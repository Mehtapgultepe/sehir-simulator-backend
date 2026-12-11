import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _os.path.join(_KOK, "tests"), _KOK]
_os.chdir(_KOK)
"""Saha: toplanma alanı ihtiyaç takibi ve arama-kurtarma koordinasyonu."""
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

import arama_kurtarma as ak
import ihtiyac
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


# ---------------------------------------------------------------- ihtiyaç modülü
assert hata_verir(lambda: ihtiyac.bildir(1, -1, {}))
assert hata_verir(lambda: ihtiyac.bildir(1, True, {}))
assert hata_verir(lambda: ihtiyac.bildir(1, 10, {"roket": 2}))
assert hata_verir(lambda: ihtiyac.bildir(1, 10, {"su": 3}))
assert hata_verir(lambda: ihtiyac.bildir(1, 10, {}, kirilgan=11))      # bakım gereken toplamı aşamaz
for i in range(ihtiyac.GECMIS + 5):
    ihtiyac.bildir(1, i, {"su": 1})
assert len(ihtiyac.gecmis(1)) == ihtiyac.GECMIS and ihtiyac.son_durumlar()["1"]["kisi"] == ihtiyac.GECMIS + 4
ihtiyac.bildir(2, 300, {"su": 2, "ilac": 2, "battaniye": 1}, kirilgan=40, not_="  yaşlılar   çok ")
s2 = ihtiyac.son_durumlar()["2"]
assert s2["not"] == "yaşlılar çok" and ihtiyac.aciliyet(s2) == 21 and ihtiyac.aciliyet(None) == 0
o = ihtiyac.ozet(ihtiyac.son_durumlar())
assert o["raporlu_alan"] == 2 and o["toplam_kisi"] == 300 + ihtiyac.GECMIS + 4 and o["bakim_gereken"] == 40
assert o["acil_alan"] == 1 and o["kategoriler"]["su"] == {"acil": 1, "az": 1} and o["kategoriler"]["gida"] == {"acil": 0, "az": 0}

# ---------------------------------------------------------------- arama-kurtarma puanı
def b(**k):
    return {"tur": "enkaz", "durum": "bekliyor", "lat": 41.0, "lon": 29.0, "olusturma": "2026-01-01T10:00:00+03:00", **k}


assert ak.oncelik(b(mahsur="evet"), 0, 0) == (50, ["Enkaz altında kalan olabilir (+50)"])
assert ak.oncelik(b(mahsur="hayir"), 0, 0) == (0, [])
assert ak.oncelik(b(), 0, 0)[0] == 15                                      # bilinmiyor / belirtilmemiş
assert ak.oncelik(b(mahsur="hayir"), 5, 0)[0] == 30                        # en fazla +30
assert ak.oncelik(b(mahsur="hayir"), 0, 10000)[0] == 20                    # en fazla +20
assert ak.oncelik(b(mahsur="hayir"), 0, 600)[0] == 2 and "600 kişi" in ak.oncelik(b(mahsur="hayir"), 0, 600)[1][0]
assert ak.oncelik(b(mahsur="hayir", foto=True, durum="onaylandi"), 0, 0)[0] == 10
L = ak.liste([
    b(id="a", mahsur="hayir"),
    b(id="b", mahsur="evet", lat=41.01),
    b(id="c", mahsur="hayir", lat=41.0003),                                # a'ya ~33 m: ikisi birbirini doğrular
    b(id="d", mahsur="evet", durum="reddedildi"),                          # reddedilen listelenmez
    b(id="e", mahsur="evet", lat=41.02, ak_durum="tamamlandi"),            # tamamlanan sona
    {**b(id="f"), "tur": "yol_kapali"},                                     # enkaz değil
])
assert [x["id"] for x in L] == ["b", "a", "c", "e"], [x["id"] for x in L]
assert L[1]["yakin_bildirim"] == 1 and L[1]["oncelik"] == 10 and L[0]["ak_durum"] == "yeni"

# ---------------------------------------------------------------- servis ve API
G = izgara()
hst = gdf(["Sol Hastane", "Sağ Hastane"], [29.0, 29.0 + 7 * ADIM], [40.98, 40.98], beds=["200", "100"])
top = gdf(["Sol Park", "Sağ Park"], [29.0, 29.0 + 7 * ADIM], [40.98 + 7 * ADIM, 40.98 + 7 * ADIM],
          alan_m2=[300.0, 5000.0])                                          # Sol Park: 300 m² / 1,5 = 200 kişi
s = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=None, nufus=nufus(G))
_os.remove(config.IHTIYAC_DOSYASI)
sol = next(d for d, v in s.toplanma_bilgi.items() if v["ad"] == "Sol Park")
assert s._kapasite(sol) == round(300 / config.TOPLANMA_M2_KISI)
assert hata_verir(lambda: s.ihtiyac_bildir(123456, 5, {}), KeyError)
r = s.ihtiyac_bildir(sol, 50, {"su": 2})
assert r["otomatik_dolu"] is False and op.alan_durumlari() == {}
r = s.ihtiyac_bildir(sol, s._kapasite(sol), {"su": 2, "cadir": 1})       # kapasite doldu
assert r["otomatik_dolu"] is True and op.alan_durumlari()[str(sol)]["durum"] == "dolu"
s.alan_durum_degistir(sol, "kapali", "hasar")
assert s.ihtiyac_bildir(sol, 999, {})["otomatik_dolu"] is False           # yöneticinin kararına dokunmaz
assert op.alan_durumlari()[str(sol)]["durum"] == "kapali"
s.alan_durum_degistir(sol, "acik")
s.ihtiyac_bildir(sol, 120, {"su": 2, "ilac": 2})
t = J(s.ihtiyac_tablosu())
assert t["alanlar"][0]["ad"] == "Sol Park" and t["alanlar"][0]["doluluk"] == round(100 * 120 / s._kapasite(sol))
assert t["alanlar"][1]["kisi"] is None and t["ozet"]["raporlu_alan"] == 1 and set(t["kategoriler"]) == set(ihtiyac.KATEGORILER)

