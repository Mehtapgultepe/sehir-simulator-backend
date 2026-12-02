"""Duyarlılık analizi: varsayımların sonuçları ne kadar değiştirdiği.

Çalıştırma (backend klasöründe):   python analiz/duyarlilik.py            (~2-5 dk)
                                   python analiz/duyarlilik.py --hizli    (afet tekrarı az)
Docker:                            make duyarlilik

Çıktılar veri/analiz_sonuclari/ klasörüne yazılır:
  1) duyarlilik_hastane.csv / .png : hastaneye ihtiyaç oranı × boş yatak oranı ızgarası;
     normal durum ve en kritik 3 yol kapalıyken yatak bulamayan nüfus ve ortalama süre
  2) duyarlilik_afet.csv / .png    : afet şiddeti (hafif, orta, şiddetli) → kopan nüfus, ortalama süre
  3) duyarlilik_saat.csv / .png    : 24 saat boyunca kişi başı ortalama hastane süresi
  4) duyarlilik_ozet.txt           : rapora/sunuma aktarılacak cümleler
"""

import argparse
import os
import sys
import time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
os.chdir(KOK)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

import config  # noqa: E402

CIKTI = os.path.join(config.VERI_KLASORU, "analiz_sonuclari")
TALEPLER = [0.25, 0.5, 1.0, 2.0]   # nüfusun yüzde kaçı hastaneye ihtiyaç duyar
BOSLAR = [10, 30, 50, 70]          # yatakların yüzde kaçı boş
SIDDETLER = {"Hafif": 0.5, "Orta": 1.0, "Şiddetli": 1.5}


def tr(x, basamak=1):
    """Türkçe sayı: 1.234,5"""
    s = f"{x:,.{basamak}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def kritik_parcalar(s, adet=3):
    k = s.kritik_yollar(adet)
    if not k.get("var"):
        return [], []
    return sorted({p for y in k["yollar"] for p in y["parcalar"]}), [y["yol"] for y in k["yollar"]]


def hastane_izgarasi(s, saat, senaryolar):
    satirlar = []
    for ad, kapali in senaryolar.items():
        for t in TALEPLER:
            for b in BOSLAR:
                o = s.hastane_kapasitesi(kapali, saat, t, b)["ozet"]
                satirlar.append({"senaryo": ad, "talep_yuzde": t, "bos_yatak_yuzde": b, "talep": o["talep"],
                                 "bos_yatak": o["bos_yatak"], "yatak_bulamayan": o["acikta"],
                                 "yatak_bulamayan_yuzde": o["acikta_yuzde"],
                                 "ort_sure_en_yakin_dk": o["ort_sure_yakin"],
                                 "ort_sure_kapasiteli_dk": o["ort_sure_kapasiteli"]})
    return pd.DataFrame(satirlar)


def hastane_grafigi(df, dosya):
    senaryolar = list(dict.fromkeys(df["senaryo"]))
    fig, eksenler = plt.subplots(1, len(senaryolar), figsize=(5.2 * len(senaryolar), 4.2), squeeze=False)
    for ax, ad in zip(eksenler[0], senaryolar):
        d = df[df["senaryo"] == ad].pivot(index="talep_yuzde", columns="bos_yatak_yuzde",
                                           values="yatak_bulamayan_yuzde")
        im = ax.imshow(d.values, cmap="Reds", vmin=0, vmax=100, origin="lower", aspect="auto")
        ax.set_xticks(range(len(d.columns)), [f"%{c}" for c in d.columns])
        ax.set_yticks(range(len(d.index)), [f"%{tr(i, 2).rstrip('0').rstrip(',')}" for i in d.index])
        for i in range(d.shape[0]):
            for j in range(d.shape[1]):
                v = d.values[i, j]
                ax.text(j, i, f"%{tr(v)}", ha="center", va="center", fontsize=9,
                        color="white" if v > 55 else "black")
        ax.set_xlabel("Afet anında boş yatak oranı")
        ax.set_ylabel("Hastaneye ihtiyaç duyan nüfus")
        ax.set_title(ad, fontsize=11)
    fig.colorbar(im, ax=eksenler[0].tolist(), label="Yatak bulamayan (%)", shrink=0.85)
    fig.suptitle("Hastane kapasitesi duyarlılığı: yatak bulamayanların oranı", fontsize=12)
    fig.savefig(dosya, dpi=160, bbox_inches="tight")
    plt.close(fig)


