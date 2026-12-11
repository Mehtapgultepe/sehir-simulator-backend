import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _os.path.join(_KOK, "tests"), _KOK]
_os.chdir(_KOK)
"""Hastane bağımlılığı, İBB hasar verisi, yönetici özeti, ilçe profili, resmî toplanma listesi, API."""
import json, subprocess, tempfile
import pandas as pd

import config

tmp = tempfile.mkdtemp()
config.HASTANE_KAPASITE_DOSYASI = _os.path.join(tmp, "kap.csv")
config.BINA_DOSYASI = _os.path.join(tmp, "yok.csv")
config.BILDIRIM_DOSYASI = _os.path.join(tmp, "bildirimler.json")
config.BILDIRIM_FOTO_KLASORU = _os.path.join(tmp, "foto")
config.HASAR_DOSYASI = _os.path.join(tmp, "deprem_senaryosu.csv")
config.YAS_DOSYASI = _os.path.join(tmp, "yas.csv")
config.OLCUM_DOSYASI = _os.path.join(tmp, "olcum.json")
config.ALAN_DURUM_DOSYASI = _os.path.join(tmp, "toplanma_durum.json")
config.DUYURU_DOSYASI = _os.path.join(tmp, "duyurular.json")
config.GERI_BILDIRIM_DOSYASI = _os.path.join(tmp, "anket.json")
config.VAPID_DOSYASI = _os.path.join(tmp, "vapid.json")
config.ABONELIK_DOSYASI = _os.path.join(tmp, "abonelikler.json")
config.TATBIKAT_DOSYASI = _os.path.join(tmp, "tatbikat.json")
config.IHTIYAC_DOSYASI = _os.path.join(tmp, "ihtiyaclar.json")

import hasar
import ozet_metin
from _sehir import ADIM, N, gdf, izgara, nufus
from api.servis import Simulator
from erisim import erisim_sureleri
from hastane_kaybi import bagimlilik_tablosu, erisim_yollari, iki_en_yakin
from nufus import tr_baslik

J = lambda x: json.loads(json.dumps(x, ensure_ascii=False))  # noqa: E731
G = izgara()
nf = nufus(G)

# ---------------------------------------------------------------- iki en yakın hastane = tek tek çıkarma
H = {0: "A", 7: "B", 63: "C"}
iki = iki_en_yakin(G, list(H), "travel_time")
for h in H:
    kalan = erisim_sureleri(G, {x: H[x] for x in H if x != h}, 1.0, "travel_time")
    for d, e in iki.items():
        if e[0][1] == h:
            beklenen = kalan.get(d)
            if beklenen is None:
                assert len(e) == 1
            else:
                assert abs(e[1][0] - beklenen) < 1e-9, (h, d, e, beklenen)
tablo = {r["Hastane"]: r for r in bagimlilik_tablosu(G, H, nf["dugum_nufus"], "travel_time")}
assert sum(r["Hizmet ettiği nüfus"] for r in tablo.values()) == 6400
assert tablo["A"]["Kopan nüfus"] == 0 and tablo["A"]["Süre artışı (dk)"] > 0 and tablo["A"]["Yedek hastane"] in ("B", "C")

# köprü kapalı ve tek hastane solda: sağ yarı kopuk; sol hastanenin yedeği yok
kopru = [(4 * N + 3, 4 * N + 4, 0), (4 * N + 4, 4 * N + 3, 0)]
from erisim import yollari_kapat
Gk = yollari_kapat(G, kopru)
t1 = bagimlilik_tablosu(Gk, {0: "Sol"}, nf["dugum_nufus"], "travel_time")
assert t1[0]["Hizmet ettiği nüfus"] == 3200 and t1[0]["Kopan nüfus"] == 3200 and t1[0]["Kişi-dakika kaybı"] == 3200 * 30

kenar_parca = {}
for i, (u, v, k) in enumerate(G.edges(keys=True)):
    kenar_parca[(u, v, k)] = (min(u, v), max(u, v))
ey = erisim_yollari(G, 0, {0: "Sol", 63: "Sağ"}, nf["dugum_nufus"], "travel_time", kenar_parca)
assert ey and ey[0][1] >= ey[-1][1]
assert ey[0][0] in {(0, 1), (0, N)}  # hastanenin kapısındaki parça en çok kişiyi taşır

