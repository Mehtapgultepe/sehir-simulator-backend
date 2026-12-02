import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
"""Senaryo kaydetme/açma (FR-17) ve toplanma alanı büyüklüklerinin kaydedilmesi."""
import json, tempfile
import networkx as nx
import pandas as pd
import config

tmp = tempfile.mkdtemp()
config.HASTANE_KAPASITE_DOSYASI = _os.path.join(tmp, "kap.csv")
config.BINA_DOSYASI = _os.path.join(tmp, "yok.csv")
config.SENARYO_DOSYASI = _os.path.join(tmp, "senaryolar.json")
config.TOPLANMA_ALAN_DOSYASI = _os.path.join(tmp, "toplanma_alan.csv")
from api.servis import Simulator
import senaryo_kayit


class Geo:
    def __init__(self, xs, ys):
        self.x, self.y = pd.Series(xs), pd.Series(ys)


def gdf(adlar, xs, ys, **ek):
    df = pd.DataFrame({"name": adlar, **ek})
    object.__setattr__(df, "geometry", Geo(xs, ys))
    return df


# 8x8 ızgara; sol ve sağ yarı tek köprüyle (satır 4) bağlı. ters=True: kenarlar başka sırayla eklenir
N = 8


def sehir(ters=False, koprusuz=False):
    G = nx.MultiDiGraph()
    for i in range(N):
        for j in range(N):
            G.add_node(i * N + j, x=29.0 + j * 0.002, y=40.98 + i * 0.002)
    kenarlar = []
    for i in range(N):
        for j in range(N - 1):
            if j == 3 and (i != 4 or koprusuz):
                continue
            kenarlar.append((i * N + j, i * N + j + 1, "Köprü" if j == 3 else f"Yatay {i}"))
    for j in range(N):
        for i in range(N - 1):
            kenarlar.append((i * N + j, (i + 1) * N + j, f"Dikey {j}"))
    for a, b, ad in (reversed(kenarlar) if ters else kenarlar):
        for u, v in ((a, b), (b, a)):
            G.add_edge(u, v, travel_time=60, length=150, name=ad, highway="residential",
                       **{f"tt_{h}": 60 for h in range(24)})
    return G


hst = gdf(["Sol Hastane"], [29.0], [40.98], beds=["200"])
top = gdf(["Park A", "Park B"], [29.0 + 7 * 0.002, 29.0], [40.98 + 7 * 0.002, 40.98 + 7 * 0.002],
          alan_m2=[2000.0, 500.0])
dn = {d: 100.0 for d in range(N * N)}
nufus = {"dugum_nufus": dn, "paylar": {d: {("sol" if d % N < 4 else "sag"): 100.0} for d in dn},
         "mahalle_bilgi": {"sol": ("Sol Mahalle", 3200), "sag": ("Sağ Mahalle", 3200)},
         "toplam_nufus": 6400, "yontem": "test", "eslesmeyen": [], "mahalleler": None}
J = lambda x: json.loads(json.dumps(x, ensure_ascii=False))
s = Simulator(G=sehir(), hastane_gdf=hst, toplanma_gdf=top, nufus=nufus)

# ---------------------------------------------------------------- toplanma alanı büyüklükleri
alanlar = {r["ad"]: r for r in J(s.toplanma_alanlari())}
assert alanlar["Park A"]["kaynak"] == "OSM" and alanlar["Park A"]["alan_m2"] == 2000
dA, dB = alanlar["Park A"]["dugum"], alanlar["Park B"]["dugum"]

# A aynen bırakıldı (kaydedilmez), B değişti (kaydedilir)
yeni = {r["ad"]: r for r in J(s.toplanma_alanlari_kaydet([{"dugum": dA, "alan_m2": 2000},
                                                         {"dugum": dB, "alan_m2": 5000}]))}
assert yeni["Park A"]["kaynak"] == "OSM" and yeni["Park B"] == {**yeni["Park B"], "alan_m2": 5000, "kaynak": "kayıtlı"}
with open(config.TOPLANMA_ALAN_DOSYASI, encoding="utf-8") as f:
    assert len(f.read().strip().splitlines()) == 2  # başlık + yalnız B
tk = J(s.toplanma_kapasitesi([]))
b_satir = next(r for r in tk["alanlar"] if r["Toplanma alanı"] == "Park B")
assert b_satir["Alan (m²)"] == 5000 and b_satir["Kapasite (kişi)"] == 2500, b_satir

# Kayıtlı değer, servis yeniden başlatılınca da kullanılır
s_yeni = Simulator(G=sehir(), hastane_gdf=hst, toplanma_gdf=top, nufus=nufus)
assert {r["ad"]: r["kaynak"] for r in s_yeni.toplanma_alanlari()}["Park B"] == "kayıtlı"

# Boş bırakılan alan OSM değerine döner
geri = {r["ad"]: r for r in J(s.toplanma_alanlari_kaydet([{"dugum": dB, "alan_m2": None}]))}
assert geri["Park B"]["alan_m2"] == 500 and geri["Park B"]["kaynak"] == "OSM"

