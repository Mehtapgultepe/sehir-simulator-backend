"""Küçük JSON kayıt dosyaları (bildirimler, geri bildirim, duyurular…): güvenli okuma ve atomik yazma."""

import json
import os
import tempfile
from datetime import datetime


def oku(dosya, varsayilan):
    """Dosya yoksa ya da bozuksa `varsayilan` (aynı türde değilse de `varsayilan`) döner."""
    if not os.path.exists(dosya):
        return varsayilan
    try:
        with open(dosya, encoding="utf-8") as f:
            veri = json.load(f)
    except (OSError, json.JSONDecodeError):
        return varsayilan
    return veri if isinstance(veri, type(varsayilan)) else varsayilan


def yaz(dosya, veri):
    """Önce geçici dosyaya yazar, sonra yerine koyar: yarıda kalan yazma eski kaydı bozmaz."""
    klasor = os.path.dirname(os.path.abspath(dosya))
    os.makedirs(klasor, exist_ok=True)
    fd, gecici = tempfile.mkstemp(dir=klasor, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=1)
    os.replace(gecici, dosya)


def simdi():
    """Şu an, saat dilimi ofsetiyle (ör. 2026-12-10T22:10:00+03:00): tarayıcı her ülkede doğru gösterir."""
    return datetime.now().astimezone().replace(microsecond=0)


def simdi_iso():
    return simdi().isoformat()


def zaman_coz(metin):
    """ISO zaman metni → saat dilimli datetime (eski, ofsetsiz kayıtlar sunucunun yerel saati sayılır)."""
    z = datetime.fromisoformat(metin)
    return z if z.tzinfo else z.astimezone()
