"""İBB olası deprem senaryosu: mahalle bazında bina hasarı ve yaralı tahmini.

Kaynak dosya: İBB Açık Veri Portalı "Deprem Senaryosu Analiz Sonuçları" (CSV; İstanbul İli Olası
Deprem Kayıp Tahminlerinin Güncellenmesi Projesi, 2019). Sütun adları portaldaki gibi:
ilce_adi, mahalle_adi, cok_agir_hasarli_bina_sayisi, agir_hasarli_bina_sayisi, ...,
agir_yarali_sayisi. Dosya bütün İstanbul'u içerir; yalnız seçili ilçenin satırları kullanılır.

İki kullanım:
1. Afet simülasyonu: mahallenin (çok ağır + ağır) hasarlı bina yoğunluğu ilçe ortalamasına bölünür;
   o mahalledeki yolların enkazla kapanma riski bu çarpanla ölçeklenir.
2. Hastane talebi: "nüfusun %0,5'i" varsayımı yerine mahallenin tahmini ağır yaralı sayısı.
"""

import csv
import io
import os

import config
from nufus import eslestir, normalize, tr_baslik

# cp1254 dosyanın latin-1 olarak açılmasıyla oluşan bozuk harfler
_BOZUK = str.maketrans({"Ý": "İ", "Ð": "Ğ", "Þ": "Ş", "ý": "ı", "ð": "ğ", "þ": "ş"})

SUTUNLAR = {
    "ilce": ("ilceadi", "ilce"),
    "mahalle": ("mahalleadi", "mahalle"),
    "cok_agir": ("cokagirhasarlibinasayisi", "cokagirhasarli"),
    "agir": ("agirhasarlibinasayisi", "agirhasarli"),
    "orta": ("ortahasarlibinasayisi", "ortahasarli"),
    "hafif": ("hafifhasarlibinasayisi", "hafifhasarli"),
    "agir_yarali": ("agiryaralisayisi", "agiryarali"),
    "hafif_yarali": ("hafifyaralisayisi", "hafifyarali"),
    "can_kaybi": ("cankaybisayisi", "cankaybi"),
}


def _metin(dosya):
    with open(dosya, "rb") as f:
        ham = f.read()
    for kodlama in ("utf-8-sig", "cp1254"):
        try:
            return ham.decode(kodlama).translate(_BOZUK)
        except UnicodeDecodeError:
            continue
    return ham.decode("latin-1").translate(_BOZUK)


def _sayi(x):
    x = str(x).strip().replace(" ", "")
    if not x:
        return 0.0
    if "," in x and "." in x:
        x = x.replace(".", "").replace(",", ".")
    else:
        x = x.replace(",", ".")
    try:
        return float(x)
    except ValueError:
        return 0.0


def _sutun_bul(baslik, adaylar, kullanilan):
    for aday in adaylar:  # önce birebir, sonra içeren (ör. "agirhasarli" "cokagirhasarli"yı yakalamasın)
        for i, b in enumerate(baslik):
            if i not in kullanilan and b == aday:
                return i
    for aday in adaylar:
        for i, b in enumerate(baslik):
            if i not in kullanilan and aday in b and not (aday.startswith("agir") and b.startswith("cok")):
                if aday in ("ilce", "mahalle") and "kod" in b:
                    continue
                return i
    return None


def hasar_tablosu_oku(dosya, ilce=None):
    """{normalize_mahalle: {"ad", "cok_agir", "agir", "orta", "hafif", "agir_yarali", ...}}

    ilce: ilçe adı (ör. "Kadıköy"); verilirse yalnız o ilçenin satırları alınır.
    """
    metin = _metin(dosya)
    ayrac = ";" if metin.count(";") > metin.count(",") else ","
    satirlar = list(csv.reader(io.StringIO(metin), delimiter=ayrac))
    if not satirlar:
        return {}
    baslik = [normalize(b) for b in satirlar[0]]
    indeks, kullanilan = {}, set()
    for alan in ("cok_agir", "agir", "orta", "hafif", "agir_yarali", "hafif_yarali", "can_kaybi",
                 "ilce", "mahalle"):
        i = _sutun_bul(baslik, SUTUNLAR[alan], kullanilan)
        if i is not None:
            indeks[alan] = i
            kullanilan.add(i)
    if "mahalle" not in indeks or not ({"cok_agir", "agir"} & set(indeks) or "agir_yarali" in indeks):
        raise ValueError("Deprem senaryosu dosyasında mahalle ve hasar/yaralı sütunları bulunamadı.")
    hedef_ilce = normalize(ilce) if ilce else None
    tablo = {}
    for r in satirlar[1:]:
        if len(r) <= max(indeks.values()) or not r[indeks["mahalle"]].strip():
            continue
        if hedef_ilce and "ilce" in indeks and normalize(r[indeks["ilce"]]) != hedef_ilce:
            continue
        ad = r[indeks["mahalle"]].strip()
        satir = tablo.setdefault(normalize(ad), {"ad": tr_baslik(ad)})
        for alan, i in indeks.items():
            if alan not in ("ilce", "mahalle"):
                satir[alan] = satir.get(alan, 0.0) + _sayi(r[i])
    return tablo


