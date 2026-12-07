from fastapi import APIRouter, Depends, HTTPException, Response

from api.bagimlilik import sim
from api.semalar import AlanKapat, Nokta, NoktaBolumu, Senaryo, Tahliye, YolAra, YolBolumu

router = APIRouter(tags=["Harita ve senaryo"])


@router.get("/bilgi", summary="İlçe, hastaneler, toplanma alanları, trafik ve nüfus bilgisi")
def bilgi(s=Depends(sim)):
    return s.bilgi()


@router.get("/yollar", summary="Tüm yol parçaları (GeoJSON)", response_class=Response)
def yollar(s=Depends(sim)):
    return Response(s.yollar_geojson(), media_type="application/geo+json")


@router.get("/mahalleler", summary="Mahalle sınırları (GeoJSON)", response_class=Response)
def mahalleler(s=Depends(sim)):
    return Response(s.mahalleler_geojson(), media_type="application/geo+json")


@router.post("/senaryo", summary="Kapalı yollarla hastaneye erişim, etkilenen nüfus, mahalle tablosu")
def senaryo(g: Senaryo, s=Depends(sim)):
    return s.senaryo(g.kapali, g.saat)


@router.post("/yol-ara", summary="Adı verilen yolun parçaları")
def yol_ara(g: YolAra, s=Depends(sim)):
    parcalar = s.yol_ara(g.ad)
    if not parcalar:
        raise HTTPException(404, f"'{g.ad}' bulunamadı.")
    return {"parcalar": parcalar}


@router.post("/en-yakin-yol", summary="Tıklanan noktaya en yakın yol parçası")
def en_yakin_yol(g: Nokta, s=Depends(sim)):
    return {"parca": s.en_yakin_parca(g.lat, g.lon)}


@router.post("/kesisen-yollar", summary="Yolu kesen sokaklar, yol boyunca sırayla")
def kesisen_yollar(g: YolAra, s=Depends(sim)):
    return s.kesisen_yollar(g.ad)


@router.post("/yol-bolumu", summary="Bir yolun iki kesişim arasındaki bölümü")
def yol_bolumu(g: YolBolumu, s=Depends(sim)):
    return s.yol_bolumu(g.ad, g.bas, g.bit)


@router.post("/yol-bolumu-nokta", summary="Haritada aynı yol üzerinde iki nokta arasındaki bölüm")
def yol_bolumu_nokta(g: NoktaBolumu, s=Depends(sim)):
    return s.yol_bolumu_nokta((g.bas.lat, g.bas.lon), (g.bit.lat, g.bit.lon))


@router.post("/alan-kapat", summary="Bir noktanın çevresindeki tüm yollar (enkaz, kaza)")
def alan_kapat(g: AlanKapat, s=Depends(sim)):
    return s.alan_kapat(g.lat, g.lon, g.yaricap_m)


@router.post("/tahliye", summary="Noktadan en yakın toplanma alanına en iyi rota + 2 alternatif")
def tahliye(g: Tahliye, s=Depends(sim)):
    return s.tahliye(g.lat, g.lon, g.kapali, g.saat)


@router.post("/saatlik", summary="24 saat boyunca ortalama hastane süresi")
def saatlik(g: Senaryo, s=Depends(sim)):
    return s.saatlik(g.kapali)