# ---------------------------------------------------------------- İBB deprem senaryosu dosyası
# cp1254 kodlamalı, latin-1 ile bozulmuş başlık/ad (portal dosyalarında görülen biçim)
csv_metin = ("id;ilce_adi;mahalle_adi;mahalle_kodu;cok_agir_hasarli_bina_sayisi;agir_hasarli_bina_sayisi;"
             "orta_hasarli_bina_sayisi;hafif_hasarli_bina_sayisi;can_kaybi_sayisi;agir_yarali_sayisi;"
             "hafif_yarali_sayisi\n"
             "1;TEST;SOL;1;10;30;50;80;5;40;100\n"
             "2;TEST;SAÐ;2;2;6;20;40;1;8;30\n"
             "3;BAÞKA;SOL;3;999;999;9;9;9;999;9\n")
with open(config.HASAR_DOSYASI, "wb") as f:
    f.write(csv_metin.encode("latin-1"))
tablo = hasar.hasar_tablosu_oku(config.HASAR_DOSYASI, "Test")
assert set(tablo) == {"sol", "sag"} and tablo["sag"]["ad"] == "Sağ"
assert tablo["sol"]["cok_agir"] == 10 and tablo["sol"]["agir"] == 30 and tablo["sol"]["agir_yarali"] == 40
mb = {"sol": ("Sol Mahalle", 3200), "sag": ("Sağ Mahalle", 3200)}
eslesen, eslesmeyen = hasar.mahalle_esle(tablo, mb)
assert set(eslesen) == {"sol", "sag"} and not eslesmeyen
carp = hasar.mahalle_carpanlari(eslesen, mb)
# yoğunluk sol 40/3200, sağ 8/3200; ortalama 24/3200 → 1,667 ve 0,333
assert abs(carp["sol"] - 40 / 24) < 0.01 and abs(carp["sag"] - 8 / 24) < 0.01
assert hasar.mahalle_carpanlari(eslesen, mb, sinir=(0.5, 1.5)) == {"sol": 1.5, "sag": 0.5}
yt = hasar.yarali_talebi(nf["paylar"], eslesen, mb)
assert abs(sum(yt.values()) - 48) < 1e-6
try:
    with open(_os.path.join(tmp, "bos.csv"), "w") as f:
        f.write("a;b\n1;2\n")
    hasar.hasar_tablosu_oku(_os.path.join(tmp, "bos.csv")); raise AssertionError
except ValueError:
    pass

config.ILCE = "Test, İstanbul, Türkiye"
hst = gdf(["Sol Hastane"], [29.0], [40.98], beds=["200"])
top = gdf(["Sol Park", "Sağ Park"], [29.0, 29.0 + 7 * ADIM], [40.98 + 7 * ADIM, 40.98 + 7 * ADIM], alan_m2=[2000.0, 500.0])
kritik = [{"yol": "Köprü", "zarar_puani": 999, "kisi_dakika_kaybi": 1000, "parca_sayisi": 2}]
s = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=kritik, nufus=nf)
hb = J(s.bilgi())["hasar"]
assert hb["var"] and hb["agir_yarali"] == 48 and hb["mahalle_sayisi"] == 2
hk = J(s.hastane_kapasitesi([], 8, 0.5, 30, talep_kaynagi="ibb"))
assert hk["ozet"]["talep"] == 48 and hk["talep_kaynagi"].startswith("İBB")
af = J(s.afet([], 8, 1.0, 3, hasar_kullan=True))
assert af["hasar_kaynagi"] and "ozet" in af
_os.remove(config.HASAR_DOSYASI)
assert J(s.bilgi())["hasar"]["var"] is False
for f in (lambda: s.afet([], 8, 1.0, 3, hasar_kullan=True), lambda: s.hastane_kapasitesi([], 8, 1, 30, talep_kaynagi="ibb")):
    try:
        f(); raise AssertionError
    except ValueError:
        pass

