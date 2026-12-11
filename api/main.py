"""Şehir Dayanıklılık Simülatörü API.

Çalıştırma:  uvicorn api.main:app --reload      Swagger: http://localhost:8000/docs
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from api import ortam

ortam.yukle()  # .env, config içe aktarılmadan önce okunmalı (ILCE_PROFILI vb.)

from api import bagimlilik  # noqa: E402
from api.routers import (analiz, bildirimler, canli, harita, pilot, planlama, rapor, saha,  # noqa: E402
                         senaryolar, vatandas)


@asynccontextmanager
async def omur(app):
    bagimlilik.yukle()  # yol ağı ve veriler bir kez yüklenir
    yield
    bagimlilik.kapat()


app = FastAPI(
    title="Şehir Dayanıklılık Simülatörü API",
    description="Yollar kapandığında hastaneye ve toplanma alanına erişimi hesaplayan karar destek API'si "
                "(afet ve acil durum planlaması için).",
    version="1.0.0",
    lifespan=omur,
)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,"
                            "http://127.0.0.1:8080,http://localhost:3000").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (harita.router, senaryolar.router, analiz.router, planlama.router, canli.router, rapor.router,
          vatandas.router, bildirimler.router, pilot.router, saha.router):
    app.include_router(r, prefix="/api")


@app.get("/api/saglik", tags=["Sistem"], summary="Servis ayakta mı, veri yüklendi mi?")
def saglik():
    return {"durum": "ok", **bagimlilik.durum()}


@app.exception_handler(ValueError)
async def deger_hatasi(request: Request, hata: ValueError):
    """Kullanıcıya gösterilecek açıklamalı hatalar (ör. canlı trafik anahtarı yok)."""
    return JSONResponse(status_code=400, content={"detail": str(hata)})


# Tek kapsayıcıda yayın (ör. Hugging Face Spaces): derlenmiş arayüz aynı adresten sunulur.
# Yerelde ve docker compose'da bu değişken yoktur; arayüzü nginx sunar.
_ARAYUZ = os.getenv("ARAYUZ_KLASORU")
if _ARAYUZ and os.path.isdir(_ARAYUZ):
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=_ARAYUZ, html=True), name="arayuz")
