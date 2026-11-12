import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
import sys, networkx as nx
from kritik import analiz_et, ana_yollar

# İki mahalle (sol ve sağ), aralarında tek bağlantı: "Köprü Caddesi" (primary)
# Hastane sol mahallede. Ayrıca sol mahallede alternatifli bir "Yan Cadde" (secondary).
G = nx.MultiDiGraph()
def d(n,x,y): G.add_node(n,x=x,y=y)
def yol(a,b,ad,tip,t=60):
    G.add_edge(a,b,travel_time=t,name=ad,highway=tip); G.add_edge(b,a,travel_time=t,name=ad,highway=tip)
for i in range(6): d(i,i,0); d(10+i,i,1)          # sol mahalle 2 sıra
for i in range(6): d(20+i,10+i,0)                  # sağ mahalle
for i in range(5):
    yol(i,i+1,"Sol Sokak","residential"); yol(10+i,11+i,"Yan Cadde","secondary"); yol(20+i,21+i,"Sağ Sokak","residential")
for i in range(6): yol(i,10+i,"Ara Sokak","residential")
yol(5,20,"Köprü Caddesi","primary",t=120)

h = {0:"Hastane"}
print("Ana yollar:", sorted(ana_yollar(G)))
sonuc = analiz_et(G, h, ilerleme=lambda *_: None)
for s in sonuc: print(s)
assert sonuc[0]["yol"] == "Köprü Caddesi" and sonuc[0]["kopan_kavsak"] == 6
yan = next(s for s in sonuc if s["yol"]=="Yan Cadde")
assert yan["kopan_kavsak"] == 0
assert sonuc[0]["darbogaz_skoru"] > yan["darbogaz_skoru"]
print("KRİTİK YOL TESTİ GEÇTİ")
