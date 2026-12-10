from typing import List

from fastapi import APIRouter, Depends

from api.bagimlilik import sim
from api.semalar import Afet, HastaneKapasite, HastaneYatak, Senaryo, ToplanmaAlan, YerOneri

router = APIRouter(prefix="/planlama", tags=["Afet planlama araçları"])


@router.post("/toplanma-kapasitesi", summary="Toplanma alanı kapasitesi (kişi başı 2 m²)")
def toplanma(g: Senaryo, s=Depends(sim)):
    return s.toplanma_kapasitesi(g.kapali)


@router.get("/toplanma-alanlari", summary="Toplanma alanlarının büyüklükleri (m²) ve kaynakları")
def toplanma_alanlari(s=Depends(sim)):
    return s.toplanma_alanlari()


@router.put("/toplanma-alanlari", summary="Toplanma alanı büyüklüklerini kaydet")
def toplanma_alanlari_kaydet(satirlar: List[ToplanmaAlan], s=Depends(sim)):
    return s.toplanma_alanlari_kaydet([r.model_dump() for r in satirlar])


@router.get("/hastane-yataklari", summary="Hastanelerin yatak sayıları ve kaynakları")
def yataklar(s=Depends(sim)):
    return s.hastane_yataklari()


@router.put("/hastane-yataklari", summary="Yatak sayılarını kaydet")
def yataklari_kaydet(satirlar: List[HastaneYatak], s=Depends(sim)):
    return s.hastane_yataklari_kaydet([r.model_dump() for r in satirlar])


@router.post("/hastane-kapasitesi", summary="Kapasiteli hastane ataması: dolan hastane, yatak bulamayanlar")
def hastane(g: HastaneKapasite, s=Depends(sim)):
    return s.hastane_kapasitesi(g.kapali, g.saat, g.talep_yuzde, g.bos_yuzde, g.yataklar, g.talep_kaynagi)


@router.get("/afet-riskleri", summary="Enkazla kapanma riski yüksek/orta yol parçaları")
def riskler(s=Depends(sim)):
    return s.risk_siniflari()


@router.post("/afet", summary="Afet sonrası enkaz kaynaklı yol kapanma simülasyonu")
def afet(g: Afet, s=Depends(sim)):
    return s.afet(g.kapali, g.saat, g.siddet, g.tekrar, g.hasar_kullan)


@router.post("/yer-oneri", summary="Yeni acil servis / toplanma alanı yeri önerisi")
def yer_oneri(g: YerOneri, s=Depends(sim)):
    return s.yer_oneri(g.kapali, g.saat, g.tur, g.adet)


@router.post("/kirilgan-gruplar", summary="Yaşlı nüfusu yüksek ve toplanma alanına uzak mahalleler")
def kirilgan(g: Senaryo, s=Depends(sim)):
    return s.kirilgan(g.kapali, g.saat)
