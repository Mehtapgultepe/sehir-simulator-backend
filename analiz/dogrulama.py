"""Model sürelerinin gerçek seyahat süreleriyle karşılaştırılması.

1) Rota öner:   python analiz/dogrulama.py oner [--adet 12] [--saat 8]
   → veri/dogrulama_rotalar.csv : her mahalleden bir başlangıç noktası ve en yakın hastane.
   Her satırdaki Google Haritalar bağlantısını açın, "Kalkış saati"ni dosyadaki saate (hafta içi)
   ayarlayın, gösterilen tipik sürenin ortasını "gercek_dk" sütununa yazın (ör. 12-18 dk → 15).
   Kendi ölçümünüz varsa (GPS, araçla) onu yazın; "kaynak" sütununa nereden aldığınızı not edin.

2) Değerlendir: python analiz/dogrulama.py degerlendir veri/dogrulama_rotalar.csv
   Üç modelin hatasını hesaplar:
     - Saatlik trafik modeli (simülatörün kullandığı): yol ağı + yol tipi hızları + saatlik trafik
     - Mesafe tabanlı model: en kısa yol uzunluğu ÷ sabit hız (varsayılan 30 km/sa)
     - Kuş uçuşu model: düz çizgi mesafe ÷ sabit hız
   Çıktılar veri/analiz_sonuclari/: dogrulama_sonuc.csv, dogrulama.png, dogrulama_ozet.txt
"""

import argparse
import math
import os
import random
import sys

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
os.chdir(KOK)

import pandas as pd  # noqa: E402

import config  # noqa: E402

CIKTI = os.path.join(config.VERI_KLASORU, "analiz_sonuclari")
ROTA_DOSYASI = os.path.join(config.VERI_KLASORU, "dogrulama_rotalar.csv")


def tr(x, basamak=1):
    s = f"{x:,.{basamak}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def kus_ucusu_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(a))


