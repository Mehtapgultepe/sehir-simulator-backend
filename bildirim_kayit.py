"""Vatandaş ve saha ekiplerinden gelen "yol kapalı" bildirimleri.

Bildirimler veri/bildirimler.json dosyasında, fotoğraflar veri/bildirim_foto/ klasöründe saklanır.
Kişisel veri tutulmaz: ad, telefon ya da IP adresi kaydedilmez; fotoğrafların konum ve cihaz
bilgileri (EXIF) yeniden kodlanarak silinir. Kapalı yol hem parça indeksiyle hem de uç kavşaklarıyla
saklanır; veri yeniden indirilse bile aynı yola bağlanır (senaryo kayıtlarıyla aynı yöntem).
"""

import base64
import binascii
import io
import os
import re
import threading
import time
import uuid
from collections import deque

import config
import json_depo

DURUMLAR = ("bekliyor", "onaylandi", "reddedildi")
TURLER = {"yol_kapali": "Yol kapalı", "enkaz": "Enkaz / çökme", "diger": "Diğer engel"}
MAHSUR = ("evet", "hayir", "bilinmiyor")  # enkaz bildiriminde: altında kalan olabilir mi?
# Arama-kurtarma: enkaz bildirimlerinin saha durumu (yetkili onayından bağımsız)
AK_DURUMLARI = {"yeni": "Yeni", "atandi": "Ekip atandı", "mudahalede": "Müdahalede", "tamamlandi": "Tamamlandı"}
_kilit = threading.Lock()


class BildirimHatasi(ValueError):
    """Kullanıcıya gösterilecek doğrulama hatası."""


# ------------------------------------------------------------ dosya

def _oku(dosya):
    return json_depo.oku(dosya, [])


def _yaz(dosya, kayitlar):
    json_depo.yaz(dosya, kayitlar)


# ------------------------------------------------------------ fotoğraf

def foto_coz(veri_url, en_fazla_kb=None):
    """data:image/...;base64,... → temizlenmiş JPEG baytları (EXIF yok, en uzun kenar 1280 px)."""
    en_fazla_kb = en_fazla_kb or config.BILDIRIM_FOTO_EN_FAZLA_KB
    m = re.fullmatch(r"data:image/(jpeg|jpg|png|webp);base64,([A-Za-z0-9+/=\s]+)", veri_url or "", re.S)
    if not m:
        raise BildirimHatasi("Fotoğraf JPEG, PNG ya da WEBP olmalı.")
    if len(m.group(2)) * 3 / 4 > en_fazla_kb * 1024:
        raise BildirimHatasi(f"Fotoğraf en fazla {en_fazla_kb} KB olabilir.")
    try:
        ham = base64.b64decode(m.group(2), validate=False)
    except (binascii.Error, ValueError):
        raise BildirimHatasi("Fotoğraf okunamadı.") from None
    try:
        from PIL import Image

        with Image.open(io.BytesIO(ham)) as im:
            im = im.convert("RGB")
            im.thumbnail((1280, 1280))
            cikti = io.BytesIO()
            im.save(cikti, "JPEG", quality=82)  # yeniden kodlama EXIF'i (konum, cihaz) atar
            return cikti.getvalue()
    except Exception:
        raise BildirimHatasi("Fotoğraf okunamadı ya da bozuk.") from None


def foto_yolu(kimlik, klasor=None):
    if not re.fullmatch(r"[0-9a-f]{12}", str(kimlik)):
        return None
    yol = os.path.join(klasor or config.BILDIRIM_FOTO_KLASORU, f"{kimlik}.jpg")
    return yol if os.path.exists(yol) else None


# ------------------------------------------------------------ kayıtlar

def ekle(kayit, foto=None, dosya=None, foto_klasoru=None):
    """kayit: {"lat","lon","tur","aciklama","parca","uclar","yol_adi"}; foto: JPEG baytları ya da None."""
    tur = kayit.get("tur", "yol_kapali")
    if tur not in TURLER:
        raise BildirimHatasi("Geçersiz bildirim türü.")
    yeni = {
        "id": uuid.uuid4().hex[:12],
        "olusturma": json_depo.simdi_iso(),
        "durum": "bekliyor",
        "tur": tur,
        "aciklama": " ".join(str(kayit.get("aciklama", "")).split())[:280],
        "lat": round(float(kayit["lat"]), 6),
        "lon": round(float(kayit["lon"]), 6),
        "parca": int(kayit["parca"]),
        "uclar": [int(x) for x in kayit["uclar"]],
        "yol_adi": kayit.get("yol_adi") or "",
        "foto": foto is not None,
        "kuyruktan": bool(kayit.get("kuyruktan")),  # çevrimdışıyken yazılıp bağlantı gelince gönderildi
        "mahsur": kayit.get("mahsur") if tur == "enkaz" and kayit.get("mahsur") in MAHSUR else None,
        "karar_zamani": None,
        "karar_notu": "",
    }
    with _kilit:
        if foto is not None:
            klasor = foto_klasoru or config.BILDIRIM_FOTO_KLASORU
            os.makedirs(klasor, exist_ok=True)
            with open(os.path.join(klasor, f"{yeni['id']}.jpg"), "wb") as f:
                f.write(foto)
        dosya = dosya or config.BILDIRIM_DOSYASI
        _yaz(dosya, _oku(dosya) + [yeni])
    return yeni


