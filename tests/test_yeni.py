import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
import sys, os, csv, math, random, networkx as nx, pandas as pd
import config
from nufus import nufus_dagit, nufus_tablosu_oku, mahalle_etkisi, nufus_etkisi
from erisim import erisim_sureleri, yollari_kapat
from tahliye import tahliye_rotalari
import trafik

tablo = nufus_tablosu_oku("veri/mahalle_nufus.csv")

# ---------- 1) Bina bazlı dağılım
dm = {1:"Göztepe Mahallesi",2:"Göztepe Mahallesi",3:"Koşuyolu Mahallesi",4:"Koşuyolu Mahallesi",5:"Caferağa Mahallesi"}
uygun = {1,2,3,4,5}
binalar = [("Göztepe Mahallesi",1,300.0),("Göztepe Mahallesi",2,100.0),   # 3:1 oranında
           ("Koşuyolu Mahallesi",3,50.0),
           ("Göztepe Mahallesi",9,999.0)]                                   # uygun olmayan kavşak: atılmalı
d = nufus_dagit(dm, tablo, uygun, binalar)
G_ = 38335; K_ = 6648; C_ = 21261
assert abs(d["dugum_nufus"][1] - G_*0.75) < 1e-6 and abs(d["dugum_nufus"][2] - G_*0.25) < 1e-6
assert abs(d["dugum_nufus"][3] - K_) < 1e-6 and 4 not in d["dugum_nufus"]   # Koşuyolu: tek bina tüm nüfusu alır
assert abs(d["dugum_nufus"][5] - C_) < 1e-6                                  # Caferağa: binasız -> kavşaklara eşit
assert d["bina_mahalle"] == 2 and d["kavsak_mahalle"] == 1
assert abs(sum(d["dugum_nufus"].values()) - (G_+K_+C_)) < 1e-6
# Sınıra yakın kavşak: başka mahallenin binası da bu kavşağa bağlanabilir -> paylar ayrı tutulmalı
d2 = nufus_dagit(dm, tablo, uygun, [("Koşuyolu Mahallesi",1,10.0),("Göztepe Mahallesi",1,10.0)])
assert set(d2["paylar"][1]) == {"Koşuyolu Mahallesi","Göztepe Mahallesi"}
mt = mahalle_etkisi({1:2.0,5:3.0}, {1:4.0,5:3.0}, d2["paylar"], d2["mahalle_bilgi"], 1)
k = {r["Mahalle"]: r for r in mt}
assert k["Koşuyolu"]["Süresi uzayan nüfus"] == K_ and k["Göztepe"]["Süresi uzayan nüfus"] == G_
print("Bina dağılımı: GEÇTİ")

# ---------- 2) Saatlik süreler + görünümle kapatma
N=6; G = nx.MultiDiGraph(crs="EPSG:4326")
for i in range(N):
    for j in range(N): G.add_node(i*N+j, x=29.0+j*0.002, y=40.98+i*0.002)
def yol(a,b): G.add_edge(a,b,travel_time=60.0); G.add_edge(b,a,travel_time=60.0)
for i in range(N):
    for j in range(N-1): yol(i*N+j,i*N+j+1)
for j in range(N):
    for i in range(N-1): yol(i*N+j,(i+1)*N+j)

bilgi = trafik.saatlik_sureleri_ekle(G, hucreler=None)       # veri yok -> varsayım profili
assert bilgi["kaynak"] == "varsayım"
e = G[0][1][0]
assert abs(e["tt_8"] - 60*config.SERBEST_AKIS_CARPANI*config.VARSAYIMSAL_SAAT_PROFILI[8]) < 1e-9
h = {0:"H"}
s3 = erisim_sureleri(G, h, 1.0, "tt_3"); s8 = erisim_sureleri(G, h, 1.0, "tt_8")
assert abs(s8[35]/s3[35] - config.VARSAYIMSAL_SAAT_PROFILI[8]/config.VARSAYIMSAL_SAAT_PROFILI[3]) < 1e-9
print(f"Saatlik: köşeden hastaneye 03:00 {s3[35]:.1f} dk, 08:00 {s8[35]:.1f} dk")

# İBB hücreli: sağ yarıda yoğun bir hücre, sol yarı hücresiz (-> saat medyanı)
hucre = ([40.985], [29.009], [[1.0]*8 + [4.0] + [1.0]*15])     # sadece 08:00'de 4 kat yavaş
G2 = G.copy()
b2 = trafik.saatlik_sureleri_ekle(G2, hucreler=hucre)
assert b2["kaynak"] == "İBB" and 0 < b2["kapsama"] <= 1
yakin = min(G2.edges(keys=True), key=lambda e: (G2.nodes[e[0]]["y"]-40.985)**2+(G2.nodes[e[0]]["x"]-29.009)**2)
assert abs(G2.edges[yakin]["tt_8"] - 60*config.SERBEST_AKIS_CARPANI*4.0) < 1e-9
print(f"İBB hücresi: kapsama %{b2['kapsama']*100:.0f}, yakın yolda 08:00 süresi ×4 — GEÇTİ")

# Görünümle kapatma = kopya ile kapatma
random.seed(3); kap = random.sample(list(G.edges(keys=True)), 15)
H = G.copy(); H.remove_edges_from(kap)
assert erisim_sureleri(yollari_kapat(G, kap), h, 1.0, "tt_8") == erisim_sureleri(H, h, 1.0, "tt_8")
assert G.number_of_edges() == 2*2*N*(N-1)
# Tahliye saatle ölçeklenir
r3 = tahliye_rotalari(G, 35, {0:"Park"}, 1, agirlik="tt_3")[0]["dakika"]
r8 = tahliye_rotalari(G, 35, {0:"Park"}, 1, agirlik="tt_8")[0]["dakika"]
assert r8 > r3
print("Görünüm/kopya eşitliği ve saatlik tahliye: GEÇTİ")

# ---------- 3) trafik_hazirla: İBB biçiminde sahte dosya
import trafik_hazirla as th
th.ilce_kutusu = lambda: (28.99, 40.97, 29.03, 41.0)
dosya = _os.path.join(__import__("tempfile").mkdtemp(), "ibb_ornek.csv")
with open(dosya, "w", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["DATE_TIME","LONGITUDE","LATITUDE","GEOHASH","MINIMUM_SPEED","MAXIMUM_SPEED","AVERAGE_SPEED","NUMBER_OF_VEHICLES"])
    for gun in (1,2):
        for saat in range(24):
            hiz = 30 if saat in (8,18) else 60
            w.writerow([f"2025-09-0{gun} {saat:02d}:00:00", 29.01, 40.985, "sxk9a", 10, 90, hiz, 100])
            w.writerow([f"2025-09-0{gun} {saat:02d}:00:00", 35.0, 39.0, "uzak", 10, 90, 5, 100])   # ilçe dışı: atılmalı
eski = config.TRAFIK_DOSYASI
config.TRAFIK_DOSYASI = _os.path.join(__import__("tempfile").mkdtemp(), "trafik_test.csv")
th.config.TRAFIK_DOSYASI = config.TRAFIK_DOSYASI
th.main([dosya])
okunan = trafik.hucreleri_oku(config.TRAFIK_DOSYASI)
assert len(okunan[0]) == 1
assert okunan[2][0][8] == 2.0 and okunan[2][0][3] == 1.0 and okunan[2][0][18] == 2.0
config.TRAFIK_DOSYASI = eski
print("trafik_hazirla: GEÇTİ")
print("YENİ ÖZELLİK TESTLERİ GEÇTİ")
