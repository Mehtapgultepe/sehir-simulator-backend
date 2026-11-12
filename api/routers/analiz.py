from fastapi import APIRouter, Depends, Query

from api.bagimlilik import sim
from api.semalar import Simulasyon

router = APIRouter(tags=["Analiz"])


@router.get("/kritik-yollar", summary="Kapanırsa en çok zarar verecek yollar (kritik.py çıktısı)")
def kritik_yollar(adet: int = Query(10, ge=1, le=50), s=Depends(sim)):
    return s.kritik_yollar(adet)


@router.post("/simulasyon", summary="Monte Carlo dayanıklılık eğrisi")
def simulasyon(g: Simulasyon, s=Depends(sim)):
    return s.simulasyon(g.oranlar, g.tekrar, g.saat)
