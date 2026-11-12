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

s = Simulator(G=G, hastane_gdf=hst, toplanma_gdf=top, kritik=kritik, nufus=nufus)
J = lambda x: json.loads(json.dumps(x, ensure_ascii=False))

b = J(s.bilgi())
assert b["parca_sayisi"] == len(s.parcalar) and b["nufus"]["var"] and len(b["toplanma"]) == 2
yj = json.loads(s.yollar_geojson())
assert len(yj["features"]) == len(s.parcalar)

normal = J(s.senaryo([], 8))
assert normal["ozet"]["nufus"]["kopan_nufus"] == 0 and len(normal["parca_sure"]) == len(s.parcalar)
kopru = s.yol_ara("Köprü")
assert len(kopru) == 1
kesik = J(s.senaryo(kopru, 8))
assert kesik["ozet"]["nufus"]["kopan_nufus"] == 3200, kesik["ozet"]
assert any(m["Mahalle"] == "Sağ Mahalle" and m["Hastaneden kopan nüfus"] == 3200 for m in kesik["mahalleler"])
assert None in kesik["parca_sure"]

assert s.en_yakin_parca(40.98 + 4 * 0.002, 29.0 + 3.5 * 0.002) == kopru[0]

t = J(s.tahliye(40.98, 29.0 + 0.002, [], 8))
assert len(t["rotalar"]) >= 1 and t["rotalar"][0]["koordinatlar"][0] == t["baslangic"]
assert len(s.saatlik(kopru)) == 24 and "senaryo_dk" in s.saatlik(kopru)[0]

k = J(s.kritik_yollar(5))
assert k["var"] and k["yollar"][0]["parcalar"] == kopru and "parca_sayisi" not in k["yollar"][0]

eg = J(s.simulasyon([10, 30], 3, 8))
assert len(eg) == 2

tk = J(s.toplanma_kapasitesi([]))
assert tk["var"] and len(tk["alanlar"]) == 2 and "konum" in tk["alanlar"][0]

y = J(s.hastane_yataklari())
assert y[0]["yatak"] == 200 and y[0]["kaynak"] == "OSM"
y2 = J(s.hastane_yataklari_kaydet([{"dugum": y[0]["dugum"], "ad": "Sol Hastane", "yatak": 50}]))
assert y2[0]["yatak"] == 50 and y2[0]["kaynak"] == "kayıtlı"
hk = J(s.hastane_kapasitesi([], 8, 2.0, 50))
assert hk["ozet"]["bos_yatak"] == 25 and hk["ozet"]["talep"] == 128 and hk["ozet"]["acikta"] == 103, hk["ozet"]
hk2 = J(s.hastane_kapasitesi(kopru, 8, 2.0, 50, {y[0]["dugum"]: 1000}))
assert hk2["ozet"]["acikta"] == 64, hk2["ozet"]  # sağ yarı (32 kavşak × 2 kişi) kopuk

r = J(s.risk_siniflari())
assert r["bina_var"] is False
af = J(s.afet([], 8, 1.0, 3))
assert "ozet" in af and af["mahalleler"]

for tur in ("acil", "toplanma"):
    o = J(s.yer_oneri(kopru, 8, tur, 2))
    assert o["oneriler"] and o["oneriler"][0]["mahalle"] in ("Sol Mahalle", "Sağ Mahalle"), o
# köprü kapalıyken yeni acil servis sağ yarıya önerilmeli
o = s.yer_oneri(kopru, 8, "acil", 1)
assert G.nodes[o["oneriler"][0]["dugum"]]["x"] >= 29.0 + 4 * 0.002 - 1e-9

assert len(excel_raporu([("A", 1)], {"Mahalleler": kesik["mahalleler"]})) > 1000
print("SERVİS TESTLERİ GEÇTİ")
