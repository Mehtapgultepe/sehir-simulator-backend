import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _os.path.join(_KOK, "tests"), _KOK]
_os.chdir(_KOK)
"""Tatbikat modu (tek tıkla deprem senaryosu) ve telefona anlık uyarı (Web Push)."""
import json, tempfile

import config

tmp = tempfile.mkdtemp()
for ad, dosya in [("GERI_BILDIRIM_DOSYASI", "anket.json"), ("ALAN_DURUM_DOSYASI", "toplanma_durum.json"),
                  ("DUYURU_DOSYASI", "duyurular.json"), ("OLCUM_DOSYASI", "olcum.json"),
                  ("BILDIRIM_DOSYASI", "bildirimler.json"), ("BILDIRIM_FOTO_KLASORU", "foto"),
                  ("HASTANE_KAPASITE_DOSYASI", "kap.csv"), ("BINA_DOSYASI", "yok.csv"), ("YAS_DOSYASI", "yas.csv"),
                  ("TOPLANMA_ALAN_DOSYASI", "toplanma_alan.csv"), ("HASAR_DOSYASI", "yok_hasar.csv"),
                  ("VAPID_DOSYASI", "vapid.json"), ("ABONELIK_DOSYASI", "abonelikler.json"),
                  ("TATBIKAT_DOSYASI", "tatbikat.json"), ("IHTIYAC_DOSYASI", "ihtiyaclar.json")]:
    setattr(config, ad, _os.path.join(tmp, dosya))

import anlik_uyari as au
import operasyon as op
from _sehir import ADIM, gdf, izgara, nufus
from api.servis import Simulator

J = lambda x: json.loads(json.dumps(x, ensure_ascii=False))  # noqa: E731


def hata_verir(fn, tur=ValueError):
    try:
        fn()
    except tur:
        return True
    return False


# ---------------------------------------------------------------- anlık uyarı: anahtar ve abonelikler
assert au.acik_mi()
a1 = au.acik_anahtar()
assert a1 == au.acik_anahtar() and len(a1) == 87          # kalıcı, 65 baytlık P-256 açık anahtar
K = {"p256dh": "BPx", "auth": "yy"}
assert hata_verir(lambda: au.abone_ekle({"endpoint": "https://evil.example.com/x", "keys": K}))   # bilinmeyen servis
assert hata_verir(lambda: au.abone_ekle({"endpoint": "http://fcm.googleapis.com/x", "keys": K}))  # https değil
assert hata_verir(lambda: au.abone_ekle({"endpoint": "https://fcm.googleapis.com.evil.io/x", "keys": K}))
assert hata_verir(lambda: au.abone_ekle({"endpoint": "https://fcm.googleapis.com/x", "keys": {"auth": "a"}}))
assert au.abone_ekle({"endpoint": "https://fcm.googleapis.com/fcm/send/1", "keys": K}, "ar") == {"abone": True, "dil": "ar"}
au.abone_ekle({"endpoint": "https://fcm.googleapis.com/fcm/send/1", "keys": K}, "en")              # aynı adres: güncellenir
au.abone_ekle({"endpoint": "https://web.push.apple.com/abc", "keys": K}, "xx")                       # bilinmeyen dil → tr
au.abone_ekle({"endpoint": "https://updates.push.services.mozilla.com/wpush/v2/z", "keys": K})
assert au.abone_sayisi() == 3

giden = []


class Yanit:
    def __init__(self, kod):
        self.status_code = kod


def sahte(abonelik, veri, vapid, iddialar):
    giden.append((abonelik["endpoint"], json.loads(veri), iddialar))
    if "apple" in abonelik["endpoint"]:
        raise au.WebPushException("gitti", response=Yanit(410))
    if "mozilla" in abonelik["endpoint"]:
        raise au.WebPushException("geçici", response=Yanit(500))


r = au.gonder("acil", "Köprü kapalı", gonderici=sahte)
assert r == {"gonderilen": 1, "silinen": 1, "hata": 1}
assert au.abone_sayisi() == 2                                              # 410 veren silindi, 500 kaldı
basliklar = {e.split("/")[2]: v["baslik"] for e, v, _ in giden}
assert basliklar["fcm.googleapis.com"] == "EMERGENCY NOTICE" and basliklar["web.push.apple.com"] == "ACİL DUYURU"
assert all(v["metin"] == "Köprü kapalı" and v["url"] == "/vatandas/" for _, v, _ in giden)
assert giden[0][2]["sub"].startswith(("mailto:", "https://"))
assert au.abone_sil("https://fcm.googleapis.com/fcm/send/1") == {"abone": False} and au.abone_sayisi() == 1
au._webpush_gonder = lambda *a: None                                       # testte ağa çıkılmaz
assert au.arka_planda_gonder("bilgi", "x") == 1                            # abone sayısı hemen döner

# ---------------------------------------------------------------- tatbikat
G = izgara()
hst = gdf(["Sol Hastane", "Sağ Hastane"], [29.0, 29.0 + 7 * ADIM], [40.98, 40.98], beds=["200", "100"])
top = gdf(["Sol Park", "Sağ Park"], [29.0, 29.0 + 7 * ADIM], [40.98 + 7 * ADIM, 40.98 + 7 * ADIM],
          alan_m2=[200.0, 5000.0])
s = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=None, nufus=nufus(G))
kopru = sorted({i for i, p in enumerate(s.parcalar) if p["ad"] == "Köprü"})
# risk yalnız köprülerde: tatbikat yalnız onları kapatabilir
s._risk = ([{"kenarlar": s.parcalar[i]["kenarlar"], "risk": 0.95 if i in kopru else 0.0}
            for i in range(len(s.parcalar))], False)
