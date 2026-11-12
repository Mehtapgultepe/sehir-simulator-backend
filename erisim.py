"""Hastaneye erişim hesabı ve yol kapatma senaryoları.

Temel fikir: Yol ağı yönlü bir graftır (kavşak = düğüm, yol parçası = kenar).
"Her kavşaktan en yakın hastaneye süre" = grafı ters çevirip tüm hastanelerden
aynı anda başlayan tek bir Dijkstra (multi-source Dijkstra). Böylece binlerce
kavşak için tek seferde hesap yapılır.
"""

import networkx as nx
import osmnx as ox


# ---------------------------------------------------------------- hastaneler

def hastane_dugumleri(G, hastaneler):
    """Her hastaneyi yol ağındaki en yakın kavşağa bağlar.

    Dönüş: {dugum_id: hastane_adi}
    """
    xs = hastaneler.geometry.x.to_list()
    ys = hastaneler.geometry.y.to_list()
    dugumler = ox.distance.nearest_nodes(G, X=xs, Y=ys)
    return {int(d): ad for d, ad in zip(dugumler, hastaneler["name"])}


# ------------------------------------------------------------------- erişim

def erisim_sureleri(G, hastane_dugum, trafik_carpani=1.0, agirlik="travel_time"):
    """Her kavşaktan en yakın hastaneye ulaşım süresi (dakika).

    trafik_carpani: trafiksiz süreleri gerçekçi hale getirmek için sabit çarpan.
    agirlik: kenar süresi alanı; saatlik trafikte "tt_8" gibi (trafik.py), o zaman çarpan 1.
    Hastaneye hiç ulaşılamayan kavşaklar sözlükte yer almaz.
    """
    ters = G.reverse(copy=False)
    kaynaklar = [d for d in hastane_dugum if d in G]
    saniye = nx.multi_source_dijkstra_path_length(ters, kaynaklar, weight=agirlik)
    return {d: s * trafik_carpani / 60 for d, s in saniye.items()}


def etiketli_dijkstra(G, kaynaklar, agirlik="length", yon="ters", kesme=None):
    """Çok kaynaklı Dijkstra; her düğüm için hem mesafeyi hem de EN YAKIN KAYNAĞI verir.

    yon="ters":   düğümden kaynağa gidiş (araçla hastaneye; tek yön kurallarına uyar)
    yon="yonsuz": yaya; tek yön kuralı yok, yol iki yönde de yürünür
    kesme: bu mesafeden uzağa bakılmaz (hız için)
    Dönüş: ({dugum: mesafe}, {dugum: en_yakin_kaynak})
    """
    import heapq

    mesafe, etiket = {}, {}
    yigin = [(0.0, s, s) for s in kaynaklar if s in G]
    heapq.heapify(yigin)
    while yigin:
        d, u, s = heapq.heappop(yigin)
        if u in mesafe:
            continue
        mesafe[u], etiket[u] = d, s
        komsular = list(G.pred[u].items())
        if yon == "yonsuz":
            komsular += list(G.succ[u].items())
        for v, kenarlar in komsular:
            if v in mesafe or not kenarlar:
                continue
            w = min(e.get(agirlik, e.get("length", 1.0)) for e in kenarlar.values())
            yeni = d + w
            if kesme is None or yeni <= kesme:
                heapq.heappush(yigin, (yeni, v, s))
    return mesafe, etiket


# ------------------------------------------------------------ yol kapatma

def _isim_eslesir(veri, aranan):
    ad = veri.get("name")
    if ad is None:
        return False
    adlar = ad if isinstance(ad, list) else [ad]
    aranan = aranan.casefold()
    return any(aranan in str(a).casefold() for a in adlar)


def isimle_yol_bul(G, yol_adi):
    """Adında `yol_adi` geçen tüm yol parçalarını (u, v, key) olarak döner.

    Örn: isimle_yol_bul(G, "Bağdat Caddesi")
    """
    return [
        (u, v, k)
        for u, v, k, veri in G.edges(keys=True, data=True)
        if _isim_eslesir(veri, yol_adi)
    ]


def yollari_kapat(G, kenarlar):
    """Verilen yol parçalarını gizleyen bir GÖRÜNÜM döner (orijinal bozulmaz).

    Grafı kopyalamaz: kapalı yollar sadece görünmez olur. Böylece her senaryo
    bellekte yeni bir şehir kopyası oluşturmaz (sonuç kopya ile birebir aynıdır).
    """
    kenarlar = [k for k in kenarlar if G.has_edge(*k)]
    return nx.restricted_view(G, [], kenarlar)


# ---------------------------------------------------------- karşılaştırma

def senaryo_karsilastir(once, sonra, esik_dakika=5):
    """Kapanma öncesi ve sonrası erişim sürelerini karşılaştırır.

    once / sonra: erisim_sureleri() çıktıları
    Dönüş: özet sözlüğü + kavşak bazında değişimler
    """
    kopan = [d for d in once if d not in sonra]
    artis = {
        d: sonra[d] - once[d]
        for d in once
        if d in sonra and sonra[d] - once[d] >= esik_dakika
    }
    ortak = [d for d in once if d in sonra]
    ort_once = sum(once[d] for d in ortak) / len(ortak) if ortak else 0
    ort_sonra = sum(sonra[d] for d in ortak) / len(ortak) if ortak else 0

    # Sadece etkilenen kavşaklar: tüm ilçe ortalaması küçük değişimleri gizler
    etk_once = sum(once[d] for d in artis) / len(artis) if artis else 0
    etk_sonra = sum(sonra[d] for d in artis) / len(artis) if artis else 0

    return {
        "hastaneden_kopan_kavsak": len(kopan),
        f"en_az_{esik_dakika}_dk_uzayan_kavsak": len(artis),
        "etkilenen_kavsak": len(artis),
        "etkilenen_ort_once_dk": round(etk_once, 1),
        "etkilenen_ort_sonra_dk": round(etk_sonra, 1),
        "en_buyuk_artis_dk": round(max(artis.values()), 1) if artis else 0,
        "ortalama_sure_once_dk": round(ort_once, 2),
        "ortalama_sure_sonra_dk": round(ort_sonra, 2),
        "kopan_dugumler": kopan,
        "uzayan_dugumler": artis,
    }
