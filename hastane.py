"""Hastane kapasitesi: en yakın hastane doluysa hasta bir sonrakine gider.

Yöntem (kapasiteli atama, "yakın olan önce yatağı alır"):
1. Her hastaneden ters graf üzerinde Dijkstra: her kavşağın HER hastaneye süresi.
2. Tüm (süre, kavşak, hastane) üçlüleri süreye göre sıralanır.
3. Sırayla: kavşakta hâlâ yatak arayan hasta ve hastanede boş yatak varsa atanır.
   Böylece hastaneye en yakın olanlar önce yerleşir, dolan hastanenin hastaları
   bir sonraki en yakın hastaneye yönlenir. Hiçbir yerde yatak kalmazsa hasta açıkta kalır.
"""

import csv
import os

import networkx as nx

import config


# ------------------------------------------------------------------- veri

def _yatak_sayisi(deger):
    """OSM "beds" etiketini sayıya çevirir ("120", "120;30", "~200" gibi)."""
    if deger is None or deger != deger:  # None ya da NaN
        return None
    toplam, bulundu = 0, False
    for parca in str(deger).replace(",", ";").split(";"):
        rakam = "".join(c for c in parca if c.isdigit())
        if rakam:
            toplam += int(rakam)
            bulundu = True
    return toplam if bulundu and toplam > 0 else None


def kapasite_dosyasi_oku(dosya=None):
    """Kullanıcının kaydettiği kapasiteler: {hastane_adı: yatak}."""
    dosya = dosya or config.HASTANE_KAPASITE_DOSYASI
    if not os.path.exists(dosya):
        return {}
    sonuc = {}
    with open(dosya, encoding="utf-8-sig") as f:
        for satir in csv.DictReader(f):
            y = _yatak_sayisi(satir.get("yatak"))
            if satir.get("hastane") and y:
                sonuc[satir["hastane"].strip()] = y
    return sonuc


def kapasite_dosyasi_yaz(satirlar, dosya=None):
    """satirlar: [{"Hastane": ad, "Yatak": sayı}, ...]"""
    dosya = dosya or config.HASTANE_KAPASITE_DOSYASI
    with open(dosya, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["hastane", "yatak"])
        for s in satirlar:
            y = _yatak_sayisi(s.get("Yatak"))
            if y:
                w.writerow([s["Hastane"], y])


def hastane_tablosu(hastane_gdf, dugumler, kayitli=None):
    """Kavşak başına hastane bilgisi (aynı kavşağa bağlanan hastaneler birleşir).

    hastane_gdf: name (ve varsa beds) sütunlu tablo; dugumler: her satırın kavşağı.
    kayitli: kapasite_dosyasi_oku() sonucu; OSM'deki yatak sayısından önce gelir.
    Dönüş: {dugum: {"ad": ..., "yatak": sayı, "kaynak": "kayıtlı" | "OSM" | "varsayım"}}
    """
    kayitli = kayitli or {}
    beds = hastane_gdf["beds"] if "beds" in hastane_gdf.columns else [None] * len(hastane_gdf)
    tablo = {}
    for d, ad, b in zip(dugumler, hastane_gdf["name"], beds):
        ad = str(ad)
        if ad in kayitli:
            yatak, kaynak = kayitli[ad], "kayıtlı"
        elif _yatak_sayisi(b):
            yatak, kaynak = _yatak_sayisi(b), "OSM"
        else:
            yatak, kaynak = config.VARSAYILAN_YATAK, "varsayım"
        d = int(d)
        if d in tablo:  # iki hastane aynı kavşakta
            t = tablo[d]
            t["ad"] += " / " + ad
            t["yatak"] += yatak
            if kaynak != t["kaynak"]:
                t["kaynak"] = "karışık"
        else:
            tablo[d] = {"ad": ad, "yatak": yatak, "kaynak": kaynak}
    for t in tablo.values():  # birleşik ("A / B") ad kaydedildiyse o geçerli
        if " / " in t["ad"] and t["ad"] in kayitli:
            t["yatak"], t["kaynak"] = kayitli[t["ad"]], "kayıtlı"
    return tablo


# ------------------------------------------------------------------- hesap

def hastane_sureleri(G, hastaneler, agirlik="travel_time"):
    """Her hastane için {kavşak: o hastaneye süre (dk)}."""
    ters = G.reverse(copy=False)
    return {
        h: {d: s / 60 for d, s in nx.single_source_dijkstra_path_length(ters, h, weight=agirlik).items()}
        for h in hastaneler if h in G
    }


def kapasiteli_atama(sureler, kapasite, talep):
    """Yakın olan önce yatağı alır.

    sureler: {hastane: {kavşak: dk}}; kapasite: {hastane: boş yatak}; talep: {kavşak: hasta}
    Dönüş: (atama, acikta)
      atama: {kavşak: [(hastane, hasta, dk), ...]}
      acikta: {kavşak: yatak bulamayan hasta}
    """
    uclu = sorted(
        (dk, d, h)
        for h, s in sureler.items() if kapasite.get(h, 0) > 0
        for d, dk in s.items() if talep.get(d, 0) > 0
    )
    kalan = {d: t for d, t in talep.items() if t > 0}
    bos = {h: float(kapasite.get(h, 0)) for h in sureler}
    toplam_bos = sum(bos.values())
    atama = {}
    for dk, d, h in uclu:
        if toplam_bos <= 1e-9:
            break
        k, b = kalan.get(d, 0), bos[h]
        if k <= 1e-9 or b <= 1e-9:
            continue
        x = min(k, b)
        kalan[d] = k - x
        bos[h] = b - x
        toplam_bos -= x
        atama.setdefault(d, []).append((h, x, dk))
    acikta = {d: k for d, k in kalan.items() if k > 1e-9}
    return atama, acikta