def listele(durum=None, dosya=None):
    """En yenisi başta; durum verilirse süzülür."""
    k = _oku(dosya or config.BILDIRIM_DOSYASI)
    if durum:
        k = [x for x in k if x.get("durum") == durum]
    return sorted(k, key=lambda x: x.get("olusturma", ""), reverse=True)


def getir(kimlik, dosya=None):
    return next((k for k in _oku(dosya or config.BILDIRIM_DOSYASI) if k.get("id") == kimlik), None)


def durum_degistir(kimlik, durum, karar_notu="", dosya=None):
    if durum not in DURUMLAR:
        raise BildirimHatasi("Geçersiz durum.")
    dosya = dosya or config.BILDIRIM_DOSYASI
    with _kilit:
        kayitlar = _oku(dosya)
        k = next((x for x in kayitlar if x.get("id") == kimlik), None)
        if k is None:
            return None
        k["durum"] = durum
        k["karar_zamani"] = None if durum == "bekliyor" else json_depo.simdi_iso()
        k["karar_notu"] = " ".join(str(karar_notu).split())[:200]
        _yaz(dosya, kayitlar)
    return k


def ak_guncelle(kimlik, durum, ekip=None, not_="", dosya=None):
    """Arama-kurtarma durumu; her değişiklik geçmişe eklenir (kim/ne zaman ne yaptı, en fazla 30 adım)."""
    if durum not in AK_DURUMLARI:
        raise BildirimHatasi("Geçersiz arama-kurtarma durumu.")
    dosya = dosya or config.BILDIRIM_DOSYASI
    with _kilit:
        kayitlar = _oku(dosya)
        k = next((x for x in kayitlar if x.get("id") == kimlik), None)
        if k is None:
            return None
        if k.get("tur") != "enkaz":
            raise BildirimHatasi("Arama-kurtarma yalnız enkaz bildirimleri içindir.")
        if ekip is not None:
            k["ekip"] = " ".join(str(ekip).split())[:40]
        adim = {"durum": durum, "ekip": k.get("ekip", ""), "not": " ".join(str(not_ or "").split())[:200],
                "zaman": json_depo.simdi_iso()}
        k["ak_durum"] = durum
        k["ak_gecmis"] = (k.get("ak_gecmis") or [])[-29:] + [adim]
        _yaz(dosya, kayitlar)
    return k


def sil(kimlik, dosya=None, foto_klasoru=None):
    dosya = dosya or config.BILDIRIM_DOSYASI
    with _kilit:
        kayitlar = _oku(dosya)
        kalan = [k for k in kayitlar if k.get("id") != kimlik]
        if len(kalan) == len(kayitlar):
            return False
        _yaz(dosya, kalan)
        yol = foto_yolu(kimlik, foto_klasoru)
        if yol:
            os.remove(yol)
    return True


# ------------------------------------------------------------ kötüye kullanım sınırı

class HizSiniri:
    """Bir istemciden pencere süresinde en fazla `adet` bildirim (bellekte; IP kaydedilmez)."""

    def __init__(self, adet, pencere_sn):
        self.adet, self.pencere = adet, pencere_sn
        self.kayit, self.kilit = {}, threading.Lock()

    def izin(self, anahtar, simdi=None):
        simdi = time.monotonic() if simdi is None else simdi
        with self.kilit:
            q = self.kayit.setdefault(anahtar, deque())
            while q and simdi - q[0] > self.pencere:
                q.popleft()
            if len(q) >= self.adet:
                return False
            q.append(simdi)
            if len(self.kayit) > 10000:  # bellek sınırı: eski boş kayıtları at
                for k in [k for k, v in self.kayit.items() if not v]:
                    del self.kayit[k]
            return True
