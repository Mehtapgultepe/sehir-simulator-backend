"""Şehir Dayanıklılık Simülatörü API.

Çalıştırma:  uvicorn api.main:app --reload      Swagger: http://localhost:8000/docs
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from api import bagimlilik
from api.routers import afad, analiz, harita, rapor, senaryolar


@asynccontextmanager
async def omur(app):
    bagimlilik.yukle()  # yol ağı ve veriler bir kez yüklenir
    yield


app = FastAPI(
    title="Şehir Dayanıklılık Simülatörü API",
    description="Yollar kapandığında hastaneye ve toplanma alanına erişimi hesaplayan karar destek API'si "
                "(AFAD ve belediyeler için).",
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

for r in (harita.router, senaryolar.router, analiz.router, afad.router, rapor.router):
    app.include_router(r, prefix="/api")


@app.get("/api/saglik", tags=["Sistem"], summary="Servis ayakta mı, veri yüklendi mi?")
def saglik():
    return {"durum": "ok", **bagimlilik.durum()}
