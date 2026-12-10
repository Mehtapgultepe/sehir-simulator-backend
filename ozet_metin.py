"""Yönetici özeti: senaryo sonuçlarını karar vericinin okuyacağı kısa Türkçe metne çevirir.

İki yol:
- Kural tabanlı (her zaman çalışır): sayılar şablon cümlelere yerleştirilir.
- Yapay zekâ (ANTHROPIC_API_KEY varsa): aynı sayılar bir dil modeline verilir, yalnız bu sayıları
  kullanarak daha akıcı bir özet istenir. Yanıt beklenen biçimde değilse, sayılardan biri metinde
  yoksa ya da istek başarısız olursa kural tabanlı özet döner. Metinde hangisinin kullanıldığı yazar.
"""

import json
import os
import re
import urllib.error
import urllib.request

import config


def _sayi(x, ondalik=0):
    if x is None:
        return "—"
    if ondalik:
        return f"{x:,.{ondalik}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{round(x):,}".replace(",", ".")


def gercekler(ilce, saat_yazi, kapali_yollar, kapali_parca, nufus_ozet, mahalleler, kritik=None,
              kirilgan=None, bildirim=None):
    """Özetin dayandığı sayılar (tek kaynak): hem kural tabanlı metin hem yapay zekâ bunları kullanır."""
    nf = nufus_ozet or {}
    etkilenen = sorted(
        [m for m in (mahalleler or []) if (m.get("Hastaneden kopan nüfus") or 0) or (m.get("Süresi uzayan nüfus") or 0)],
        key=lambda m: (-(m.get("Hastaneden kopan nüfus") or 0), -(m.get("Süresi uzayan nüfus") or 0)))[:3]
    return {
        "ilce": ilce,
        "saat": saat_yazi,
        "kapali_yollar": kapali_yollar[:6],
        "kapali_yol_sayisi": len(kapali_yollar),
        "kapali_parca": kapali_parca,
        "ort_sure_once": nf.get("ort_sure_once_dk"),
        "ort_sure_sonra": nf.get("ort_sure_sonra_dk"),
        "kopan_nufus": nf.get("kopan_nufus"),
        "uzayan_nufus": nf.get("uzayan_nufus"),
        "kisi_dakika_kaybi": nf.get("kisi_dakika_kaybi"),
        "en_cok_etkilenen": [{"mahalle": m.get("Mahalle"), "kopan": m.get("Hastaneden kopan nüfus"),
                              "uzayan": m.get("Süresi uzayan nüfus")} for m in etkilenen],
        "kritik_yollar": [k["yol"] for k in (kritik or [])[:3]],
        "kirilgan_oncelikli": [m["Mahalle"] for m in (kirilgan or []) if m.get("Öncelikli")][:3],
        "bekleyen_bildirim": (bildirim or {}).get("bekliyor", 0),
        "onayli_bildirim": (bildirim or {}).get("onaylandi", 0),
    }


def kural_tabanli(g):
    """Şablon cümlelerle özet: {"paragraflar": [...], "oneriler": [...]}"""
    p, o = [], []
    if g["kapali_yol_sayisi"]:
        adlar = ", ".join(g["kapali_yollar"][:3]) + (" ve diğerleri" if g["kapali_yol_sayisi"] > 3 else "")
        p.append(f"{g['ilce']} için {g['saat']} senaryosunda {g['kapali_parca']} yol parçası kapalı "
                 f"({adlar}).")
    else:
        p.append(f"{g['ilce']} için {g['saat']} senaryosunda kapalı yol yok; değerler olağan durumu gösteriyor.")
    if g["ort_sure_sonra"] is not None:
        if g["kapali_parca"]:
            once, sonra = g["ort_sure_once"] or 0, g["ort_sure_sonra"] or 0
            if sonra - once >= 0.05:
                c = (f"Hastaneye kişi başı ortalama süre {_sayi(once, 1)} dakikadan {_sayi(sonra, 1)} "
                     "dakikaya çıkıyor")
            else:
                c = f"İlçe genelinde hastaneye kişi başı ortalama süre pek değişmiyor ({_sayi(sonra, 1)} dakika)"
            c += f"; {_sayi(g['uzayan_nufus'])} kişinin süresi uzuyor"
            if g["kopan_nufus"]:
                c += f", {_sayi(g['kopan_nufus'])} kişi hiçbir hastaneye ulaşamıyor"
            p.append(c + f" (toplam {_sayi(g['kisi_dakika_kaybi'])} kişi-dakika kayıp).")
        else:
            p.append(f"Hastaneye kişi başı ortalama süre {_sayi(g['ort_sure_sonra'], 1)} dakika.")
    if g["en_cok_etkilenen"]:
        m = "; ".join(f"{x['mahalle']} (" + (f"{_sayi(x['kopan'])} kişi kopuk, " if x["kopan"] else "")
                      + f"{_sayi(x['uzayan'])} kişinin süresi uzun)" for x in g["en_cok_etkilenen"])
        p.append(f"En çok etkilenen mahalleler: {m}.")
    if g["kopan_nufus"]:
        o.append("Hastaneden kopan bölgelere öncelikle ulaşım açılmalı ya da sahra sağlık noktası kurulmalı.")
    if g["kapali_yol_sayisi"]:
        o.append(f"Önce açılması gereken yollar: {', '.join(g['kapali_yollar'][:3])}.")
    if g["kritik_yollar"]:
        o.append(f"Afet öncesinde güçlendirilmesi ve açık tutulması gereken kritik yollar: "
                 f"{', '.join(g['kritik_yollar'])}.")
    if g["kirilgan_oncelikli"]:
        o.append(f"Yaşlı nüfusu yüksek ve toplanma alanına uzak mahallelerde ({', '.join(g['kirilgan_oncelikli'])}) "
                 "tahliyeye destek ekibi planlanmalı.")
    if g["bekleyen_bildirim"]:
        o.append(f"Onay bekleyen {g['bekleyen_bildirim']} vatandaş bildirimi incelenmeli.")
    if not o:
        o.append("Senaryoda kritik bir aksama görünmüyor; kritik yol listesi düzenli gözden geçirilmeli.")
    return {"paragraflar": p, "oneriler": o}


