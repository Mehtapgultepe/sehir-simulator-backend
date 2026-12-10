"""Mahalle nüfusu: "kaç kavşak etkilendi" yerine "kaç kişi etkilendi".

Yöntem:
1. Her kavşak, içinde bulunduğu mahalleye atanır (OSM mahalle sınırları).
2. Mahallenin nüfusu, o mahalledeki kavşaklara eşit paylaştırılır.
   (Varsayım: nüfus mahalle içinde yol ağına eşit dağılmış.)
3. Bir senaryoda süresi uzayan / hastaneden kopan kavşakların nüfusu toplanır.
"""

import csv
import os
import re
import unicodedata

import config

KOPMA_CEZASI_DK = 30  # kritik yol analiziyle aynı


# ------------------------------------------------------------ isim eşleştirme

def normalize(ad):
    """'Sahrayı Cedit Mahallesi' ve 'SAHRAYICEDİT' -> 'sahrayicedit'."""
    s = unicodedata.normalize("NFKD", str(ad))
    s = "".join(c for c in s if not unicodedata.combining(c))  # ş->s, ğ->g, İ->I ...
    s = s.replace("ı", "i").replace("I", "i").lower()
    s = re.sub(r"\bmah(allesi|\.)?(?=\W|$)", "", s)
    return re.sub(r"[^0-9a-z]", "", s)


def tr_baslik(ad):
    """Türkçe büyük/küçük harf kurallarıyla baş harfleri büyütür: 'SUADİYE' → 'Suadiye', 'KOZYATAĞI' → 'Kozyatağı'."""
    kucuk = str(ad).replace("I", "ı").replace("İ", "i").lower()
    return " ".join(
        (k[0].replace("i", "İ").replace("ı", "I").upper() + k[1:]) if k else k for k in kucuk.split(" "))


def eslestir(ad, adaylar):
    """`ad`ı normalize edilmiş adaylar arasında bulur; yoksa None.

    Önce birebir, sonra kısaltmalar için baş eşleşmesi ('19may' ~ '19mayis').
    """
    n = normalize(ad)
    if n in adaylar:
        return n
    bulunan = [a for a in adaylar if min(len(a), len(n)) >= 4 and (a.startswith(n) or n.startswith(a))]
    return bulunan[0] if len(bulunan) == 1 else None


# ------------------------------------------------------------ nüfus dosyası

def nufus_tablosu_oku(dosya):
    """Belediye/TÜİK CSV'si -> {normalize_ad: (gorunen_ad, nufus)}.

    Ayraç ';' veya ',' olabilir. 'Mahalle' ve 'Toplam' (ya da 'Nüfus') sütunlarını arar.
    """
    for kodlama in ("utf-8-sig", "cp1254"):
        try:
            with open(dosya, encoding=kodlama) as f:
                metin = f.read()
            break
        except UnicodeDecodeError:
            continue
    ayrac = ";" if metin.count(";") > metin.count(",") else ","
    satirlar = list(csv.reader(metin.splitlines(), delimiter=ayrac))
    baslik = [normalize(b) for b in satirlar[0]]
    i_ad = next(i for i, b in enumerate(baslik) if "mahalle" in b or b == "ad")
    i_nf = next(i for i, b in enumerate(baslik) if b in ("toplam", "nufus", "toplamnufus"))

    tablo = {}
    for r in satirlar[1:]:
        if len(r) <= max(i_ad, i_nf) or not r[i_ad].strip():
            continue
        n = normalize(r[i_ad])
        if n in ("toplam", "genel toplam", "geneltoplam"):
            continue
        sayi = int(re.sub(r"[^0-9]", "", r[i_nf]) or 0)
        tablo[n] = (tr_baslik(r[i_ad].strip()), sayi)
    return tablo


# ------------------------------------------------------------ kavşak -> mahalle

