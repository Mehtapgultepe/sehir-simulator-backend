"""Proje ayarları.

İlçe seçimi: ILCE_PROFILI ortam değişkeni `ilceler/<profil>/profil.json` dosyasındaki ilçeyi ve
`veri/<profil>/` klasörünü seçer (ör. `ILCE_PROFILI=basaksehir`). Verilmezse Kadıköy ve `veri/`.
ILCE ve VERI_KLASORU ortam değişkenleri bunları ayrıca ezebilir.
"""

import json
import os

_KOK = os.path.dirname(os.path.abspath(__file__))
ILCE_PROFILI = os.getenv("ILCE_PROFILI", "").strip()
PROFIL_KLASORU = os.path.join(_KOK, "ilceler", ILCE_PROFILI) if ILCE_PROFILI else None
_profil = {}
if PROFIL_KLASORU:
    _dosya = os.path.join(PROFIL_KLASORU, "profil.json")
    if not os.path.exists(_dosya):
        raise SystemExit(f"İlçe profili bulunamadı: {_dosya}")
    with open(_dosya, encoding="utf-8") as _f:
        _profil = json.load(_f)

ILCE = os.getenv("ILCE") or _profil.get("ilce", "Kadıköy, İstanbul, Türkiye")
# Arayüzdeki hazır "ana cadde kapanırsa" senaryosu için yol adı (yol ağında yoksa düğme gösterilmez)
ORNEK_YOL = _profil.get("ornek_yol", None if ILCE_PROFILI else "Bağdat Caddesi")

# İlçe sınırının etrafına eklenecek tampon (metre).
# Komşu ilçedeki yakın hastaneleri de hesaba katmak için gerekli.
TAMPON_METRE = 2000

# Sadece araç yolları
AG_TIPI = "drive"

# Kaydedilecek dosyalar
VERI_KLASORU = os.getenv("VERI_KLASORU") or (f"veri/{ILCE_PROFILI}" if ILCE_PROFILI else "veri")
GRAF_DOSYASI = f"{VERI_KLASORU}/yol_agi.graphml"
HASTANE_DOSYASI = f"{VERI_KLASORU}/hastaneler.geojson"
SINIR_DOSYASI = f"{VERI_KLASORU}/ilce_siniri.geojson"
KRITIK_DOSYASI = f"{VERI_KLASORU}/kritik_yollar.json"
TOPLANMA_DOSYASI = f"{VERI_KLASORU}/toplanma_alanlari.geojson"
MAHALLE_DOSYASI = f"{VERI_KLASORU}/mahalleler.geojson"

# Mahalle nüfusları (Mahalle;Toplam). Kadıköy için kaynak: Kadıköy Belediyesi Açık Veri
# Portalı, "2025_Mahalle Nüfuslarının Cinsiyete Göre Dağılımı" (TÜİK ADNKS, CC BY 4.0).
# Başka ilçe seçerseniz bu dosyayı o ilçenin mahalle nüfuslarıyla değiştirin.
NUFUS_DOSYASI = f"{VERI_KLASORU}/mahalle_nufus.csv"

# 65 yaş ve üzeri nüfus (Mahalle;Toplam_65_Yas_ve_Uzeri). Kadıköy için kaynak: Kadıköy Belediyesi
# Açık Veri Portalı, "2024_65 Yaş ve Üzeri Nüfusun Mahalle Dağılımı" (TÜİK, CC BY 4.0).
# Yoksa kırılgan grup analizi yalnız toplam nüfusla yapılır.
YAS_DOSYASI = f"{VERI_KLASORU}/mahalle_yas.csv"

# Yaya yol ağı (python veri_indir.py --yaya): merdivenleri ve yaya yollarını içerir.
# Yoksa vatandaş rotaları araç yol ağı üzerinde iki yönlü yürünerek hesaplanır.
YAYA_GRAF_DOSYASI = f"{VERI_KLASORU}/yaya_agi.graphml"

# Konut binaları (python veri_indir.py --bina). Varsa nüfus binalara göre dağıtılır.
BINA_DOSYASI = f"{VERI_KLASORU}/binalar.csv"
# Kat sayısı OSM'de yazmayan binalar için: bilinen binaların medyanı, o da yoksa bu değer
VARSAYILAN_KAT = 4

# OSM süreleri trafiksiz hız sınırlarına göre hesaplanır.
# Sabit çarpan: kritik.py, senaryo.py ve saat seçilmeyen hesaplar bunu kullanır.
# Arayüzdeki saat kaydırıcısı ise aşağıdaki saatlik trafiği kullanır.
TRAFIK_CARPANI = 2.5

