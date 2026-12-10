"""Pilot: kullanıcı geri bildirimi, ölçümler ve afet anında saha yönetimi (toplanma alanı durumu, duyurular).

Anket gönderme, alan durumlarını ve duyuruları okuma herkese açıktır; sonuçlar, ölçümler ve değişiklikler
yöneticiye aittir (bkz. api/yetki.py).
"""

from fastapi import APIRouter, Depends, HTTPException, Request

import geri_bildirim
import operasyon
from api.bagimlilik import sim
from api.semalar import AlanDurum, Duyuru, GeriBildirim
from api.yetki import istemci, yonetici

router = APIRouter(tags=["Pilot ve saha yönetimi"])


@router.post("/geri-bildirim", summary="Vatandaş sayfası kısa anketi (anonim)")
def anket_gonder(g: GeriBildirim, request: Request, s=Depends(sim)):
    return s.geri_bildirim_ekle(g.model_dump(), istemci(request))


@router.get("/geri-bildirim", summary="Anket yanıtları ve özeti (yönetici)", dependencies=[Depends(yonetici)])
def anket_listele():
    kayitlar = geri_bildirim.listele()
    return {"ozet": geri_bildirim.ozet(kayitlar), "kayitlar": kayitlar}


@router.delete("/geri-bildirim/{kimlik}", summary="Anket yanıtını sil (yönetici)", dependencies=[Depends(yonetici)])
def anket_sil(kimlik: str):
    if not geri_bildirim.sil(kimlik):
        raise HTTPException(status_code=404, detail="Yanıt bulunamadı.")
    return {"silindi": kimlik}


@router.get("/pilot-olcumleri", summary="Pilot ölçümleri: hız, güvenilirlik, bildirim, geri bildirim (yönetici)",
            dependencies=[Depends(yonetici)])
def olcumler(s=Depends(sim)):
    return s.pilot_ozeti()


@router.delete("/pilot-olcumleri", summary="Rota sayaçlarını sıfırla: pilot başlangıcı (yönetici)",
               dependencies=[Depends(yonetici)])
def olcum_sifirla(s=Depends(sim)):
    s.olcum.sifirla()
    return s.pilot_ozeti()


@router.get("/toplanma-durum", summary="Toplanma alanlarının durumu (açık / dolu / kapalı)")
def alan_durumlari(s=Depends(sim)):
    return s.toplanma_durumlari()


@router.put("/toplanma-durum/{dugum}", summary="Toplanma alanını açık / dolu / kapalı işaretle (yönetici)",
            dependencies=[Depends(yonetici)])
def alan_durum(dugum: int, g: AlanDurum, s=Depends(sim)):
    try:
        return s.alan_durum_degistir(dugum, g.durum, g.not_)
    except KeyError:
        raise HTTPException(status_code=404, detail="Toplanma alanı bulunamadı.") from None


@router.get("/duyurular", summary="Geçerli duyurular")
def duyuru_listele(hepsi: bool = False):
    return operasyon.duyurular(hepsi=hepsi)


@router.post("/duyurular", summary="Vatandaşlara duyuru yayınla (yönetici)", dependencies=[Depends(yonetici)])
def duyuru_ekle(g: Duyuru):
    return operasyon.duyuru_ekle(g.metin, g.seviye, g.sure_saat)


@router.delete("/duyurular/{kimlik}", summary="Duyuruyu kaldır (yönetici)", dependencies=[Depends(yonetici)])
def duyuru_sil(kimlik: str):
    if not operasyon.duyuru_sil(kimlik):
        raise HTTPException(status_code=404, detail="Duyuru bulunamadı.")
    return {"silindi": kimlik}
