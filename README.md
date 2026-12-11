# Şehir Dayanıklılık Simülatörü – Backend

Yollar kapandığında hastaneye ve toplanma alanına erişimi hesaplayan FastAPI servisi. Frontend: `sehir-simulator-frontend`, kurulum: `sehir-simulator-infrastructure`.

## Çalıştırma
```bash
pip install -r requirements.txt
python veri_indir.py            # bir kez: OSM verisi (yol ağı, hastaneler, toplanma, mahalle)
python veri_indir.py --bina     # önerilir: nüfusu binalara dağıtır
python veri_indir.py --yaya     # önerilir: yaya ağı (merdivenler; vatandaş rotaları ve kırılgan gruplar)
python kritik.py                # isteğe bağlı: kritik yol analizi
uvicorn api.main:app --host 127.0.0.1 --port 8000
```
Swagger: http://127.0.0.1:8000/docs

Toplanma alanı büyüklükleri arayüzden girilebilir ya da resmî listeden yüklenebilir:
`python toplanma_alan_yukle.py liste.csv` (enlem, boylam, alan sütunları kendiliğinden bulunur).

Ek veri ve ayarlar (hepsi isteğe bağlı, yoksa ilgili seçenek arayüzde kapalı görünür):
- Resmî toplanma alanlarını ekleme (OSM'de eksikse): `python toplanma_alan_yukle.py liste.csv --ekle`
- İBB "Deprem Senaryosu Analiz Sonuçları" → `veri/deprem_senaryosu.csv`: afet modelinde mahalle hasarı, hastane talebinde ağır yaralı tahmini
- Başka ilçe: `ILCE_PROFILI=basaksehir` (profil ve nüfus `ilceler/basaksehir/`, veri `veri/basaksehir/`)
- `YONETICI_ANAHTARI`: bildirim onayı, saha yönetimi ve pilot sonuçları yalnız anahtarı bilene açık · `GOREVLI_ANAHTARI`: saha görevlisi sayfası (toplanma alanı ihtiyaçları, arama-kurtarma); yönetim ekranlarını açmaz · `ANTHROPIC_API_KEY`: yönetici özeti yapay zekâyla (sayılar doğrulanır, olmazsa kural tabanlı) · `KVKK_ILETISIM`: vatandaş sayfasındaki aydınlatma metninde gösterilecek e-posta · `VAPID_ILETISIM`: anlık uyarı için push servislerine bildirilen iletişim (`mailto:` ya da `https:`; boşsa `KVKK_ILETISIM`)

Canlı trafik (isteğe bağlı): `.env` dosyasına `TOMTOM_API_KEY=...` yazın (developer.tomtom.com, ücretsiz katman). Arayüzde "Şu an (canlı)" seçilince ilçedeki ~40 ana yol noktası ölçülür; sonuç 10 dakika önbellekte tutulur.

## Yapı
- `api/` – FastAPI: `main.py`, `servis.py` (iş mantığı), `semalar.py`, `routers/`
- Kök dizin – hesap modülleri: `erisim`, `bolum` (kısmi kapatma), `nufus`, `trafik`, `kritik`, `tahliye`, `simulasyon`, `toplanma`, `hastane`, `afet`, `yer_oneri`, `rapor`, `vatandas` (yaya rotaları), `kirilgan` (65+), `hastane_kaybi` (hastane bağımlılığı), `hasar` (İBB deprem senaryosu), `bildirim_kayit`, `ozet_metin`, `geri_bildirim` (anket), `olcum` (pilot ölçümleri), `operasyon` (alan durumu, duyurular, tatbikat), `ihtiyac` (toplanma alanı ihtiyaçları), `arama_kurtarma` (enkaz önceliği), `anlik_uyari` (Web Push; `pywebpush` kurulu değilse kapalı)
- `ilceler/` – ilçe profilleri (Başakşehir)
- `veri/` – indirilen veriler, kayıtlı senaryolar, vatandaş bildirimleri ve analiz çıktıları (git'e girmez; `mahalle_nufus.csv`, `mahalle_yas.csv` hariç)
- `analiz/` – duyarlılık analizi ve gerçek sürelerle doğrulama (`analiz/README.md`)
- `tests/` – `python tests/calistir.py`

## Uç noktalar (`/api`)
`bilgi`, `yollar`, `mahalleler`, `senaryo`, `senaryolar` (kaydet/aç/sil), `yol-ara`, `en-yakin-yol`, `kesisen-yollar`, `yol-bolumu`, `yol-bolumu-nokta`, `alan-kapat`, `tahliye`, `saatlik`, `kritik-yollar`, `simulasyon`, `planlama/toplanma-kapasitesi`, `planlama/toplanma-alanlari`, `planlama/hastane-yataklari`, `planlama/hastane-kapasitesi`, `planlama/afet-riskleri`, `planlama/afet`, `planlama/yer-oneri`, `planlama/kirilgan-gruplar`, `hastane-bagimlilik`, `hastane-erisim-yollari`, `yonetici-ozeti`, `vatandas/rota`, `vatandas/paket`, `bildirimler` (gönder; liste/onay/sil yönetici), `bildirimler/onayli-kapali`, `geri-bildirim`, `pilot-olcumleri`, `toplanma-durum`, `duyurular`, `anlik-uyari/*`, `tatbikat` (`/baslat`, `/bitir`), `ihtiyac`, `arama-kurtarma` (görevli), `canli-trafik`, `canli-trafik/yenile`, `rapor`, `saglik`
