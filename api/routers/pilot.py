"""Pilot: kullanıcı geri bildirimi, ölçümler ve afet anında saha yönetimi (toplanma alanı durumu, duyurular).

Anket gönderme, alan durumlarını ve duyuruları okuma herkese açıktır; sonuçlar, ölçümler ve değişiklikler
yöneticiye aittir (bkz. api/yetki.py).
"""

from fastapi import APIRouter, Depends, HTTPException, Request

import anlik_uyari
import bildirim_kayit
import config
import geri_bildirim
import operasyon
from api.bagimlilik import sim
from api.semalar import Abonelik, AbonelikSil, AlanDurum, Duyuru, GeriBildirim, Tatbikat
from api.yetki import istemci, yonetici

router = APIRouter(tags=["Pilot ve saha yönetimi"])
_abonelik_siniri = bildirim_kayit.HizSiniri(20, config.BILDIRIM_SINIRI[1])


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
    d = operasyon.duyuru_ekle(g.metin, g.seviye, g.sure_saat)
    n = anlik_uyari.arka_planda_gonder(g.seviye, d["metin"]) if g.uyari_gonder else 0
    return {**d, "uyari_gonderilen": n}


@router.delete("/duyurular/{kimlik}", summary="Duyuruyu kaldır (yönetici)", dependencies=[Depends(yonetici)])
def duyuru_sil(kimlik: str):
    if not operasyon.duyuru_sil(kimlik):
        raise HTTPException(status_code=404, detail="Duyuru bulunamadı.")
    return {"silindi": kimlik}


# ------------------------------------------------------------ telefona anlık uyarı

@router.get("/anlik-uyari/anahtar", summary="Anlık uyarı açık mı; tarayıcı aboneliği için açık anahtar")
def uyari_anahtari():
    return {"acik": anlik_uyari.acik_mi(), "anahtar": anlik_uyari.acik_anahtar() if anlik_uyari.acik_mi() else None}


@router.post("/anlik-uyari/abonelik", summary="Bu telefona acil duyuruları gönder")
def abone_ol(g: Abonelik, request: Request):
    if not anlik_uyari.acik_mi():
        raise HTTPException(status_code=503, detail="Anlık uyarı bu sunucuda kurulu değil.")
    if not _abonelik_siniri.izin(istemci(request)):
        raise HTTPException(status_code=429, detail="Çok sık denendi; birkaç dakika sonra tekrar deneyin.")
    try:
        return anlik_uyari.abone_ekle(g.abonelik.model_dump(), g.dil)
    except anlik_uyari.AbonelikHatasi as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@router.post("/anlik-uyari/abonelik-sil", summary="Bu telefonun aboneliğini kaldır")
def abonelik_sil(g: AbonelikSil):
    return anlik_uyari.abone_sil(g.endpoint)


# ------------------------------------------------------------ tatbikat

@router.get("/tatbikat", summary="Süren tatbikat")
def tatbikat(s=Depends(sim)):
    return s.tatbikat_durumu()


@router.post("/tatbikat/baslat", summary="Tek tıkla deprem tatbikatı başlat (yönetici)",
             dependencies=[Depends(yonetici)])
def tatbikat_baslat(g: Tatbikat, s=Depends(sim)):
    return s.tatbikat_baslat(g.siddet, g.saat, g.dolu_alan, g.duyuru, g.uyari, g.tohum)


@router.post("/tatbikat/bitir", summary="Tatbikatı bitir, her şeyi geri al (yönetici)",
             dependencies=[Depends(yonetici)])
def tatbikat_bitir(s=Depends(sim)):
    return s.tatbikat_bitir()
