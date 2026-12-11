import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _os.path.join(_KOK, "tests"), _KOK]
_os.chdir(_KOK)
"""Vatandaş rotaları, yaya ağı, merdiven ve kapalı yol eşlemesi, bildirimler, kırılgan gruplar."""
import base64, io, json, tempfile
import networkx as nx
from PIL import Image
from shapely.geometry import LineString

import config

tmp = tempfile.mkdtemp()
config.HASTANE_KAPASITE_DOSYASI = _os.path.join(tmp, "kap.csv")
config.BINA_DOSYASI = _os.path.join(tmp, "yok.csv")
config.BILDIRIM_DOSYASI = _os.path.join(tmp, "bildirimler.json")
config.BILDIRIM_FOTO_KLASORU = _os.path.join(tmp, "foto")
config.YAS_DOSYASI = _os.path.join(tmp, "yas.csv")
config.TOPLANMA_ALAN_DOSYASI = _os.path.join(tmp, "toplanma_alan.csv")
config.ALAN_DURUM_DOSYASI = _os.path.join(tmp, "toplanma_durum.json")
config.DUYURU_DOSYASI = _os.path.join(tmp, "duyurular.json")
config.OLCUM_DOSYASI = _os.path.join(tmp, "olcum.json")
config.VAPID_DOSYASI = _os.path.join(tmp, "vapid.json")
config.ABONELIK_DOSYASI = _os.path.join(tmp, "abonelikler.json")
config.TATBIKAT_DOSYASI = _os.path.join(tmp, "tatbikat.json")
config.IHTIYAC_DOSYASI = _os.path.join(tmp, "ihtiyaclar.json")

import bildirim_kayit
from _sehir import ADIM, N, gdf, izgara, nufus
from api.servis import Simulator
from vatandas import (NoktaBulucu, kapali_yaya_kenarlari, mesafe_m, yaya_grafi, yurume_mesafeleri,
                      yurume_rotalari)

J = lambda x: json.loads(json.dumps(x, ensure_ascii=False))  # noqa: E731
G = izgara()

# ---------------------------------------------------------------- yaya grafı (araç ağından)
Y = yaya_grafi(G_arac=G)
assert isinstance(Y, nx.Graph) and not Y.is_directed()
assert Y.number_of_edges() == G.number_of_edges() // 2
assert not Y.graph["merdiven_bilgisi"] and not Y.graph["ayri_ag"]
assert Y[0][1]["uzunluk"] == 150 and Y[0][1]["merdivensiz"] == 150

# tek yön yol araçta tek yönlü ama yaya iki yönde yürür
T = nx.MultiDiGraph()
T.add_node(1, x=29.0, y=41.0); T.add_node(2, x=29.001, y=41.0)
T.add_edge(1, 2, length=80)
YT = yaya_grafi(G_arac=T)
assert nx.shortest_path_length(YT, 2, 1, weight="uzunluk") == 80

# rotalar: hedef sol alt köşe ve sağ üst köşe; köprü yoksa sağdan sola yol yok
hedef = {0: "Sol Park", 63: "Sağ Park"}
r = yurume_rotalari(Y, 1, hedef, hiz_kmh=6.0)
assert r and r[0]["hedef"] == "Sol Park" and r[0]["mesafe_m"] == 150
assert abs(r[0]["dakika"] - 150 / (6000 / 60)) < 0.05
assert len({tuple(x["dugumler"]) for x in r}) == len(r) <= 3
assert [x["dakika"] for x in r] == sorted(x["dakika"] for x in r)
assert r[0]["koordinatlar"][0] == [40.98, 29.002]

kopru = [(4 * N + 3, 4 * N + 4, 0), (4 * N + 4, 4 * N + 3, 0)]
kapali = kapali_yaya_kenarlari(Y, kopru, G)
assert kapali == [(4 * N + 3, 4 * N + 4)]
sag = yurume_rotalari(Y, 4 * N + 7, {0: "Sol Park"}, kapali)
assert sag == []  # köprü kapalı: sağ yarıdan sol parka yürünemez
m, en_yakin = yurume_mesafeleri(Y, [0, 63], kapali)
assert en_yakin[4 * N + 7] == 63 and en_yakin[1] == 0 and m[0] == 0

# ---------------------------------------------------------------- ayrı yaya ağı: merdiven ve geometrik eşleme
YG = nx.MultiDiGraph()
for d, v in G.nodes(data=True):
    YG.add_node(d, **v)
for u, v, k, e in G.edges(keys=True, data=True):
    YG.add_edge(u, v, length=e["length"], highway="footway")
