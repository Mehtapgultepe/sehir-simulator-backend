import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
"""Kısmi kapatma: iki kesişim arası, haritada iki nokta arası, bir noktanın çevresi."""
import tempfile
import networkx as nx
import pandas as pd
import config

tmp = tempfile.mkdtemp()
config.HASTANE_KAPASITE_DOSYASI = _os.path.join(tmp, "kap.csv")
config.BINA_DOSYASI = _os.path.join(tmp, "yok.csv")
config.SENARYO_DOSYASI = _os.path.join(tmp, "senaryolar.json")
config.TOPLANMA_ALAN_DOSYASI = _os.path.join(tmp, "alan.csv")
import bolum
from api.servis import Simulator


class Geo:
    def __init__(self, xs, ys):
        self.x, self.y = pd.Series(xs), pd.Series(ys)


def gdf(adlar, xs, ys, **ek):
    df = pd.DataFrame({"name": adlar, **ek})
    object.__setattr__(df, "geometry", Geo(xs, ys))
    return df


# Çift şeritli "Ana Cadde" (güney şerit doğuya, kuzey şerit batıya, ~22 m arayla)
# ve onu kesip kuzeye giden "Sokak 1..5".
N, DX = 7, 0.002
G = nx.MultiDiGraph()
GUNEY, KUZEY, UST = 0, 100, 200
for j in range(N):
    G.add_node(GUNEY + j, x=29.0 + j * DX, y=40.98)
    G.add_node(KUZEY + j, x=29.0 + j * DX, y=40.9802)
    G.add_node(UST + j, x=29.0 + j * DX, y=40.982)


def kenar(u, v, ad, iki_yon=True):
    for a, b in ((u, v), (v, u)) if iki_yon else ((u, v),):
        G.add_edge(a, b, travel_time=30, length=160, name=ad, highway="residential",
                   **{f"tt_{h}": 30 for h in range(24)})


for j in range(N - 1):
    kenar(GUNEY + j, GUNEY + j + 1, "Ana Cadde", iki_yon=False)
    kenar(KUZEY + j + 1, KUZEY + j, "Ana Cadde", iki_yon=False)
    kenar(UST + j, UST + j + 1, "Üst Sokak")
for j in range(1, N - 1):
    kenar(GUNEY + j, KUZEY + j, f"Sokak {j}")
    kenar(KUZEY + j, UST + j, f"Sokak {j}")
kenar(GUNEY, KUZEY, "Ana Cadde")            # uçlarda şeritler birleşiyor
kenar(GUNEY + N - 1, KUZEY + N - 1, "Ana Cadde")

hst = gdf(["Hastane"], [29.0], [40.982], beds=["100"])
top = gdf(["Park"], [29.0 + 6 * DX], [40.982], alan_m2=[1000.0])
s = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top)


def parca(a, b):
    return s.kenar_parca[(a, b, 0)]


ana = s.yol_ara("Ana Cadde")
assert len(ana) == 2 * (N - 1) + 2

# 1) kesişen sokaklar yol boyunca sırada, başta ve sonda yolun uçları
k = s.kesisen_yollar("Ana Cadde")
adlar = [x["ad"] for x in k["kesisenler"]]
assert adlar == [bolum.BAS] + [f"Sokak {j}" for j in range(1, N - 1)] + [bolum.SON], adlar
konumlar = [x["konum_m"] for x in k["kesisenler"]]
assert konumlar == sorted(konumlar) and konumlar[-1] > 900

# 2) Sokak 2 ile Sokak 4 arası: iki şeritte ikişer parça, fazlası yok
r = s.yol_bolumu("Ana Cadde", "Sokak 2", "Sokak 4")
beklenen = {parca(GUNEY + 2, GUNEY + 3), parca(GUNEY + 3, GUNEY + 4),
            parca(KUZEY + 3, KUZEY + 2), parca(KUZEY + 4, KUZEY + 3)}
assert set(r["parcalar"]) == beklenen, (r, beklenen)
assert r["uzunluk_m"] == 320 and r["toplam_parca"] == len(ana)
# sıra fark etmez
assert set(s.yol_bolumu("Ana Cadde", "Sokak 4", "Sokak 2")["parcalar"]) == beklenen

# 3) yolun başından Sokak 1'e
r = s.yol_bolumu("Ana Cadde", bolum.BAS, "Sokak 1")
assert parca(GUNEY, GUNEY + 1) in r["parcalar"] and parca(KUZEY + 1, KUZEY) in r["parcalar"]
assert parca(GUNEY + 1, GUNEY + 2) not in r["parcalar"]

# 4) bölüm kapalıyken ana cadde boyunca gidiş uzar ama kopma olmaz (sokaklar açık)
once = s.senaryo([], 8)
sonra = s.senaryo(s.yol_bolumu("Ana Cadde", "Sokak 2", "Sokak 4")["parcalar"], 8)
assert sonra["ozet"]["hastaneden_kopan_kavsak"] == 0

# 5) haritada iki tıklama: güney şeritte j=1.5 ve j=3.5 → 1..4 arası, tıklanan parçalar dahil
r = s.yol_bolumu_nokta((40.98, 29.0 + 1.5 * DX), (40.98, 29.0 + 3.5 * DX))
assert {parca(GUNEY + j, GUNEY + j + 1) for j in (1, 2, 3)} <= set(r["parcalar"]), r
assert parca(GUNEY, GUNEY + 1) not in r["parcalar"] and parca(GUNEY + 4, GUNEY + 5) not in r["parcalar"]
assert parca(KUZEY + 3, KUZEY + 2) in r["parcalar"]          # karşı şerit
assert r["ad"] == "Ana Cadde"
# ikinci tıklama başka yolda → anlaşılır hata
try:
    s.yol_bolumu_nokta((40.98, 29.0 + 1.5 * DX), (40.982, 29.0 + 3.5 * DX))
    raise AssertionError("hata bekleniyordu")
except ValueError as e:
    assert "Üst Sokak" in str(e)

# 6) bir noktanın çevresi: Sokak 3 kesişiminin 100 m çevresi
lat, lon = 40.9801, 29.0 + 3 * DX
r = s.alan_kapat(lat, lon, 100)
assert r["parcalar"] and all(bolum.metre(lat, lon, *s._ortalar()[p]) <= 100 for p in r["parcalar"])
assert "Sokak 3" in r["yollar"] and "Ana Cadde" in r["yollar"]
assert parca(GUNEY, GUNEY + 1) not in r["parcalar"]
try:
    s.alan_kapat(41.5, 29.5, 50)
    raise AssertionError("hata bekleniyordu")
except ValueError:
    pass

# 7) olmayan yol / kesişmeyen sokak
for f in (lambda: s.kesisen_yollar("Yok Caddesi"), lambda: s.yol_bolumu("Ana Cadde", "Sokak 2", "Üst Sokak")):
    try:
        f()
        raise AssertionError("hata bekleniyordu")
    except ValueError:
        pass

print("KISMİ KAPATMA TESTLERİ GEÇTİ")
