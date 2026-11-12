import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
import sys, networkx as nx
from kritik import analiz_et
from simulasyon import dayaniklilik_egrisi
from erisim import erisim_sureleri

# Sol mahalle (hastane) - Köprü Caddesi - sağ mahalle (kalabalık)
G = nx.MultiDiGraph()
for i in range(6): G.add_node(i,x=i,y=0); G.add_node(10+i,x=i,y=1); G.add_node(20+i,x=10+i,y=0)
def yol(a,b,ad,tip,t=60):
    G.add_edge(a,b,travel_time=t,name=ad,highway=tip); G.add_edge(b,a,travel_time=t,name=ad,highway=tip)
for i in range(5):
    yol(i,i+1,"Sol Sokak","residential"); yol(10+i,11+i,"Yan Cadde","secondary"); yol(20+i,21+i,"Sağ Sokak","residential")
for i in range(6): yol(i,10+i,"Ara Sokak","residential")
yol(5,20,"Köprü Caddesi","primary",t=120)
h={0:"H"}
once = erisim_sureleri(G,h)
dn = {d: (1000 if d>=20 else 10) for d in once}  # sağ mahalle kalabalık
s = analiz_et(G, h, ilerleme=lambda *_:None, dugum_nufus=dn)
for r in s: print(r)
assert s[0]["yol"]=="Köprü Caddesi" and s[0]["kopan_nufus"]==6000 and s[0]["kisi_dakika_kaybi"]==180000
eg = dayaniklilik_egrisi(G,h,once,oranlar=(0.0,0.5),tekrar=10,dugum_nufus=dn)
print(eg); assert eg[0]["ort_kopan_yuzde"]==0
print("NÜFUSLU KRİTİK/SİMÜLASYON GEÇTİ")