# OSM'de büyüklük hiç yoksa: önce "bilinmiyor", kaydedince kapasite hesabına girer
top_alansiz = gdf(["Park A", "Park B"], [29.0 + 7 * 0.002, 29.0], [40.98 + 7 * 0.002, 40.98 + 7 * 0.002])
s2 = Simulator(G=sehir(), hastane_gdf=hst, toplanma_gdf=top_alansiz, nufus=nufus)
assert not s2.toplanma_alanli and all(r["kaynak"] == "bilinmiyor" for r in s2.toplanma_alanlari())
assert not J(s2.toplanma_kapasitesi([]))["alan_bilgisi_var"]
s2.toplanma_alanlari_kaydet([{"dugum": dA, "alan_m2": "1.500"}])  # Türkçe binlik ayırıcı
assert s2.toplanma_alanli and J(s2.toplanma_kapasitesi([]))["ozet"]["alani_bilinen"] == 1
print("toplanma alanı büyüklükleri: GEÇTİ")

# ---------------------------------------------------------------- senaryo kaydetme / açma (FR-17)
kopru = s.yol_ara("Köprü")
k1 = J(s.senaryo_kaydet("Köprü kapalı", kopru, 8, "deneme"))
assert k1["id"] and k1["kapali"] == kopru and k1["yollar"] == ["Köprü"] and k1["saat"] == 8
assert k1["ozet"]["kopan_nufus"] == 3200, k1["ozet"]
assert len(s.senaryolar()) == 1

# Aynı ad: üzerine yazar (kimlik aynı kalır)
k1b = J(s.senaryo_kaydet("köprü KAPALI", kopru, 18))
assert k1b["id"] == k1["id"] and len(s.senaryolar()) == 1 and s.senaryolar()[0]["saat"] == 18
k2 = J(s.senaryo_kaydet("Normal durum", [], 8))
assert len(s.senaryolar()) == 2 and k2["ozet"]["kopan_nufus"] == 0

ac = J(s.senaryo_ac(k1["id"]))
assert ac["kapali"] == kopru and ac["saat"] == 18 and ac["bulunamayan"] == 0

# Veri yeniden indirildi, parça sırası değişti: senaryo yine aynı yolla açılır
s_ters = Simulator(G=sehir(ters=True), hastane_gdf=hst, toplanma_gdf=top, nufus=nufus)
kopru_ters = s_ters.yol_ara("Köprü")
assert kopru_ters != kopru, "test anlamlı olsun diye indeksler farklı olmalı"
assert J(s_ters.senaryo_ac(k1["id"]))["kapali"] == kopru_ters
assert J(s_ters.senaryo(s_ters.senaryo_ac(k1["id"])["kapali"], 18))["ozet"]["nufus"]["kopan_nufus"] == 3200

# Yol artık haritada yoksa kullanıcıya bildirilir
s_yok = Simulator(G=sehir(koprusuz=True), hastane_gdf=hst, toplanma_gdf=top, nufus=nufus)
assert J(s_yok.senaryo_ac(k1["id"]))["bulunamayan"] == 1

# Silme
assert s.senaryo_sil(k1["id"]) and not s.senaryo_sil(k1["id"]) and s.senaryo_ac(k1["id"]) is None
assert len(s.senaryolar()) == 1

# Bozuk dosya uygulamayı düşürmez
with open(config.SENARYO_DOSYASI, "w", encoding="utf-8") as f:
    f.write("{bozuk")
assert senaryo_kayit.listele() == []
print("senaryo kaydetme: GEÇTİ")

# ---------------------------------------------------------------- resmî listeden alan yükleme
from toplanma_alan_yukle import yukle, sutun_bul
config.TOPLANMA_ALAN_DOSYASI = _os.path.join(tmp, "toplanma_alan2.csv")
s3 = Simulator(G=sehir(), hastane_gdf=hst, toplanma_gdf=top_alansiz, nufus=nufus)
s3.toplanma_alanlari_kaydet([{"dugum": dB, "alan_m2": 777}])          # elle girilmiş değer korunmalı
liste = pd.DataFrame({"ALAN ADI": ["A parkı", "Uzak alan", "Bozuk"],
                      "ENLEM": ["40,994", 41.2, None], "BOYLAM": [29.014, 29.5, 29.0],
                      "ALAN (m²)": ["3.200", "900", "100"]})
assert sutun_bul(liste, "lat") == "ENLEM" and sutun_bul(liste, "alan") == "ALAN (m²)"
n, eslesmeyen = yukle(s3, liste, mesafe=150)
assert n == 1 and eslesmeyen == ["Uzak alan", "Bozuk"], (n, eslesmeyen)
son = {r["ad"]: r for r in s3.toplanma_alanlari()}
assert son["Park A"]["alan_m2"] == 3200 and son["Park A"]["kaynak"] == "kayıtlı"
assert son["Park B"]["alan_m2"] == 777 and son["Park B"]["kaynak"] == "kayıtlı"
try:
    yukle(s3, pd.DataFrame({"x1": [1]}))
    raise AssertionError("eksik sütun hatası bekleniyordu")
except ValueError as e:
    assert "Sütun bulunamadı" in str(e)
print("resmî listeden yükleme: GEÇTİ")
