import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
import sys, networkx as nx
from tahliye import tahliye_rotalari
from simulasyon import dayaniklilik_egrisi, yol_parcalari
from erisim import erisim_sureleri, yollari_kapat

N=6
G = nx.MultiDiGraph()
for i in range(N):
    for j in range(N): G.add_node(i*N+j, x=j, y=i)
def yol(a,b):
    G.add_edge(a,b,travel_time=60); G.add_edge(b,a,travel_time=60)
for i in range(N):
    for j in range(N-1): yol(i*N+j,i*N+j+1)
for j in range(N):
    for i in range(N-1): yol(i*N+j,(i+1)*N+j)

# Tahliye: köşe 0'dan karşı köşelerdeki iki toplanma alanından en yakına
t = {35:"Uzak Park", 5:"Yakın Park"}
r = tahliye_rotalari(G, 0, t, rota_sayisi=3)
for x in r: print(x["hedef"], x["dakika"], "dk", x["dugumler"])
assert r[0]["hedef"]=="Yakın Park" and r[0]["dakika"]==5.0
assert len(r)==3 and len({tuple(x["dugumler"]) for x in r})==3
# alternatifler ilkinden kısa olamaz
assert all(x["dakika"]>=r[0]["dakika"] for x in r)

# Yol kapatınca rota değişmeli
kap = [(0,1,0),(1,0,0)]
r2 = tahliye_rotalari(yollari_kapat(G,kap), 0, t, rota_sayisi=1)
assert r2[0]["dugumler"][1] != 1 and r2[0]["dakika"] > 5.0, r2
print("Kapanma sonrası:", r2[0]["dakika"], "dk")

# Ulaşılamayan başlangıç
G3 = yollari_kapat(G, [(a,b,k) for a,b,k in G.edges(keys=True) if 0 in (a,b)])
assert tahliye_rotalari(G3, 0, t) == []
print("Tahliye testleri GEÇTİ")

# Simülasyon
assert len(yol_parcalari(G)) == 2*N*(N-1)
h={0:"H"}
once = erisim_sureleri(G,h)
eg = dayaniklilik_egrisi(G,h,once,oranlar=(0.0,0.1,0.3,0.6),tekrar=20)
for e in eg: print(e)
assert eg[0]["ort_kopan_yuzde"]==0
assert eg[-1]["ort_kopan_yuzde"] >= eg[1]["ort_kopan_yuzde"]
print("Simülasyon testleri GEÇTİ")
