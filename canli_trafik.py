"""Canlı trafik: anlık hız verisinden yollara güncel geçiş süreleri (tt_canli).

Kaynak: TomTom Traffic Flow – Flow Segment Data (ücretsiz katman günde ~2.500 istek).
Her yolu ayrı sorgulamak kotayı aşar; bu yüzden ilçeye yayılmış ~40 ana yol noktası
ölçülür ve her yol parçası en yakın ölçüm noktasının yavaşlama oranını alır:

    oran = serbest akış hızı / anlık hız   (1 = boş yol, 5'e kadar sınırlanır)
    tt_canli = travel_time × SERBEST_AKIS_CARPANI × oran

Kaynak "roadClosure" bildirirse o nokta kapalı yol olarak raporlanır.
API anahtarı: ortam değişkeni TOMTOM_API_KEY (backend klasöründeki .env dosyası).
"""

import json
import math
import os
import time
import urllib.parse
import urllib.request

import config

URL = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
ANA_YOLLAR = {"motorway", "trunk", "primary", "secondary"}


def api_anahtari():
    return os.getenv("TOMTOM_API_KEY", "").strip()


def _tipler(veri):
    h = veri.get("highway")
    return {str(t).replace("_link", "") for t in (h if isinstance(h, list) else [h])}


def ornek_noktalar(G, adet=None):
    """İlçeye eşit yayılmış ana yol noktaları: [(lat, lon), ...]."""
    adet = adet or config.CANLI_ORNEK_SAYISI
    adaylar = []
    for u, v, veri in G.edges(data=True):
        if _tipler(veri) & ANA_YOLLAR:
            adaylar.append(((G.nodes[u]["y"] + G.nodes[v]["y"]) / 2, (G.nodes[u]["x"] + G.nodes[v]["x"]) / 2))
    if len(adaylar) < 3 * adet:  # ana yol azsa tüm yollardan seç
        adaylar = [((G.nodes[u]["y"] + G.nodes[v]["y"]) / 2, (G.nodes[u]["x"] + G.nodes[v]["x"]) / 2)
                   for u, v in G.edges()]
    lat0, lat1 = min(a[0] for a in adaylar), max(a[0] for a in adaylar)
    lon0, lon1 = min(a[1] for a in adaylar), max(a[1] for a in adaylar)
    n = max(1, round(math.sqrt(adet)))
    hucre = {}
    for lat, lon in adaylar:
        i = min(n - 1, int((lat - lat0) / ((lat1 - lat0) or 1) * n))
        j = min(n - 1, int((lon - lon0) / ((lon1 - lon0) or 1) * n))
        merkez = (lat0 + (i + 0.5) * (lat1 - lat0) / n, lon0 + (j + 0.5) * (lon1 - lon0) / n)
        uzak = (lat - merkez[0]) ** 2 + (lon - merkez[1]) ** 2
        if (i, j) not in hucre or uzak < hucre[(i, j)][0]:
            hucre[(i, j)] = (uzak, (lat, lon))
    return [p for _, p in sorted(hucre.values())][:adet]


def olcum_al(lat, lon, anahtar, zaman_asimi=8):
    """Tek nokta için kaynağın ham cevabı (flowSegmentData sözlüğü)."""
    adres = URL + "?" + urllib.parse.urlencode({"key": anahtar, "point": f"{lat:.6f},{lon:.6f}", "unit": "kmph"})
    with urllib.request.urlopen(adres, timeout=zaman_asimi) as r:
        return json.loads(r.read().decode("utf-8"))["flowSegmentData"]


def olcumleri_al(G, anahtar=None, getir=None, adet=None):
    """Tüm örnek noktaları ölçer. getir: testler için olcum_al yerine geçen fonksiyon."""
    anahtar = anahtar or api_anahtari()
    getir = getir or (lambda lat, lon: olcum_al(lat, lon, anahtar))
    olcumler, hatalar = [], 0
    for lat, lon in ornek_noktalar(G, adet):
        try:
            d = getir(lat, lon)
        except Exception:  # tek noktanın hatası tüm ölçümü bozmasın
            hatalar += 1
            continue
        anlik, serbest = float(d.get("currentSpeed") or 0), float(d.get("freeFlowSpeed") or 0)
        kapali = bool(d.get("roadClosure"))
        if serbest <= 0:
            hatalar += 1
            continue
        oran = 5.0 if (kapali or anlik <= 0) else min(5.0, max(1.0, serbest / anlik))
        olcumler.append({"konum": [round(lat, 6), round(lon, 6)], "anlik_kmh": round(anlik),
                         "serbest_kmh": round(serbest), "oran": round(oran, 2), "kapali": kapali,
                         "guven": d.get("confidence")})
    return olcumler, hatalar


def canli_agirlik_ekle(G, olcumler, yaricap_m=1000):
    """Her yola tt_canli yazar; ölçümü olmayan bölgeler ilçe medyanını alır. Dönüş: medyan oran."""
    from sklearn.neighbors import BallTree

    if not olcumler:
        raise ValueError("Canlı trafik ölçümü alınamadı.")
    oranlar = sorted(o["oran"] for o in olcumler)
    medyan = oranlar[len(oranlar) // 2]
    agac = BallTree([[math.radians(o["konum"][0]), math.radians(o["konum"][1])] for o in olcumler],
                    metric="haversine")
    kenarlar = list(G.edges(keys=True, data=True))
    noktalar = [[math.radians((G.nodes[u]["y"] + G.nodes[v]["y"]) / 2),
                 math.radians((G.nodes[u]["x"] + G.nodes[v]["x"]) / 2)] for u, v, _, _ in kenarlar]
    uzaklik, sira = agac.query(noktalar, k=1)
    for (u, v, k, veri), m, s in zip(kenarlar, uzaklik[:, 0], sira[:, 0]):
        oran = olcumler[s]["oran"] if m * 6371000 <= yaricap_m else medyan
        veri["tt_canli"] = veri.get("travel_time", 1) * config.SERBEST_AKIS_CARPANI * oran
    return medyan


class CanliTrafik:
    """Önbellekli canlı trafik durumu (kota için en sık CANLI_ONBELLEK_DK dakikada bir yenilenir)."""

    def __init__(self, G, getir=None):
        self.G, self.getir = G, getir
        self.zaman = None
        self.olcumler, self.hatalar, self.medyan = [], 0, None

    def yapilandirildi(self):
        return bool(self.getir or api_anahtari())

    def taze(self):
        return self.zaman is not None and time.time() - self.zaman < config.CANLI_ONBELLEK_DK * 60

    def yenile(self, zorla=False):
        if not self.yapilandirildi():
            raise ValueError("Canlı trafik için API anahtarı tanımlı değil (TOMTOM_API_KEY).")
        if self.taze() and not zorla:
            return False
        olcumler, hatalar = olcumleri_al(self.G, getir=self.getir)
        self.medyan = canli_agirlik_ekle(self.G, olcumler)
        self.olcumler, self.hatalar, self.zaman = olcumler, hatalar, time.time()
        return True

    def durum(self):
        return {
            "yapilandirildi": self.yapilandirildi(),
            "kaynak": "TomTom Traffic Flow",
            "guncelleme": time.strftime("%H:%M", time.localtime(self.zaman)) if self.zaman else None,
            "guncelleme_unix": self.zaman,
            "onbellek_dk": config.CANLI_ONBELLEK_DK,
            "olcum_sayisi": len(self.olcumler),
            "hatali_olcum": self.hatalar,
            "medyan_oran": self.medyan,
            "olcumler": self.olcumler,
        }
