"""Toplanma alanı ihtiyaç takibi: alan görevlisi telefondan kişi sayısını ve ihtiyaçları bildirir.

Her kategori üç düzeyle işaretlenir (0 yeterli, 1 az, 2 acil): sahada sayım yapmadan hızlı girilir.
Her alan için son 20 bildirim saklanır; tabloda en sonuncusu kullanılır.
"""

import threading

import config
import json_depo

KATEGORILER = {
    "su": "Su", "gida": "Gıda", "battaniye": "Battaniye / giysi", "cadir": "Çadır / barınak",
    "ilac": "İlaç / ilk yardım", "bebek": "Bebek ve çocuk", "hijyen": "Hijyen / tuvalet",
    "enerji": "Şarj / enerji",
}
DUZEYLER = {0: "Yeterli", 1: "Az", 2: "Acil"}
GECMIS = 20
_kilit = threading.Lock()


class IhtiyacHatasi(ValueError):
    """Kullanıcıya gösterilecek doğrulama hatası."""


def _dosya(dosya):
    return dosya or config.IHTIYAC_DOSYASI


def bildir(dugum, kisi, ihtiyaclar, kirilgan=None, not_="", dosya=None):
    if not isinstance(kisi, int) or isinstance(kisi, bool) or not 0 <= kisi <= 200000:
        raise IhtiyacHatasi("Kişi sayısı 0 ile 200.000 arasında olmalı.")
    if kirilgan is not None and (not isinstance(kirilgan, int) or not 0 <= kirilgan <= kisi):
        raise IhtiyacHatasi("Bakıma ihtiyacı olan kişi sayısı, toplam kişi sayısını aşamaz.")
    temiz = {}
    for k, v in (ihtiyaclar or {}).items():
        if k not in KATEGORILER or v not in DUZEYLER:
            raise IhtiyacHatasi("Geçersiz ihtiyaç kategorisi ya da düzeyi.")
        temiz[k] = v
    yeni = {"zaman": json_depo.simdi_iso(), "kisi": kisi, "kirilgan": kirilgan, "ihtiyaclar": temiz,
            "not": " ".join(str(not_ or "").split())[:200]}
    with _kilit:
        kayit = json_depo.oku(_dosya(dosya), {})
        kayit[str(dugum)] = (kayit.get(str(dugum)) or [])[-(GECMIS - 1):] + [yeni]
        json_depo.yaz(_dosya(dosya), kayit)
    return yeni


def son_durumlar(dosya=None):
    """{"<kavşak>": son bildirim}"""
    return {d: g[-1] for d, g in json_depo.oku(_dosya(dosya), {}).items() if g}


def gecmis(dugum, dosya=None):
    return json_depo.oku(_dosya(dosya), {}).get(str(dugum), [])


def aciliyet(son):
    """Sıralama için: acil kategori sayısı × 10 + az kategori sayısı."""
    d = list((son or {}).get("ihtiyaclar", {}).values())
    return 10 * d.count(2) + d.count(1)


def ozet(sonlar):
    kat = {k: {"acil": 0, "az": 0} for k in KATEGORILER}
    for s in sonlar.values():
        for k, v in s.get("ihtiyaclar", {}).items():
            if v == 2:
                kat[k]["acil"] += 1
            elif v == 1:
                kat[k]["az"] += 1
    return {"raporlu_alan": len(sonlar), "toplam_kisi": sum(s["kisi"] for s in sonlar.values()),
            "bakim_gereken": sum(s.get("kirilgan") or 0 for s in sonlar.values()),
            "acil_alan": sum(1 for s in sonlar.values() if 2 in s.get("ihtiyaclar", {}).values()),
            "kategoriler": kat}