# ---- Saatlik trafik (trafik.py) ----
# İBB "Saatlik Trafik Yoğunluk Veri Seti"nden hazırlanan dosya (python trafik_hazirla.py ...)
TRAFIK_DOSYASI = f"{VERI_KLASORU}/trafik_hucreleri.csv"

# Gece, yollar boşken bile OSM hız sınırlarına göre ne kadar yavaş gidilir
# (kavşak, ışık, park etmiş araç kayıpları). Saatlik süre = OSM süresi × bu × yoğunluk oranı.
SERBEST_AKIS_CARPANI = 1.3

# İBB verisi YOKSA kullanılan saatlik yoğunluk oranları (1 = boş yol). BUNLAR VARSAYIMDIR,
# ölçüm değildir; arayüzde de öyle etiketlenir. İBB verisi hazırlanınca kullanılmaz.
VARSAYIMSAL_SAAT_PROFILI = [
    1.0, 1.0, 1.0, 1.0, 1.0, 1.0,   # 00-05
    1.2, 1.6, 2.2, 1.9, 1.6, 1.6,   # 06-11
    1.6, 1.6, 1.6, 1.7, 1.8, 2.1,   # 12-17
    2.4, 2.0, 1.6, 1.4, 1.2, 1.1,   # 18-23
]
VARSAYILAN_SAAT = 8

# ---- AFAD araçları ----
# Toplanma alanında kişi başına gereken alan (m²). Kaynak: AFAD, Kasım 2020: İstanbul'da
# kişi başına 1,29 m² düştüğü, hedefin "2 metrekarenin üzerine" çıkarmak olduğu açıklandı.
TOPLANMA_M2_KISI = 2.0
YURUME_HIZI_KMH = 4.0  # afet sonrası, kalabalıkta yürüme hızı (varsayım)

# Vatandaş rotası yürüme profilleri (km/sa). Yaşlı: ABD MUTCD (2009, 4E.06) yavaş yayalar için
# 0,9 m/sn (3,3 km/sa) önerir; afet kalabalığı için standart profildeki 4/5 oranıyla düşürülmüştür.
# Tekerlekli sandalye: aynı hız, merdivenli yollar kullanılmaz. Hepsi varsayımdır.
YURUME_PROFILLERI = {
    "standart": {"ad": "Standart", "hiz_kmh": YURUME_HIZI_KMH, "merdiven": True},
    "yasli": {"ad": "Yaşlı / yavaş yürüyen", "hiz_kmh": 2.6, "merdiven": True},
    "tekerlekli": {"ad": "Tekerlekli sandalye / bebek arabası", "hiz_kmh": 2.6, "merdiven": False},
}
# Kapalı araç yolu, yaya ağında bu mesafedeki (m) yaya kenarlarını da kapatır
YAYA_KAPATMA_MESAFESI_M = 12

# ---- Kırılgan gruplar ----
KIRILGAN_YURUME_ESIGI_DK = 10   # yaşlı yürüyüşüyle toplanma alanına bundan uzun süren mahalle öncelikli

# ---- İBB olası deprem senaryosu (mahalle bazında hasar ve yaralı tahmini) ----
# Dosya: İBB Açık Veri Portalı "Deprem Senaryosu Analiz Sonuçları" (CSV). Varsa afet simülasyonu ve
# hastane talebi bu tahminlerle yapılabilir; yoksa yukarıdaki varsayımlar kullanılır.
# İBB dosyası tüm İstanbul'u kapsar (ilçeye göre süzülür): bütün ilçe profilleri aynı dosyayı kullanır
HASAR_DOSYASI = os.getenv("HASAR_DOSYASI") or "veri/deprem_senaryosu.csv"
HASAR_CARPAN_SINIRI = (0.25, 3.0)  # mahalle hasar yoğunluğu / ilçe ortalaması bu aralığa sıkıştırılır

# ---- Vatandaş bildirimleri ----
BILDIRIM_DOSYASI = f"{VERI_KLASORU}/bildirimler.json"
BILDIRIM_FOTO_KLASORU = f"{VERI_KLASORU}/bildirim_foto"
BILDIRIM_FOTO_EN_FAZLA_KB = 1500
BILDIRIM_SINIRI = (10, 600)      # bir adresten en fazla 10 bildirim / 600 sn
# Onay/ret için yönetici anahtarı (YONETICI_ANAHTARI ortam değişkeni). Boşsa korumasız (yerel kullanım).

