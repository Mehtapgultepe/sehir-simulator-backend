"""Kırılgan gruplar: yaşlı nüfusu yüksek ve toplanma alanına uzak mahalleler.

Yöntem:
1. Mahallenin 65 yaş ve üzeri nüfusu (TÜİK, belediye açık verisi) mahalle tablosundan okunur.
2. Her kavşaktan en yakın toplanma alanına yürüme süresi, yaşlı yürüme hızıyla (config) hesaplanır;
   kapalı yollar hesaba katılır.
3. Mahalle değerleri, kavşakların nüfus paylarıyla ağırlıklı ortalanır.
4. Öncelik: yaşlı oranı ilçe ortalamasının üzerinde VE (ortalama yaşlı yürüyüşü eşikten uzun YA DA
   toplanma alanına hiç ulaşamayan nüfus var).
5. Öncelik puanı (kişi-dakika) = yaşlı kişi × eşiği aşan ortalama dakika
   + ulaşamayan yaşlı × 30 dk (kopma cezası, kritik yol analiziyle aynı).
   Yaş verisi yoksa yaşlı yerine toplam nüfus kullanılır.
"""

import csv

from nufus import KOPMA_CEZASI_DK, eslestir, normalize, tr_baslik


def yas_tablosu_oku(dosya):
    """CSV → {normalize_mahalle: (gorunen_ad, yasli_sayisi)}. '65' geçen ilk toplam sütunu alınır."""
    metin = None
    for kodlama in ("utf-8-sig", "cp1254"):
        try:
            with open(dosya, encoding=kodlama) as f:
                metin = f.read()
            break
        except UnicodeDecodeError:
            continue
    if not metin:
        return {}
    ayrac = ";" if metin.count(";") > metin.count(",") else ","
    satirlar = list(csv.reader(metin.splitlines(), delimiter=ayrac))
    baslik = [normalize(b) for b in satirlar[0]]
    i_ad = next((i for i, b in enumerate(baslik) if "mahalle" in b or b == "ad"), None)
    adaylar = [i for i, b in enumerate(baslik) if "65" in b]
    i_say = next((i for i in adaylar if "toplam" in baslik[i]), adaylar[0] if adaylar else None)
    if i_ad is None or i_say is None:
        raise ValueError("Yaş dosyasında 'Mahalle' ve 65 yaş üstü sütunu bulunamadı.")
    tablo = {}
    for r in satirlar[1:]:
        if len(r) <= max(i_ad, i_say) or not r[i_ad].strip():
            continue
        n = normalize(r[i_ad])
        if n in ("toplam", "geneltoplam"):
            continue
        sayi = "".join(c for c in r[i_say] if c.isdigit())
        tablo[n] = (tr_baslik(r[i_ad].strip()), int(sayi or 0))
    return tablo


def analiz(yurume_dk, hastane_dk, paylar, mahalle_bilgi, yas_tablosu=None, esik_dk=10.0):
    """Mahalle tablosu ve ilçe özeti.

    yurume_dk: {kavsak: yaşlı yürüyüşüyle en yakın toplanma alanına dakika} (ulaşılamayan yok)
    hastane_dk: {kavsak: araçla en yakın hastaneye dakika}
    paylar, mahalle_bilgi: nufus.nufus_yukle çıktısı
    yas_tablosu: yas_tablosu_oku çıktısı ya da None
    """
    top = {}
    for d, p in paylar.items():
        y, h = yurume_dk.get(d), hastane_dk.get(d)
        for m, kisi in p.items():
            r = top.setdefault(m, {"kisi": 0.0, "yurume": 0.0, "yurume_kisi": 0.0, "uzak": 0.0,
                                   "ulasamayan": 0.0, "hastane": 0.0, "hastane_kisi": 0.0})
            r["kisi"] += kisi
            if y is None:
                r["ulasamayan"] += kisi
            else:
                r["yurume"] += kisi * y
                r["yurume_kisi"] += kisi
                if y > esik_dk:
                    r["uzak"] += kisi
            if h is not None:
                r["hastane"] += kisi * h
                r["hastane_kisi"] += kisi

    yas_var = bool(yas_tablosu)
    satirlar, eslesmeyen = [], []
    for m, r in top.items():
        gorunen, nufus = mahalle_bilgi[m]
        yasli = None
        if yas_var:
            n = eslestir(gorunen, yas_tablosu) or eslestir(m, yas_tablosu)
            if n:
                yasli = yas_tablosu[n][1]
            else:
                eslesmeyen.append(gorunen)
        ort_y = r["yurume"] / r["yurume_kisi"] if r["yurume_kisi"] else None
        satirlar.append({
            "osm": m,
            "Mahalle": gorunen,
            "Nüfus": nufus,
            "65+ nüfus": yasli,
            "65+ oranı (%)": round(100 * yasli / nufus, 1) if yasli is not None and nufus else None,
            "Toplanmaya ort. yaşlı yürüyüşü (dk)": round(ort_y, 1) if ort_y is not None else None,
            f"{esik_dk:g} dk'dan uzak nüfus (%)": round(100 * r["uzak"] / r["kisi"], 1) if r["kisi"] else 0.0,
            "Toplanmaya ulaşamayan": round(r["ulasamayan"] * nufus / r["kisi"]) if r["kisi"] else 0,
            "Hastaneye ort. araç süresi (dk)": (round(r["hastane"] / r["hastane_kisi"], 1)
                                                if r["hastane_kisi"] else None),
        })

    ilce_nufus = sum(s["Nüfus"] for s in satirlar)
    ilce_yasli = sum(s["65+ nüfus"] or 0 for s in satirlar) if yas_var else None
    ilce_oran = 100 * ilce_yasli / ilce_nufus if yas_var and ilce_nufus else None
    for s in satirlar:
        ort_y = s["Toplanmaya ort. yaşlı yürüyüşü (dk)"]
        asim = max(0.0, (ort_y or 0) - esik_dk)
        hedef = s["65+ nüfus"] if s["65+ nüfus"] is not None else s["Nüfus"]
        oran = hedef / s["Nüfus"] if s["Nüfus"] else 0.0
        s["Öncelik puanı (kişi-dk)"] = round(hedef * asim + s["Toplanmaya ulaşamayan"] * oran * KOPMA_CEZASI_DK)
        oran_yuksek = (s["65+ oranı (%)"] or 0) >= ilce_oran if ilce_oran is not None else True
        s["Öncelikli"] = bool(oran_yuksek and ((ort_y or 0) > esik_dk or s["Toplanmaya ulaşamayan"] > 0))
    satirlar.sort(key=lambda s: (-s["Öncelikli"], -s["Öncelik puanı (kişi-dk)"],
                                 -(s["Toplanmaya ort. yaşlı yürüyüşü (dk)"] or 0)))
    ozet = {
        "yas_verisi": yas_var,
        "esik_dk": esik_dk,
        "ilce_nufus": ilce_nufus,
        "ilce_yasli": ilce_yasli,
        "ilce_yasli_orani": round(ilce_oran, 1) if ilce_oran is not None else None,
        "oncelikli_mahalle": sum(1 for s in satirlar if s["Öncelikli"]),
        "eslesmeyen": eslesmeyen,
    }
    return {"ozet": ozet, "mahalleler": satirlar}
