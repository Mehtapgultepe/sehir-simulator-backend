from fastapi import APIRouter, Depends

from api.bagimlilik import sim
from api.semalar import VatandasRota

router = APIRouter(prefix="/vatandas", tags=["Vatandaş"])


@router.post("/rota", summary="Bir noktadan en yakın toplanma alanlarına yürüyüş rotası ve en yakın hastane")
def rota(g: VatandasRota, s=Depends(sim)):
    return s.vatandas_rota(g.lat, g.lon, g.profil, g.saat, g.kapali)


@router.get("/paket", summary="Çevrimdışı kullanım paketi: toplanma alanları, hastaneler, onaylı kapalı yollar")
def paket(s=Depends(sim)):
    return s.vatandas_paketi()
