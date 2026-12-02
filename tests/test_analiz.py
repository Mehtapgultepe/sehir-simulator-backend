import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
"""analiz/duyarlilik.py ve analiz/dogrulama.py yapay şehirde uçtan uca çalışıyor mu?"""
import importlib.util, sys, tempfile
import networkx as nx
import pandas as pd
import config

tmp = tempfile.mkdtemp()
config.HASTANE_KAPASITE_DOSYASI = _os.path.join(tmp, "kap.csv")
config.BINA_DOSYASI = _os.path.join(tmp, "yok.csv")
config.SENARYO_DOSYASI = _os.path.join(tmp, "senaryolar.json")
config.TOPLANMA_ALAN_DOSYASI = _os.path.join(tmp, "toplanma_alan.csv")
import api.servis
from api.servis import Simulator


class Geo:
    def __init__(self, xs, ys):
        self.x, self.y = pd.Series(xs), pd.Series(ys)


def gdf(adlar, xs, ys, **ek):
    df = pd.DataFrame({"name": adlar, **ek})
    object.__setattr__(df, "geometry", Geo(xs, ys))
    return df


N = 8
G = nx.MultiDiGraph()
for i in range(N):
    for j in range(N):
        G.add_node(i * N + j, x=29.0 + j * 0.002, y=40.98 + i * 0.002)
for i in range(N):
    for j in range(N - 1):
        if j == 3 and i != 4:
            continue
        for u, v in ((i * N + j, i * N + j + 1), (i * N + j + 1, i * N + j)):
            G.add_edge(u, v, travel_time=40, length=150, name="Köprü" if j == 3 else f"Yatay {i}",
                       highway="residential", **{f"tt_{h}": 40 * (2 if h == 8 else 1) for h in range(24)})
for j in range(N):
    for i in range(N - 1):
        for u, v in ((i * N + j, (i + 1) * N + j), ((i + 1) * N + j, i * N + j)):
            G.add_edge(u, v, travel_time=40, length=150, name=f"Dikey {j}", highway="residential",
                       **{f"tt_{h}": 40 * (2 if h == 8 else 1) for h in range(24)})
dn = {d: 100.0 for d in G.nodes}
nufus = {"dugum_nufus": dn, "paylar": {d: {("sol" if d % N < 4 else "sag"): 100.0} for d in dn},
         "mahalle_bilgi": {"sol": ("Sol Mahalle", 3200), "sag": ("Sağ Mahalle", 3200)},
         "toplam_nufus": 6400, "yontem": "test", "eslesmeyen": [], "mahalleler": None}
s = Simulator(G=G, hastane_gdf=gdf(["Sol Hastane", "Sağ Hastane"], [29.0, 29.0 + 7 * 0.002], [40.98, 40.98],
                                   beds=["40", "20"]),
              toplanma_gdf=gdf(["Park"], [29.0], [40.994], alan_m2=[2000.0]),
              kritik=[{"yol": "Köprü", "zarar_puani": 9, "kisi_dakika_kaybi": 10, "parca_sayisi": 2}], nufus=nufus)
api.servis.Simulator = lambda: s  # betikler veri/ yerine yapay şehri yükler


def modul(yol):
    spec = importlib.util.spec_from_file_location(_os.path.basename(yol)[:-3], yol)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ---------------------------------------------------------------- duyarlılık
duy = modul("analiz/duyarlilik.py")
duy.CIKTI = _os.path.join(tmp, "sonuc")
sys.argv = ["duyarlilik.py", "--hizli"]
duy.main()
h = pd.read_csv(_os.path.join(duy.CIKTI, "duyarlilik_hastane.csv"))
assert len(h) == 2 * len(duy.TALEPLER) * len(duy.BOSLAR) and set(h["senaryo"]) == {"Normal durum", "En kritik 1 yol kapalı"}
# Talep arttıkça ya da boş yatak azaldıkça yatak bulamayan azalmamalı
for (_, b), g in h[h["senaryo"] == "Normal durum"].groupby(["senaryo", "bos_yatak_yuzde"]):
    assert g.sort_values("talep_yuzde")["yatak_bulamayan"].is_monotonic_increasing, g
assert len(pd.read_csv(_os.path.join(duy.CIKTI, "duyarlilik_afet.csv"))) == 3
assert len(pd.read_csv(_os.path.join(duy.CIKTI, "duyarlilik_saat.csv"))) == 24
for f in ("duyarlilik_hastane.png", "duyarlilik_afet.png", "duyarlilik_saat.png", "duyarlilik_ozet.txt"):
    assert _os.path.getsize(_os.path.join(duy.CIKTI, f)) > 0, f
print("duyarlılık analizi: GEÇTİ")

# ---------------------------------------------------------------- doğrulama
dog = modul("analiz/dogrulama.py")
dog.CIKTI, dog.ROTA_DOSYASI = _os.path.join(tmp, "sonuc"), _os.path.join(tmp, "rotalar.csv")
assert dog.sayi("12-18") == 15 and dog.sayi("12,5") == 12.5 and dog.sayi("") is None
sys.argv = ["dogrulama.py", "oner", "--adet", "6", "--saat", "8"]
dog.main()
r = pd.read_csv(dog.ROTA_DOSYASI)
assert len(r) == 6 and r["google_haritalar"].str.startswith("https://www.google.com/maps/dir/").all()
assert set(r["mahalle"]) == {"Sol Mahalle", "Sağ Mahalle"}
# "Gerçek" süre = trafik modeli × 1,1 (+ küçük sapma): trafik modeli mesafe modelinden iyi çıkmalı
m = dog.model_sureleri(s, r, 30)
r["gercek_dk"] = [f"{x * 1.1 + 0.1 * (i % 3):.1f}".replace(".", ",") for i, x in enumerate(m["trafik_modeli_dk"])]
r.to_csv(dog.ROTA_DOSYASI, index=False)
sys.argv = ["dogrulama.py", "degerlendir", dog.ROTA_DOSYASI]
dog.main()
sonuc = pd.read_csv(_os.path.join(dog.CIKTI, "dogrulama_sonuc.csv"))
mape = lambda k: ((sonuc[k] - sonuc["gercek_dk"]).abs() / sonuc["gercek_dk"]).mean()
assert mape("trafik_modeli_dk") < mape("mesafe_modeli_dk"), (mape("trafik_modeli_dk"), mape("mesafe_modeli_dk"))
assert _os.path.getsize(_os.path.join(dog.CIKTI, "dogrulama.png")) > 0
print("doğrulama: GEÇTİ")
