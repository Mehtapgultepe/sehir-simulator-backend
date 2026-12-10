import time

from fastapi import APIRouter, Depends

from api.bagimlilik import sim
from api.semalar import VatandasRota

router = APIRouter(prefix="/vatandas", tags=["Vatandaş"])


@router.post("/rota", summary="En yakın toplanma alanlarına yürüyüş rotası, tarif ve en yakın hastane")
def rota(g: VatandasRota, s=Depends(sim)):
    # Pilot ölçümü: yanıt süresi ve sonuç (konum kaydedilmez)
    bas = time.perf_counter()
    try:
        r = s.vatandas_rota(g.lat, g.lon, g.profil, g.saat, g.kapali)
    except ValueError:
        s.olcum.rota((time.perf_counter() - bas) * 1000, "hata", g.profil)
        raise
    ilk = r["rotalar"][0] if r["rotalar"] else None
    s.olcum.rota((time.perf_counter() - bas) * 1000, "basarili" if ilk else "rotasiz", g.profil,
                 ilk["dakika"] if ilk else None)
    return r


@router.get("/paket", summary="Çevrimdışı paket: toplanma alanları, hastaneler, kapalı yollar, duyurular")
def paket(s=Depends(sim)):
    s.olcum.paket()
    return s.vatandas_paketi()
