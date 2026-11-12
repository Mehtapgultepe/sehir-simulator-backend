"""Çoklu senaryo (Monte Carlo) simülasyonu.

Yolların rastgele bir yüzdesi kapatılır, hastaneye erişim hesaplanır; bu işlem
birçok kez tekrarlanıp ortalama alınır. Sonuç: "Yolların %X'i kapanırsa ilçenin
yüzde kaçı hastaneden kopar?" sorusunun cevabı ve şehrin dayanıklılık eğrisi.
"""

import random

from erisim import erisim_sureleri, yollari_kapat


def yol_parcalari(G):
    """Çift yönlü yolları tek parça sayar: {(küçük_id, büyük_id): [kenarlar]}."""
    parcalar = {}
    for u, v, k in G.edges(keys=True):
        parcalar.setdefault((min(u, v), max(u, v)), []).append((u, v, k))
    return list(parcalar.values())


def rastgele_senaryo(G, hastane_dugum, once, oran, rng, trafik_carpani=1.0, dugum_nufus=None,
                     agirlik="travel_time"):
    """Yol parçalarının `oran` kadarını rastgele kapatır; sonucu döner.

    dugum_nufus verilirse kopma oranı kavşak yerine nüfusa göre hesaplanır.
    """
    parcalar = yol_parcalari(G)
    secilen = rng.sample(parcalar, int(len(parcalar) * oran))
    kapali = [k for parca in secilen for k in parca]
    sonra = erisim_sureleri(yollari_kapat(G, kapali), hastane_dugum, trafik_carpani, agirlik)

    if dugum_nufus:
        sayim = dugum_nufus                         # kişi
    else:
        sayim = {d: 1 for d in once}                # kavşak
    toplam = sum(sayim.values())
    kopan = sum(w for d, w in sayim.items() if d not in sonra)
    ulasan = {d: w for d, w in sayim.items() if d in sonra}
    ort_sure = (sum(w * sonra[d] for d, w in ulasan.items()) / sum(ulasan.values())
                if ulasan else 0)
    return {"kopan_yuzde": 100 * kopan / toplam, "ort_sure_dk": ort_sure}


def dayaniklilik_egrisi(G, hastane_dugum, once, oranlar=(0.05, 0.1, 0.2, 0.3),
                        tekrar=10, tohum=42, trafik_carpani=1.0, ilerleme=None,
                        dugum_nufus=None, agirlik="travel_time"):
    """Her kapanma oranı için `tekrar` kez simülasyon yapıp ortalamaları döner."""
    rng = random.Random(tohum)
    sonuc = []
    toplam_is = len(oranlar) * tekrar
    yapilan = 0
    for oran in oranlar:
        kosular = []
        for _ in range(tekrar):
            kosular.append(rastgele_senaryo(G, hastane_dugum, once, oran, rng,
                                            trafik_carpani, dugum_nufus, agirlik))
            yapilan += 1
            if ilerleme:
                ilerleme(yapilan / toplam_is)
        kopanlar = [k["kopan_yuzde"] for k in kosular]
        sonuc.append({
            "kapali_yol_yuzde": round(oran * 100),
            "ort_kopan_yuzde": round(sum(kopanlar) / len(kopanlar), 1),
            "en_kotu_kopan_yuzde": round(max(kopanlar), 1),
            "ort_sure_dk": round(sum(k["ort_sure_dk"] for k in kosular) / len(kosular), 1),
        })
    return sonuc
