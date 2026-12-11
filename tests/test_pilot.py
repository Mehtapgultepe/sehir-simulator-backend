import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _os.path.join(_KOK, "tests"), _KOK]
_os.chdir(_KOK)
"""Pilot: kullanıcı anketi, ölçümler, toplanma alanı durumu, duyurular ve adım adım yürüme tarifi."""
import json, tempfile
from datetime import timedelta

import networkx as nx

import config

tmp = tempfile.mkdtemp()
config.GERI_BILDIRIM_DOSYASI = _os.path.join(tmp, "anket.json")
config.ALAN_DURUM_DOSYASI = _os.path.join(tmp, "toplanma_durum.json")
config.DUYURU_DOSYASI = _os.path.join(tmp, "duyurular.json")
config.OLCUM_DOSYASI = _os.path.join(tmp, "olcum.json")
config.BILDIRIM_DOSYASI = _os.path.join(tmp, "bildirimler.json")
config.BILDIRIM_FOTO_KLASORU = _os.path.join(tmp, "foto")
config.HASTANE_KAPASITE_DOSYASI = _os.path.join(tmp, "kap.csv")
config.BINA_DOSYASI = _os.path.join(tmp, "yok.csv")
config.YAS_DOSYASI = _os.path.join(tmp, "yas.csv")
config.TOPLANMA_ALAN_DOSYASI = _os.path.join(tmp, "toplanma_alan.csv")
config.VAPID_DOSYASI = _os.path.join(tmp, "vapid.json")
config.ABONELIK_DOSYASI = _os.path.join(tmp, "abonelikler.json")
config.TATBIKAT_DOSYASI = _os.path.join(tmp, "tatbikat.json")
config.IHTIYAC_DOSYASI = _os.path.join(tmp, "ihtiyaclar.json")

import bildirim_kayit
import geri_bildirim as gb
import json_depo
import operasyon as op
from _sehir import ADIM, N, gdf, izgara, nufus
from api.servis import Simulator
from olcum import Olcumler
from vatandas import _buyuk_harfle, tarif, yaya_grafi, yurume_rotalari

J = lambda x: json.loads(json.dumps(x, ensure_ascii=False))  # noqa: E731


def hata_verir(fn, tur=ValueError):
    try:
        fn()
    except tur:
        return True
    return False


# ---------------------------------------------------------------- json_depo
d = _os.path.join(tmp, "a", "b.json")
assert json_depo.oku(d, []) == []
json_depo.yaz(d, {"x": 1})
assert json_depo.oku(d, {}) == {"x": 1} and json_depo.oku(d, []) == []  # tür uymazsa varsayılan
open(d, "w").write("{bozuk")
assert json_depo.oku(d, []) == []

# ---------------------------------------------------------------- anket
assert hata_verir(lambda: gb.ekle({}))                                  # boş
assert hata_verir(lambda: gb.ekle({"puanlar": {"kolay": 6}}))           # aralık dışı
assert hata_verir(lambda: gb.ekle({"puanlar": {"kolay": True}}))        # bool sayı değil
assert hata_verir(lambda: gb.ekle({"puanlar": {"bilinmeyen": 3}}))
k1 = gb.ekle({"puanlar": {"kolay": 5, "guven": 4, "kullanir": 2}, "profil": "yasli", "cihaz": "telefon",
              "rota_gosterildi": True, "yorum": "  çok   iyi  "})
assert k1["yorum"] == "çok iyi" and k1["profil"] == "yasli" and len(k1["id"]) == 12
k2 = gb.ekle({"puanlar": {"kolay": 3, "guven": None}, "profil": "ucan", "cihaz": "tablet"})
assert k2["profil"] is None and k2["cihaz"] is None and k2["puanlar"] == {"kolay": 3}
gb.ekle({"yorum": "x" * 900})
kayitlar = gb.listele()
assert len(kayitlar) == 3 and len(kayitlar[0]["yorum"]) == gb.YORUM_EN_FAZLA
o = gb.ozet(kayitlar)
assert o["toplam"] == 3 and o["yorumlu"] == 2 and o["rota_gorup_yanitlayan"] == 1
assert o["sorular"]["kolay"]["yanit"] == 2 and o["sorular"]["kolay"]["ortalama"] == 4.0
assert o["sorular"]["kolay"]["olumlu_yuzde"] == 50.0 and o["sorular"]["kolay"]["dagilim"]["5"] == 1
assert o["sorular"]["guven"]["yanit"] == 1 and o["sorular"]["kullanir"]["olumlu_yuzde"] == 0.0
assert o["profil"]["yasli"] == 1 and o["profil"]["bilinmiyor"] == 2 and o["cihaz"]["telefon"] == 1
assert gb.sil(k2["id"]) and not gb.sil(k2["id"]) and gb.ozet(gb.listele())["toplam"] == 2
assert gb.ozet([])["sorular"]["kolay"]["ortalama"] is None

