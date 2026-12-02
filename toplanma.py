"""Toplanma alanı kapasite analizi (AFAD).

Herkes, yürüyerek en yakın toplanma alanına gider (yaya: tek yön kuralı yok).
Her alan için: kaç kişi gelir, alanın kapasitesi ne (alan m² / kişi başı m²), doluluk %.
Her mahalle için: kişi başına düşen toplanma alanı (m²) — AFAD'ın kullandığı ölçü.
"""

import csv
import os
import re

import config
from erisim import etiketli_dijkstra


def m2_sayisi(x):
    """'1.234,5' / '1.500' / '1234.5' / 1234 → sayı; boş ya da geçersizse None."""
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x) if x == x and x > 0 else None
    s = str(x).strip().replace(" ", "").replace("m²", "").replace("m2", "")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):  # Türkçe binlik ayırıcı: 1.500
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v > 0 else None


def alan_dosyasi_oku(dosya=None):
    """Kaydedilmiş alan büyüklükleri: {dugum: {"ad": str, "alan_m2": float}}."""
    dosya = dosya or config.TOPLANMA_ALAN_DOSYASI
    if not os.path.exists(dosya):
        return {}
    sonuc = {}
    with open(dosya, encoding="utf-8-sig") as f:
        for satir in csv.DictReader(f):
            a = m2_sayisi(satir.get("alan_m2"))
            try:
                d = int(satir.get("dugum"))
            except (TypeError, ValueError):
                continue
            if a:
                sonuc[d] = {"ad": (satir.get("ad") or "").strip(), "alan_m2": a}
    return sonuc


