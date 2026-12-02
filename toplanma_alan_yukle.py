"""Resmî toplanma alanı listesinden alan büyüklüklerini (m²) yükler.

Kullanım:  python toplanma_alan_yukle.py liste.csv        (ya da .xlsx)
           python toplanma_alan_yukle.py liste.csv --mesafe 200

Dosyada enlem, boylam ve alan (m²) sütunları bulunmalı; sütun adları kendiliğinden bulunur
(ör. ENLEM / BOYLAM / ALAN ya da lat / lon / alan_m2). Her satır, verilen mesafe içindeki en yakın
toplanma alanına eşlenir. Eşleşen büyüklükler veri/toplanma_alan.csv dosyasına yazılır ve arayüzde
"kayıtlı" kaynağıyla görünür; daha önce arayüzden girilen değerler korunur.
"""

import argparse
import math
import sys

import pandas as pd

from toplanma import m2_sayisi

# Her tür için: (birebir eşleşen adlar, içinde geçen parçalar, bulunursa sütunu eleyen parçalar)
SUTUN_ADAYLARI = {
    "lat": (["enlem", "lat", "latitude", "y"], ["enlem", "latitude", "lat"], []),
    "lon": (["boylam", "lon", "lng", "longitude", "x"], ["boylam", "longitude", "lon", "lng"], []),
    "alan": (["alanm2", "alan", "m2", "area"], ["m2", "area", "yuzolcum", "buyukluk", "alan"],
             ["adi", "isim", "name", "id"]),
    "ad": (["ad", "adi", "name", "isim"], ["adi", "name", "isim"], ["m2"]),
}


def _sade(s):
    s = str(s).strip().lower()
    for a, b in (("ı", "i"), ("ü", "u"), ("ö", "o"), ("ş", "s"), ("ç", "c"), ("ğ", "g"), ("²", "2")):
        s = s.replace(a, b)
    return "".join(ch for ch in s if ch.isalnum())


def sutun_bul(df, tur):
    birebir, icinde, haric = SUTUN_ADAYLARI[tur]
    sade = {c: _sade(c) for c in df.columns}
    for aday in birebir:
        for c, s in sade.items():
            if s == aday:
                return c
    for parca in icinde:
        for c, s in sade.items():
            if parca in s and not any(h in s for h in haric):
                return c
    return None


def mesafe_m(lat1, lon1, lat2, lon2):
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * r * math.asin(math.sqrt(a))


def _sayi(x):
    try:
        return float(str(x).replace(",", "."))
    except ValueError:
        return None


def yukle(s, df, mesafe=150):
    """s: Simulator, df: resmî liste. Döner: (eşleşen sayısı, eşleşmeyen satır adları)."""
    c_lat, c_lon, c_alan, c_ad = (sutun_bul(df, t) for t in ("lat", "lon", "alan", "ad"))
    eksik = [t for t, c in (("enlem", c_lat), ("boylam", c_lon), ("alan", c_alan)) if c is None]
    if eksik:
        raise ValueError(f"Sütun bulunamadı: {', '.join(eksik)}. Dosyadaki sütunlar: {list(df.columns)}")

    mevcut = s.toplanma_alanlari()
    konum = {r["dugum"]: s.nokta(r["dugum"]) for r in mevcut}
    toplam, eslesmeyen = {}, []
    for i, satir in df.iterrows():
        lat, lon, alan = _sayi(satir[c_lat]), _sayi(satir[c_lon]), m2_sayisi(satir[c_alan])
        ad = str(satir[c_ad]) if c_ad else f"{i + 2}. satır"
        if lat is None or lon is None or not alan:
            eslesmeyen.append(ad)
            continue
        d, m = min(((d, mesafe_m(lat, lon, *k)) for d, k in konum.items()), key=lambda x: x[1],
                   default=(None, None))
        if d is None or m > mesafe:
            eslesmeyen.append(ad)
            continue
        toplam[d] = toplam.get(d, 0) + alan

    satirlar = [{"dugum": d, "alan_m2": a} for d, a in toplam.items()]
    satirlar += [{"dugum": r["dugum"], "alan_m2": r["alan_m2"]} for r in mevcut
                 if r["kaynak"] == "kayıtlı" and r["dugum"] not in toplam]
    s.toplanma_alanlari_kaydet(satirlar)
    return len(toplam), eslesmeyen


def oku(dosya):
    if dosya.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(dosya)
    for kod in ("utf-8-sig", "cp1254"):
        try:
            return pd.read_csv(dosya, sep=None, engine="python", encoding=kod)
        except UnicodeDecodeError:
            continue
    raise ValueError("Dosya okunamadı (UTF-8 ya da Windows-1254 olmalı).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dosya", help="Resmî toplanma alanı listesi (.csv ya da .xlsx)")
    ap.add_argument("--mesafe", type=float, default=150, help="En fazla eşleşme mesafesi (m), varsayılan 150")
    a = ap.parse_args()

    df = oku(a.dosya)
    from api.servis import Simulator  # veri/ klasöründen yükler (birkaç saniye sürer)
    s = Simulator()
    try:
        n, eslesmeyen = yukle(s, df, a.mesafe)
    except ValueError as e:
        sys.exit(str(e))
    print(f"{len(df)} satırdan {len(df) - len(eslesmeyen)} tanesi {n} toplanma alanına eşlendi.")
    if eslesmeyen:
        print(f"Eşleşmeyen {len(eslesmeyen)} satır (ilk 10): {', '.join(eslesmeyen[:10])}")
    print("Kaydedildi: veri/toplanma_alan.csv. Arayüzde 'Toplanma alanı kapasitesi' sekmesinden kontrol edin.")


if __name__ == "__main__":
    main()