# ---------------------------------------------------------------- servis: bağımlılık, erişim yolları
hb = J(s.hastane_bagimlilik([], 8))
assert hb["hastaneler"][0]["Hastane"] == "Sol Hastane" and hb["hastaneler"][0]["Hizmet ettiği nüfus"] == 6400
ey = J(s.hastane_erisim_yollari(list(s.h_dugum)[0], [], 8, 3))
assert ey["yollar"] and ey["yollar"][0]["tasinan_kisi"] > 0 and ey["yollar"][0]["parcalar"]
assert any(y["yol"] == "Köprü" for y in J(s.hastane_erisim_yollari(list(s.h_dugum)[0], [], 8, 20))["yollar"])
try:
    s.hastane_erisim_yollari(12345, [], 8); raise AssertionError
except ValueError:
    pass

# ---------------------------------------------------------------- yönetici özeti
oz = J(s.yonetici_ozeti(s.yol_ara("Köprü"), 8, anahtar_api=""))
assert oz["kaynak"] == "kural" and any("Köprü" in p for p in oz["paragraflar"])
assert any("3.200" in p for p in oz["paragraflar"])  # sağ yarı kopuk
assert any("Köprü" in o for o in oz["oneriler"])
g = oz["gercekler"]


class Yanit:
    def __init__(self, govde):
        self.govde = govde

    def read(self):
        return json.dumps(self.govde).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def ac_ile(metin, gorulen=None):
    def ac(istek, timeout):
        if gorulen is not None:
            gorulen.append(json.loads(istek.data))
        return Yanit({"content": [{"type": "text", "text": metin}]})
    return ac


istekler = []
dogru = json.dumps({"paragraflar": [f"Köprü kapalı; {g['kopan_nufus']:,} kişi hastaneye ulaşamıyor.".replace(",", ".")],
                    "oneriler": ["Köprü öncelikle açılmalı."]}, ensure_ascii=False)
y = ozet_metin.ozet_uret(g, "anahtar", ac=ac_ile(dogru, istekler))
assert y["kaynak"] == "yapay_zeka" and istekler and istekler[0]["model"] == config.OZET_MODELI
assert json.loads(istekler[0]["messages"][0]["content"]) == g
uydurma = json.dumps({"paragraflar": ["Tam 98765 kişi etkilendi."], "oneriler": ["x"]})
assert ozet_metin.ozet_uret(g, "anahtar", ac=ac_ile(uydurma))["kaynak"] == "kural"
assert ozet_metin.ozet_uret(g, "anahtar", ac=ac_ile("JSON değil"))["kaynak"] == "kural"


def kopuk(istek, timeout):
    raise TimeoutError()


assert ozet_metin.ozet_uret(g, "anahtar", ac=kopuk)["kaynak"] == "kural"
bos = ozet_metin.kural_tabanli(ozet_metin.gercekler("X", "08:00", [], 0, {"ort_sure_sonra_dk": 2.0}, []))
assert "kapalı yol yok" in bos["paragraflar"][0] and bos["oneriler"]

# ---------------------------------------------------------------- Türkçe başlık, ilçe profili
assert tr_baslik("KOZYATAĞI") == "Kozyatağı" and tr_baslik("SUADİYE") == "Suadiye" and tr_baslik("19 MAYIS") == "19 Mayıs"
kod = "import config; print(config.ILCE + '|' + config.VERI_KLASORU + '|' + config.NUFUS_DOSYASI)"
r = subprocess.run([_sys.executable, "-c", kod], capture_output=True, text=True, cwd=_KOK,
                   env={**_os.environ, "ILCE_PROFILI": "basaksehir"})
assert r.stdout.strip() == "Başakşehir, İstanbul, Türkiye|veri/basaksehir|veri/basaksehir/mahalle_nufus.csv", r
r = subprocess.run([_sys.executable, "-c", kod], capture_output=True, text=True, cwd=_KOK,
                   env={**_os.environ, "ILCE_PROFILI": "olmayan"})
assert r.returncode != 0 and "profili bulunamadı" in r.stderr
from nufus import nufus_tablosu_oku
bt = nufus_tablosu_oku(_os.path.join(_KOK, "ilceler", "basaksehir", "mahalle_nufus.csv"))
assert sum(n for _, n in bt.values()) == 514900 and len(bt) == 11

