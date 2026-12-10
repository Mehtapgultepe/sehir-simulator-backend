from fastapi import APIRouter, Depends, Query

from api.bagimlilik import sim
from api.semalar import HastaneErisim, Senaryo, Simulasyon

router = APIRouter(tags=["Analiz"])


@router.get("/kritik-yollar", summary="Kapanırsa en çok zarar verecek yollar (kritik.py çıktısı)")
def kritik_yollar(adet: int = Query(10, ge=1, le=50), s=Depends(sim)):
    return s.kritik_yollar(adet)


@router.post("/simulasyon", summary="Monte Carlo dayanıklılık eğrisi")
def simulasyon(g: Simulasyon, s=Depends(sim)):
    return s.simulasyon(g.oranlar, g.tekrar, g.saat)


@router.post("/hastane-bagimlilik", summary="Her hastane kapanırsa hizmet ettiği nüfusun kaybı (kişi-dakika)")
def hastane_bagimlilik(g: Senaryo, s=Depends(sim)):
    return s.hastane_bagimlilik(g.kapali, g.saat)


@router.post("/hastane-erisim-yollari", summary="Bir hastaneye en çok nüfus taşıyan erişim yolları")
def hastane_erisim_yollari(g: HastaneErisim, s=Depends(sim)):
    return s.hastane_erisim_yollari(g.hastane, g.kapali, g.saat, g.adet)


@router.post("/yonetici-ozeti", summary="Senaryonun kısa Türkçe yönetici özeti (kural tabanlı ya da yapay zekâ)")
def yonetici_ozeti(g: Senaryo, s=Depends(sim)):
    return s.yonetici_ozeti(g.kapali, g.saat)
