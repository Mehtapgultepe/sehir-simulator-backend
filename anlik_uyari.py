"""Telefona anlık uyarı (Web Push): acil duyurular sayfa kapalıyken de bildirim olarak gelir.

- Anahtar çifti (VAPID) ilk kullanımda üretilir ve veri klasöründe saklanır (git'e girmez).
- Abonelik = tarayıcının verdiği bildirim adresi + şifreleme anahtarları + seçilen dil; başka bilgi yok.
  Abonelik kapatılınca ya da push servisi adresin geçersiz olduğunu söyleyince silinir.
- Sunucu yalnız bilinen push servislerine istek gönderir (Google, Mozilla, Apple, Microsoft): istemcinin
  verdiği adres başka bir yere istek attırmak için kullanılamaz.
- pywebpush kurulu değilse özellik kapalıdır; uygulamanın geri kalanı etkilenmez.
"""

import json
import os
import threading
from urllib.parse import urlparse

import config
import json_depo

try:  # isteğe bağlı bağımlılık
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid02, b64urlencode
    from pywebpush import WebPushException, webpush
    KURULU = True
except ImportError:  # pragma: no cover - kurulum yoksa
    KURULU = False

PUSH_SUNUCULARI = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.apple.com",
                   "notify.windows.com")
DILLER = ("tr", "en", "ar")
EN_FAZLA_ABONE = 20000
BASLIKLAR = {
    "acil": {"tr": "ACİL DUYURU", "en": "EMERGENCY NOTICE", "ar": "إشعار طارئ"},
    "uyari": {"tr": "Uyarı", "en": "Warning", "ar": "تحذير"},
    "bilgi": {"tr": "Duyuru", "en": "Notice", "ar": "إعلان"},
}
_kilit = threading.Lock()


class AbonelikHatasi(ValueError):
    """Kullanıcıya gösterilecek doğrulama hatası."""


def acik_mi():
    return KURULU


# ------------------------------------------------------------ anahtarlar

def _anahtar(dosya=None):
    """(Vapid02 nesnesi, tarayıcıya verilecek açık anahtar base64url)."""
    dosya = dosya or config.VAPID_DOSYASI
    with _kilit:
        kayit = json_depo.oku(dosya, {})
        if not kayit.get("ozel"):
            v = Vapid02()
            v.generate_keys()
            kayit = {"ozel": v.private_pem().decode()}
            json_depo.yaz(dosya, kayit)
            try:
                os.chmod(dosya, 0o600)
            except OSError:
                pass
    v = Vapid02.from_pem(kayit["ozel"].encode())
    acik = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return v, b64urlencode(acik)


def acik_anahtar(dosya=None):
    return _anahtar(dosya)[1]


# ------------------------------------------------------------ abonelikler

def _gecerli_adres(adres):
    u = urlparse(adres or "")
    host = (u.hostname or "").lower()
    return u.scheme == "https" and len(adres) <= 1000 and any(host == s or host.endswith("." + s)
                                                              for s in PUSH_SUNUCULARI)


def abone_ekle(abonelik, dil="tr", dosya=None):
    adres = abonelik.get("endpoint", "")
    anahtarlar = abonelik.get("keys") or {}
    if not _gecerli_adres(adres):
        raise AbonelikHatasi("Bu tarayıcının bildirim servisi desteklenmiyor.")
    if not anahtarlar.get("p256dh") or not anahtarlar.get("auth"):
        raise AbonelikHatasi("Abonelik anahtarları eksik.")
    yeni = {"endpoint": adres,
            "keys": {"p256dh": str(anahtarlar["p256dh"])[:200], "auth": str(anahtarlar["auth"])[:100]},
            "dil": dil if dil in DILLER else "tr", "zaman": json_depo.simdi_iso()}
    dosya = dosya or config.ABONELIK_DOSYASI
    with _kilit:
        liste = [a for a in json_depo.oku(dosya, []) if a.get("endpoint") != adres]
        if len(liste) >= EN_FAZLA_ABONE:
            raise AbonelikHatasi("Abone sınırına ulaşıldı.")
        json_depo.yaz(dosya, liste + [yeni])
    return {"abone": True, "dil": yeni["dil"]}


def abone_sil(adres, dosya=None):
    dosya = dosya or config.ABONELIK_DOSYASI
    with _kilit:
        liste = json_depo.oku(dosya, [])
        kalan = [a for a in liste if a.get("endpoint") != adres]
        if len(kalan) != len(liste):
            json_depo.yaz(dosya, kalan)
    return {"abone": False}


def abone_sayisi(dosya=None):
    return len(json_depo.oku(dosya or config.ABONELIK_DOSYASI, []))


# ------------------------------------------------------------ gönderim

def _iletisim():
    if config.VAPID_ILETISIM:
        return config.VAPID_ILETISIM
    return f"mailto:{config.KVKK_ILETISIM}" if config.KVKK_ILETISIM else "https://github.com/Mehtapgultepe"


def _webpush_gonder(abonelik, veri, vapid, iddialar):
    webpush(abonelik, data=veri, vapid_private_key=vapid, vapid_claims=dict(iddialar), ttl=6 * 3600, timeout=10)


def gonder(seviye, metin, url="/vatandas/", dosya=None, anahtar_dosyasi=None, gonderici=None):
    """Tüm abonelere gönderir; geçersiz abonelikleri siler. Dönüş: {"gonderilen", "silinen", "hata"}."""
    if not KURULU:
        return {"gonderilen": 0, "silinen": 0, "hata": 0, "kapali": True}
    dosya = dosya or config.ABONELIK_DOSYASI
    vapid, _ = _anahtar(anahtar_dosyasi)
    gonderici = gonderici or _webpush_gonder
    basliklar = BASLIKLAR.get(seviye, BASLIKLAR["bilgi"])
    gonderilen, silinecek, hata = 0, set(), 0
    for a in json_depo.oku(dosya, []):
        veri = json.dumps({"baslik": basliklar.get(a.get("dil"), basliklar["tr"]), "metin": metin, "url": url,
                           "seviye": seviye}, ensure_ascii=False)
        try:
            gonderici({"endpoint": a["endpoint"], "keys": a["keys"]}, veri, vapid, {"sub": _iletisim()})
            gonderilen += 1
        except WebPushException as e:
            durum = getattr(e.response, "status_code", None)
            if durum in (404, 410):
                silinecek.add(a["endpoint"])
            else:
                hata += 1
        except Exception:  # ağ hatası vb.: bu abone atlanır, diğerlerine devam
            hata += 1
    if silinecek:
        with _kilit:
            json_depo.yaz(dosya, [a for a in json_depo.oku(dosya, []) if a.get("endpoint") not in silinecek])
    return {"gonderilen": gonderilen, "silinen": len(silinecek), "hata": hata}


def arka_planda_gonder(seviye, metin, url="/vatandas/"):
    """Yönetici isteği beklemesin diye ayrı iş parçacığında gönderir; abone sayısını hemen döner."""
    n = abone_sayisi()
    if KURULU and n:
        threading.Thread(target=gonder, args=(seviye, metin, url), daemon=True).start()
    return n if KURULU else 0
