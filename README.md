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

## Yapı
- `api/` – FastAPI: `main.py`, `servis.py` (iş mantığı), `semalar.py`, `routers/`
- Kök dizin – hesap modülleri: `erisim`, `nufus`, `trafik`, `kritik`, `tahliye`, `simulasyon`, `toplanma`, `hastane`, `afet`, `yer_oneri`, `rapor`
- `veri/` – indirilen veriler, kayıtlı senaryolar ve analiz çıktıları (git'e girmez, `mahalle_nufus.csv` hariç)
- `analiz/` – duyarlılık analizi ve gerçek sürelerle doğrulama (`analiz/README.md`)
- `tests/` – `python tests/calistir.py`

## Uç noktalar (`/api`)
`bilgi`, `yollar`, `mahalleler`, `senaryo`, `senaryolar` (kaydet/aç/sil), `yol-ara`, `en-yakin-yol`, `tahliye`, `saatlik`, `kritik-yollar`, `simulasyon`, `afad/toplanma-kapasitesi`, `afad/toplanma-alanlari`, `afad/hastane-yataklari`, `afad/hastane-kapasitesi`, `afad/afet-riskleri`, `afad/afet`, `afad/yer-oneri`, `rapor`, `saglik`