assert s.isletme_kapali() == [] and s.tatbikat_durumu() == {"aktif": False}
assert hata_verir(lambda: s.tatbikat_bitir())

t = J(s.tatbikat_baslat(siddet=1.0, saat=8, tohum=3))
assert t["aktif"] and t["parcalar"] and set(t["parcalar"]) <= set(kopru)
assert t["yol_adlari"] == ["Köprü"] and t["etki"]["nufus"]["uzayan_nufus"] >= 0
assert t["alan"]["ad"] == "Sol Park"                                       # küçük alan: doluluk oranı en yüksek
ad = op.alan_durumlari()[str(t["alan"]["dugum"])]
assert ad["durum"] == "dolu" and ad["not"] == "Tatbikat"
assert t["duyuru"]["seviye"] == "acil" and t["duyuru"]["metin"].startswith("TATBİKAT")
assert "gerçek bir afet değildir" in t["duyuru"]["metin"] and t["uyari_gonderilen"] == 1
assert hata_verir(lambda: s.tatbikat_baslat())                             # ikinci tatbikat yok
assert s.isletme_kapali() == sorted(t["parcalar"])
nokta = (40.98 + 7 * ADIM, 29.0 + 1 * ADIM)
v = J(s.vatandas_rota(*nokta, "standart"))
# tek köprü kapandı ve bu yakadaki alan dolu: açık alana yürüyüş yolu kalmadı
assert v["kapali_parca_sayisi"] == len(t["parcalar"]) == 1 and v["rotalar"] == []
assert [k["kod"] for k in v["uyari_kodlari"]] == ["alan_kullanilamaz", "rota_yok"] and len(v["uyarilar"]) == 2
p = J(s.vatandas_paketi())
assert p["tatbikat"] is True and len(p["kapali_yollar"]["features"]) == len(t["parcalar"]) and p["anlik_uyari"] is True
assert p["duyurular"][0]["id"] == t["duyuru"]["id"]
assert s.bilgi()["tatbikat"] is True
assert J(s.tatbikat_durumu())["parcalar"] == t["parcalar"]

b = s.tatbikat_bitir()
assert b == {"aktif": False, "acilan_parcalar": t["parcalar"]}
assert op.alan_durumlari() == {} and op.duyurular() == [] and s.isletme_kapali() == []
assert J(s.vatandas_paketi())["tatbikat"] is False

# yönetici tatbikat sırasında alanı başka bir duruma aldıysa bitirmek ona dokunmaz
t2 = J(s.tatbikat_baslat(tohum=3, uyari=False))
assert t2["uyari_gonderilen"] == 0 and t2["parcalar"] == t["parcalar"]   # aynı tohum: aynı tatbikat
s.alan_durum_degistir(t2["alan"]["dugum"], "kapali", "gerçek hasar")
s.tatbikat_bitir()
assert op.alan_durumlari()[str(t2["alan"]["dugum"])]["durum"] == "kapali"
s.alan_durum_degistir(t2["alan"]["dugum"], "acik")

# duyurusuz, alansız tatbikat
t3 = J(s.tatbikat_baslat(tohum=3, dolu_alan=False, duyuru=False))
assert t3["alan"] is None and t3["duyuru"] is None and op.duyurular() == []
s.tatbikat_bitir()

# ---------------------------------------------------------------- API
from fastapi.testclient import TestClient
from api import bagimlilik
import api.main as ana

bagimlilik._simulator = s
c = TestClient(ana.app)
k = c.get("/api/anlik-uyari/anahtar").json()
assert k == {"acik": True, "anahtar": a1}
ab = {"endpoint": "https://fcm.googleapis.com/fcm/send/api", "keys": {"p256dh": "a", "auth": "b"}}
assert c.post("/api/anlik-uyari/abonelik", json={"abonelik": ab, "dil": "tr"}).json() == {"abone": True, "dil": "tr"}
assert c.post("/api/anlik-uyari/abonelik", json={"abonelik": {**ab, "endpoint": "https://x.io/"}}).status_code == 400
assert c.post("/api/anlik-uyari/abonelik", json={"abonelik": ab, "dil": "de"}).status_code == 422
assert c.post("/api/anlik-uyari/abonelik-sil", json={"endpoint": ab["endpoint"]}).json() == {"abone": False}
d = c.post("/api/duyurular", json={"metin": "Su dağıtımı", "seviye": "bilgi", "uyari_gonder": True}).json()
assert d["uyari_gonderilen"] == au.abone_sayisi()
assert c.get("/api/tatbikat").json() == {"aktif": False}
tb = c.post("/api/tatbikat/baslat", json={"siddet": 1.0, "tohum": 3, "uyari": False}).json()
assert tb["aktif"] and c.get("/api/tatbikat").json()["aktif"]
assert c.post("/api/tatbikat/baslat", json={}).status_code == 400
assert c.post("/api/tatbikat/baslat", json={"siddet": 9}).status_code == 422
_os.environ["YONETICI_ANAHTARI"] = "gizli"
try:
    assert c.post("/api/tatbikat/bitir").status_code == 401
    assert c.get("/api/tatbikat").status_code == 200
    assert c.post("/api/tatbikat/bitir", headers={"X-Yonetici-Anahtari": "gizli"}).json()["aktif"] is False
finally:
    del _os.environ["YONETICI_ANAHTARI"]
print("tamam")
