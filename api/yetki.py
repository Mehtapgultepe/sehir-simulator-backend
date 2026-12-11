"""Yönetici ve saha görevlisi işlemleri için anahtar denetimi; istemci adresi (hız sınırı için; kaydedilmez).

YONETICI_ANAHTARI verilmişse yönetici istekleri `X-Yonetici-Anahtari` başlığında aynı anahtarı taşımalıdır.
GOREVLI_ANAHTARI saha görevlilerine verilir: yalnız ihtiyaç bildirimi ve arama-kurtarma durumu içindir
(yönetici anahtarı da geçerlidir). İkisi de boşsa (yerel kullanım) denetim yapılmaz.
"""

import hmac
import os
from typing import Optional

from fastapi import Header, HTTPException, Request


def yonetici(x_yonetici_anahtari: Optional[str] = Header(None)):
    beklenen = os.getenv("YONETICI_ANAHTARI", "")
    if beklenen and not hmac.compare_digest(x_yonetici_anahtari or "", beklenen):
        raise HTTPException(status_code=401, detail="Bu işlem için yönetici anahtarı gerekiyor.")


def gorevli(x_yonetici_anahtari: Optional[str] = Header(None)):
    gecerli = [a for a in (os.getenv("YONETICI_ANAHTARI", ""), os.getenv("GOREVLI_ANAHTARI", "")) if a]
    if gecerli and not any(hmac.compare_digest(x_yonetici_anahtari or "", a) for a in gecerli):
        raise HTTPException(status_code=401, detail="Bu işlem için görevli ya da yönetici anahtarı gerekiyor.")


def istemci(request: Request):
    ileten = request.headers.get("x-forwarded-for", "")
    return ileten.split(",")[0].strip() or (request.client.host if request.client else "?")