def dugum_mahalle_ata(G, mahalleler):
    """Her kavşağı içinde bulunduğu mahalleye atar: {dugum: mahalle_osm_adi}.

    mahalleler: 'ad' ve 'geometry' sütunlu GeoDataFrame (alan ya da nokta).
    Nokta verisinde (sınır yoksa) her kavşak en yakın mahalle noktasına atanır.
    """
    import geopandas as gpd

    dugumler = list(G.nodes)
    noktalar = gpd.GeoDataFrame(
        {"dugum": dugumler},
        geometry=gpd.points_from_xy([G.nodes[d]["x"] for d in dugumler],
                                    [G.nodes[d]["y"] for d in dugumler]),
        crs="EPSG:4326",
    )
    mah = mahalleler.to_crs("EPSG:4326")[["ad", "geometry"]]
    alan_mi = mah.geometry.geom_type.isin(["Polygon", "MultiPolygon"]).all()

    if alan_mi:
        j = gpd.sjoin(noktalar, mah, how="inner", predicate="within")
    else:
        # Sınır yok: önce ilçe içindekileri al, sonra en yakın mahalle noktası
        if os.path.exists(config.SINIR_DOSYASI):
            sinir = gpd.read_file(config.SINIR_DOSYASI).to_crs("EPSG:4326")
            noktalar = gpd.sjoin(noktalar, sinir[["geometry"]], how="inner",
                                 predicate="within").drop(columns="index_right")
        crs_m = noktalar.estimate_utm_crs()
        j = gpd.sjoin_nearest(noktalar.to_crs(crs_m), mah.to_crs(crs_m), how="inner")
    j = j.drop_duplicates("dugum")
    return dict(zip(j["dugum"], j["ad"]))


def nufus_dagit(dugum_mahalle, nufus_tablosu, uygun_dugumler, binalar=None):
    """Mahalle nüfusunu kavşaklara dağıtır.

    binalar: [(osm_mahalle_adi, en_yakin_dugum, agirlik), ...] ya da None.
      Varsa: mahalle nüfusu binalara ağırlıkla (taban alanı × kat) paylaşılır, her binanın
      payı en yakın kavşağa gider. Binası olmayan mahallede kavşaklara eşit paylaşım yapılır.
    uygun_dugumler: normal durumda hastaneye ulaşabilen kavşaklar (nüfus sadece bunlara gider)

    Dönüş: {
      "dugum_nufus": {dugum: kişi},
      "paylar": {dugum: {osm_mahalle: kişi}},   # mahalle tablosu için
      "mahalle_bilgi": {osm_mahalle: (gorunen_ad, nufus)},
      "eslesmeyen": [...], "bina_mahalle": int, "kavsak_mahalle": int,
    }
    """
    binalar = [b for b in (binalar or []) if b[1] in uygun_dugumler]
    adaylar = set(nufus_tablosu)
    mahalle_bilgi, eslesmeyen = {}, []
    tum_mahalleler = set(dugum_mahalle.values()) | {b[0] for b in binalar}
    for osm_ad in sorted(tum_mahalleler):
        n = eslestir(osm_ad, adaylar)
        if n is None:
            eslesmeyen.append(osm_ad)
        else:
            mahalle_bilgi[osm_ad] = nufus_tablosu[n]

    paylar = {}

    def ekle(d, m, kisi):
        paylar.setdefault(d, {})
        paylar[d][m] = paylar[d].get(m, 0) + kisi

    # 1) Binası olan mahalleler: ağırlıklı paylaşım
    toplam_agirlik = {}
    for m, d, w in binalar:
        if m in mahalle_bilgi and w > 0:
            toplam_agirlik[m] = toplam_agirlik.get(m, 0) + w
    for m, d, w in binalar:
        if m in toplam_agirlik and w > 0:
            ekle(d, m, mahalle_bilgi[m][1] * w / toplam_agirlik[m])

    # 2) Binası olmayan mahalleler: kavşaklara eşit paylaşım
    say = {}
    for d, m in dugum_mahalle.items():
        if m in mahalle_bilgi and m not in toplam_agirlik and d in uygun_dugumler:
            say[m] = say.get(m, 0) + 1
    for d, m in dugum_mahalle.items():
        if m in say and d in uygun_dugumler:
            ekle(d, m, mahalle_bilgi[m][1] / say[m])

    return {
        "dugum_nufus": {d: sum(p.values()) for d, p in paylar.items()},
        "paylar": paylar,
        "mahalle_bilgi": mahalle_bilgi,
        "eslesmeyen": eslesmeyen,
        "bina_mahalle": len(toplam_agirlik),
        "kavsak_mahalle": len(say),
    }


