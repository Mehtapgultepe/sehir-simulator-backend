import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
"""Servis katmanı (API'nin arkası) yapay bir şehirde uçtan uca."""
import json, tempfile
import networkx as nx
import pandas as pd
import config

tmp = tempfile.mkdtemp()
config.HASTANE_KAPASITE_DOSYASI = _os.path.join(tmp, "kap.csv")
config.BINA_DOSYASI = _os.path.join(tmp, "yok.csv")
from api.servis import Simulator
from rapor import excel_raporu


class Geo:
    def __init__(self, xs, ys):
        self.x, self.y = pd.Series(xs), pd.Series(ys)


def gdf(adlar, xs, ys, **ek):
    df = pd.DataFrame({"name": adlar, **ek})
    object.__setattr__(df, "geometry", Geo(xs, ys))
    return df


# 8x8 ızgara; sol yarı ile sağ yarı tek köprüyle (satır 4) bağlı
N = 8
G = nx.MultiDiGraph()
for i in range(N):
    for j in range(N):
        G.add_node(i * N + j, x=29.0 + j * 0.002, y=40.98 + i * 0.002)


def yol(a, b, ad, hw="residential"):
    for u, v in ((a, b), (b, a)):
        G.add_edge(u, v, travel_time=60, length=150, name=ad, highway=hw,
                   **{f"tt_{h}": 60 for h in range(24)})


for i in range(N):
    for j in range(N - 1):
        if j == 3 and i != 4:
            continue  # köprü yalnız satır 4'te
        yol(i * N + j, i * N + j + 1, "Köprü" if j == 3 else f"Yatay {i}", "primary" if j == 3 else "residential")
for j in range(N):
    for i in range(N - 1):
        yol(i * N + j, (i + 1) * N + j, f"Dikey {j}")

hst = gdf(["Sol Hastane"], [29.0], [40.98], beds=["200"])
top = gdf(["Park A", "Park B"], [29.0 + 7 * 0.002, 29.0], [40.98 + 7 * 0.002, 40.98 + 7 * 0.002], alan_m2=[2000.0, 500.0])
dugum_nufus = {d: 100.0 for d in G.nodes}
paylar = {d: {("sol" if d % N < 4 else "sag"): 100.0} for d in G.nodes}
nufus = {"dugum_nufus": dugum_nufus, "paylar": paylar,
         "mahalle_bilgi": {"sol": ("Sol Mahalle", 3200), "sag": ("Sağ Mahalle", 3200)},
         "toplam_nufus": 6400, "yontem": "test", "eslesmeyen": [], "mahalleler": None}
kritik = [{"yol": "Köprü", "zarar_puani": 999, "kisi_dakika_kaybi": 1000, "parca_sayisi": 2}]


cagri = []


def sahte(lat, lon):
    cagri.append((lat, lon))
    if len(cagri) == 1:
        return {"currentSpeed": 0, "freeFlowSpeed": 50, "roadClosure": True, "confidence": 1}
    return {"currentSpeed": 25, "freeFlowSpeed": 50, "roadClosure": False, "confidence": 0.9}


s = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=kritik, nufus=nufus, canli_getir=sahte)
J = lambda x: json.loads(json.dumps(x, ensure_ascii=False))
assert J(s.bilgi())["canli_yapilandirildi"] is True
normal = s.senaryo([], 8)
canli = J(s.senaryo([], -1))
assert cagri, "ölçüm yapılmadı"
n1 = len(cagri)
s.senaryo([], -1)
assert len(cagri) == n1, "önbellek çalışmıyor"
d = J(s.canli_durum())
assert d["olcum_sayisi"] == n1 and d["medyan_oran"] == 2.0 and d["guncelleme"]
assert any(o["kapali"] and "parca" in o for o in d["olcumler"])
# canlı trafik yavaşsa ortalama süre artar
assert canli["ozet"]["nufus"]["ort_sure_sonra_dk"] > normal["ozet"]["nufus"]["ort_sure_sonra_dk"]
d2 = J(s.canli_yenile())
assert len(cagri) == 2 * n1
# diğer araçlar canlı modda çalışır
assert J(s.tahliye(40.98, 29.002, [], -1))["rotalar"]
assert J(s.hastane_kapasitesi([], -1, 1.0, 50))["var"]

# anahtar yoksa açıklayıcı hata
import os
os.environ.pop("TOMTOM_API_KEY", None)
s2 = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=None, nufus=nufus)
try:
    s2.senaryo([], -1)
    raise AssertionError("hata bekleniyordu")
except ValueError as e:
    assert "TOMTOM_API_KEY" in str(e)
print("CANLI TRAFİK TESTLERİ GEÇTİ")