def ilce_adi():
    """config.ILCE → yalnız ilçe ("Kadıköy, İstanbul, Türkiye" → "Kadıköy")."""
    return config.ILCE.split(",")[0].strip()


def mahalle_esle(tablo, mahalle_bilgi):
    """OSM mahalle adı → hasar satırı. Dönüş: ({osm_ad: satir}, [eşleşmeyen OSM mahalleleri])"""
    eslesen, eslesmeyen = {}, []
    for osm, (gorunen, _) in mahalle_bilgi.items():
        n = eslestir(gorunen, tablo) or eslestir(osm, tablo)
        if n:
            eslesen[osm] = tablo[n]
        else:
            eslesmeyen.append(gorunen)
    return eslesen, eslesmeyen


def mahalle_carpanlari(eslesen, mahalle_bilgi, sinir=None):
    """Mahalle hasar çarpanı = (çok ağır + ağır hasarlı bina / nüfus) / ilçe ortalaması, sınırlı."""
    alt, ust = sinir or config.HASAR_CARPAN_SINIRI
    agir = {m: s.get("cok_agir", 0.0) + s.get("agir", 0.0) for m, s in eslesen.items()}
    nufus = {m: mahalle_bilgi[m][1] for m in eslesen if mahalle_bilgi[m][1] > 0}
    toplam_n = sum(nufus.values())
    if not toplam_n or not sum(agir[m] for m in nufus):
        return {}
    ortalama = sum(agir[m] for m in nufus) / toplam_n
    return {m: round(min(ust, max(alt, (agir[m] / nufus[m]) / ortalama)), 3) for m in nufus}


def dugum_carpanlari(paylar, carpanlar):
    """Her kavşağa, nüfusunun en büyük kısmının bulunduğu mahallenin çarpanı."""
    sonuc = {}
    for d, p in paylar.items():
        if p:
            m = max(p, key=p.get)
            if m in carpanlar:
                sonuc[d] = carpanlar[m]
    return sonuc


def yarali_talebi(paylar, eslesen, mahalle_bilgi):
    """Kavşak başına tahmini ağır yaralı: mahallenin ağır yaralısı, kavşağın nüfus payıyla dağıtılır."""
    talep = {}
    for d, p in paylar.items():
        t = 0.0
        for m, kisi in p.items():
            n = mahalle_bilgi.get(m, (None, 0))[1]
            if m in eslesen and n:
                t += eslesen[m].get("agir_yarali", 0.0) * kisi / n
        if t:
            talep[d] = t
    return talep


def ozet(eslesen, eslesmeyen):
    return {
        "mahalle_sayisi": len(eslesen),
        "eslesmeyen": eslesmeyen,
        "cok_agir_hasarli": round(sum(s.get("cok_agir", 0) for s in eslesen.values())),
        "agir_hasarli": round(sum(s.get("agir", 0) for s in eslesen.values())),
        "agir_yarali": round(sum(s.get("agir_yarali", 0) for s in eslesen.values())),
        "yarali_var": any("agir_yarali" in s for s in eslesen.values()),
    }


def kaynak_metni():
    return ("İBB, İstanbul İli Olası Deprem Kayıp Tahminlerinin Güncellenmesi Projesi (2019), "
            "Deprem Senaryosu Analiz Sonuçları")


def dosya_var():
    return os.path.exists(config.HASAR_DOSYASI)
