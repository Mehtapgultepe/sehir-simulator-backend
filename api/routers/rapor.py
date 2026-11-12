from urllib.parse import quote

from fastapi import APIRouter, Response

from api.semalar import Rapor
from rapor import excel_raporu

router = APIRouter(tags=["Rapor"])


@router.post("/rapor", summary="Verilen tabloları Excel raporu (.xlsx) olarak döner",
             response_class=Response)
def rapor(g: Rapor):
    veri = excel_raporu([tuple(x[:2]) for x in g.ozet], g.sayfalar)
    return Response(
        veri,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(g.dosya_adi)}"},
    )