def dugum_nufus_hesapla(dugum_mahalle, nufus_tablosu, uygun_dugumler):
    """Eski arayüz (sadece kavşaklara eşit paylaşım)."""
    s = nufus_dagit(dugum_mahalle, nufus_tablosu, uygun_dugumler)
    return s["dugum_nufus"], s["mahalle_bilgi"], s["eslesmeyen"]


def binalari_ata(G, mahalleler, dugum_mahalle, uygun_dugumler):
    """veri/binalar.csv -> [(osm_mahalle, en_yakin_uygun_dugum, agirlik)]; dosya yoksa None."""
    if not os.path.exists(config.BINA_DOSYASI):
        return None
    import geopandas as gpd
    import osmnx as ox
    import pandas as pd

    b = pd.read_csv(config.BINA_DOSYASI)
    if b.empty:
        return None
    nokta = gpd.GeoDataFrame(b, geometry=gpd.points_from_xy(b.x, b.y), crs="EPSG:4326")

    # Binanın en yakın (hastaneye ulaşabilen) kavşağı
    H = G.subgraph(uygun_dugumler)
    nokta["dugum"] = [int(d) for d in ox.distance.nearest_nodes(H, X=b.x.tolist(), Y=b.y.tolist())]

    # Binanın mahallesi: sınır varsa içinde bulunduğu mahalle, yoksa en yakın kavşağın mahallesi
    mah = mahalleler.to_crs("EPSG:4326")[["ad", "geometry"]]
    if mah.geometry.geom_type.isin(["Polygon", "MultiPolygon"]).all():
        j = gpd.sjoin(nokta, mah, how="inner", predicate="within")
        j = j[~j.index.duplicated()]
        mahalle = j["ad"]
        nokta = nokta.loc[j.index]
    else:
        mahalle = nokta["dugum"].map(dugum_mahalle)
    return [
        (m, d, w)
        for m, d, w in zip(mahalle, nokta["dugum"], nokta["agirlik"])
        if isinstance(m, str)
    ]


def dosya_damgasi():
    """Nüfus dosyalarının değişme zamanları (önbelleği dosya değişince yenilemek için)."""
    return tuple(
        os.path.getmtime(p) if os.path.exists(p) else 0
        for p in (config.MAHALLE_DOSYASI, config.NUFUS_DOSYASI, config.BINA_DOSYASI)
    )


def nufus_yukle(G, once):
    """Nüfus verisini hazırlar.

    Dönüş: (veri_sozlugu, None) ya da sorun varsa (None, "neden").
    """
    if not os.path.exists(config.NUFUS_DOSYASI):
        return None, f"`{config.NUFUS_DOSYASI}` dosyası yok."
    if not os.path.exists(config.MAHALLE_DOSYASI):
        return None, "Mahalle sınırları yok: terminalde `python veri_indir.py --mahalle` çalıştırın."
    import geopandas as gpd

    mahalleler = gpd.read_file(config.MAHALLE_DOSYASI)
    if len(mahalleler) == 0:
        return None, "Mahalle dosyası boş: OpenStreetMap'ten mahalle bulunamadı."
    tablo = nufus_tablosu_oku(config.NUFUS_DOSYASI)
    if not tablo:
        return None, f"`{config.NUFUS_DOSYASI}` okunamadı ya da boş."
    dugum_mahalle = dugum_mahalle_ata(G, mahalleler)
    if not dugum_mahalle:
        return None, "Hiçbir kavşak bir mahalleye atanamadı (mahalle sınırları yol ağıyla örtüşmüyor)."
    uygun = set(once)
    binalar = binalari_ata(G, mahalleler, dugum_mahalle, uygun)
    d = nufus_dagit(dugum_mahalle, tablo, uygun, binalar)
    if not d["dugum_nufus"]:
        return None, ("Mahalle adları nüfus dosyasıyla eşleşmedi. OSM'deki adlar: "
                      + ", ".join(sorted(set(dugum_mahalle.values()))[:25]))
    if d["bina_mahalle"] and not d["kavsak_mahalle"]:
        yontem = f"bina bazlı ({len(binalar):,} konut binası)".replace(",", ".")
    elif d["bina_mahalle"]:
        yontem = (f"bina bazlı ({d['bina_mahalle']} mahalle), "
                  f"{d['kavsak_mahalle']} mahallede kavşaklara eşit")
    else:
        yontem = "kavşaklara eşit paylaşım (bina verisi yok)"
    return {
        "mahalleler": mahalleler,
        "dugum_mahalle": dugum_mahalle,
        "dugum_nufus": d["dugum_nufus"],
        "paylar": d["paylar"],
        "mahalle_bilgi": d["mahalle_bilgi"],
        "eslesmeyen": d["eslesmeyen"],
        "toplam_nufus": round(sum(d["dugum_nufus"].values())),
        "yontem": yontem,
    }, None