# ---------------------------------------------------------------- ölçümler
od = _os.path.join(tmp, "olc.json")
m = Olcumler(od, yazma_araligi=0)
for i in range(1, 101):
    m.rota(float(i), "basarili", "standart", 10.0)
m.rota(500.0, "rotasiz", "yasli")
m.rota(5.0, "hata", "tekerlekli")
m.paket(); m.paket()
z = m.ozet()
assert z["rota_istegi"] == 102 and z["rota_basarili"] == 100 and z["rota_bulunamadi"] == 1 and z["rota_hata"] == 1
assert z["basari_yuzde"] == round(100 * 100 / 102, 1) and z["ort_yurume_dk"] == 10.0
assert z["yanit_medyan_ms"] == 50.0 and z["yanit_p95_ms"] == 96.0  # 1..100, 5, 500 sıralı
assert z["profil"] == {"standart": 100, "yasli": 1, "tekerlekli": 1} and z["paket_indirme"] == 2
assert Olcumler(od).ozet()["rota_istegi"] == 102  # diske yazıldı, yeniden okunur
m.sifirla()
assert m.ozet()["rota_istegi"] == 0 and m.ozet()["basari_yuzde"] is None and Olcumler(od).ozet()["paket_indirme"] == 0
yavas = Olcumler(_os.path.join(tmp, "yavas.json"), yazma_araligi=3600)
yavas.rota(1.0, "basarili")          # ilk kayıt hemen yazılır
yavas.rota(1.0, "basarili")          # sonraki aralık dolmadan yazılmaz
assert Olcumler(yavas.dosya).ozet()["rota_istegi"] == 1
yavas.kapat()
assert Olcumler(yavas.dosya).ozet()["rota_istegi"] == 2

# ---------------------------------------------------------------- toplanma alanı durumu
assert hata_verir(lambda: op.alan_durum_yaz(5, "yarim"))
op.alan_durum_yaz(5, "dolu", "  kapasite   doldu ")
op.alan_durum_yaz(7, "kapali")
dur = op.alan_durumlari()
assert dur["5"]["durum"] == "dolu" and dur["5"]["not"] == "kapasite doldu" and op.kullanilamaz(dur) == {5, 7}
assert op.alan_durum_yaz(5, "acik")["durum"] == "acik" and "5" not in op.alan_durumlari()
op.alan_durum_yaz(7, "acik")
assert op.alan_durumlari() == {}

# ---------------------------------------------------------------- duyurular
assert hata_verir(lambda: op.duyuru_ekle("   "))
assert hata_verir(lambda: op.duyuru_ekle("x", "felaket"))
d1 = op.duyuru_ekle("Su dağıtımı saat 14'te", "bilgi")
d2 = op.duyuru_ekle("Köprü yolu kapalı", "acil", sure_saat=2)
assert d1["bitis"] is None and d2["bitis"] > d2["olusturma"]
assert [d["id"] for d in op.duyurular()] == [d2["id"], d1["id"]]       # acil önce
ileri = json_depo.simdi() + timedelta(hours=3)
assert [d["id"] for d in op.duyurular(simdi=ileri)] == [d1["id"]]       # süresi dolan düşer
assert [d["aktif"] for d in op.duyurular(hepsi=True, simdi=ileri)] == [False, True]  # acil (süresi dolmuş) önce
assert json_depo.zaman_coz(d1["olusturma"]).utcoffset() is not None                  # saat dilimli
assert json_depo.zaman_coz("2026-01-01T10:00:00").tzinfo is not None                # eski kayıt yerel sayılır
assert len(op.duyuru_ekle("a" * 400)["metin"]) == op.METIN_EN_FAZLA
assert op.duyuru_sil(d1["id"]) and not op.duyuru_sil(d1["id"])

