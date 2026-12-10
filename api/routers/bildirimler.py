"""Vatandaş "yol kapalı" bildirimleri.

Gönderme herkese açıktır (kötüye kullanıma karşı istemci başına sınır var). Listeleme, fotoğraf,
onay/ret ve silme yöneticiye aittir: YONETICI_ANAHTARI ortam değişkeni verilmişse istek
`X-Yonetici-Anahtari` başlığında aynı anahtarı taşımalıdır (yerel kullanımda boş bırakılabilir).
"""

import hmac
import os
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse

import bildirim_kayit
from api.bagimlilik import sim
from api.semalar import BildirimDurum, BildirimGonder

router = APIRouter(prefix="/bildirimler", tags=["Vatandaş bildirimleri"])


def yonetici(x_yonetici_anahtari: Optional[str] = Header(None)):
    beklenen = os.getenv("YONETICI_ANAHTARI", "")
    if beklenen and not hmac.compare_digest(x_yonetici_anahtari or "", beklenen):
        raise HTTPException(status_code=401, detail="Bu işlem için yönetici anahtarı gerekiyor.")


def _istemci(request: Request):
    ileten = request.headers.get("x-forwarded-for", "")
    return ileten.split(",")[0].strip() or (request.client.host if request.client else "?")


@router.post("", summary="Yol kapalı bildirimi gönder (konum, tür, açıklama, isteğe bağlı fotoğraf)")
def gonder(g: BildirimGonder, request: Request, s=Depends(sim)):
    return s.bildirim_ekle(g.lat, g.lon, g.tur, g.aciklama, g.foto, _istemci(request))


@router.get("", summary="Bildirimler (yönetici)", dependencies=[Depends(yonetici)])
def listele(durum: Optional[str] = Query(None, pattern="^(bekliyor|onaylandi|reddedildi)$"), s=Depends(sim)):
    return {"bildirimler": s.bildirimler(durum), "sayilar": s.bildirim_sayilari()}


@router.get("/onayli-kapali", summary="Onaylanmış bildirimlerdeki kapalı yol parçaları")
def onayli_kapali(s=Depends(sim)):
    return {"parcalar": s.onayli_kapali()}


@router.get("/{kimlik}/foto", summary="Bildirim fotoğrafı (yönetici)", dependencies=[Depends(yonetici)])
def foto(kimlik: str):
    yol = bildirim_kayit.foto_yolu(kimlik)
    if not yol:
        raise HTTPException(status_code=404, detail="Fotoğraf yok.")
    return FileResponse(yol, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.put("/{kimlik}/durum", summary="Bildirimi onayla / reddet (yönetici)", dependencies=[Depends(yonetici)])
def durum(kimlik: str, g: BildirimDurum, s=Depends(sim)):
    k = s.bildirim_durum(kimlik, g.durum, g.karar_notu)
    if k is None:
        raise HTTPException(status_code=404, detail="Bildirim bulunamadı.")
    return k


@router.delete("/{kimlik}", summary="Bildirimi sil (yönetici)", dependencies=[Depends(yonetici)])
def sil(kimlik: str):
    if not bildirim_kayit.sil(kimlik):
        raise HTTPException(status_code=404, detail="Bildirim bulunamadı.")
    return {"silindi": kimlik}