ISTEM = (
    "Bir belediyenin afet koordinasyon merkezi için kısa bir durum özeti yazıyorsun. Yalnız sana verilen "
    "JSON'daki bilgileri kullan; yeni sayı, yer adı ya da tahmin ekleme. Türkçe, sade ve resmi yaz. "
    "Yanıtın yalnız şu biçimde bir JSON olsun: {\"paragraflar\": [en fazla 3 kısa paragraf], "
    "\"oneriler\": [en fazla 4 kısa, uygulanabilir öneri]}."
)


def _metin_sayilari(metin):
    return {s.replace(".", "").replace(",", ".") for s in re.findall(r"\d+(?:[.,]\d+)*", metin)}


def _gecerli_mi(yanit, g):
    """Biçim ve sayı denetimi: metindeki her sayı verilen gerçeklerde geçmeli (uydurma sayı yok)."""
    if not isinstance(yanit, dict):
        return False
    p, o = yanit.get("paragraflar"), yanit.get("oneriler")
    if not (isinstance(p, list) and isinstance(o, list) and p and all(isinstance(x, str) for x in p + o)):
        return False
    if len(p) > 4 or len(o) > 6 or sum(len(x) for x in p + o) > 2500:
        return False
    izinli = _metin_sayilari(json.dumps(g, ensure_ascii=False)) | {str(i) for i in range(0, 25)}
    for x in (g.get("ort_sure_once"), g.get("ort_sure_sonra")):
        if x is not None:
            izinli |= {f"{x:.1f}", f"{x:g}", str(round(x))}
    return _metin_sayilari(" ".join(p + o)) <= izinli


def yapay_zeka(g, anahtar, model=None, zaman_asimi=None, ac=urllib.request.urlopen):
    """Anthropic Messages API ile özet; başarısızsa None."""
    govde = {
        "model": model or config.OZET_MODELI,
        "max_tokens": 900,
        "system": ISTEM,
        "messages": [{"role": "user", "content": json.dumps(g, ensure_ascii=False)}],
    }
    istek = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=json.dumps(govde).encode("utf-8"), method="POST",
        headers={"content-type": "application/json", "x-api-key": anahtar, "anthropic-version": "2023-06-01"})
    try:
        with ac(istek, timeout=zaman_asimi or config.OZET_ZAMAN_ASIMI_SN) as r:
            cevap = json.loads(r.read().decode("utf-8"))
        metin = "".join(b.get("text", "") for b in cevap.get("content", []) if b.get("type") == "text")
        m = re.search(r"\{.*\}", metin, re.S)
        yanit = json.loads(m.group(0)) if m else None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    return yanit if _gecerli_mi(yanit, g) else None


def ozet_uret(g, anahtar=None, ac=urllib.request.urlopen):
    """{"paragraflar", "oneriler", "kaynak": "yapay_zeka"|"kural", "model"?, "gercekler"}"""
    anahtar = anahtar if anahtar is not None else os.getenv("ANTHROPIC_API_KEY", "")
    if anahtar:
        y = yapay_zeka(g, anahtar, ac=ac)
        if y:
            return {**y, "kaynak": "yapay_zeka", "model": config.OZET_MODELI, "gercekler": g}
    return {**kural_tabanli(g), "kaynak": "kural", "gercekler": g}
