from fastapi import APIRouter, Depends

from api.bagimlilik import sim

router = APIRouter(prefix="/canli-trafik", tags=["Canlı trafik"])


@router.get("", summary="Canlı trafik durumu: yapılandırma, son güncelleme, ölçüm noktaları")
def durum(s=Depends(sim)):
    return s.canli_durum()


@router.post("/yenile", summary="Anlık trafik ölçümlerini yeniden al (kota: ~40 istek)")
def yenile(s=Depends(sim)):
    return s.canli_yenile()
