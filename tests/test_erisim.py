import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
import sys, networkx as nx
import types
from erisim import erisim_sureleri, isimle_yol_bul, yollari_kapat, senaryo_karsilastir, hastane_dugumleri

# 6x6 ızgara şehir, çift yönlü yollar, her parça 60 sn
G = nx.MultiDiGraph()
N = 6
for i in range(N):
    for j in range(N):
        G.add_node(i*N+j, x=j*0.01, y=i*0.01)
def yol(a,b,ad):
    G.add_edge(a,b,travel_time=60,name=ad); G.add_edge(b,a,travel_time=60,name=ad)
for i in range(N):
    for j in range(N-1):
        yol(i*N+j, i*N+j+1, f"Yatay {i} Sokak")
for j in range(N):
    for i in range(N-1):
        yol(i*N+j, (i+1)*N+j, "Ana Cadde" if j==2 else f"Dikey {j} Sokak")

# Hastane köşede (0,0) noktası yakınında
class P:  # geometri taklidi
    def __init__(s,xs,ys): s.x=types.SimpleNamespace(to_list=lambda:xs); s.y=types.SimpleNamespace(to_list=lambda:ys)
hast = types.SimpleNamespace(geometry=P([0.001],[0.001]))
hast.__getitem__=None
class H(types.SimpleNamespace):
    def __getitem__(s,k): return s.name
hast = H(geometry=P([0.001],[0.001]), name=["Merkez Hastanesi"])
h = hastane_dugumleri(G, hast)
assert h == {0: "Merkez Hastanesi"}, h

once = erisim_sureleri(G, h)
assert once[0] == 0 and abs(once[35] - 10) < 1e-9, once[35]   # 10 adım * 1 dk
print("Normal: en uzak kavşak", max(once.values()), "dk")

# 1) Ana Cadde kapatılırsa: ızgara olduğu için kopma yok, süre değişmemeli/az değişmeli
k = isimle_yol_bul(G, "ana cadde")
assert len(k) == 2*(N-1), len(k)
s1 = senaryo_karsilastir(once, erisim_sureleri(yollari_kapat(G,k), h), esik_dakika=1)
print("Ana Cadde kapalı:", {a:b for a,b in s1.items() if not a.endswith('dugumler')})
assert s1["hastaneden_kopan_kavsak"] == 0

# 2) Hastanenin bağlı olduğu tüm yollar kapanırsa herkes kopmalı
k2 = [(u,v,kk) for u,v,kk in G.edges(keys=True) if 0 in (u,v)]
s2 = senaryo_karsilastir(once, erisim_sureleri(yollari_kapat(G,k2), h))
print("Hastane çevresi kapalı:", s2["hastaneden_kopan_kavsak"], "kavşak koptu")
assert s2["hastaneden_kopan_kavsak"] == N*N-1

# 3) Sadece hastaneden çıkan tek yön kapanırsa yönlülük doğru mu?
#   0->1 ve 0->6 kapalı (hastaneden çıkış): diğer kavşaklardan hastaneye GELİŞ hâlâ mümkün olmalı
k3 = [(0,1,0),(0,6,0)]
s3 = senaryo_karsilastir(once, erisim_sureleri(yollari_kapat(G,k3), h))
assert s3["hastaneden_kopan_kavsak"] == 0, "yön hatası"
print("Tek yön testi OK (hastaneye geliş yönü doğru hesaplanıyor)")

# 4) Orijinal graf bozulmamalı
assert G.number_of_edges() == 2*2*N*(N-1)
print("TÜM TESTLER GEÇTİ")