def sayi(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    s = str(x).strip().replace(",", ".")
    if "-" in s[1:]:  # "12-18" yazılmışsa ortası
        a, b = s.split("-", 1)
        try:
            return (float(a) + float(b)) / 2
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def harita_baglantisi(lat1, lon1, lat2, lon2):
    return (f"https://www.google.com/maps/dir/?api=1&origin={lat1:.6f},{lon1:.6f}"
            f"&destination={lat2:.6f},{lon2:.6f}&travelmode=driving")


def oner(s, adet, saat, tohum):
    from erisim import etiketli_dijkstra
    from trafik import agirlik_adi

    rnd = random.Random(tohum)
    _, etiket = etiketli_dijkstra(s.G, list(s.h_dugum), agirlik_adi(saat), "ters")
    adaylar = []  # (mahalle adı, düğüm, kişi)
    for d, p in (s.nufus["paylar"] if s.nufus else {}).items():
        if d in etiket and etiket[d] != d:
            m = max(p, key=p.get)
            adaylar.append((s.nufus["mahalle_bilgi"][m][0], d, p[m]))
    if not adaylar:
        adaylar = [("—", d, 1.0) for d in etiket if etiket[d] != d]
    mahalleler = sorted({a[0] for a in adaylar})
    rnd.shuffle(mahalleler)
    secilen = []
    for m in (mahalleler * (adet // max(len(mahalleler), 1) + 1))[:adet]:
        grup = [a for a in adaylar if a[0] == m and a[1] not in {x[1] for x in secilen}]
        if grup:
            secilen.append(rnd.choices(grup, weights=[g[2] for g in grup])[0])
    satirlar = []
    for no, (mahalle, d, _) in enumerate(secilen, 1):
        h = etiket[d]
        (lat1, lon1), (lat2, lon2) = s.nokta(d), s.nokta(h)
        satirlar.append({"no": no, "mahalle": mahalle, "baslangic_lat": lat1, "baslangic_lon": lon1,
                         "hedef": s.h_dugum[h], "hedef_lat": lat2, "hedef_lon": lon2, "saat": saat,
                         "google_haritalar": harita_baglantisi(lat1, lon1, lat2, lon2),
                         "gercek_dk": "", "kaynak": ""})
    return pd.DataFrame(satirlar)


def model_sureleri(s, df, hiz_kmh):
    import networkx as nx

    from trafik import agirlik_adi

    satirlar = []
    for _, r in df.iterrows():
        o = int(s.ox.distance.nearest_nodes(s.G, X=float(r["baslangic_lon"]), Y=float(r["baslangic_lat"])))
        h = int(s.ox.distance.nearest_nodes(s.G, X=float(r["hedef_lon"]), Y=float(r["hedef_lat"])))
        try:
            trafik = nx.shortest_path_length(s.G, o, h, weight=agirlik_adi(int(r["saat"]))) / 60
            yol_m = nx.shortest_path_length(s.G, o, h, weight="length")
        except nx.NetworkXNoPath:
            trafik = yol_m = None
        kus = kus_ucusu_m(float(r["baslangic_lat"]), float(r["baslangic_lon"]),
                          float(r["hedef_lat"]), float(r["hedef_lon"]))
        satirlar.append({"trafik_modeli_dk": round(trafik, 2) if trafik is not None else None,
                         "mesafe_modeli_dk": round(yol_m / 1000 / hiz_kmh * 60, 2) if yol_m is not None else None,
                         "kus_ucusu_dk": round(kus / 1000 / hiz_kmh * 60, 2),
                         "yol_km": round(yol_m / 1000, 2) if yol_m is not None else None})
    return pd.DataFrame(satirlar, index=df.index)


def hata_ozeti(gercek, tahmin):
    e = (tahmin - gercek)
    return {"MAPE (%)": round(float((e.abs() / gercek).mean() * 100), 1),
            "MAE (dk)": round(float(e.abs().mean()), 2),
            "Ortalama sapma (dk)": round(float(e.mean()), 2)}


def degerlendir(s, dosya, hiz_kmh):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    df = pd.read_csv(dosya, sep=None, engine="python", encoding="utf-8-sig")
    df["gercek_dk"] = df["gercek_dk"].map(sayi)
    df = df[df["gercek_dk"].notna() & (df["gercek_dk"] > 0)].copy()
    if len(df) < 3:
        sys.exit(f"En az 3 rotanın 'gercek_dk' sütunu dolu olmalı (şu an {len(df)}).")
    df = df.join(model_sureleri(s, df, hiz_kmh))
    df = df[df["trafik_modeli_dk"].notna()]

    modeller = {"Saatlik trafik modeli": "trafik_modeli_dk", "Mesafe tabanlı model": "mesafe_modeli_dk",
                "Kuş uçuşu model": "kus_ucusu_dk"}
    tablo = pd.DataFrame({ad: hata_ozeti(df["gercek_dk"], df[s_]) for ad, s_ in modeller.items()}).T
    for ad, s_ in modeller.items():
        df[f"hata_{s_}"] = (df[s_] - df["gercek_dk"]).round(2)

    test = ""
    try:
        from scipy.stats import wilcoxon

        a = (df["trafik_modeli_dk"] - df["gercek_dk"]).abs()
        b = (df["mesafe_modeli_dk"] - df["gercek_dk"]).abs()
        if (a - b).abs().sum() > 0:
            p = wilcoxon(a, b, alternative="less").pvalue
            test = (f"Wilcoxon işaretli sıralar testi (n={len(df)}): trafik modelinin mutlak hatası mesafe tabanlı "
                    f"modelden küçük mü? p = {tr(p, 4)} → {'anlamlı (p < 0,05)' if p < 0.05 else 'anlamlı değil (p ≥ 0,05)'}.")
    except ImportError:
        test = "scipy kurulu olmadığı için anlamlılık testi atlandı."

    os.makedirs(CIKTI, exist_ok=True)
    df.to_csv(os.path.join(CIKTI, "dogrulama_sonuc.csv"), index=False, encoding="utf-8-sig")
    fig, ax = plt.subplots(figsize=(5.6, 5.2))
    ust = max(df["gercek_dk"].max(), df[list(modeller.values())].max().max()) * 1.1
    ax.plot([0, ust], [0, ust], color="#888", lw=1, ls="--", label="Mükemmel tahmin")
    for (ad, s_), renk in zip(modeller.items(), ["#b2182b", "#2166ac", "#999999"]):
        ax.scatter(df["gercek_dk"], df[s_], s=36, color=renk,
                   label=f"{ad} (MAPE %{tr(tablo.loc[ad, 'MAPE (%)'])})", alpha=0.85)
    ax.set_xlim(0, ust)
    ax.set_ylim(0, ust)
    ax.set_xlabel("Gerçek süre (dk)")
    ax.set_ylabel("Model süresi (dk)")
    ax.set_title(f"Model ve gerçek seyahat süreleri ({len(df)} rota)", fontsize=12)
    ax.legend(fontsize=8.5, loc="upper left")
    ax.grid(alpha=0.3)
    fig.savefig(os.path.join(CIKTI, "dogrulama.png"), dpi=160, bbox_inches="tight")
    plt.close(fig)

    satirlar = [f"Doğrulama · {len(df)} rota · sabit hız {tr(hiz_kmh, 0)} km/sa", tablo.to_string(), test]
    with open(os.path.join(CIKTI, "dogrulama_ozet.txt"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(satirlar) + "\n")
    print("\n\n".join(satirlar))
    print(f"\nÇıktılar: {CIKTI}/")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = ap.add_subparsers(dest="komut", required=True)
    o = alt.add_parser("oner", help="Karşılaştırma için rota listesi üretir")
    o.add_argument("--adet", type=int, default=12)
    o.add_argument("--saat", type=int, default=config.VARSAYILAN_SAAT)
    o.add_argument("--tohum", type=int, default=42)
    d = alt.add_parser("degerlendir", help="Doldurulmuş listeyle hataları hesaplar")
    d.add_argument("dosya", nargs="?", default=ROTA_DOSYASI)
    d.add_argument("--hiz", type=float, default=30.0, help="Mesafe tabanlı modelin sabit hızı (km/sa)")
    a = ap.parse_args()

    from api.servis import Simulator

    print("Veri yükleniyor…")
    s = Simulator()
    if a.komut == "oner":
        df = oner(s, a.adet, a.saat, a.tohum)
        df.to_csv(ROTA_DOSYASI, index=False, encoding="utf-8-sig")
        print(f"{len(df)} rota yazıldı: {ROTA_DOSYASI}")
        print("Her bağlantıyı açın, kalkış saatini ayarlayın ve 'gercek_dk' sütununu doldurun; sonra:")
        print(f"  python analiz/dogrulama.py degerlendir {ROTA_DOSYASI}")
    else:
        degerlendir(s, a.dosya, a.hiz)


if __name__ == "__main__":
    main()