# 0 ile 9 arasında merdivenli kestirme (köşegen) — normal yürüyüşte daha kısa
for u, v in ((0, 9), (9, 0)):
    YG.add_edge(u, v, length=100, highway="steps")
YA = yaya_grafi(G_arac=G, G_yaya=YG)
assert YA.graph["merdiven_bilgisi"] and YA.graph["ayri_ag"] and YA[0][9]["merdiven"]
assert YA[0][9]["merdivensiz"] is None
st = yurume_rotalari(YA, 9, {0: "Park"}, merdiven_serbest=True)
tk = yurume_rotalari(YA, 9, {0: "Park"}, merdiven_serbest=False)
assert st[0]["mesafe_m"] == 100 and st[0]["merdiven"]
assert tk[0]["mesafe_m"] == 300 and not tk[0]["merdiven"]
# paralel merdivensiz yol varsa parça geçilebilir kalır
YG2 = YG.copy(); YG2.add_edge(0, 9, length=180, highway="footway")
YA2 = yaya_grafi(G_arac=G, G_yaya=YG2)
assert not YA2[0][9]["merdiven"] and YA2[0][9]["merdivensiz"] == 180 and YA2[0][9]["uzunluk"] == 100

# geometrik eşleme: kapalı köprü (geometrili) yalnız üzerindeki yaya parçasını kapatır
G[4 * N + 3][4 * N + 4][0]["geometry"] = LineString([(29.0 + 3 * ADIM, 40.98 + 4 * ADIM),
                                                     (29.0 + 4 * ADIM, 40.98 + 4 * ADIM)])
kp = kapali_yaya_kenarlari(YA, kopru, G, yakinlik_m=12)
assert {tuple(sorted(e)) for e in kp} == {(4 * N + 3, 4 * N + 4)}, kp

b = NoktaBulucu(Y)
d, uz = b.en_yakin(40.98 + 0.00001, 29.0)
assert d == 0 and uz < 2
assert abs(mesafe_m(41.0, 29.0, 41.001, 29.0) - 111.2) < 0.5

# ---------------------------------------------------------------- servis: vatandaş rotası ve bildirimler
hst = gdf(["Sol Hastane", "Sağ Hastane"], [29.0, 29.0 + 7 * ADIM], [40.98, 40.98], beds=["200", "100"])
top = gdf(["Sol Park", "Sağ Park"], [29.0, 29.0 + 7 * ADIM], [40.98 + 7 * ADIM, 40.98 + 7 * ADIM],
          alan_m2=[2000.0, 500.0])
s = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=None, nufus=nufus(G))
b = J(s.bilgi())
assert b["yaya_agi_var"] is False and b["yurume_profilleri"]["yasli"]["hiz_kmh"] < b["yurume_profilleri"]["standart"]["hiz_kmh"]
assert b["hasar"]["var"] is False and b["yonetici_korumali"] is False

v = J(s.vatandas_rota(40.98 + 7 * ADIM, 29.0 + 1 * ADIM, "standart"))
assert v["rotalar"][0]["hedef"] == "Sol Park" and v["rotalar"][0]["kapasite_kisi"] == 1000
assert v["rotalar"][0]["koordinatlar"][0] == [round(40.98 + 7 * ADIM, 6), round(29.0 + ADIM, 6)]
assert v["hastane"]["ad"] == "Sol Hastane" and v["kapali_parca_sayisi"] == 0
yv = J(s.vatandas_rota(40.98 + 7 * ADIM, 29.0 + 1 * ADIM, "yasli"))
assert yv["rotalar"][0]["dakika"] > v["rotalar"][0]["dakika"]
tv = J(s.vatandas_rota(40.98 + 7 * ADIM, 29.0 + 1 * ADIM, "tekerlekli"))
assert any("merdiven" in u for u in tv["uyarilar"])  # yaya ağı yok: merdiven bilinmiyor uyarısı
try:
    s.vatandas_rota(41.5, 29.5, "standart"); raise AssertionError("uzak nokta kabul edildi")
except ValueError:
    pass
try:
    s.vatandas_rota(40.98, 29.0, "ucan"); raise AssertionError("geçersiz profil kabul edildi")
except ValueError:
    pass

