# Şehir Dayanıklılık Simülatörü – Backend

Yollar kapandığında hastaneye ve toplanma alanına erişimi hesaplayan FastAPI servisi. Frontend: `sehir-simulator-frontend`, kurulum: `sehir-simulator-infrastructure`.

## Çalıştırma
```bash
pip install -r requirements.txt
python veri_indir.py            # bir kez: OSM verisi (yol ağı, hastaneler, toplanma, mahalle)
python veri_indir.py --bina     # önerilir: nüfusu binalara dağıtır
python kritik.py                # isteğe bağlı: kritik yol analizi
uvicorn api.main:app --host 127.0.0.1 --port 8000
```
Swagger: http://127.0.0.1:8000/docs

Toplanma alanı büyüklükleri arayüzden girilebilir ya da resmî listeden yüklenebilir:
`python toplanma_alan_yukle.py liste.csv` (enlem, boylam, alan sütunları kendiliğinden bulunur).

Canlı trafik (isteğe bağlı): `.env` dosyasına `TOMTOM_API_KEY=...` yazın (developer.tomtom.com, ücretsiz katman). Arayüzde "Şu an (canlı)" seçilince ilçedeki ~40 ana yol noktası ölçülür; sonuç 10 dakika önbellekte tutulur.

## Yapı
- `api/` – FastAPI: `main.py`, `servis.py` (iş mantığı), `semalar.py`, `routers/`
- Kök dizin – hesap modülleri: `erisim`, `bolum` (kısmi kapatma), `nufus`, `trafik`, `kritik`, `tahliye`, `simulasyon`, `toplanma`, `hastane`, `afet`, `yer_oneri`, `rapor`
- `veri/` – indirilen veriler, kayıtlı senaryolar ve analiz çıktıları (git'e girmez, `mahalle_nufus.csv` hariç)
- `analiz/` – duyarlılık analizi ve gerçek sürelerle doğrulama (`analiz/README.md`)
- `tests/` – `python tests/calistir.py`

## Uç noktalar (`/api`)
`bilgi`, `yollar`, `mahalleler`, `senaryo`, `senaryolar` (kaydet/aç/sil), `yol-ara`, `en-yakin-yol`, `kesisen-yollar`, `yol-bolumu`, `yol-bolumu-nokta`, `alan-kapat`, `tahliye`, `saatlik`, `kritik-yollar`, `simulasyon`, `planlama/toplanma-kapasitesi`, `planlama/toplanma-alanlari`, `planlama/hastane-yataklari`, `planlama/hastane-kapasitesi`, `planlama/afet-riskleri`, `planlama/afet`, `planlama/yer-oneri`, `canli-trafik`, `canli-trafik/yenile`, `rapor`, `saglik`
