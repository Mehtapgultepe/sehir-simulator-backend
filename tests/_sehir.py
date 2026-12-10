"""Testler için ortak yapay şehir: 8x8 ızgara, sol ve sağ yarı tek köprüyle (satır 4) bağlı."""
import networkx as nx
import pandas as pd

N = 8
ADIM = 0.002


class Geo:
    def __init__(self, xs, ys):
        self.x, self.y = pd.Series(xs), pd.Series(ys)


def gdf(adlar, xs, ys, **ek):
    df = pd.DataFrame({"name": adlar, **ek})
    object.__setattr__(df, "geometry", Geo(xs, ys))
    return df


def izgara():
    G = nx.MultiDiGraph()
    for i in range(N):
        for j in range(N):
            G.add_node(i * N + j, x=29.0 + j * ADIM, y=40.98 + i * ADIM)

    def yol(a, b, ad, hw="residential"):
        for u, v in ((a, b), (b, a)):
            G.add_edge(u, v, travel_time=60, length=150, name=ad, highway=hw, **{f"tt_{h}": 60 for h in range(24)})

    for i in range(N):
        for j in range(N - 1):
            if j == 3 and i != 4:
                continue
            yol(i * N + j, i * N + j + 1, "Köprü" if j == 3 else f"Yatay {i}", "primary" if j == 3 else "residential")
    for j in range(N):
        for i in range(N - 1):
            yol(i * N + j, (i + 1) * N + j, f"Dikey {j}")
    return G


def nufus(G):
    paylar = {d: {("sol" if d % N < 4 else "sag"): 100.0} for d in G.nodes}
    return {"dugum_nufus": {d: 100.0 for d in G.nodes}, "paylar": paylar,
            "mahalle_bilgi": {"sol": ("Sol Mahalle", 3200), "sag": ("Sağ Mahalle", 3200)},
            "toplam_nufus": 6400, "yontem": "test", "eslesmeyen": [], "mahalleler": None}
