""".env dosyasındaki ANAHTAR=değer satırlarını ortam değişkenlerine ekler (varsa).

config.py içe aktarılırken okunan ayarlar (ILCE_PROFILI, OZET_MODELI…) da .env'den alınabilsin diye
api/main.py bunu diğer içe aktarmalardan önce çağırır. Terminalde verilen değer .env'dekini ezer.
"""

import os


def yukle(dosya=".env"):
    if os.path.exists(dosya):
        for satir in open(dosya, encoding="utf-8"):
            if "=" in satir and not satir.lstrip().startswith("#"):
                k, v = satir.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))

