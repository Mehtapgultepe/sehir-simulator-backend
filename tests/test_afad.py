import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
import sys, os, networkx as nx, pandas as pd, io
import config
from erisim import etiketli_dijkstra, erisim_sureleri, yollari_kapat
from toplanma import kapasite_analizi
from yer_oneri import aday_dugumler, yer_oner
from afet import kenar_riskleri, afet_simulasyonu
from rapor import excel_raporu

# 6x6 ızgara, kavşaklar arası 100 m, 60 sn; köşede hastane
N=6; G = nx.MultiDiGraph()
for i in range(N):
    for j in range(N): G.add_node(i*N+j, x=29.0+j*0.0012, y=40.98+i*0.0009)
def yol(a,b,tip="residential"):
    for x,y in ((a,b),(b,a)): G.add_edge(x,y,travel_time=60.0,length=100.0,highway=tip)
for i in range(N):
    for j in range(N-1): yol(i*N+j,i*N+j+1, "primary" if i==0 else "residential")
for j in range(N):
    for i in range(N-1): yol(i*N+j,(i+1)*N+j)
# Tek yönlü bir yol: yaya için fark etmemeli, araç için etmeli
G.remove_edge(1,0,0)

# ---- etiketli_dijkstra
m, e = etiketli_dijkstra(G, [0, 35], "length", "yonsuz")
assert m[1] == 100 and e[1] == 0 and e[34] == 35 and m[14] == 400
m2, e2 = etiketli_dijkstra(G, [0], "length", "ters")   # 1 -> 0 kapalı (sadece 0->1 var)
assert m2[1] == 300, m2[1]                              # 1 -> 7 -> 6 -> 0 (3 parça)
m3, _ = etiketli_dijkstra(G, [0], "length", "ters", kesme=250)
assert max(m3.values()) <= 250
print("etiketli_dijkstra: GEÇTİ")

# ---- kapasite: iki alan (köşeler), herkes 100 kişi
dn = {d: 100.0 for d in G.nodes}
paylar = {d: {("Sol" if d % N < 3 else "Sağ"): 100.0} for d in G.nodes}
mb = {"Sol": ("Sol", 1800), "Sağ": ("Sağ", 1800)}
bilgi = {0: {"ad": "Park A", "alan_m2": 4000.0, "sayi": 1}, 35: {"ad": "Park B", "alan_m2": None, "sayi": 1}}
k = kapasite_analizi(G, bilgi, dn, paylar, mb, m2_kisi=2.0, yurume_kmh=6.0)
A = next(r for r in k["alanlar"] if r["Toplanma alanı"] == "Park A")
B = next(r for r in k["alanlar"] if r["Toplanma alanı"] == "Park B")
assert A["Gelecek nüfus"] + B["Gelecek nüfus"] == 3600
assert A["Kapasite (kişi)"] == 2000 and B["Kapasite (kişi)"] is None
assert A["Doluluk (%)"] == round(100 * A["Gelecek nüfus"] / 2000)
assert k["ozet"]["kapasite_asan"] == (1 if A["Doluluk (%)"] > 100 else 0)
for r in k["mahalleler"]: print("  ", r)
print("  Park A:", A)
# Yol kapanınca: Park A'nın tüm bağlantıları kapalı -> herkes B'ye
kap = [(u,v,kk) for u,v,kk in G.edges(keys=True) if 0 in (u,v)]
k2 = kapasite_analizi(yollari_kapat(G,kap), bilgi, dn)
B2 = next(r for r in k2["alanlar"] if r["Toplanma alanı"] == "Park B")
assert B2["Gelecek nüfus"] == 3500 and k2["ozet"]["ulasamayan"] == 0   # 0'daki 100 kişi A'nın kendisinde
print("kapasite: GEÇTİ")

