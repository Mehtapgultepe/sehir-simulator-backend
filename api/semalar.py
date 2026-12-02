"""İstek gövdeleri (Swagger'da görünen şemalar)."""

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class Senaryo(BaseModel):
    kapali: List[int] = Field(default_factory=list, description="Kapalı yol parçalarının indeksleri")
    saat: int = Field(8, ge=-1, le=23, description="Günün saati (0–23); -1 = canlı trafik")


class SenaryoKayit(Senaryo):
    ad: str = Field(..., min_length=1, max_length=80, examples=["Bağdat Caddesi kapalı, sabah"])
    aciklama: str = Field("", max_length=300)


class ToplanmaAlan(BaseModel):
    dugum: int
    ad: str = ""
    alan_m2: Optional[float] = Field(None, ge=0, description="Boş bırakılırsa OSM tahmini kullanılır")


class YolAra(BaseModel):
    ad: str = Field(..., min_length=2, examples=["Bağdat Caddesi"])


class Nokta(BaseModel):
    lat: float = Field(..., examples=[40.985])
    lon: float = Field(..., examples=[29.03])


class Tahliye(Senaryo, Nokta):
    pass


class Simulasyon(BaseModel):
    oranlar: List[int] = Field(default=[5, 10, 20, 30], description="Kapalı yol yüzdeleri")
    tekrar: int = Field(10, ge=3, le=50)
    saat: int = Field(8, ge=-1, le=23, description="-1 = canlı trafik")


class HastaneKapasite(Senaryo):
    talep_yuzde: float = Field(0.5, gt=0, le=20, description="Hastaneye ihtiyaç duyan nüfus (%)")
    bos_yuzde: float = Field(30, gt=0, le=100, description="Afet anında boş yatak oranı (%)")
    yataklar: Optional[Dict[int, int]] = Field(None, description="Kavşak → yatak (geçici değişiklik)")


class HastaneYatak(BaseModel):
    dugum: int
    ad: str
    yatak: int = Field(..., ge=0)


class Afet(Senaryo):
    siddet: float = Field(1.0, gt=0, le=2, description="0,5 hafif · 1 orta · 1,5 şiddetli")
    tekrar: int = Field(15, ge=3, le=60)


class YerOneri(Senaryo):
    tur: Literal["acil", "toplanma"] = "acil"
    adet: int = Field(3, ge=1, le=5)


class Rapor(BaseModel):
    ozet: List[List] = Field(default_factory=list, description="[[başlık, değer], ...]")
    sayfalar: Dict[str, List[dict]] = Field(default_factory=dict, description="Sayfa adı → satırlar")
    dosya_adi: str = "planlama_raporu.xlsx"
