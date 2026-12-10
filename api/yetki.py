"""Yönetici işlemleri için anahtar denetimi ve istemci adresi (hız sınırı için; kaydedilmez).

YONETICI_ANAHTARI ortam değişkeni verilmişse yönetici istekleri `X-Yonetici-Anahtari` başlığında aynı
anahtarı taşımalıdır. Boşsa (yerel kullanım) denetim yapılmaz.
"""

import hmac
import os
from typing import Optional

from fastapi import Header, HTTPException, Request


def yonetici(x_yonetici_anahtari: Optional[str] = Header(None)):
    beklenen = os.getenv("YONETICI_ANAHTARI", "")
    if beklenen and not hmac.compare_digest(x_yonetici_anahtari or "", beklenen):
        raise HTTPException(status_code=401, detail="Bu işlem için yönetici anahtarı gerekiyor.")


def istemci(request: Request):
    ileten = request.headers.get("x-forwarded-for", "")
    return ileten.split(",")[0].strip() or (request.client.host if request.client else "?")