def afet_tablosu(s, saat, tekrar):
    satirlar = []
    for ad, siddet in SIDDETLER.items():
        o = s.afet([], saat, siddet, tekrar)["ozet"]
        satirlar.append({"siddet": ad, "carpan": siddet, "tekrar": o["tekrar"],
                         "ort_kapali_yol_yuzde": o["ort_kapali_yol_yuzde"], "ort_kopan_yuzde": o["ort_kopan_yuzde"],
                         "en_kotu_kopan_yuzde": o["en_kotu_kopan_yuzde"], "ort_kopan_kisi": o["ort_kopan"],
                         "ort_sure_once_dk": o["ort_sure_once"], "ort_sure_afet_dk": o["ort_sure_afet"]})
    return pd.DataFrame(satirlar)


def afet_grafigi(df, dosya):
    fig, ax = plt.subplots(figsize=(6.4, 4))
    x = range(len(df))
    ax.bar(x, df["ort_kopan_yuzde"], color="#d73027", alpha=0.85, label="Ortalama")
    ax.plot(x, df["en_kotu_kopan_yuzde"], "ko--", label="En kötü tekrar")
    ax.set_xticks(list(x), [f"{a}\n(%{tr(k, 1)} yol kapalı)" for a, k in zip(df["siddet"], df["ort_kapali_yol_yuzde"])])
    ax.set_ylabel("Hastaneden kopan nüfus (%)")
    ax.set_title("Afet şiddetine göre hastaneden kopan nüfus", fontsize=12)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.savefig(dosya, dpi=160, bbox_inches="tight")
    plt.close(fig)


