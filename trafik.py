"""Saatlik trafik: her yolun geçiş süresi günün saatine göre değişir.

Her yol parçasına 24 ayrı süre alanı eklenir: tt_0 ... tt_23 (saniye).
    tt_h = travel_time (OSM, trafiksiz) × SERBEST_AKIS_CARPANI × yoğunluk_oranı(h)

yoğunluk_oranı(h) = o bölgedeki serbest akış hızı / saat h'deki ortalama hız
- İBB verisi hazırlanmışsa (python trafik_hazirla.py ...): her yol en yakın ölçüm
  hücresinin oranını alır; 750 m içinde hücre yoksa o saatin ilçe medyanını.
- Yoksa: config.VARSAYIMSAL_SAAT_PROFILI (açıkça varsayım olarak etiketlenir).
"""

import csv
import math
import os

import config

SAATLER = range(24)
EN_UZAK_HUCRE_M = 750


def agirlik_adi(saat):
    return f"tt_{int(saat)}"


def hucreleri_oku(dosya=None):
    """trafik_hazirla.py çıktısı -> (enlemler, boylamlar, oranlar[hücre][saat]); yoksa None."""
    dosya = dosya or config.TRAFIK_DOSYASI
    if not os.path.exists(dosya):
        return None
    enl, boy, oran = [], [], []
    with open(dosya, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            enl.append(float(r["lat"]))
            boy.append(float(r["lon"]))
            oran.append([float(r[f"h{h}"]) for h in SAATLER])
    return (enl, boy, oran) if enl else None


def saat_medyanlari(oran):
    """Her saat için tüm hücrelerin medyan oranı (ilçe geneli profil)."""
    sonuc = []
    for h in SAATLER:
        degerler = sorted(o[h] for o in oran)
        n = len(degerler)
        sonuc.append(degerler[n // 2] if n % 2 else (degerler[n // 2 - 1] + degerler[n // 2]) / 2)
    return sonuc


def _en_yakin_hucre(G, enl, boy):
    """Her yol parçasının orta noktasına en yakın hücre: {(u,v,k): hücre_no ya da None}."""
    from sklearn.neighbors import BallTree

    agac = BallTree([[math.radians(a), math.radians(b)] for a, b in zip(enl, boy)],
                    metric="haversine")
    kenarlar = list(G.edges(keys=True))
    orta = [[math.radians((G.nodes[u]["y"] + G.nodes[v]["y"]) / 2),
             math.radians((G.nodes[u]["x"] + G.nodes[v]["x"]) / 2)] for u, v, _ in kenarlar]
    mesafe, indeks = agac.query(orta, k=1)
    return {
        e: (int(i[0]) if d[0] * 6371000 <= EN_UZAK_HUCRE_M else None)
        for e, d, i in zip(kenarlar, mesafe, indeks)
    }


def saatlik_sureleri_ekle(G, hucreler="oku"):
    """Grafın her yol parçasına tt_0..tt_23 alanlarını ekler (yerinde).

    Dönüş: {"kaynak": "İBB" | "varsayım", "profil": [24 oran], "kapsama": hücreli yol oranı}
    """
    if hucreler == "oku":
        hucreler = hucreleri_oku()
    baz = config.SERBEST_AKIS_CARPANI

    if hucreler:
        enl, boy, oran = hucreler
        profil = saat_medyanlari(oran)
        eslesme = _en_yakin_hucre(G, enl, boy)
        kapsama = sum(1 for i in eslesme.values() if i is not None) / max(len(eslesme), 1)
        for (u, v, k), i in eslesme.items():
            veri = G[u][v][k]
            tt = veri.get("travel_time", 1.0)
            satir = oran[i] if i is not None else profil
            for h in SAATLER:
                veri[agirlik_adi(h)] = tt * baz * satir[h]
        return {"kaynak": "İBB", "profil": profil, "kapsama": kapsama}

    profil = list(config.VARSAYIMSAL_SAAT_PROFILI)
    for _, _, veri in G.edges(data=True):
        tt = veri.get("travel_time", 1.0)
        for h in SAATLER:
            veri[agirlik_adi(h)] = tt * baz * profil[h]
    return {"kaynak": "varsayım", "profil": profil, "kapsama": 0.0}
