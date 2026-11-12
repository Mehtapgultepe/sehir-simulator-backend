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

## Yapı
- `api/` – FastAPI: `main.py`, `servis.py` (iş mantığı), `semalar.py`, `routers/`
- Kök dizin – hesap modülleri: `erisim`, `nufus`, `trafik`, `kritik`, `tahliye`, `simulasyon`, `toplanma`, `hastane`, `afet`, `yer_oneri`, `rapor`
- `veri/` – indirilen veriler (git'e girmez, `mahalle_nufus.csv` hariç)
- `tests/` – `python tests/calistir.py`

## Uç noktalar (`/api`)
`bilgi`, `yollar`, `mahalleler`, `senaryo`, `yol-ara`, `en-yakin-yol`, `tahliye`, `saatlik`, `kritik-yollar`, `simulasyon`, `afad/toplanma-kapasitesi`, `afad/hastane-yataklari`, `afad/hastane-kapasitesi`, `afad/afet-riskleri`, `afad/afet`, `afad/yer-oneri`, `rapor`, `saglik`