def kapasite_analizi(sureler, hastane_bilgi, dugum_nufus, talep_orani, bos_oran,
                     paylar=None, mahalle_bilgi=None, talep=None):
    """Arayüz için özet, hastane ve mahalle tabloları.

    talep: {kavsak: hasta} verilirse (ör. İBB ağır yaralı tahmini) nüfus × talep_orani yerine kullanılır.
    """
    kapasite = {h: hastane_bilgi[h]["yatak"] * bos_oran for h in sureler if h in hastane_bilgi}
    if talep is None:
        talep = {d: n * talep_orani for d, n in dugum_nufus.items()}
    atama, acikta = kapasiteli_atama(sureler, kapasite, talep)

    # en yakın hastane (kapasite yokmuş gibi)
    en_yakin = {}
    for h, s in sureler.items():
        for d, dk in s.items():
            if d not in en_yakin or dk < en_yakin[d][1]:
                en_yakin[d] = (h, dk)

    gelen = {h: 0.0 for h in sureler}
    yonlenen_gelen = {h: 0.0 for h in sureler}
    top_talep = sum(talep.values())
    yatakli = yonlenen = sure_kap = sure_yakin = 0.0
    dugum_ozet = {}
    for d, liste in atama.items():
        yakin_h, yakin_dk = en_yakin[d]
        kisi_d = sure_d = 0.0
        for h, x, dk in liste:
            gelen[h] += x
            yatakli += x
            sure_kap += x * dk
            sure_yakin += x * yakin_dk
            kisi_d += x
            sure_d += x * dk
            if h != yakin_h:
                yonlenen += x
                yonlenen_gelen[h] += x
        dugum_ozet[d] = (kisi_d, sure_d, kisi_d * yakin_dk)

    hastaneler = []
    for h in sureler:
        kap = kapasite.get(h, 0)
        hastaneler.append({
            "dugum": h,
            "Hastane": hastane_bilgi[h]["ad"],
            "Yatak": hastane_bilgi[h]["yatak"],
            "Yatak kaynağı": hastane_bilgi[h]["kaynak"],
            "Boş yatak": round(kap),
            "Gelen hasta": round(gelen[h]),
            "Doluluk (%)": round(100 * gelen[h] / kap) if kap else None,
            "Başka bölgeden yönlenen": round(yonlenen_gelen[h]),
        })
    hastaneler.sort(key=lambda r: -(r["Doluluk (%)"] or 0))

    mahalleler = []
    if paylar and mahalle_bilgi:
        top = {}
        for d, p in paylar.items():
            n = dugum_nufus.get(d, 0)
            if not n:
                continue
            kisi_d, sure_d, yakin_d = dugum_ozet.get(d, (0.0, 0.0, 0.0))
            ack = acikta.get(d, 0.0)
            for m, kisi in p.items():
                pay = kisi / n
                r = top.setdefault(m, [0.0, 0.0, 0.0, 0.0, 0.0])
                r[0] += talep.get(d, 0) * pay
                r[1] += kisi_d * pay
                r[2] += sure_d * pay
                r[3] += yakin_d * pay
                r[4] += ack * pay
        for m, (tlp, yer, sure, yakin, ack) in top.items():
            mahalleler.append({
                "Mahalle": mahalle_bilgi[m][0],
                "Hastaneye ihtiyaç duyan": round(tlp),
                "Yatak bulamayan": round(ack),
                "Ort. süre, en yakın (dk)": round(yakin / yer, 1) if yer else None,
                "Ort. süre, yatak olan (dk)": round(sure / yer, 1) if yer else None,
            })
        mahalleler.sort(key=lambda r: (-r["Yatak bulamayan"], -(r["Ort. süre, yatak olan (dk)"] or 0)))

    acikta_top = sum(acikta.values())
    ozet = {
        "talep": round(top_talep),
        "bos_yatak": round(sum(kapasite.values())),
        "yatakli": round(yatakli),
        "acikta": round(acikta_top),
        "acikta_yuzde": round(100 * acikta_top / top_talep, 1) if top_talep else 0.0,
        "yonlenen": round(yonlenen),
        "dolu_hastane": sum(1 for r in hastaneler if (r["Doluluk (%)"] or 0) >= 99.5),
        "ort_sure_yakin": round(sure_yakin / yatakli, 2) if yatakli else 0.0,
        "ort_sure_kapasiteli": round(sure_kap / yatakli, 2) if yatakli else 0.0,
    }
    return {"ozet": ozet, "hastaneler": hastaneler, "mahalleler": mahalleler}
