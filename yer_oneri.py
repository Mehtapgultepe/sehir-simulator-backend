"""Yeni tesis yeri önerisi: "Bir acil servis / toplanma alanı eklenecekse nereye?"

Yöntem (açgözlü / greedy tesis yerleştirme):
1. Aday noktalar: ilçe ~400 m'lik ızgaraya bölünür; her hücreden en kalabalık kavşak aday olur.
2. Her aday için tek bir Dijkstra ile "herkesin bu adaya uzaklığı" hesaplanır.
3. Kazanç = Σ kişi × (şu anki süre − adaya süre), sadece aday daha yakınsa.
4. En çok kazandıran aday seçilir; süreler güncellenir; 2. ve 3. yer aynı şekilde seçilir.
   (Yeni Dijkstra gerekmez: adayların mesafeleri bir kez hesaplanmıştır.)
"""

import math

KOPMA_CEZASI_DK = 30


def aday_dugumler(G, agirliklar, izgara_m=400, en_fazla=120):
    """Kalabalık bölgelere yayılmış aday kavşaklar."""
    if not agirliklar:
        return []
    ort_enlem = sum(G.nodes[d]["y"] for d in agirliklar) / len(agirliklar)
    dy = izgara_m / 111320
    dx = izgara_m / (111320 * math.cos(math.radians(ort_enlem)))
    hucreler = {}
    for d, w in agirliklar.items():
        k = (int(G.nodes[d]["x"] // dx), int(G.nodes[d]["y"] // dy))
        h = hucreler.setdefault(k, {"toplam": 0.0, "en_iyi": d, "en_iyi_w": -1})
        h["toplam"] += w
        if w > h["en_iyi_w"]:
            h["en_iyi"], h["en_iyi_w"] = d, w
    secilen = sorted(hucreler.values(), key=lambda h: -h["toplam"])[:en_fazla]
    return [h["en_iyi"] for h in secilen]


def yer_oner(mevcut, agirliklar, adaylar, mesafe_fn, adet=3, ilerleme=None):
    """Açgözlü tesis yerleştirme.

    mevcut: {dugum: şu anki süre (dk)}; listede olmayan = tesise hiç ulaşamıyor
    agirliklar: {dugum: kişi}
    mesafe_fn(aday) -> {dugum: adaya süre (dk)}
    Dönüş: [{"dugum", "kazanc_kisi_dk", "ort_once", "ort_sonra", "iyilesen_kisi"}]
    """
    mesafeler = {}
    for i, c in enumerate(adaylar, 1):
        mesafeler[c] = mesafe_fn(c)
        if ilerleme:
            ilerleme(i / len(adaylar))

    toplam = sum(agirliklar.values()) or 1

    def ortalama(sure):
        return sum(w * sure.get(d, KOPMA_CEZASI_DK) for d, w in agirliklar.items()) / toplam

    simdiki = dict(mevcut)
    sonuc = []
    for _ in range(adet):
        en_iyi, en_iyi_kazanc = None, 0.0
        for c, dc in mesafeler.items():
            kazanc = 0.0
            for d, t_yeni in dc.items():
                w = agirliklar.get(d)
                if not w:
                    continue
                t_eski = simdiki.get(d, KOPMA_CEZASI_DK)
                if t_yeni < t_eski:
                    kazanc += w * (t_eski - t_yeni)
            if kazanc > en_iyi_kazanc:
                en_iyi, en_iyi_kazanc = c, kazanc
        if en_iyi is None:
            break
        once_ort = ortalama(simdiki)
        iyilesen = 0.0
        for d, t_yeni in mesafeler[en_iyi].items():
            if t_yeni < simdiki.get(d, KOPMA_CEZASI_DK):
                simdiki[d] = t_yeni
                iyilesen += agirliklar.get(d, 0)
        sonuc.append({
            "dugum": en_iyi,
            "kazanc_kisi_dk": round(en_iyi_kazanc),
            "ort_once": round(once_ort, 2),
            "ort_sonra": round(ortalama(simdiki), 2),
            "iyilesen_kisi": round(iyilesen),
        })
        del mesafeler[en_iyi]
    return sonuc
