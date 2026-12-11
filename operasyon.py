"""Afet anında saha yönetimi: toplanma alanı durumu (açık / dolu / kapalı) ve vatandaşa duyurular.

Dolu ya da kapalı işaretlenen alan vatandaş rotalarına alınmaz. Duyurular vatandaş sayfasının üstünde
görünür ve çevrimdışı pakete girer (bağlantı kesilse de son duyurular telefonda kalır).
"""

import threading
import uuid
from datetime import timedelta

import config
import json_depo

ALAN_DURUMLARI = {"acik": "Açık", "dolu": "Dolu", "kapali": "Kapalı"}
SEVIYELER = {"bilgi": "Bilgi", "uyari": "Uyarı", "acil": "Acil"}
METIN_EN_FAZLA = 280
_kilit = threading.Lock()


class OperasyonHatasi(ValueError):
    """Kullanıcıya gösterilecek doğrulama hatası."""


def _simdi():
    return json_depo.simdi_iso()


# ------------------------------------------------------------ toplanma alanı durumu

def alan_durumlari(dosya=None):
    """{"<kavşak>": {"durum", "not", "zaman"}} — yalnız açık olmayan alanlar saklanır."""
    return json_depo.oku(dosya or config.ALAN_DURUM_DOSYASI, {})


def alan_durum_yaz(dugum, durum, not_="", dosya=None):
    if durum not in ALAN_DURUMLARI:
        raise OperasyonHatasi("Geçersiz alan durumu.")
    dosya = dosya or config.ALAN_DURUM_DOSYASI
    with _kilit:
        kayit = json_depo.oku(dosya, {})
        if durum == "acik":
            kayit.pop(str(dugum), None)
        else:
            kayit[str(dugum)] = {"durum": durum, "not": " ".join(str(not_ or "").split())[:140], "zaman": _simdi()}
        json_depo.yaz(dosya, kayit)
    return kayit.get(str(dugum), {"durum": "acik", "not": "", "zaman": _simdi()})


def kullanilamaz(durumlar):
    """Rotaya alınmayacak alanların kavşakları (int)."""
    return {int(d) for d, k in durumlar.items() if k.get("durum") in ("dolu", "kapali")}


# ------------------------------------------------------------ duyurular

def duyuru_ekle(metin, seviye="bilgi", sure_saat=None, dosya=None):
    metin = " ".join(str(metin or "").split())
    if not metin:
        raise OperasyonHatasi("Duyuru metni boş olamaz.")
    if seviye not in SEVIYELER:
        raise OperasyonHatasi("Geçersiz duyuru seviyesi.")
    simdi = json_depo.simdi()
    yeni = {
        "id": uuid.uuid4().hex[:12], "metin": metin[:METIN_EN_FAZLA], "seviye": seviye,
        "olusturma": simdi.isoformat(),
        "bitis": (simdi + timedelta(hours=float(sure_saat))).isoformat() if sure_saat else None,
    }
    dosya = dosya or config.DUYURU_DOSYASI
    with _kilit:
        json_depo.yaz(dosya, json_depo.oku(dosya, []) + [yeni])
    return yeni


def duyurular(hepsi=False, simdi=None, dosya=None):
    """Süresi dolmamış duyurular (hepsi=True: hepsi, "aktif" alanıyla), en yenisi başta; acil olanlar önce."""
    simdi = simdi or json_depo.simdi()
    k = [{**d, "aktif": not d.get("bitis") or json_depo.zaman_coz(d["bitis"]) > simdi}
         for d in json_depo.oku(dosya or config.DUYURU_DOSYASI, [])]
    if not hepsi:
        k = [d for d in k if d["aktif"]]
    k = sorted(k[::-1], key=lambda d: json_depo.zaman_coz(d["olusturma"]), reverse=True)
    return sorted(k, key=lambda d: d.get("seviye") != "acil")


def duyuru_sil(kimlik, dosya=None):
    dosya = dosya or config.DUYURU_DOSYASI
    with _kilit:
        k = json_depo.oku(dosya, [])
        kalan = [d for d in k if d.get("id") != kimlik]
        if len(kalan) == len(k):
            return False
        json_depo.yaz(dosya, kalan)
    return True


# ------------------------------------------------------------ tatbikat durumu

def tatbikat_durumu(dosya=None):
    """Süren tatbikatın kaydı ({"aktif": True, ...}) ya da {"aktif": False}."""
    k = json_depo.oku(dosya or config.TATBIKAT_DOSYASI, {})
    return k if k.get("aktif") else {"aktif": False}


def tatbikat_kaydet(kayit, dosya=None):
    with _kilit:
        json_depo.yaz(dosya or config.TATBIKAT_DOSYASI, {**kayit, "aktif": True})


def tatbikat_temizle(dosya=None):
    with _kilit:
        json_depo.yaz(dosya or config.TATBIKAT_DOSYASI, {"aktif": False})
