"""Saha: toplanma alanı ihtiyaçları ve arama-kurtarma koordinasyonu.

Okuma ve yazma saha görevlisine (GOREVLI_ANAHTARI) ya da yöneticiye açıktır (bkz. api/yetki.py).
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.bagimlilik import sim
from api.semalar import AramaKurtarma, IhtiyacBildir
from api.yetki import gorevli

router = APIRouter(tags=["Saha: ihtiyaçlar ve arama-kurtarma"], dependencies=[Depends(gorevli)])


@router.get("/ihtiyac", summary="Toplanma alanlarının son ihtiyaç durumu (acil olan önce)")
def ihtiyac_tablosu(s=Depends(sim)):
    return s.ihtiyac_tablosu()


@router.post("/ihtiyac/{dugum}", summary="Alan görevlisi: kişi sayısı ve ihtiyaçlar")
def ihtiyac_bildir(dugum: int, g: IhtiyacBildir, s=Depends(sim)):
    try:
        return s.ihtiyac_bildir(dugum, g.kisi, g.ihtiyaclar, g.kirilgan, g.not_)
    except KeyError:
        raise HTTPException(status_code=404, detail="Toplanma alanı bulunamadı.") from None


@router.get("/arama-kurtarma", summary="Enkaz bildirimleri öncelik sırasıyla (gerekçeleriyle)")
def arama_kurtarma(durum: Optional[str] = Query(None, pattern="^(yeni|atandi|mudahalede|tamamlandi)$"),
                   s=Depends(sim)):
    return s.arama_kurtarma(durum)


@router.put("/arama-kurtarma/{kimlik}", summary="Ekip ata, durumu güncelle (müdahalede, tamamlandı)")
def arama_kurtarma_guncelle(kimlik: str, g: AramaKurtarma, s=Depends(sim)):
    k = s.arama_kurtarma_guncelle(kimlik, g.durum, g.ekip, g.not_)
    if k is None:
        raise HTTPException(status_code=404, detail="Bildirim bulunamadı.")
    return k