# ---- Pilot: kullanıcı geri bildirimi, ölçümler, saha yönetimi ----
GERI_BILDIRIM_DOSYASI = f"{VERI_KLASORU}/geri_bildirim.json"
GERI_BILDIRIM_SINIRI = (5, 600)  # bir adresten en fazla 5 anket / 600 sn
OLCUM_DOSYASI = f"{VERI_KLASORU}/pilot_olcumleri.json"
ALAN_DURUM_DOSYASI = f"{VERI_KLASORU}/toplanma_durum.json"
DUYURU_DOSYASI = f"{VERI_KLASORU}/duyurular.json"
# Vatandaş sayfasındaki aydınlatma metninde gösterilecek iletişim adresi (KVKK başvuruları için)
KVKK_ILETISIM = os.getenv("KVKK_ILETISIM", "")
# Telefona anlık uyarı (Web Push): anahtar çifti ilk kullanımda üretilir; VAPID_ILETISIM push servisleri için
# yönetici iletişim adresi (mailto: ya da https:), boşsa KVKK_ILETISIM kullanılır
VAPID_DOSYASI = f"{VERI_KLASORU}/vapid.json"
ABONELIK_DOSYASI = f"{VERI_KLASORU}/abonelikler.json"
VAPID_ILETISIM = os.getenv("VAPID_ILETISIM", "")
# Tatbikat: başlatılınca kapanan yollar, dolu işaretlenen alan ve duyuru burada tutulur (bitirince geri alınır)
TATBIKAT_DOSYASI = f"{VERI_KLASORU}/tatbikat.json"
TATBIKAT_DUYURU_SAAT = 2
# Saha: toplanma alanı ihtiyaçları (alan görevlileri bildirir)
IHTIYAC_DOSYASI = f"{VERI_KLASORU}/ihtiyaclar.json"

# ---- Yönetici özeti ----
# ANTHROPIC_API_KEY varsa özet yapay zekâ ile yazılır; yoksa ya da hata olursa kural tabanlı özet döner.
OZET_MODELI = os.getenv("OZET_MODELI", "claude-haiku-5-5")
OZET_ZAMAN_ASIMI_SN = 30

# Afet sonrası enkaz yüzünden yol kapanma olasılığı (basit risk modeli, varsayım):
# olasılık = yol tipine göre taban risk × (yanındaki en yüksek bina katı / REFERANS_KAT, en çok 1)
#            × afet şiddeti çarpanı
YOL_TABAN_RISKI = {
    "motorway": 0.02, "trunk": 0.03, "primary": 0.08, "secondary": 0.15,
    "tertiary": 0.25, "unclassified": 0.4, "residential": 0.5,
    "living_street": 0.6, "service": 0.5,
}
YOL_TABAN_RISKI_DIGER = 0.4
REFERANS_KAT = 8          # bu kat ve üstü bina, riski tam uygular
ENKAZ_YARICAPI_M = 25     # yola bu mesafedeki binalar etkiler

# Bir kavşağın "etkilendi" sayılması için süresinin en az kaç dakika uzaması gerekir
ETKI_ESIGI_DK = 1

# Harita renk aralıkları (dakika)
SURE_ARALIKLARI = [5, 10, 15]

# ------------------------------------------------------------ hastane kapasitesi
# Yatak sayıları: önce kullanıcının kaydettiği dosya, sonra OSM "beds" etiketi, yoksa varsayım.
HASTANE_KAPASITE_DOSYASI = f"{VERI_KLASORU}/hastane_kapasite.csv"
VARSAYILAN_YATAK = 100          # varsayım: yatak sayısı bilinmeyen hastane
BOS_YATAK_ORANI = 0.30          # varsayım: yatakların ne kadarı afet anında boş
HASTANE_TALEP_ORANI = 0.005     # varsayım: nüfusun ne kadarı hastaneye ihtiyaç duyar (%0,5)

# ------------------------------------------------------------ canlı trafik
# API anahtarı: TOMTOM_API_KEY ortam değişkeni (backend/.env). Ücretsiz katman ~2.500 istek/gün.
CANLI_ORNEK_SAYISI = 40       # ilçede ölçülen ana yol noktası
CANLI_ONBELLEK_DK = 10        # en sık bu kadar dakikada bir yenilenir (kota için)
# ---- Senaryo kayıtları (FR-17) ----
SENARYO_DOSYASI = f"{VERI_KLASORU}/senaryolar.json"

# ---- Toplanma alanı büyüklükleri ----
# Arayüzden girilen ya da resmi listeden yüklenen alan büyüklükleri (m²); OSM tahmininin önüne geçer.
TOPLANMA_ALAN_DOSYASI = f"{VERI_KLASORU}/toplanma_alan.csv"
