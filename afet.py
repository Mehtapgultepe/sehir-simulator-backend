"""Afet sonrası enkaz kaynaklı yol kapanma simülasyonu.

Basit risk modeli (mühendislik hasar modeli DEĞİL, karşılaştırma amaçlı):
  kapanma olasılığı = yol tipinin taban riski          (dar sokak > ana cadde)
                    × min(1, yanındaki en yüksek bina katı / REFERANS_KAT)
                    × afet şiddeti çarpanı              (en çok 0,95)
Yanında bina olmayan yol enkazla kapanmaz (olasılık 0).

Monte Carlo: her turda her yol kendi olasılığıyla kapanır, hastaneye erişim yeniden
hesaplanır. Sonuç: ortalama ve en kötü durumda hastaneden kopan nüfus, mahallelerin
kopma olasılığı.
"""

import math
import random

import config
from erisim import erisim_sureleri, yollari_kapat

ADIM_M = 20  # yol üzerinde her 20 m'de bir bina araması


def _liste(x):
    return x if isinstance(x, list) else [x]


def _yol_tipi(veri):
    for t in _liste(veri.get("highway")):
        t = str(t).replace("_link", "")
        if t in config.YOL_TABAN_RISKI:
            return t
    return None


def kenar_riskleri(G, binalar=None):
    """Her yol parçası (iki yönü birlikte) için kapanma riski.

    binalar: x, y, kat sütunlu tablo (veri/binalar.csv) ya da None
    Dönüş: [{"kenarlar": [(u,v,k), ...], "risk": 0..1, "kat": en yüksek bina katı, "tip": ...}]
    """
    parcalar = {}
    for u, v, k, veri in G.edges(keys=True, data=True):
        p = parcalar.setdefault((min(u, v), max(u, v)), {"kenarlar": [], "veri": veri})
        p["kenarlar"].append((u, v, k))

    kat_bul = None
    if binalar is not None and len(binalar):
        from sklearn.neighbors import BallTree

        agac = BallTree([[math.radians(y), math.radians(x)] for x, y in zip(binalar["x"], binalar["y"])],
                        metric="haversine")
        katlar = list(binalar["kat"])
        r = config.ENKAZ_YARICAPI_M / 6371000

        def kat_bul(u, v):
            y1, x1, y2, x2 = G.nodes[u]["y"], G.nodes[u]["x"], G.nodes[v]["y"], G.nodes[v]["x"]
            uzunluk = math.hypot((y2 - y1) * 111320, (x2 - x1) * 111320 * math.cos(math.radians(y1)))
            n = max(1, int(uzunluk // ADIM_M))
            noktalar = [[math.radians(y1 + (y2 - y1) * i / n), math.radians(x1 + (x2 - x1) * i / n)]
                        for i in range(n + 1)]
            en_yuksek = 0.0
            for grup in agac.query_radius(noktalar, r=r):
                for i in grup:
                    en_yuksek = max(en_yuksek, katlar[i])
            return en_yuksek

    sonuc = []
    for (u, v), p in parcalar.items():
        tip = _yol_tipi(p["veri"])
        taban = config.YOL_TABAN_RISKI.get(tip, config.YOL_TABAN_RISKI_DIGER)
        if kat_bul:
            kat = kat_bul(u, v)
            bina_etkisi = min(1.0, kat / config.REFERANS_KAT)
        else:
            kat, bina_etkisi = None, 0.5  # bina verisi yoksa: orta varsayım
        sonuc.append({"kenarlar": p["kenarlar"], "risk": round(taban * bina_etkisi, 4),
                      "kat": kat, "tip": tip or "diğer"})
    return sonuc


def afet_simulasyonu(G, hastane_dugum, riskler, siddet=1.0, tekrar=20, agirlik="travel_time",
                     dugum_nufus=None, paylar=None, mahalle_bilgi=None, tohum=7, ilerleme=None):
    """Monte Carlo afet simülasyonu.

    Dönüş: {"ozet": {...}, "mahalleler": [...], "kapanma_sikligi": {kenar: oran}}
    """
    rng = random.Random(tohum)
    once = erisim_sureleri(G, hastane_dugum, 1.0, agirlik)
    sayim = dugum_nufus or {d: 1 for d in once}
    toplam = sum(sayim.values()) or 1

    kopma_sayisi = {d: 0 for d in sayim}
    artis_top = {d: 0.0 for d in sayim}
    kapanma_sayisi = {}
    turlar = []
    for t in range(tekrar):
        kapali = []
        for p in riskler:
            if rng.random() < min(0.95, siddet * p["risk"]):
                kapali += p["kenarlar"]
                kapanma_sayisi[p["kenarlar"][0]] = kapanma_sayisi.get(p["kenarlar"][0], 0) + 1
        sonra = erisim_sureleri(yollari_kapat(G, kapali), hastane_dugum, 1.0, agirlik)
        kopan = 0.0
        ulasan_top = ulasan_kisi = 0.0
        for d, w in sayim.items():
            t1 = sonra.get(d)
            if t1 is None:
                kopan += w
                kopma_sayisi[d] += 1
            else:
                ulasan_top += w * t1
                ulasan_kisi += w
                artis_top[d] += max(0.0, t1 - once.get(d, t1))
        turlar.append({
            "kapali_yol_yuzde": 100 * len({k for k in kapali}) / max(G.number_of_edges(), 1),
            "kopan_yuzde": 100 * kopan / toplam,
            "kopan": kopan,
            "ort_sure": ulasan_top / ulasan_kisi if ulasan_kisi else 0,
        })
        if ilerleme:
            ilerleme((t + 1) / tekrar)

    ort_once = sum(w * once.get(d, 0) for d, w in sayim.items()) / toplam
    ozet = {
        "tekrar": tekrar,
        "ort_kapali_yol_yuzde": round(sum(t["kapali_yol_yuzde"] for t in turlar) / tekrar, 1),
        "ort_kopan_yuzde": round(sum(t["kopan_yuzde"] for t in turlar) / tekrar, 2),
        "en_kotu_kopan_yuzde": round(max(t["kopan_yuzde"] for t in turlar), 2),
        "ort_kopan": round(sum(t["kopan"] for t in turlar) / tekrar),
        "ort_sure_once": round(ort_once, 2),
        "ort_sure_afet": round(sum(t["ort_sure"] for t in turlar) / tekrar, 2),
    }

    mahalleler = []
    if paylar and mahalle_bilgi:
        top = {}
        for d, p in paylar.items():
            for m, kisi in p.items():
                r = top.setdefault(m, {"kisi": 0.0, "kopma": 0.0, "artis": 0.0})
                r["kisi"] += kisi
                r["kopma"] += kisi * kopma_sayisi.get(d, 0) / tekrar
                r["artis"] += kisi * artis_top.get(d, 0.0) / tekrar
        for m, r in top.items():
            mahalleler.append({
                "Mahalle": mahalle_bilgi[m][0],
                "Nüfus": mahalle_bilgi[m][1],
                "Hastaneden kopma olasılığı (%)": round(100 * r["kopma"] / r["kisi"], 1),
                "Beklenen kopan kişi": round(r["kopma"]),
                "Ort. süre artışı (dk)": round(r["artis"] / r["kisi"], 1),
            })
        mahalleler.sort(key=lambda r: (-r["Hastaneden kopma olasılığı (%)"], -r["Ort. süre artışı (dk)"]))

    sikllik = {k: n / tekrar for k, n in kapanma_sayisi.items()}
    return {"ozet": ozet, "mahalleler": mahalleler, "kapanma_sikligi": sikllik}