# ---------------------------------------------------------------- tarif
G = izgara()
Y = yaya_grafi(G_arac=G)
r = yurume_rotalari(Y, 4 * N + 7, {0: "Sol Park"}, baslangic_m=40)[0]
yonler = [a["yon"] for a in r["tarif"]]
assert yonler == ["basla", "basla", "duz", "sol", "sag", "var"], yonler
assert r["tarif"][1]["metin"] == "Yatay 4 boyunca 450 m yürüyün." and r["tarif"][-1]["metin"].startswith("Sol Park")
assert sum(a["mesafe_m"] for a in r["tarif"][1:]) == r["mesafe_m"]
assert yurume_rotalari(Y, 1, {0: "P"})[0]["tarif"][0]["yon"] == "basla"   # yakın başlangıçta yaklaşma adımı yok
assert tarif(Y, [0], "P") == [{"yon": "var", "tip": "var", "metin": "P toplanma alanına vardınız.", "mesafe_m": 0}]
assert [a["tip"] for a in r["tarif"]] == ["yaklas", "yol", "yol", "yol", "yol", "var"]
assert r["tarif"][1]["ad"] == "Yatay 4" and r["tarif"][1]["yol_turu"] is None and r["tarif"][1]["merdiven"] is False
assert _buyuk_harfle("isimsiz yol") == "İsimsiz yol" and _buyuk_harfle("") == ""

# kısa adsız geçit ayrı adım olmaz; adsız yaya yolu ve merdiven doğru adlandırılır; liste halindeki ad
K = nx.MultiDiGraph()
for i, (x, y) in enumerate([(29.0, 41.0), (29.002, 41.0), (29.00205, 41.0), (29.004, 41.0), (29.004, 41.002),
                            (29.004, 41.003)]):
    K.add_node(i, x=x, y=y)
K.add_edge(0, 1, length=170, name="['A Sokak', 'Eski Ad']", highway="residential")
K.add_edge(1, 2, length=5, highway="footway")
K.add_edge(2, 3, length=165, name="A Sokak", highway="residential")
K.add_edge(3, 4, length=220, highway="footway")
K.add_edge(4, 5, length=110, highway="steps")
YK = yaya_grafi(G_yaya=K)
t = tarif(YK, [0, 1, 2, 3, 4, 5], "Park")
assert [a["yon"] for a in t] == ["basla", "sol", "duz", "var"], t
assert t[0]["metin"] == "A Sokak boyunca 340 m yürüyün." and t[0]["mesafe_m"] == 340
assert t[1]["metin"] == "Sola dönün, yaya yolu üzerinden 220 m yürüyün."
assert t[2]["metin"] == "Düz devam edin, merdivenleri kullanarak 110 m ilerleyin."
uzun = nx.MultiDiGraph()
uzun.add_node(0, x=29.0, y=41.0); uzun.add_node(1, x=29.02, y=41.0)
uzun.add_edge(0, 1, length=1540, name="Uzun Cadde")
assert tarif(yaya_grafi(G_arac=uzun), [0, 1], "P")[0]["metin"] == "Uzun Cadde boyunca 1,5 km yürüyün."

# ---------------------------------------------------------------- servis: rota dolu alanı atlar, paket, ölçüm özeti
hst = gdf(["Sol Hastane", "Sağ Hastane"], [29.0, 29.0 + 7 * ADIM], [40.98, 40.98], beds=["200", "100"])
top = gdf(["Sol Park", "Sağ Park"], [29.0, 29.0 + 7 * ADIM], [40.98 + 7 * ADIM, 40.98 + 7 * ADIM],
          alan_m2=[2000.0, 500.0])
s = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=None, nufus=nufus(G))
nokta = (40.98 + 7 * ADIM, 29.0 + 1 * ADIM)                 # Sol Park'a çok yakın
v = J(s.vatandas_rota(*nokta, "standart"))
assert v["rotalar"][0]["hedef"] == "Sol Park" and v["rotalar"][0]["tarif"][-1]["yon"] == "var"
sol = next(a for a in s.toplanma_durumlari() if a["ad"] == "Sol Park")
assert sol["durum"] == "acik"
assert s.alan_durum_degistir(sol["dugum"], "dolu", "doldu")["durum"] == "dolu"
assert hata_verir(lambda: s.alan_durum_degistir(999999, "dolu"), KeyError)
v2 = J(s.vatandas_rota(*nokta, "standart"))
assert {r["hedef"] for r in v2["rotalar"]} == {"Sağ Park"}
assert any("dolu ya da kapalı" in u for u in v2["uyarilar"])
assert s.toplanma_durumlari()[0]["durum"] == "dolu"                  # dolu/kapalı olanlar listede önce
p = J(s.vatandas_paketi())
assert {a["ad"]: a["durum"] for a in p["toplanma"]} == {"Sol Park": "dolu", "Sağ Park": "acik"}
assert p["duyurular"] and p["duyurular"][0]["seviye"] == "acil" and set(p["anket_sorulari"]) == set(gb.SORULAR)
assert p["kvkk_iletisim"] is None and p["veri_saklama"]["bildirim_istemci_sn"] == config.BILDIRIM_SINIRI[1]
s.alan_durum_degistir(sol["dugum"], "acik")
assert J(s.vatandas_rota(*nokta, "standart"))["rotalar"][0]["hedef"] == "Sol Park"

