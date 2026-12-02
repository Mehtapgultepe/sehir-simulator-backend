"""Senaryo kaydetme ve yeniden açma (FR-17).

Senaryolar veri/senaryolar.json dosyasında saklanır. Kapalı yollar hem parça indeksiyle hem de
uç kavşaklarıyla (OSM düğüm kimlikleri) kaydedilir; veri yeniden indirilip indeksler değişse bile
senaryo aynı yollarla açılır. Aynı adla kaydedilen senaryo öncekinin üzerine yazılır.
"""

import json
import os
import tempfile
import threading
import uuid
from datetime import datetime

import config

_kilit = threading.Lock()


def _oku(dosya):
    if not os.path.exists(dosya):
        return []
    try:
        with open(dosya, encoding="utf-8") as f:
            veri = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    return veri if isinstance(veri, list) else []


def _yaz(dosya, kayitlar):
    """Önce geçici dosyaya yazar, sonra yerine koyar (yarım kalmış dosya oluşmaz)."""
    klasor = os.path.dirname(os.path.abspath(dosya))
    os.makedirs(klasor, exist_ok=True)
    fd, gecici = tempfile.mkstemp(dir=klasor, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(kayitlar, f, ensure_ascii=False, indent=1)
    os.replace(gecici, dosya)


def _ad_anahtari(ad):
    """Türkçe büyük/küçük harf farkını yok sayar (I→ı, İ→i)."""
    return " ".join(str(ad).replace("I", "ı").replace("İ", "i").lower().split())


def listele(dosya=None):
    """Kayıtlı senaryolar, en yenisi başta."""
    return sorted(_oku(dosya or config.SENARYO_DOSYASI), key=lambda k: k.get("olusturma", ""), reverse=True)


def kaydet(kayit, dosya=None):
    """kayit: {"ad", "saat", "kapali", "uclar", ...}. Döner: kimlik ve tarih eklenmiş kayıt."""
    dosya = dosya or config.SENARYO_DOSYASI
    ad = str(kayit["ad"]).strip()
    with _kilit:
        kayitlar = _oku(dosya)
        eski = next((k for k in kayitlar if _ad_anahtari(k.get("ad", "")) == _ad_anahtari(ad)), None)
        yeni = {**kayit, "ad": ad, "id": eski["id"] if eski else uuid.uuid4().hex[:12],
                "olusturma": datetime.now().isoformat(timespec="seconds")}
        _yaz(dosya, [k for k in kayitlar if k is not eski] + [yeni])
    return yeni


def getir(kimlik, dosya=None):
    return next((k for k in _oku(dosya or config.SENARYO_DOSYASI) if k.get("id") == kimlik), None)


def sil(kimlik, dosya=None):
    dosya = dosya or config.SENARYO_DOSYASI
    with _kilit:
        kayitlar = _oku(dosya)
        kalan = [k for k in kayitlar if k.get("id") != kimlik]
        if len(kalan) == len(kayitlar):
            return False
        _yaz(dosya, kalan)
    return True