# ---------------------------------------------------------------- resmî toplanma alanı listesi (--ekle)
import geopandas as gpd
from shapely.geometry import Point, box
from toplanma_alan_yukle import resmi_alanlari_ekle

sinir = _os.path.join(tmp, "sinir.geojson")
gpd.GeoDataFrame({"ad": ["ilçe"]}, geometry=[box(29.0, 40.98, 29.02, 41.0)], crs=4326).to_file(sinir, driver="GeoJSON")
tdos = _os.path.join(tmp, "toplanma.geojson")
gpd.GeoDataFrame({"name": ["OSM Park", "OSM Meydan"], "alan_m2": [1000.0, None]},
                 geometry=[Point(29.005, 40.985), Point(29.015, 40.995)], crs=4326).to_file(tdos, driver="GeoJSON")
liste = pd.DataFrame({"ALAN ADI": ["Resmî Park", "Okul Bahçesi", "Uzak Alan"], "ENLEM": ["40,9851", "40.990", "41.3"],
                      "BOYLAM": ["29,0051", "29.010", "29.5"], "ALAN (m2)": ["1.200", "800", "5000"]})
n, cikan, disarida = resmi_alanlari_ekle(liste, tdos, sinir, tampon_m=500)
yeni = gpd.read_file(tdos)
assert (n, cikan, disarida) == (2, 1, 1), (n, cikan, disarida)
assert set(yeni["name"]) == {"Resmî Park", "Okul Bahçesi", "OSM Meydan"}
assert float(yeni[yeni["name"] == "Resmî Park"]["alan_m2"].iloc[0]) == 1200
n2, _, _ = resmi_alanlari_ekle(liste.iloc[:1], tdos, sinir, tampon_m=500)  # yeniden içe aktarma eskisinin yerini alır
assert n2 == 1 and set(gpd.read_file(tdos)["name"]) == {"Resmî Park", "OSM Meydan"}

# ---------------------------------------------------------------- API: yönetici anahtarı ve uç noktalar
from fastapi.testclient import TestClient
from api import bagimlilik
from api.main import app

bagimlilik._simulator = s
c = TestClient(app)
r = c.post("/api/bildirimler", json={"lat": 40.98 + 4 * ADIM, "lon": 29.0 + 3.5 * ADIM, "tur": "yol_kapali"})
assert r.status_code == 200, r.text
kim = r.json()["id"]
_os.environ["YONETICI_ANAHTARI"] = "gizli"
assert c.get("/api/bildirimler").status_code == 401
assert c.put(f"/api/bildirimler/{kim}/durum", json={"durum": "onaylandi"}).status_code == 401
h = {"X-Yonetici-Anahtari": "gizli"}
assert c.get("/api/bildirimler", headers=h).json()["sayilar"]["bekliyor"] == 1
assert c.put(f"/api/bildirimler/{kim}/durum", json={"durum": "onaylandi"}, headers=h).json()["durum"] == "onaylandi"
assert c.put("/api/bildirimler/yok/durum", json={"durum": "onaylandi"}, headers=h).status_code == 404
assert c.get("/api/bildirimler/onayli-kapali").json()["parcalar"] == s.yol_ara("Köprü")
assert c.get("/api/bilgi").json()["yonetici_korumali"] is True
assert c.post("/api/vatandas/rota", json={"lat": 40.98, "lon": 29.002, "profil": "yasli"}).status_code == 200
assert c.post("/api/vatandas/rota", json={"lat": 40.98, "lon": 29.002, "profil": "x"}).status_code == 422
assert c.get("/api/vatandas/paket").json()["kapali_yollar"]["features"]
assert c.post("/api/hastane-bagimlilik", json={"kapali": [], "saat": 8}).status_code == 200
assert c.post("/api/yonetici-ozeti", json={"kapali": [], "saat": 8}).json()["kaynak"] in ("kural", "yapay_zeka")
assert c.post("/api/planlama/kirilgan-gruplar", json={"kapali": [], "saat": 8}).json()["var"] is True
assert c.delete(f"/api/bildirimler/{kim}", headers=h).status_code == 200
del _os.environ["YONETICI_ANAHTARI"]
print("EK ANALİZ TESTLERİ GEÇTİ")
