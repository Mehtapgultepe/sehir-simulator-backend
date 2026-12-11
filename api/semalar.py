"""İstek gövdeleri (Swagger'da görünen şemalar)."""

from typing import Annotated, Dict, List, Literal, Optional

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


class YolBolumu(BaseModel):
    ad: str = Field(..., min_length=2, examples=["Bağdat Caddesi"])
    bas: str = Field(..., min_length=1, description="Kesişen sokak adı ya da 'Yolun başı'")
    bit: str = Field(..., min_length=1, description="Kesişen sokak adı ya da 'Yolun sonu'")


class NoktaBolumu(BaseModel):
    bas: Nokta
    bit: Nokta


class AlanKapat(Nokta):
    yaricap_m: float = Field(150, ge=25, le=1500, description="Kapatılacak çevrenin yarıçapı (m)")


class Simulasyon(BaseModel):
    oranlar: List[int] = Field(default=[5, 10, 20, 30], description="Kapalı yol yüzdeleri")
    tekrar: int = Field(10, ge=3, le=50)
    saat: int = Field(8, ge=-1, le=23, description="-1 = canlı trafik")


class HastaneKapasite(Senaryo):
    talep_yuzde: float = Field(0.5, gt=0, le=20, description="Hastaneye ihtiyaç duyan nüfus (%)")
    bos_yuzde: float = Field(30, gt=0, le=100, description="Afet anında boş yatak oranı (%)")
    yataklar: Optional[Dict[int, int]] = Field(None, description="Kavşak → yatak (geçici değişiklik)")
    talep_kaynagi: Literal["oran", "ibb"] = Field("oran", description="oran: nüfus × talep yüzdesi; "
                                                  "ibb: İBB deprem senaryosundaki ağır yaralı tahmini")


class HastaneYatak(BaseModel):
    dugum: int
    ad: str
    yatak: int = Field(..., ge=0)


class Afet(Senaryo):
    siddet: float = Field(1.0, gt=0, le=2, description="0,5 hafif · 1 orta · 1,5 şiddetli")
    tekrar: int = Field(15, ge=3, le=60)
    hasar_kullan: bool = Field(False, description="İBB deprem senaryosundaki mahalle hasar yoğunluğunu kullan")


class YerOneri(Senaryo):
    tur: Literal["acil", "toplanma"] = "acil"
    adet: int = Field(3, ge=1, le=5)


class Rapor(BaseModel):
    ozet: List[List] = Field(default_factory=list, description="[[başlık, değer], ...]")
    sayfalar: Dict[str, List[dict]] = Field(default_factory=dict, description="Sayfa adı → satırlar")
    dosya_adi: str = "planlama_raporu.xlsx"


Profil = Literal["standart", "yasli", "tekerlekli"]


class VatandasRota(Nokta):
    profil: Profil = Field("standart", description="standart · yasli · tekerlekli (merdivensiz)")
    saat: Optional[int] = Field(None, ge=0, le=23, description="Hastane süresi için saat; boşsa varsayılan")
    kapali: Optional[List[int]] = Field(None, description="Boşsa onaylanmış vatandaş bildirimleri kullanılır")


class BildirimGonder(Nokta):
    tur: Literal["yol_kapali", "enkaz", "diger"] = "yol_kapali"
    aciklama: str = Field("", max_length=280)
    foto: Optional[str] = Field(None, max_length=2_200_000, description="data:image/jpeg;base64,... (en fazla 1,5 MB)")
    kuyruktan: bool = Field(False, description="Çevrimdışıyken yazılıp bağlantı gelince gönderildi")
    mahsur: Optional[Literal["evet", "hayir", "bilinmiyor"]] = Field(
        None, description="Enkaz bildiriminde: altında kalan olabilir mi?")


class BildirimDurum(BaseModel):
    durum: Literal["bekliyor", "onaylandi", "reddedildi"]
    karar_notu: str = Field("", max_length=200)


class HastaneErisim(Senaryo):
    hastane: int = Field(..., description="Hastanenin kavşak kimliği (bilgi.hastaneler[].dugum)")
    adet: int = Field(5, ge=1, le=20)


class GeriBildirim(BaseModel):
    puanlar: Dict[Literal["kolay", "guven", "kullanir"], Optional[Annotated[int, Field(ge=1, le=5)]]] = Field(
        default_factory=dict, description="Soru başına 1–5 puan")
    yorum: str = Field("", max_length=500)
    profil: Optional[Literal["standart", "yasli", "tekerlekli"]] = None
    cihaz: Optional[Literal["telefon", "bilgisayar"]] = None
    rota_gosterildi: bool = False


class AlanDurum(BaseModel):
    durum: Literal["acik", "dolu", "kapali"]
    not_: str = Field("", max_length=140, alias="not")

    model_config = {"populate_by_name": True}


class Duyuru(BaseModel):
    metin: str = Field(..., min_length=1, max_length=280)
    seviye: Literal["bilgi", "uyari", "acil"] = "bilgi"
    sure_saat: Optional[float] = Field(None, gt=0, le=720, description="Boşsa süresiz")
    uyari_gonder: bool = Field(False, description="Abone telefonlara anlık uyarı olarak da gönder")


class PushAnahtarlari(BaseModel):
    p256dh: str = Field(..., max_length=200)
    auth: str = Field(..., max_length=100)


class PushAbonelik(BaseModel):
    endpoint: str = Field(..., max_length=1000)
    keys: PushAnahtarlari


class Abonelik(BaseModel):
    abonelik: PushAbonelik
    dil: Literal["tr", "en", "ar"] = "tr"


class AbonelikSil(BaseModel):
    endpoint: str = Field(..., max_length=1000)


class Tatbikat(BaseModel):
    siddet: float = Field(1.0, ge=0.2, le=3.0, description="Afet modelindeki şiddet çarpanı")
    saat: Optional[int] = Field(None, ge=0, le=23)
    dolu_alan: bool = Field(True, description="En yüklü toplanma alanını dolu işaretle")
    duyuru: bool = Field(True, description="Acil tatbikat duyurusu yayınla")
    uyari: bool = Field(True, description="Duyuruyu abone telefonlara anlık uyarı olarak gönder")
    tohum: Optional[int] = Field(None, description="Aynı tatbikatı tekrarlamak için rastgelelik tohumu")


class IhtiyacBildir(BaseModel):
    kisi: int = Field(..., ge=0, le=200000, description="Alandaki kişi sayısı (yaklaşık)")
    kirilgan: Optional[int] = Field(None, ge=0, le=200000, description="Bakıma ihtiyacı olan (yaşlı, engelli, bebek)")
    ihtiyaclar: Dict[Literal["su", "gida", "battaniye", "cadir", "ilac", "bebek", "hijyen", "enerji"],
                     Literal[0, 1, 2]] = Field(default_factory=dict, description="0 yeterli, 1 az, 2 acil")
    not_: str = Field("", max_length=200, alias="not")

    model_config = {"populate_by_name": True}


class AramaKurtarma(BaseModel):
    durum: Literal["yeni", "atandi", "mudahalede", "tamamlandi"]
    ekip: Optional[str] = Field(None, max_length=40)
    not_: str = Field("", max_length=200, alias="not")

    model_config = {"populate_by_name": True}
