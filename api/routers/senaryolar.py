from fastapi import APIRouter, Depends, HTTPException

from api.bagimlilik import sim
from api.semalar import SenaryoKayit

router = APIRouter(prefix="/senaryolar", tags=["Senaryo kayıtları (FR-17)"])


@router.get("", summary="Kayıtlı senaryolar (en yenisi başta)")
def listele(s=Depends(sim)):
    return s.senaryolar()


@router.post("", summary="Senaryoyu kaydet (aynı ad varsa üzerine yazar)")
def kaydet(g: SenaryoKayit, s=Depends(sim)):
    return s.senaryo_kaydet(g.ad, g.kapali, g.saat, g.aciklama)


@router.get("/{kimlik}", summary="Kayıtlı senaryoyu aç: kapalı yollar ve saat")
def ac(kimlik: str, s=Depends(sim)):
    k = s.senaryo_ac(kimlik)
    if k is None:
        raise HTTPException(status_code=404, detail="Senaryo bulunamadı.")
    return k


@router.delete("/{kimlik}", summary="Kayıtlı senaryoyu sil")
def sil(kimlik: str, s=Depends(sim)):
    if not s.senaryo_sil(kimlik):
        raise HTTPException(status_code=404, detail="Senaryo bulunamadı.")
    return {"silindi": True}
