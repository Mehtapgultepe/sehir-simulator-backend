"""Kritik yol analizi.

Her ana caddeyi tek tek kapatır, hastaneye erişime verdiği zararı ölçer ve sıralar.
Ayrıca ağın darboğaz yollarını "ara bağlantı merkeziliği" (betweenness) ile bulur.

Kullanım:  python kritik.py      (bir kez; sonuç veri/kritik_yollar.json'a kaydedilir)
"""

import json
import time

import networkx as nx

import config
from erisim import erisim_sureleri, yollari_kapat

ANA_YOL_TIPLERI = {"motorway", "trunk", "primary", "secondary", "tertiary"}
KOPMA_CEZASI_DK = 30  # hastaneden kopan her kavşak, 30 dk gecikme sayılır


def _liste(deger):
    return deger if isinstance(deger, list) else [deger]


def ana_yollar(G):
    """Ana yol tipindeki ve adı olan yolları {yol_adi: [kenarlar]} olarak gruplar."""
    gruplar = {}
    for u, v, k, veri in G.edges(keys=True, data=True):
        tipler = {str(t).replace("_link", "") for t in _liste(veri.get("highway"))}
        if not tipler & ANA_YOL_TIPLERI:
            continue
        for ad in _liste(veri.get("name")):
            if ad and ad == ad:  # None ve NaN değil
                gruplar.setdefault(str(ad), []).append((u, v, k))
    return gruplar


def zarar_puani(once, sonra):
    """Kapanmanın toplam zararı: uzayan sürelerin toplamı + kopan kavşak cezası."""
    toplam, etkilenen, kopan = 0.0, 0, 0
    for d, t0 in once.items():
        t1 = sonra.get(d)
        if t1 is None:
            kopan += 1
            toplam += KOPMA_CEZASI_DK
        elif t1 - t0 >= config.ETKI_ESIGI_DK:
            etkilenen += 1
            toplam += t1 - t0
    return round(toplam, 1), etkilenen, kopan


def darbogaz_skorlari(G, ornek=400, tohum=42):
    """Her yol adı için en yüksek kenar ara bağlantı merkeziliği (0-1, örneklemeli)."""
    # MultiDiGraph -> DiGraph: paralel yollardan en hızlısı kalır
    D = nx.DiGraph()
    for u, v, veri in G.edges(data=True):
        t = veri.get("travel_time", 1)
        if not D.has_edge(u, v) or t < D[u][v]["travel_time"]:
            D.add_edge(u, v, travel_time=t)
    ornek = min(ornek, D.number_of_nodes())
    bc = nx.edge_betweenness_centrality(D, k=ornek, weight="travel_time", seed=tohum)

    skor = {}
    for u, v, k, veri in G.edges(keys=True, data=True):
        for ad in _liste(veri.get("name")):
            if ad and ad == ad:
                skor[str(ad)] = max(skor.get(str(ad), 0), bc.get((u, v), 0))
    return skor


def analiz_et(G, hastane_dugum, ilerleme=print, dugum_nufus=None):
    """Her ana caddeyi kapatıp zararını ölçer.

    dugum_nufus verilirse (nufus.py) etkilenen nüfus ve kişi-dakika kaybı da hesaplanır
    ve sıralama kişi-dakika kaybına göre yapılır.
    """
    from nufus import nufus_etkisi

    once = erisim_sureleri(G, hastane_dugum, config.TRAFIK_CARPANI)
    yollar = ana_yollar(G)
    ilerleme(f"{len(yollar)} ana cadde tek tek kapatılıyor...")

    sonuc = []
    for i, (ad, kenarlar) in enumerate(sorted(yollar.items()), 1):
        sonra = erisim_sureleri(yollari_kapat(G, kenarlar), hastane_dugum, config.TRAFIK_CARPANI)
        puan, etkilenen, kopan = zarar_puani(once, sonra)
        satir = {
            "yol": ad,
            "zarar_puani": puan,
            "etkilenen_kavsak": etkilenen,
            "kopan_kavsak": kopan,
            "parca_sayisi": len(kenarlar),
        }
        if dugum_nufus:
            n = nufus_etkisi(once, sonra, dugum_nufus, config.ETKI_ESIGI_DK)
            satir["etkilenen_nufus"] = n["uzayan_nufus"] + n["kopan_nufus"]
            satir["kopan_nufus"] = n["kopan_nufus"]
            satir["kisi_dakika_kaybi"] = n["kisi_dakika_kaybi"]
        sonuc.append(satir)
        if i % 20 == 0:
            ilerleme(f"  {i}/{len(yollar)}")

    ilerleme("Darboğaz skorları hesaplanıyor...")
    bc = darbogaz_skorlari(G)
    for s in sonuc:
        s["darbogaz_skoru"] = round(bc.get(s["yol"], 0), 4)

    sirala = "kisi_dakika_kaybi" if dugum_nufus else "zarar_puani"
    sonuc.sort(key=lambda s: s[sirala], reverse=True)
    return sonuc


def main():
    import geopandas as gpd
    import osmnx as ox

    from erisim import hastane_dugumleri
    from nufus import nufus_yukle

    G = ox.load_graphml(config.GRAF_DOSYASI)
    hastaneler = gpd.read_file(config.HASTANE_DOSYASI)
    h_dugum = hastane_dugumleri(G, hastaneler)

    nufus, sorun = nufus_yukle(G, erisim_sureleri(G, h_dugum, config.TRAFIK_CARPANI))
    if nufus:
        print(f"Nüfus verisi yüklendi: {nufus['toplam_nufus']:,} kişi".replace(",", "."))
        if nufus["eslesmeyen"]:
            print("  Nüfusu bulunamayan mahalleler:", ", ".join(nufus["eslesmeyen"]))
    else:
        print("Nüfus verisi kullanılamıyor:", sorun)
        print("Sadece kavşak bazında analiz yapılacak.")

    bas = time.time()
    sonuc = analiz_et(G, h_dugum, dugum_nufus=nufus["dugum_nufus"] if nufus else None)
    with open(config.KRITIK_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(sonuc, f, ensure_ascii=False, indent=2)

    print(f"\nBitti ({time.time() - bas:.0f} sn). En kritik 10 yol:")
    for i, s in enumerate(sonuc[:10], 1):
        ek = (f"  etkilenen nüfus={s['etkilenen_nufus']:>6}  kişi-dk={s['kisi_dakika_kaybi']:>8}"
              if nufus else "")
        print(f"{i:2}. {s['yol']:<40} zarar={s['zarar_puani']:>8}  "
              f"etkilenen={s['etkilenen_kavsak']:>4}  kopan={s['kopan_kavsak']}{ek}")
    print("Kaydedildi:", config.KRITIK_DOSYASI)


if __name__ == "__main__":
    main()