# anket hız sınırı (istemci başına)
for _ in range(config.GERI_BILDIRIM_SINIRI[0]):
    s.geri_bildirim_ekle({"puanlar": {"kolay": 4}}, "1.2.3.4")
assert hata_verir(lambda: s.geri_bildirim_ekle({"puanlar": {"kolay": 4}}, "1.2.3.4"))
s.geri_bildirim_ekle({"puanlar": {"kolay": 4}}, "5.6.7.8")

# bildirim kararı süresi ve çevrimdışı kuyruk sayımı
b1 = s.bildirim_ekle(40.98 + 4 * ADIM, 29.0 + 3.5 * ADIM, "yol_kapali", kuyruktan=True)
b2 = s.bildirim_ekle(40.98 + 2 * ADIM, 29.0 + 1.5 * ADIM, "enkaz")
assert b1["kuyruktan"] is True and b2["kuyruktan"] is False
s.bildirim_durum(b1["id"], "onaylandi")
po = J(s.pilot_ozeti())
assert po["bildirim"]["toplam"] == 2 and po["bildirim"]["onaylanan"] == 1 and po["bildirim"]["bekleyen"] == 1
assert po["bildirim"]["cevrimdisi_kuyruktan"] == 1 and po["bildirim"]["karar_medyan_dk"] is not None
assert po["geri_bildirim"]["toplam"] == 2 + config.GERI_BILDIRIM_SINIRI[0] + 1
assert po["saha"] == {"dolu_alan": 0, "kapali_alan": 0, "aktif_duyuru": 2, "anlik_uyari_abone": 0,
                     "ihtiyac_raporlu_alan": 0}
assert po["olcum"]["rota_istegi"] == 0   # sayaçlar API katmanında artar (bkz. api/routers/vatandas.py)
assert bildirim_kayit.getir(b1["id"])["kuyruktan"] is True

# ---------------------------------------------------------------- API: rota ölçümü ve yönetici koruması
from fastapi.testclient import TestClient
from api import bagimlilik
import api.main as ana

bagimlilik._simulator = s
s.olcum = Olcumler(_os.path.join(tmp, "api_olcum.json"), yazma_araligi=0)
c = TestClient(ana.app)
assert c.post("/api/vatandas/rota", json={"lat": nokta[0], "lon": nokta[1], "profil": "yasli"}).status_code == 200
assert c.post("/api/vatandas/rota", json={"lat": 41.5, "lon": 29.5}).status_code == 400
assert c.get("/api/vatandas/paket").status_code == 200
oz = c.get("/api/pilot-olcumleri").json()["olcum"]
assert oz["rota_istegi"] == 2 and oz["rota_basarili"] == 1 and oz["rota_hata"] == 1 and oz["paket_indirme"] == 1
assert oz["profil"] == {"yasli": 1, "standart": 1}
assert c.post("/api/geri-bildirim", json={"puanlar": {"kolay": 9}}).status_code == 422
assert c.post("/api/geri-bildirim", json={"puanlar": {"kolay": 5}, "cihaz": "telefon"},
              headers={"x-forwarded-for": "9.9.9.9"}).status_code == 200
assert c.put(f"/api/toplanma-durum/{sol['dugum']}", json={"durum": "kapali", "not": "hasar"}).json()["not"] == "hasar"
assert c.put("/api/toplanma-durum/123456789", json={"durum": "dolu"}).status_code == 404
assert c.post("/api/duyurular", json={"metin": "Deneme", "seviye": "uyari", "sure_saat": 1}).status_code == 200
assert any(d["metin"] == "Deneme" for d in c.get("/api/duyurular").json())
_os.environ["YONETICI_ANAHTARI"] = "gizli"
try:
    assert c.get("/api/pilot-olcumleri").status_code == 401
    assert c.get("/api/geri-bildirim").status_code == 401
    assert c.post("/api/duyurular", json={"metin": "x"}).status_code == 401
    assert c.put(f"/api/toplanma-durum/{sol['dugum']}", json={"durum": "acik"}).status_code == 401
    assert c.get("/api/toplanma-durum").status_code == 200 and c.get("/api/duyurular").status_code == 200
    assert c.get("/api/geri-bildirim", headers={"X-Yonetici-Anahtari": "gizli"}).json()["ozet"]["toplam"] > 0
    assert c.delete("/api/pilot-olcumleri", headers={"X-Yonetici-Anahtari": "gizli"}).json()["olcum"]["rota_istegi"] == 0
finally:
    del _os.environ["YONETICI_ANAHTARI"]
print("tamam")
