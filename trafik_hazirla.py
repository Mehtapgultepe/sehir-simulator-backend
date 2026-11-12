"""İBB "Saatlik Trafik Yoğunluk Veri Seti" dosyalarını ilçe için hazırlar.

Kullanım:
    python trafik_hazirla.py ~/Downloads/traffic_density_202509.csv [başka_ay.csv ...]

Ne yapar:
1. Dosyaları parça parça okur (çok büyük olabilirler), sadece ilçe çevresindeki satırları alır.
2. Her ölçüm hücresi (geohash) ve her saat için ortalama hızı hesaplar.
3. Hücrenin serbest akış hızı = günün en hızlı saatinin ortalaması.
4. yoğunluk_oranı(saat) = serbest akış / o saatin ortalaması  (1 = trafik yok)
Çıktı: veri/trafik_hucreleri.csv  (lat, lon, h0 ... h23)
"""

import os
import sys

import pandas as pd

import config

ARANAN = {
    "zaman": ["DATE_TIME", "DATETIME", "TARIH", "TARİH", "ZAMAN"],
    "lat": ["LATITUDE", "LAT", "ENLEM"],
    "lon": ["LONGITUDE", "LON", "LNG", "BOYLAM"],
    "hiz": ["AVERAGE_SPEED", "AVG_SPEED", "ORTALAMA_HIZ", "ORTALAMAHIZ"],
    "hucre": ["GEOHASH"],
}
ORAN_SINIRI = (1.0, 5.0)
EN_AZ_SAAT = 8  # bir hücrenin kullanılması için en az kaç farklı saatte ölçümü olmalı
TAMPON_DERECE = 0.01  # ilçe sınır kutusunun etrafına ~1 km


def sutunlari_bul(baslik):
    buyuk = {c.strip().upper(): c for c in baslik}
    sonuc = {}
    for anahtar, adaylar in ARANAN.items():
        for a in adaylar:
            if a in buyuk:
                sonuc[anahtar] = buyuk[a]
                break
    eksik = [a for a in ("zaman", "lat", "lon", "hiz") if a not in sonuc]
    if eksik:
        sys.exit(f"Şu sütunlar bulunamadı: {eksik}. Dosyadaki sütunlar: {list(baslik)}")
    return sonuc


def ilce_kutusu():
    import geopandas as gpd

    if not os.path.exists(config.SINIR_DOSYASI):
        sys.exit("Önce python veri_indir.py çalıştırın (ilçe sınırı gerekli).")
    minx, miny, maxx, maxy = gpd.read_file(config.SINIR_DOSYASI).to_crs("EPSG:4326").total_bounds
    t = TAMPON_DERECE
    return minx - t, miny - t, maxx + t, maxy + t


def dosyayi_oku(yol, kutu):
    with open(yol, encoding="utf-8-sig", errors="replace") as f:
        ilk = f.readline()
    ayrac = ";" if ilk.count(";") > ilk.count(",") else ","
    baslik = [b.strip().strip('"') for b in ilk.strip().split(ayrac)]
    s = sutunlari_bul(baslik)
    minx, miny, maxx, maxy = kutu

    parcalar = []
    for parca in pd.read_csv(yol, sep=ayrac, usecols=list(s.values()), chunksize=500_000,
                             encoding="utf-8-sig", encoding_errors="replace"):
        parca = parca.rename(columns={v: k for k, v in s.items()})
        for c in ("lat", "lon", "hiz"):
            parca[c] = pd.to_numeric(parca[c].astype(str).str.replace(",", "."), errors="coerce")
        parca = parca[(parca.lon.between(minx, maxx)) & (parca.lat.between(miny, maxy))
                      & (parca.hiz > 0) & (parca.hiz < 150)]
        if parca.empty:
            continue
        parca["saat"] = pd.to_datetime(parca["zaman"], errors="coerce").dt.hour
        parca = parca.dropna(subset=["saat"])
        if "hucre" not in parca:
            parca["hucre"] = parca.lat.round(3).astype(str) + "_" + parca.lon.round(3).astype(str)
        parcalar.append(parca.groupby(["hucre", "saat"]).agg(
            hiz_top=("hiz", "sum"), n=("hiz", "size"), lat=("lat", "mean"), lon=("lon", "mean")))
        print(f"  {yol}: {sum(len(p) for p in parcalar)} hücre-saat")
    return parcalar


def main(dosyalar):
    if not dosyalar:
        sys.exit(__doc__)
    kutu = ilce_kutusu()
    tum = []
    for d in dosyalar:
        print("Okunuyor:", d)
        tum += dosyayi_oku(os.path.expanduser(d), kutu)
    if not tum:
        sys.exit("İlçe çevresinde hiç ölçüm bulunamadı. Doğru dosyayı mı seçtiniz?")

    df = pd.concat(tum).reset_index()
    df["lat_top"] = df.lat * df.n
    df["lon_top"] = df.lon * df.n
    df = df.groupby(["hucre", "saat"]).agg(hiz_top=("hiz_top", "sum"), n=("n", "sum"),
                                           lat_top=("lat_top", "sum"), lon_top=("lon_top", "sum"))
    df["hiz"] = df.hiz_top / df.n
    tablo = df["hiz"].unstack("saat")  # hücre x saat
    tablo = tablo[tablo.notna().sum(axis=1) >= EN_AZ_SAAT]
    serbest = tablo.max(axis=1)
    oran = tablo.rdiv(serbest, axis=0).clip(*ORAN_SINIRI)
    medyan = oran.median(axis=0)
    for h in range(24):
        if h not in oran.columns:
            oran[h] = medyan.median() if len(medyan) else 1.0
    oran = oran[list(range(24))].fillna(medyan.reindex(range(24)).fillna(1.0))

    konum = df.groupby("hucre")[["lat_top", "lon_top", "n"]].sum()
    cikti = pd.DataFrame({
        "lat": (konum.lat_top / konum.n).reindex(oran.index),
        "lon": (konum.lon_top / konum.n).reindex(oran.index),
    })
    for h in range(24):
        cikti[f"h{h}"] = oran[h].round(3)
    os.makedirs(config.VERI_KLASORU, exist_ok=True)
    cikti.to_csv(config.TRAFIK_DOSYASI, index=False)

    print(f"\n{len(cikti)} ölçüm hücresi kaydedildi: {config.TRAFIK_DOSYASI}")
    print("İlçe geneli yoğunluk oranı (1 = boş yol):")
    profil = cikti[[f"h{h}" for h in range(24)]].median()
    for h in range(24):
        print(f"  {h:02d}:00  {profil[f'h{h}']:.2f}  " + "#" * int(profil[f'h{h}'] * 10))


if __name__ == "__main__":
    main(sys.argv[1:])