# enkaz bildirimleri: mahsur alanı, puan, nüfus, ekip ve geçmiş
yol = (40.98 + 4 * ADIM, 29.0 + 3.5 * ADIM)
e1 = s.bildirim_ekle(*yol, "enkaz", "bina çöktü", mahsur="evet")
e2 = s.bildirim_ekle(yol[0] + 0.0002, yol[1], "enkaz", mahsur="bilinmiyor")
y1 = s.bildirim_ekle(40.98 + 2 * ADIM, 29.0 + 1.5 * ADIM, "yol_kapali", mahsur="evet")
assert e1["mahsur"] == "evet" and y1["mahsur"] is None                   # mahsur yalnız enkazda
assert hata_verir(lambda: s.arama_kurtarma_guncelle(y1["id"], "atandi"))
assert hata_verir(lambda: s.arama_kurtarma_guncelle(e1["id"], "kayip"))
assert s.arama_kurtarma_guncelle("yok", "atandi") is None
a = J(s.arama_kurtarma())
assert [x["id"] for x in a["bildirimler"]] == [e1["id"], e2["id"]] and a["sayilar"]["yeni"] == 2
assert a["bildirimler"][0]["yakin_bildirim"] == 1 and a["bildirimler"][0]["yakin_nufus"] > 0
assert a["bildirimler"][0]["oncelik"] >= 60 and a["atama_medyan_dk"] is None
g = s.arama_kurtarma_guncelle(e1["id"], "atandi", "AKUT-1", "yola çıktı")
assert g["ak_durum"] == "atandi" and g["ekip"] == "AKUT-1" and len(g["ak_gecmis"]) == 1
s.arama_kurtarma_guncelle(e1["id"], "mudahalede")
s.arama_kurtarma_guncelle(e1["id"], "tamamlandi", not_="2 kişi kurtarıldı")
a = J(s.arama_kurtarma())
assert [x["id"] for x in a["bildirimler"]] == [e2["id"], e1["id"]]       # tamamlanan sona
son = a["bildirimler"][1]
assert son["ekip"] == "AKUT-1" and [x["durum"] for x in son["ak_gecmis"]] == ["atandi", "mudahalede", "tamamlandi"]
assert a["ekipler"] == ["AKUT-1"] and a["sayilar"]["tamamlandi"] == 1 and a["atama_medyan_dk"] is not None
assert [x["id"] for x in J(s.arama_kurtarma("tamamlandi"))["bildirimler"]] == [e1["id"]]
po = J(s.pilot_ozeti())
assert po["arama_kurtarma"]["tamamlandi"] == 1 and po["saha"]["ihtiyac_raporlu_alan"] == 1

from fastapi.testclient import TestClient
from api import bagimlilik
import api.main as ana

bagimlilik._simulator = s
c = TestClient(ana.app)
assert c.get("/api/ihtiyac").json()["ozet"]["raporlu_alan"] == 1
assert c.post(f"/api/ihtiyac/{sol}", json={"kisi": 10, "ihtiyaclar": {"su": 5}}).status_code == 422
assert c.post(f"/api/ihtiyac/{sol}", json={"kisi": 10, "kirilgan": 20}).status_code == 400
assert c.post("/api/ihtiyac/123456", json={"kisi": 1}).status_code == 404
assert c.post(f"/api/ihtiyac/{sol}", json={"kisi": 10, "ihtiyaclar": {"gida": 2}, "not": "x"}).json()["not"] == "x"
assert c.get("/api/arama-kurtarma?durum=kayip").status_code == 422
assert c.put(f"/api/arama-kurtarma/{e2['id']}", json={"durum": "atandi", "ekip": "İtfaiye 3"}).json()["ekip"] == "İtfaiye 3"
assert c.post("/api/bildirimler", json={"lat": yol[0], "lon": yol[1], "tur": "enkaz", "mahsur": "belki"}).status_code == 422
_os.environ["GOREVLI_ANAHTARI"] = "saha"
_os.environ["YONETICI_ANAHTARI"] = "yon"
try:
    assert c.get("/api/ihtiyac").status_code == 401
    assert c.get("/api/ihtiyac", headers={"X-Yonetici-Anahtari": "saha"}).status_code == 200
    assert c.get("/api/arama-kurtarma", headers={"X-Yonetici-Anahtari": "yon"}).status_code == 200
    assert c.get(f"/api/bildirimler/{e1['id']}/foto", headers={"X-Yonetici-Anahtari": "saha"}).status_code == 404
    assert c.get("/api/bildirimler", headers={"X-Yonetici-Anahtari": "saha"}).status_code == 401   # görevli yönetici değil
    assert c.post("/api/duyurular", json={"metin": "x"}, headers={"X-Yonetici-Anahtari": "saha"}).status_code == 401
finally:
    del _os.environ["GOREVLI_ANAHTARI"], _os.environ["YONETICI_ANAHTARI"]
print("tamam")