# bildirim: köprünün üzerine
im = Image.new("RGB", (40, 30), (10, 200, 10))
exif = Image.Exif(); exif[0x010F] = "GizliCihaz"
ham = io.BytesIO(); im.save(ham, "JPEG", exif=exif.tobytes())
assert b"GizliCihaz" in ham.getvalue()
foto = "data:image/jpeg;base64," + base64.b64encode(ham.getvalue()).decode()
k = J(s.bildirim_ekle(40.98 + 4 * ADIM, 29.0 + 3.5 * ADIM, "enkaz", "  bina   yıkıldı  ", foto, "1.2.3.4"))
assert k["parca"] == s.yol_ara("Köprü")[0] and k["aciklama"] == "bina yıkıldı" and k["foto"]
assert k["durum"] == "bekliyor" and k["yol_adi"] == "Köprü"
temiz = open(bildirim_kayit.foto_yolu(k["id"]), "rb").read()
assert temiz[:2] == b"\xff\xd8" and b"GizliCihaz" not in temiz  # EXIF silindi
assert s.onayli_kapali() == []
s.bildirim_durum(k["id"], "onaylandi", "ekip doğruladı")
assert s.onayli_kapali() == s.yol_ara("Köprü")
assert s.bildirim_sayilari() == {"bekliyor": 0, "onaylandi": 1, "reddedildi": 0}
# onaylı kapalı köprü: sağ yarıdaki kişi artık sol parka gidemez, sağ parka yönlenir
vk = J(s.vatandas_rota(40.98 + 4 * ADIM, 29.0 + 4 * ADIM, "standart"))
assert vk["kapali_parca_sayisi"] == 1 and all(r["hedef"] == "Sağ Park" for r in vk["rotalar"])
p = J(s.vatandas_paketi())
assert len(p["kapali_yollar"]["features"]) == 1 and len(p["toplanma"]) == 2 and p["toplanma"][0]["kapasite_kisi"]
for hatali in ({"tur": "uydurma"},):
    try:
        bildirim_kayit.ekle({"lat": 1, "lon": 1, "parca": 0, "uclar": [0, 1], **hatali}); raise AssertionError
    except bildirim_kayit.BildirimHatasi:
        pass
for kotu in ("data:image/gif;base64,AAAA", "data:image/png;base64,bm90IGFuIGltYWdl"):
    try:
        bildirim_kayit.foto_coz(kotu); raise AssertionError(kotu)
    except bildirim_kayit.BildirimHatasi:
        pass
try:
    s.bildirim_ekle(41.5, 29.5, "yol_kapali", istemci="5.5.5.5"); raise AssertionError("yolsuz konum")
except ValueError:
    pass
sinir = bildirim_kayit.HizSiniri(2, 60)
assert sinir.izin("a", 0) and sinir.izin("a", 1) and not sinir.izin("a", 2) and sinir.izin("b", 2)
assert sinir.izin("a", 62)
assert bildirim_kayit.foto_yolu("../../etc/passwd") is None
assert bildirim_kayit.sil(k["id"]) and bildirim_kayit.foto_yolu(k["id"]) is None and not bildirim_kayit.sil(k["id"])

# ---------------------------------------------------------------- kırılgan gruplar
with open(config.YAS_DOSYASI, "w", encoding="utf-8") as f:
    f.write("Mahalle;Toplam_65_Yas_ve_Uzeri;Erkek_65_Yas_ve_Uzeri\nSOL MAHALLE;300;100\nSAĞ MAHALLE;900;400\nTOPLAM;1200;500\n")
kg = J(s.kirilgan([], 8))
assert kg["var"] and kg["ozet"]["yas_verisi"] and kg["ozet"]["ilce_yasli"] == 1200
sag = next(m for m in kg["mahalleler"] if m["Mahalle"] == "Sağ Mahalle")
assert sag["65+ nüfus"] == 900 and sag["65+ oranı (%)"] == round(100 * 900 / 3200, 1)
assert sag["Toplanmaya ort. yaşlı yürüyüşü (dk)"] > 0
# köprü kapalıyken de iki yarının kendi parkı var: kimse kopmaz
kg2 = J(s.kirilgan(s.yol_ara("Köprü"), 8))
assert all(m["Toplanmaya ulaşamayan"] == 0 for m in kg2["mahalleler"])
_os.remove(config.YAS_DOSYASI)
kg3 = J(s.kirilgan([], 8))
assert kg3["ozet"]["yas_verisi"] is False and kg3["mahalleler"][0]["65+ nüfus"] is None

# ayrı yaya ağıyla servis (merdivenli kestirme) ve kırılgan grup analizi
s2 = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=None, nufus=nufus(G), yaya=YG)
st = J(s2.vatandas_rota(40.98 + ADIM, 29.0 + ADIM, "standart"))
tk = J(s2.vatandas_rota(40.98 + ADIM, 29.0 + ADIM, "tekerlekli"))
assert st["merdiven_bilgisi"] and not any("merdiven" in u for u in tk["uyarilar"])
assert J(s2.kirilgan([], 8))["ozet"]["yaya_agi"] is True
print("VATANDAŞ TESTLERİ GEÇTİ")