def saat_grafigi(df, dosya, kritik_adlar):
    fig, ax = plt.subplots(figsize=(7.4, 3.8))
    ax.plot(df["saat"], df["normal_dk"], "o-", color="#2166ac", label="Normal durum")
    if "senaryo_dk" in df:
        ax.plot(df["saat"], df["senaryo_dk"], "o-", color="#b2182b",
                label=f"En kritik {len(kritik_adlar)} yol kapalı")
    ax.set_xticks(range(0, 24, 2))
    ax.set_xlabel("Günün saati")
    ax.set_ylabel("Kişi başı ort. süre (dk)")
    ax.set_title("Hastaneye ortalama ulaşma süresinin saate göre değişimi", fontsize=12)
    ax.grid(alpha=0.3)
    ax.legend()
    fig.savefig(dosya, dpi=160, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description="Duyarlılık analizi")
    ap.add_argument("--saat", type=int, default=config.VARSAYILAN_SAAT)
    ap.add_argument("--hizli", action="store_true", help="Afet simülasyonunu 5 tekrarla çalıştırır")
    a = ap.parse_args()
    os.makedirs(CIKTI, exist_ok=True)

    t0 = time.time()
    print("Veri yükleniyor…")
    from api.servis import Simulator

    s = Simulator()
    if not s.nufus:
        sys.exit("Nüfus verisi gerekli (veri/mahalle_nufus.csv ve mahalleler). Önce: python veri_indir.py")
    kritik, kritik_adlar = kritik_parcalar(s)
    senaryolar = {"Normal durum": []}
    if kritik:
        senaryolar[f"En kritik {len(kritik_adlar)} yol kapalı"] = kritik
    else:
        print("  Kritik yol listesi yok (python kritik.py); yalnız normal durum hesaplanacak.")
    ozet = [f"Duyarlılık analizi · {config.ILCE} · saat {a.saat:02d}:00 · nüfus {tr(s.nufus['toplam_nufus'], 0)}"]

    print("1/3 Hastane kapasitesi ızgarası…")
    h = hastane_izgarasi(s, a.saat, senaryolar)
    h.to_csv(os.path.join(CIKTI, "duyarlilik_hastane.csv"), index=False, encoding="utf-8-sig")
    hastane_grafigi(h, os.path.join(CIKTI, "duyarlilik_hastane.png"))
    for ad in senaryolar:
        d = h[h["senaryo"] == ad]
        v = d[(d["talep_yuzde"] == 0.5) & (d["bos_yatak_yuzde"] == 30)].iloc[0]
        en_iyi, en_kotu = d["yatak_bulamayan_yuzde"].min(), d["yatak_bulamayan_yuzde"].max()
        ozet.append(f"[Hastane · {ad}] Varsayılan değerlerde (talep %0,5, boş yatak %30) "
                    f"{tr(v['yatak_bulamayan'], 0)} kişi (%{tr(v['yatak_bulamayan_yuzde'])}) yatak bulamıyor; "
                    f"kişi başı süre en yakın hastaneye {tr(v['ort_sure_en_yakin_dk'], 2)} dk, "
                    f"kapasite dikkate alınınca {tr(v['ort_sure_kapasiteli_dk'], 2)} dk. "
                    f"Varsayımlar değiştikçe yatak bulamayanların oranı %{tr(en_iyi)} ile %{tr(en_kotu)} arasında değişiyor.")

    print("2/3 Afet şiddeti…")
    tekrar = 5 if a.hizli else 15
    af = afet_tablosu(s, a.saat, tekrar)
    af.to_csv(os.path.join(CIKTI, "duyarlilik_afet.csv"), index=False, encoding="utf-8-sig")
    afet_grafigi(af, os.path.join(CIKTI, "duyarlilik_afet.png"))
    for _, r in af.iterrows():
        ozet.append(f"[Afet · {r['siddet']}] Kapanan yol oranı ortalama %{tr(r['ort_kapali_yol_yuzde'])}; "
                    f"hastaneden kopan nüfus ortalama %{tr(r['ort_kopan_yuzde'], 2)} "
                    f"(en kötü tekrarda %{tr(r['en_kotu_kopan_yuzde'], 2)}); ulaşabilenlerin kişi başı süresi "
                    f"{tr(r['ort_sure_once_dk'], 2)} → {tr(r['ort_sure_afet_dk'], 2)} dk ({int(r['tekrar'])} tekrar).")

    print("3/3 24 saat…")
    sa = pd.DataFrame(s.saatlik(kritik))
    sa.to_csv(os.path.join(CIKTI, "duyarlilik_saat.csv"), index=False, encoding="utf-8-sig")
    saat_grafigi(sa, os.path.join(CIKTI, "duyarlilik_saat.png"), kritik_adlar)
    en_yogun = sa.loc[sa["normal_dk"].idxmax()]
    en_bos = sa.loc[sa["normal_dk"].idxmin()]
    ozet.append(f"[Saat] Normal durumda kişi başı süre en düşük saat {int(en_bos['saat']):02d}:00 "
                f"({tr(en_bos['normal_dk'], 2)} dk), en yüksek saat {int(en_yogun['saat']):02d}:00 "
                f"({tr(en_yogun['normal_dk'], 2)} dk). Trafik kaynağı: {s.trafik['kaynak']}.")
    if kritik_adlar:
        ozet.append(f"Kritik yollar: {', '.join(kritik_adlar)}")

    with open(os.path.join(CIKTI, "duyarlilik_ozet.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(ozet) + "\n")
    print("\n".join(ozet))
    print(f"\nBitti ({time.time() - t0:.0f} sn). Çıktılar: {CIKTI}/")


if __name__ == "__main__":
    main()