# ------------------------------------------------------------ etki hesapları

def nufus_etkisi(once, sonra, dugum_nufus, esik_dakika):
    """Senaryonun nüfusa etkisi (ilçe geneli)."""
    uzayan = kopan = top_once = top_sonra = kisi_sonra = kisi_dakika = 0.0
    for d, kisi in dugum_nufus.items():
        t0 = once[d]
        top_once += kisi * t0
        t1 = sonra.get(d)
        if t1 is None:
            kopan += kisi
            kisi_dakika += kisi * KOPMA_CEZASI_DK
            continue
        top_sonra += kisi * t1
        kisi_sonra += kisi
        if t1 - t0 >= esik_dakika:
            uzayan += kisi
            kisi_dakika += kisi * (t1 - t0)
    toplam = sum(dugum_nufus.values()) or 1
    return {
        "uzayan_nufus": round(uzayan),
        "kopan_nufus": round(kopan),
        "kopan_yuzde": round(100 * kopan / toplam, 2),
        "ort_sure_once_dk": round(top_once / toplam, 2),
        "ort_sure_sonra_dk": round(top_sonra / kisi_sonra, 2) if kisi_sonra else 0,
        "kisi_dakika_kaybi": round(kisi_dakika),
    }


def mahalle_etkisi(once, sonra, paylar, mahalle_bilgi, esik_dakika):
    """Mahalle bazında tablo (liste); nüfus ağırlıklı ortalama süreler.

    paylar: {dugum: {osm_mahalle: kişi}} (nufus_dagit çıktısı)
    """
    satirlar = {}
    for d, osm_ad, kisi in ((d, m, k) for d, p in paylar.items() for m, k in p.items()):
        r = satirlar.setdefault(osm_ad, {
            "Mahalle": mahalle_bilgi[osm_ad][0], "Nüfus": mahalle_bilgi[osm_ad][1],
            "_once": 0.0, "_sonra": 0.0, "_kisi_sonra": 0.0, "_kisi": 0.0,
            "Süresi uzayan nüfus": 0.0, "Hastaneden kopan nüfus": 0.0,
        })
        t0, t1 = once[d], sonra.get(d)
        r["_kisi"] += kisi
        r["_once"] += kisi * t0
        if t1 is None:
            r["Hastaneden kopan nüfus"] += kisi
        else:
            r["_sonra"] += kisi * t1
            r["_kisi_sonra"] += kisi
            if t1 - t0 >= esik_dakika:
                r["Süresi uzayan nüfus"] += kisi

    sonuc = []
    for r in satirlar.values():
        once_ort = r["_once"] / r["_kisi"]
        sonra_ort = r["_sonra"] / r["_kisi_sonra"] if r["_kisi_sonra"] else None
        sonuc.append({
            "Mahalle": r["Mahalle"],
            "Nüfus": r["Nüfus"],
            "Hastaneye ort. süre (dk)": round(once_ort, 1),
            "Senaryoda (dk)": round(sonra_ort, 1) if sonra_ort is not None else None,
            "Fark (dk)": round(sonra_ort - once_ort, 1) if sonra_ort is not None else None,
            "Süresi uzayan nüfus": round(r["Süresi uzayan nüfus"]),
            "Hastaneden kopan nüfus": round(r["Hastaneden kopan nüfus"]),
        })
    sonuc.sort(key=lambda s: (s["Hastaneden kopan nüfus"], s["Süresi uzayan nüfus"],
                              s["Hastaneye ort. süre (dk)"]), reverse=True)
    return sonuc