def alan_dosyasi_yaz(satirlar, dosya=None):
    """satirlar: [{"dugum", "ad", "alan_m2"}, ...]; alanı boş olanlar yazılmaz."""
    dosya = dosya or config.TOPLANMA_ALAN_DOSYASI
    os.makedirs(os.path.dirname(os.path.abspath(dosya)), exist_ok=True)
    with open(dosya, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dugum", "ad", "alan_m2"])
        for s in satirlar:
            a = m2_sayisi(s.get("alan_m2"))
            if a:
                w.writerow([int(s["dugum"]), s.get("ad", ""), round(a, 1)])


def toplanma_bilgisi(G, toplanma_gdf, en_yakin_dugum):
    """Toplanma alanlarını kavşaklara bağlar. Aynı kavşağa düşen alanlar birleştirilir.

    Dönüş: {dugum: {"ad": str, "alan_m2": float|None, "sayi": int}}
    """
    dugumler = en_yakin_dugum(toplanma_gdf)
    bilgi = {}
    alanlar = toplanma_gdf["alan_m2"] if "alan_m2" in toplanma_gdf.columns else [None] * len(toplanma_gdf)
    for d, ad, a in zip(dugumler, toplanma_gdf["name"], alanlar):
        a = None if a is None or a != a else float(a)  # NaN -> None
        b = bilgi.setdefault(int(d), {"ad": str(ad), "alan_m2": None, "sayi": 0})
        b["sayi"] += 1
        if b["sayi"] > 1:
            b["ad"] = f"{b['ad']} (+{b['sayi'] - 1})"
        if a is not None:
            b["alan_m2"] = (b["alan_m2"] or 0) + a
    return bilgi


def kapasite_analizi(G, bilgi, dugum_nufus, paylar=None, mahalle_bilgi=None,
                     m2_kisi=None, yurume_kmh=None):
    """Kapasite tablosu.

    G: (yolları kapatılmış olabilir) yol ağı, kenarlarda 'length' (metre)
    bilgi: toplanma_bilgisi() çıktısı
    dugum_nufus: {dugum: kişi}; paylar: {dugum: {mahalle: kişi}} (mahalle tablosu için)
    """
    m2_kisi = m2_kisi or config.TOPLANMA_M2_KISI
    yurume_kmh = yurume_kmh or config.YURUME_HIZI_KMH
    m_dk = yurume_kmh * 1000 / 60  # metre/dakika

    mesafe, etiket = etiketli_dijkstra(G, list(bilgi), agirlik="length", yon="yonsuz")

    atanan, mesafe_top, ulasamayan = {}, {}, 0.0
    for d, kisi in dugum_nufus.items():
        s = etiket.get(d)
        if s is None:
            ulasamayan += kisi
            continue
        atanan[s] = atanan.get(s, 0) + kisi
        mesafe_top[s] = mesafe_top.get(s, 0) + kisi * mesafe[d]

    alanlar = []
    for s, b in bilgi.items():
        n = atanan.get(s, 0)
        alan = b["alan_m2"]
        kapasite = alan / m2_kisi if alan else None
        ort_m = mesafe_top.get(s, 0) / n if n else None
        alanlar.append({
            "dugum": s,
            "Toplanma alanı": b["ad"],
            "Alan (m²)": round(alan) if alan else None,
            "Kapasite (kişi)": round(kapasite) if kapasite else None,
            "Gelecek nüfus": round(n),
            "Doluluk (%)": round(100 * n / kapasite) if kapasite else None,
            "Kişi başı alan (m²)": round(alan / n, 2) if alan and n else None,
            "Ort. yürüme (m)": round(ort_m) if ort_m is not None else None,
            "Ort. yürüme (dk)": round(ort_m / m_dk, 1) if ort_m is not None else None,
        })
    alanlar.sort(key=lambda r: (r["Doluluk (%)"] is None, -(r["Doluluk (%)"] or 0)))

    # Mahalle bazında kişi başı alan: her kişi, gittiği alanın (alan / gelen kişi) payını alır
    mahalleler = []
    if paylar and mahalle_bilgi:
        top = {}
        for d, p in paylar.items():
            s = etiket.get(d)
            for m, kisi in p.items():
                r = top.setdefault(m, {"kisi": 0.0, "m2": 0.0, "bilinen": 0.0, "mesafe": 0.0,
                                       "ulasamayan": 0.0})
                r["kisi"] += kisi
                if s is None:
                    r["ulasamayan"] += kisi
                    continue
                r["mesafe"] += kisi * mesafe[d]
                alan, n = bilgi[s]["alan_m2"], atanan.get(s, 0)
                if alan and n:
                    r["m2"] += kisi * alan / n
                    r["bilinen"] += kisi
        for m, r in top.items():
            ulasan = r["kisi"] - r["ulasamayan"]
            mahalleler.append({
                "Mahalle": mahalle_bilgi[m][0],
                "Nüfus": mahalle_bilgi[m][1],
                "Kişi başı toplanma alanı (m²)": round(r["m2"] / r["bilinen"], 2) if r["bilinen"] else None,
                f"{m2_kisi:g} m² hedefini karşılıyor mu": (
                    None if not r["bilinen"] else ("Evet" if r["m2"] / r["bilinen"] >= m2_kisi else "Hayır")),
                "Ort. yürüme (dk)": round(r["mesafe"] / ulasan / m_dk, 1) if ulasan else None,
                "Toplanma alanına ulaşamayan": round(r["ulasamayan"]),
            })
        mahalleler.sort(key=lambda r: (r["Kişi başı toplanma alanı (m²)"] is None,
                                       r["Kişi başı toplanma alanı (m²)"] or 0))

    toplam_kisi = sum(dugum_nufus.values())
    alanli = [r for r in alanlar if r["Alan (m²)"]]
    toplam_alan = sum(r["Alan (m²)"] for r in alanli)
    alanli_kisi = sum(r["Gelecek nüfus"] for r in alanli)
    return {
        "alanlar": alanlar,
        "mahalleler": mahalleler,
        "ozet": {
            "alan_sayisi": len(bilgi),
            "alani_bilinen": len(alanli),
            "kisi_basi_m2": round(toplam_alan / alanli_kisi, 2) if alanli_kisi else None,
            "kapasite_asan": sum(1 for r in alanlar if (r["Doluluk (%)"] or 0) > 100),
            "ulasamayan": round(ulasamayan),
            "toplam_kisi": round(toplam_kisi),
        },
    }
