# Analizler

Backend klasöründe çalıştırılır; gerçek veri (`python veri_indir.py`) gerekir. Çıktılar `veri/analiz_sonuclari/` klasörüne yazılır.

| Komut | Ne yapar |
| --- | --- |
| `python analiz/duyarlilik.py` | Hastane kapasitesi (talep × boş yatak), afet şiddeti ve 24 saat duyarlılığı: CSV + grafik + `duyarlilik_ozet.txt` |
| `python analiz/dogrulama.py oner` | Her mahalleden en yakın hastaneye rota listesi (`veri/dogrulama_rotalar.csv`) ve Google Haritalar bağlantıları |
| `python analiz/dogrulama.py degerlendir` | Doldurulan gerçek sürelerle saatlik trafik modeli, mesafe tabanlı model ve kuş uçuşu modelin hatası (MAPE, MAE, Wilcoxon) |

Gerçek süreler: her bağlantıda kalkış saatini dosyadaki saate (hafta içi) ayarlayın, Google Haritalar'ın verdiği tipik sürenin ortasını `gercek_dk` sütununa yazın (ör. 12-18 dk → 15) ya da araçla ölçtüğünüz süreyi girin; `kaynak` sütununa nereden aldığınızı not edin.

Docker: `make duyarlilik`, `make dogrulama DOSYA=veri/dogrulama_rotalar.csv`.
