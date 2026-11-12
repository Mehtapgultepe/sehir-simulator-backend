import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
import random, networkx as nx, pandas as pd, os, tempfile
import config
from hastane import (_yatak_sayisi, hastane_tablosu, hastane_sureleri, kapasiteli_atama,
                     kapasite_analizi, kapasite_dosyasi_yaz, kapasite_dosyasi_oku)

assert _yatak_sayisi("120") == 120 and _yatak_sayisi("100;20") == 120 and _yatak_sayisi(float("nan")) is None
assert _yatak_sayisi("~200") == 200 and _yatak_sayisi("yok") is None

# Çizgi şehir: 0-1-2-3-4-5-6, her kenar 60 sn (1 dk); hastaneler 0 ve 6
G = nx.MultiDiGraph()
for i in range(6):
    G.add_edge(i, i + 1, travel_time=60); G.add_edge(i + 1, i, travel_time=60)
S = hastane_sureleri(G, [0, 6])
assert S[0][3] == 3 and S[6][1] == 5
# 0 hastanesi 10 yatak; 1,2 düğümlerinde 10'ar hasta -> 1 yerleşir, 2 hastanesi 6'ya gider
atama, acik = kapasiteli_atama(S, {0: 10, 6: 100}, {1: 10, 2: 10})
assert atama[1] == [(0, 10, 1.0)], atama
assert atama[2] == [(6, 10, 4.0)], atama
assert not acik
# toplam kapasite yetmezse açıkta kalan
atama, acik = kapasiteli_atama(S, {0: 5, 6: 5}, {3: 20})
assert abs(acik[3] - 10) < 1e-9

# rastgele grafta değişmezler
rng = random.Random(1)
H = nx.gnm_random_graph(200, 600, seed=3)
G = nx.MultiDiGraph()
for u, v in H.edges():
    G.add_edge(u, v, travel_time=rng.randint(20, 200)); G.add_edge(v, u, travel_time=rng.randint(20, 200))
hs = rng.sample(list(G.nodes), 6)
S = hastane_sureleri(G, hs)
kap = {h: rng.randint(5, 40) for h in hs}
talep = {d: rng.random() * 3 for d in G.nodes}
atama, acik = kapasiteli_atama(S, kap, talep)
gelen = {h: 0 for h in hs}
for d, l in atama.items():
    tot = sum(x for _, x, _ in l) + acik.get(d, 0)
    assert abs(tot - talep[d]) < 1e-6
    for h, x, _ in l: gelen[h] += x
for h in hs: assert gelen[h] <= kap[h] + 1e-6
# açıkta hasta varsa tüm ulaşılabilir hastaneler dolu olmalı
if acik:
    for h in hs: assert abs(gelen[h] - kap[h]) < 1e-6
# kapasite sonsuzsa herkes en yakına
atama, acik = kapasiteli_atama(S, {h: 1e9 for h in hs}, talep)
for d, l in atama.items():
    assert len(l) == 1 and abs(l[0][2] - min(S[h][d] for h in hs if d in S[h])) < 1e-9

# hastane_tablosu + dosya
df = pd.DataFrame({"name": ["A Hst", "B Hst", "C Hst"], "beds": ["250", None, None]})
yol = os.path.join(tempfile.mkdtemp(), "k.csv")
kapasite_dosyasi_yaz([{"Hastane": "B Hst", "Yatak": 80}], yol)
kay = kapasite_dosyasi_oku(yol)
t = hastane_tablosu(df, [10, 11, 11], kay)
assert t[10] == {"ad": "A Hst", "yatak": 250, "kaynak": "OSM"}
assert t[11]["yatak"] == 80 + config.VARSAYILAN_YATAK and t[11]["kaynak"] == "karışık" and t[11]["ad"] == "B Hst / C Hst"

# analiz
bilgi = {h: {"ad": f"H{h}", "yatak": kap[h] * 2, "kaynak": "varsayım"} for h in hs}
nuf = {d: 1000 for d in G.nodes}
paylar = {d: {"m1" if d < 100 else "m2": 1000} for d in G.nodes}
r = kapasite_analizi(S, bilgi, nuf, 0.005, 0.5, paylar, {"m1": ("Bir", 100000), "m2": ("İki", 100000)})
o = r["ozet"]
assert o["talep"] == round(5 * G.number_of_nodes()) and o["bos_yatak"] == sum(kap.values())
assert abs(o["yatakli"] + o["acikta"] - o["talep"]) <= 1
assert o["ort_sure_kapasiteli"] >= o["ort_sure_yakin"]
assert sum(m["Hastaneye ihtiyaç duyan"] for m in r["mahalleler"]) - o["talep"] in (-1, 0, 1)
assert sum(m["Yatak bulamayan"] for m in r["mahalleler"]) - o["acikta"] in (-1, 0, 1)
print(o)
print("HASTANE TESTLERİ GEÇTİ")
# birleşik ad kaydı + geçersiz yatak atlanır
kapasite_dosyasi_yaz([{"Hastane": "B Hst / C Hst", "Yatak": 300}, {"Hastane": "A Hst", "Yatak": float("nan")}], yol)
kay = kapasite_dosyasi_oku(yol)
assert kay == {"B Hst / C Hst": 300}, kay
t = hastane_tablosu(df, [10, 11, 11], kay)
assert t[11]["yatak"] == 300 and t[11]["kaynak"] == "kayıtlı"
print("BİRLEŞİK AD TESTİ GEÇTİ")
