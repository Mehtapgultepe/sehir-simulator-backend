"""Hastane bağımlılığı: bir hastane hizmet dışı kalırsa ya da yolları kapanırsa ne olur?

1. Her kavşak en yakın hastaneye atanır (etiketli çok kaynaklı Dijkstra): hastanenin "hizmet alanı".
2. Hastane çıkarılınca hizmet alanındaki nüfus ikinci en yakın hastaneye gider (tek geçişte, her
   kavşağın en yakın iki hastanesi bulunur). Fark = o hastaneye bağımlılık: kişi-dakika kaybı
   (yedeği olmayan kişi için 30 dk kopma cezası) ve en çok kişinin gideceği yedek hastane.
3. Bir hastane için erişim yolları: hizmet alanındaki her kavşağın hastaneye en hızlı rotası
   çıkarılır; bir yol parçasından geçen nüfus toplanır. En çok nüfus taşıyan yollar, kapanırsa
   o hastaneye erişimi en çok bozacak yollardır.
"""

import networkx as nx

from erisim import etiketli_dijkstra
from nufus import KOPMA_CEZASI_DK


def hizmet_alanlari(G, hastaneler, agirlik):
    """({kavsak: dakika}, {kavsak: en_yakin_hastane})"""
    saniye, etiket = etiketli_dijkstra(G, list(hastaneler), agirlik=agirlik, yon="ters")
    return {d: s / 60 for d, s in saniye.items()}, etiket


def iki_en_yakin(G, kaynaklar, agirlik):
    """Her kavşak için en yakın İKİ farklı hastane: {kavsak: [(dakika, hastane), (dakika, hastane)]}.

    k-en-yakın-kaynak Dijkstra'sı: bir kavşak, farklı kaynaklardan gelen ilk iki etiketi kabul eder.
    Bir hastane çıkarıldığında hizmet alanındaki kavşağın yeni süresi ikinci etikettir; böylece
    hastane başına ayrı arama yapmadan tek geçişte bütün hastanelerin kaybı hesaplanır.
    """
    import heapq

    sonuc = {}
    yigin = [(0.0, s, s) for s in kaynaklar if s in G]
    heapq.heapify(yigin)
    while yigin:
        d, u, s = heapq.heappop(yigin)
        etiketler = sonuc.setdefault(u, [])
        if len(etiketler) >= 2 or any(x[1] == s for x in etiketler):
            continue
        etiketler.append((d / 60, s))
        for v, kenarlar in G.pred[u].items():
            if not kenarlar:
                continue
            ev = sonuc.get(v, ())
            if len(ev) >= 2 or any(x[1] == s for x in ev):
                continue
            w = min(e.get(agirlik, e.get("length", 1.0)) for e in kenarlar.values())
            heapq.heappush(yigin, (d + w, v, s))
    return sonuc


def bagimlilik_tablosu(G, hastaneler, nufus, agirlik):
    """Her hastane için hizmet nüfusu ve hastane kapanırsa oluşan kayıp.

    hastaneler: {kavsak: ad}; nufus: {kavsak: kişi}
    """
    iki = iki_en_yakin(G, list(hastaneler), agirlik)
    top = {h: {"kisi": 0.0, "once": 0.0, "artis": 0.0, "sonra": 0.0, "ulasan": 0.0, "kopan": 0.0, "yedek": {}}
           for h in hastaneler}
    for d, kisi in nufus.items():
        e = iki.get(d)
        if not kisi or not e:
            continue
        (t1, h1), ikinci = e[0], (e[1] if len(e) > 1 else None)
        r = top[h1]
        r["kisi"] += kisi
        r["once"] += kisi * t1
        if ikinci is None:
            r["kopan"] += kisi
        else:
            r["ulasan"] += kisi
            r["sonra"] += kisi * ikinci[0]
            r["artis"] += kisi * (ikinci[0] - t1)
            r["yedek"][ikinci[1]] = r["yedek"].get(ikinci[1], 0.0) + kisi
    satirlar = []
    for h, ad in hastaneler.items():
        r = top[h]
        kisi = r["kisi"]
        once = r["once"] / kisi if kisi else None
        sonra = r["sonra"] / r["ulasan"] if r["ulasan"] else None
        kayip = r["artis"] + r["kopan"] * KOPMA_CEZASI_DK
        satirlar.append({
            "dugum": h, "Hastane": ad, "Hizmet ettiği nüfus": round(kisi),
            "Ort. süre (dk)": round(once, 1) if once is not None else None,
            "Kapanırsa ort. süre (dk)": round(sonra, 1) if sonra is not None else None,
            "Süre artışı (dk)": round(r["artis"] / r["ulasan"], 1) if r["ulasan"] else None,
            "Kişi-dakika kaybı": round(kayip),
            "Kopan nüfus": round(r["kopan"]),
            "Yedek hastane": hastaneler.get(max(r["yedek"], key=r["yedek"].get)) if r["yedek"] else None,
        })
    satirlar.sort(key=lambda x: -x["Kişi-dakika kaybı"])
    return satirlar


def erisim_yollari(G, hastane, hastaneler, nufus, agirlik, kenar_parca):
    """Hastanenin hizmet alanındaki nüfusu taşıyan yol parçaları: [(parca, kişi), ...] çoktan aza.

    kenar_parca: {(u, v, k): parca}
    """
    _, etiket = hizmet_alanlari(G, hastaneler, agirlik)
    uyeler = [d for d, h in etiket.items() if h == hastane and nufus.get(d)]
    if not uyeler or hastane not in G:
        return []
    ters = G.reverse(copy=False)
    _, yollar = nx.single_source_dijkstra(ters, hastane, weight=agirlik)
    tasinan = {}
    for d in uyeler:
        yol = yollar.get(d)
        if not yol:
            continue
        # ters grafta hastane → kavşak; gerçek yön kavşak → hastane: (yol[i+1], yol[i])
        for a, b in zip(yol, yol[1:]):
            u, v = b, a
            k = min(G[u][v], key=lambda kk: G[u][v][kk].get(agirlik, float("inf")))
            p = kenar_parca[(u, v, k)]
            tasinan[p] = tasinan.get(p, 0.0) + nufus[d]
    return sorted(tasinan.items(), key=lambda x: -x[1])
