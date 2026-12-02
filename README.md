# Şehir Dayanıklılık Simülatörü – Backend

Yollar kapandığında hastaneye ve toplanma alanına erişimi hesaplayan FastAPI servisi. Frontend: `sehir-simulator-frontend`, kurulum: `sehir-simulator-infrastructure`.

## Çalıştırma
```bash
pip install -r requirements.txt
python veri_indir.py            # bir kez: OSM verisi (yol ağı, hastaneler, toplanma, mahalle)
python veri_indir.py --bina     # önerilir: nüfusu binalara dağıtır
python kritik.py                # isteğe bağlı: kritik yol analizi
uvicorn api.main:app --reload
```
Swagger: http://localhost:8000/docs

Canlı trafik (isteğe bağlı): `.env` dosyasına `TOMTOM_API_KEY=...` yazın (developer.tomtom.com, ücretsiz katman). Arayüzde "Şu an (canlı)" seçilince ilçedeki ~40 ana yol noktası ölçülür; sonuç 10 dakika önbellekte tutulur.

## Yapı
- `api/` – FastAPI: `main.py`, `servis.py` (iş mantığı), `semalar.py`, `routers/`
- Kök dizin – hesap modülleri: `erisim`, `nufus`, `trafik`, `kritik`, `tahliye`, `simulasyon`, `toplanma`, `hastane`, `afet`, `yer_oneri`, `rapor`
- `veri/` – indirilen veriler (git'e girmez, `mahalle_nufus.csv` hariç)
- `tests/` – `python tests/calistir.py`

## Uç noktalar (`/api`)
`bilgi`, `yollar`, `mahalleler`, `senaryo`, `yol-ara`, `en-yakin-yol`, `tahliye`, `saatlik`, `kritik-yollar`, `simulasyon`, `planlama/toplanma-kapasitesi`, `planlama/hastane-yataklari`, `planlama/hastane-kapasitesi`, `planlama/afet-riskleri`, `planlama/afet`, `planlama/yer-oneri`, `canli-trafik`, `canli-trafik/yenile`, `rapor`, `saglik`