# ---- yer önerisi: hastane köşede (0); en iyi yeni yer karşı köşe tarafında olmalı
once = erisim_sureleri(G, {0: "H"})
ad = aday_dugumler(G, dn, izgara_m=150, en_fazla=50)
assert len(ad) > 5
ters = G.reverse(copy=False)
def mf(c):
    return {d: s/60 for d, s in nx.single_source_dijkstra_path_length(ters, c, weight="travel_time").items()}
oner = yer_oner(once, dn, ad, mf, adet=3)
for o in oner: print("  öneri:", o, "konum:", divmod(o["dugum"], N))
r0, c0 = divmod(oner[0]["dugum"], N)
assert r0 + c0 >= 4, "ilk öneri hastaneden uzak bölgede olmalı"
assert oner[0]["ort_sonra"] < oner[0]["ort_once"] and oner[1]["ort_once"] == oner[0]["ort_sonra"]
assert oner[0]["kazanc_kisi_dk"] >= oner[1]["kazanc_kisi_dk"]
# Kaba kontrol: brute-force en iyi tek yer ile aynı mı (adaylar içinde)
def kazanc(c):
    dc = mf(c); return sum(100*(once[d]-min(once[d], dc.get(d, 1e9))) for d in once)
assert max(ad, key=kazanc) == oner[0]["dugum"]
print("yer önerisi: GEÇTİ")

# ---- afet: binalar sadece üst sıra boyunca (y en büyük), 10 katlı
binalar = pd.DataFrame({"x": [29.0+j*0.0012 for j in range(N)], "y": [40.98+(N-1)*0.0009+0.0001]*N, "kat": [10]*N})
r = kenar_riskleri(G, binalar)
yuksek = [p for p in r if p["risk"] > 0]
assert all(p["kat"] == 10 for p in yuksek)
ust = {(min(u,v),max(u,v)) for u,v in [((N-1)*N+j,(N-1)*N+j+1) for j in range(N-1)]}
assert ust <= {(min(p["kenarlar"][0][:2]),max(p["kenarlar"][0][:2])) for p in yuksek}
assert all(p["risk"] == 0 for p in r if p["kenarlar"][0][0] < N and p["kenarlar"][0][1] < N), "binasız alt sıra riskli çıkmamalı"
r_yok = kenar_riskleri(G, None)
assert all(abs(p["risk"] - config.YOL_TABAN_RISKI.get(p["tip"], config.YOL_TABAN_RISKI_DIGER)*0.5) < 1e-9 for p in r_yok)
s0 = afet_simulasyonu(G, {0:"H"}, r, siddet=0.0, tekrar=5, dugum_nufus=dn, paylar=paylar, mahalle_bilgi=mb)
assert s0["ozet"]["ort_kopan_yuzde"] == 0 and s0["ozet"]["ort_sure_afet"] == s0["ozet"]["ort_sure_once"]
# Tümüyle kapanan senaryo: tüm riskleri 1 yap
r_tam = [dict(p, risk=1.0) for p in r]
s1 = afet_simulasyonu(G, {0:"H"}, r_tam, siddet=1.0, tekrar=10, dugum_nufus=dn, paylar=paylar, mahalle_bilgi=mb)
print("  şiddetli afet:", s1["ozet"])
assert s1["ozet"]["ort_kopan_yuzde"] > 50
assert s1["mahalleler"][0]["Hastaneden kopma olasılığı (%)"] >= s1["mahalleler"][-1]["Hastaneden kopma olasılığı (%)"]
print("afet: GEÇTİ")

# ---- Excel
b = excel_raporu([("Saat", "08:00"), ("Kapalı yol", 3)],
                 {"Toplanma alanları": [{k: v for k, v in A.items()}], "Boş": [], "Mahalleler": pd.DataFrame(k["mahalleler"])})
x = pd.read_excel(io.BytesIO(b), sheet_name=None)
assert list(x) == ["Özet", "Toplanma alanları", "Mahalleler"], list(x)
assert x["Özet"].iloc[0, 1] == "08:00"
print("Excel: GEÇTİ")
print("AFAD TESTLERİ GEÇTİ")
