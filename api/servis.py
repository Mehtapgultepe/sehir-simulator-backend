"""Servis katmanı: veriyi bir kez yükler, hesapları önbellekle yapar.

FastAPI'den bağımsızdır; böylece testlerde doğrudan kullanılabilir.
Yol parçası (parça) = bir yolun iki yönü birlikte. Arayüz parçaları indeksleriyle tanır.
"""

import json
import math
import os
import random
import threading
from collections import OrderedDict

import networkx as nx

import anlik_uyari
import arama_kurtarma
import bildirim_kayit
import bolum
import config
import geri_bildirim
import hasar
import ihtiyac
import json_depo
import operasyon
import senaryo_kayit
from afet import afet_simulasyonu, kenar_riskleri
from canli_trafik import CanliTrafik
from hastane_kaybi import bagimlilik_tablosu, erisim_yollari, hizmet_alanlari
from kirilgan import analiz as kirilgan_analizi, yas_tablosu_oku
from ozet_metin import gercekler, ozet_uret
from erisim import (erisim_sureleri, etiketli_dijkstra, hastane_dugumleri, isimle_yol_bul,
                    senaryo_karsilastir, yollari_kapat)
from hastane import (hastane_sureleri, hastane_tablosu, kapasite_analizi as hastane_kapasite_analizi,
                     kapasite_dosyasi_oku, kapasite_dosyasi_yaz)
from nufus import mahalle_etkisi, nufus_etkisi, nufus_yukle
from olcum import Olcumler
from simulasyon import dayaniklilik_egrisi
from tahliye import tahliye_rotalari
from toplanma import (alan_dosyasi_oku, alan_dosyasi_yaz, kapasite_analizi as toplanma_kapasite_analizi,
                      m2_sayisi, toplanma_bilgisi)
from trafik import agirlik_adi, saatlik_sureleri_ekle
from vatandas import (NoktaBulucu, kapali_yaya_kenarlari, mesafe_m, yaya_grafi, yurume_mesafeleri,
                      yurume_rotalari)
from yer_oneri import aday_dugumler, yer_oner


CANLI = -1  # saat yerine: canlı trafik


def temizle(x):
    """JSON'a uygun hale getirir: numpy sayıları, NaN, küme ve demetler."""
    if isinstance(x, dict):
        return {str(k): temizle(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [temizle(v) for v in x]
    if hasattr(x, "item") and not isinstance(x, (str, bytes)):
        try:
            x = x.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    return x


class Onbellek:
    """Basit, iş parçacığı güvenli LRU önbellek."""

    def __init__(self, boyut=48):
        self.boyut, self.veri, self.kilit = boyut, OrderedDict(), threading.Lock()

    def al(self, anahtar, uret):
        with self.kilit:
            if anahtar in self.veri:
                self.veri.move_to_end(anahtar)
                return self.veri[anahtar]
        deger = uret()
        with self.kilit:
            self.veri[anahtar] = deger
            if len(self.veri) > self.boyut:
                self.veri.popitem(last=False)
        return deger


def _ad(veri):
    ad = veri.get("name")
    if isinstance(ad, list):
        return " / ".join(str(a) for a in ad)
    return str(ad) if ad and ad == ad else ""


class Simulator:
    def __init__(self, G=None, hastane_gdf=None, toplanma_gdf=None, kritik=None, nufus=None, canli_getir=None,
                 yaya=None):
        """Parametresiz: veri/ klasöründen yükler. Parametreli: testler için hazır veri (yaya: ayrı yaya ağı)."""
        import osmnx as ox

        self.ox = ox
        if G is None:
            import geopandas as gpd

            G = ox.load_graphml(config.GRAF_DOSYASI)
            hastane_gdf = gpd.read_file(config.HASTANE_DOSYASI)
            if os.path.exists(config.TOPLANMA_DOSYASI):
                toplanma_gdf = gpd.read_file(config.TOPLANMA_DOSYASI)
            if os.path.exists(config.KRITIK_DOSYASI):
                with open(config.KRITIK_DOSYASI, encoding="utf-8") as f:
                    kritik = json.load(f)
            dosyadan = True
        else:
            dosyadan = False
        self.trafik = saatlik_sureleri_ekle(G) if dosyadan else {"kaynak": "test", "profil": [1.0] * 24}
        self.G = G
        self.hastane_gdf = hastane_gdf
        self.h_dugum = hastane_dugumleri(G, hastane_gdf)
        self.once_sabit = erisim_sureleri(G, self.h_dugum, config.TRAFIK_CARPANI)

        # parçalar: iki yön birlikte
        self.parcalar, self.kenar_parca = [], {}
        indeks = {}
        for u, v, k, veri in G.edges(keys=True, data=True):
            anahtar = (min(u, v), max(u, v))
            if anahtar not in indeks:
                indeks[anahtar] = len(self.parcalar)
                self.parcalar.append({"u": u, "v": v, "kenarlar": [], "ad": _ad(veri)})
            p = indeks[anahtar]
            self.parcalar[p]["kenarlar"].append((u, v, k))
            self.kenar_parca[(u, v, k)] = p

        if dosyadan:
            self.nufus, self.nufus_sorun = nufus_yukle(G, self.once_sabit)
        else:
            self.nufus, self.nufus_sorun = nufus, (None if nufus else "test")

        self.toplanma, self.toplanma_bilgi, self.toplanma_alanli = {}, {}, False
        if toplanma_gdf is not None and len(toplanma_gdf):
            self.toplanma_bilgi = toplanma_bilgisi(
                G, toplanma_gdf,
                lambda g: ox.distance.nearest_nodes(G, X=g.geometry.x.tolist(), Y=g.geometry.y.tolist()))
            self.toplanma = {d: b["ad"] for d, b in self.toplanma_bilgi.items()}
        self._toplanma_osm = {d: b["alan_m2"] for d, b in self.toplanma_bilgi.items()}
        self._alanlari_uygula()

        self.kritik = kritik
        self._dosyadan = dosyadan
        self._yaya_girdi = yaya
        self._yaya = None
        self._yaya_kilit = threading.Lock()
        self._yaya_kapali = Onbellek(16)
        self._etiket = Onbellek(8)
        self._bagimlilik = Onbellek(8)
        self._hasar = None
        self._sinir = bildirim_kayit.HizSiniri(*config.BILDIRIM_SINIRI)
        self._anket_siniri = bildirim_kayit.HizSiniri(*config.GERI_BILDIRIM_SINIRI)
        self.olcum = Olcumler(config.OLCUM_DOSYASI)
        self._nufus_bulucu = None  # arama-kurtarma: bildirim çevresindeki nüfus
        self._sure = Onbellek(48)
        self._hsure = Onbellek(8)
        self.canli = CanliTrafik(G, getir=canli_getir)
        self._risk = None
        self._yollar_json = None
        self._orta = None

    # ------------------------------------------------------------------ yardımcılar

    def nokta(self, d):
        n = self.G.nodes[d]
        return [round(n["y"], 6), round(n["x"], 6)]

    def anahtar(self, kapali):
        return tuple(sorted({int(p) for p in kapali if 0 <= int(p) < len(self.parcalar)}))

    def kapali_graf(self, anahtar):
        if not anahtar:
            return self.G
        kenarlar = [k for p in anahtar for k in self.parcalar[p]["kenarlar"]]
        return yollari_kapat(self.G, kenarlar)

    def agirlik(self, saat):
        """Kenar süresi alanı: saat 0–23 → tt_<saat>, CANLI (-1) → tt_canli (gerekirse yenilenir)."""
        if saat == CANLI:
            self.canli.yenile()
            return "tt_canli"
        return agirlik_adi(saat)

    def _surum(self, saat):
        return (saat, self.canli.zaman) if saat == CANLI else saat

    def sureler(self, anahtar, saat):
        w = self.agirlik(saat)
        return self._sure.al((anahtar, self._surum(saat)), lambda: erisim_sureleri(
            self.kapali_graf(anahtar), self.h_dugum, 1.0, w))

    def _alanlari_uygula(self):
        """Toplanma alanı büyüklüğü: önce kayıtlı değer, yoksa OSM tahmini."""
        kayitli = alan_dosyasi_oku()
        adla = {}
        for r in kayitli.values():
            adla.setdefault(r["ad"], []).append(r)
        for d, b in self.toplanma_bilgi.items():
            r = kayitli.get(d)
            if r is None and len(adla.get(b["ad"], [])) == 1:
                r = adla[b["ad"]][0]  # veri yeniden indirildiyse kavşak değişmiş olabilir: adla eşleştir
            if r is not None:
                b["alan_m2"], b["alan_kaynak"] = r["alan_m2"], "kayıtlı"
            else:
                osm = self._toplanma_osm.get(d)
                b["alan_m2"], b["alan_kaynak"] = osm, ("OSM" if osm else "bilinmiyor")
        self.toplanma_alanli = any(b["alan_m2"] for b in self.toplanma_bilgi.values())

    def agirliklar(self):
        return self.nufus["dugum_nufus"] if self.nufus else {d: 1.0 for d in self.once_sabit}

    # ------------------------------------------------------------------ bilgi / harita

    def bilgi(self):
        xs = [d["x"] for _, d in self.G.nodes(data=True)]
        ys = [d["y"] for _, d in self.G.nodes(data=True)]
        n = self.nufus
        return temizle({
            "ilce": config.ILCE,
            "ornek_yol": config.ORNEK_YOL if any(p["ad"] == config.ORNEK_YOL for p in self.parcalar) else None,
            "merkez": [sum(ys) / len(ys), sum(xs) / len(xs)],
            "parca_sayisi": len(self.parcalar),
            "varsayilan_saat": config.VARSAYILAN_SAAT,
            "sure_araliklari": config.SURE_ARALIKLARI,
            "trafik": {"kaynak": self.trafik["kaynak"], "profil": self.trafik["profil"]},
            "hastaneler": [{"dugum": d, "ad": ad, "konum": self.nokta(d)} for d, ad in self.h_dugum.items()],
            "toplanma": [{"dugum": d, "ad": b["ad"], "alan_m2": b.get("alan_m2"), "konum": self.nokta(d)}
                         for d, b in self.toplanma_bilgi.items()],
            "toplanma_alanli": self.toplanma_alanli,
            "nufus": ({"var": True, "yontem": n["yontem"], "toplam": n["toplam_nufus"],
                       "mahalle_sayisi": len(n["mahalle_bilgi"]), "eslesmeyen": n["eslesmeyen"]}
                      if n else {"var": False, "sorun": self.nufus_sorun}),
            "kritik_var": self.kritik is not None,
            "canli_yapilandirildi": self.canli.yapilandirildi(),
            "bina_var": os.path.exists(config.BINA_DOSYASI),
            "yas_var": os.path.exists(config.YAS_DOSYASI),
            "yaya_agi_var": os.path.exists(config.YAYA_GRAF_DOSYASI) if self._dosyadan else self._yaya_girdi is not None,
            "hasar": self.hasar_ozeti(),
            "yonetici_korumali": bool(os.getenv("YONETICI_ANAHTARI")),
            "tatbikat": operasyon.tatbikat_durumu()["aktif"],
            "anlik_uyari": anlik_uyari.acik_mi(),
            "yapay_zeka_ozeti": bool(os.getenv("ANTHROPIC_API_KEY")),
            "yurume_profilleri": {k: {"ad": v["ad"], "hiz_kmh": v["hiz_kmh"]} for k, v in config.YURUME_PROFILLERI.items()},
        })

    def yollar_geojson(self):
        """Tüm yol parçaları (bir kez üretilip saklanır)."""
        if self._yollar_json is None:
            G, ozellikler = self.G, []
            for i, p in enumerate(self.parcalar):
                u, v, k = p["kenarlar"][0]
                geo = G[u][v][k].get("geometry")
                if geo is not None:
                    koord = list(geo.simplify(0.00003).coords)
                else:
                    koord = [(G.nodes[u]["x"], G.nodes[u]["y"]), (G.nodes[v]["x"], G.nodes[v]["y"])]
                ozellikler.append({
                    "type": "Feature",
                    "geometry": {"type": "LineString",
                                 "coordinates": [[round(x, 5), round(y, 5)] for x, y in koord]},
                    "properties": {"i": i, "ad": p["ad"]},
                })
            self._yollar_json = json.dumps({"type": "FeatureCollection", "features": ozellikler},
                                           ensure_ascii=False, separators=(",", ":"))
        return self._yollar_json

    def mahalleler_geojson(self):
        if not self.nufus:
            return json.dumps({"type": "FeatureCollection", "features": []})
        m = self.nufus["mahalleler"]
        return m[["ad", "geometry"]].to_json()

    def yol_ara(self, ad):
        return sorted({self.kenar_parca[e] for e in isimle_yol_bul(self.G, ad)})

    def en_yakin_parca(self, lat, lon):
        u, v, k = self.ox.distance.nearest_edges(self.G, X=lon, Y=lat)
        return self.kenar_parca[(int(u), int(v), int(k))]

    # ------------------------------------------------------------------ kısmi kapatma

    def _ortalar(self):
        if self._orta is None:
            self._orta = [bolum.parca_ortasi(self.G, p) for p in self.parcalar]
        return self._orta

    def _ana_parcalar(self, ad):
        ana = self.yol_ara(ad)
        if not ana:
            raise ValueError(f"“{ad}” adında yol bulunamadı.")
        return ana

    def kesisen_yollar(self, ad):
        """Yolu kesen sokaklar, yol boyunca sırayla (bölüm seçimi için)."""
        ana = self._ana_parcalar(ad)
        satirlar = bolum.kesisenler(self.G, self.parcalar, ana)
        return {"ad": ad, "parca_sayisi": len(ana),
                "kesisenler": [{"ad": s["ad"], "konum_m": s["konum_m"]} for s in satirlar]}

    def yol_bolumu(self, ad, bas, bit):
        """`ad` yolunun `bas` ile `bit` kesişimleri (sokak adı) arasındaki parçaları."""
        if bas == bit:
            raise ValueError("Başlangıç ve bitiş aynı; iki farklı kesişim seçin.")
        ana = self._ana_parcalar(ad)
        satirlar = {s["ad"]: s["dugumler"] for s in bolum.kesisenler(self.G, self.parcalar, ana)}
        for s in (bas, bit):
            if s not in satirlar:
                raise ValueError(f"“{s}”, {ad} ile kesişmiyor.")
        r = bolum.bolum(self.G, self.parcalar, ana, satirlar[bas], satirlar[bit], self._ortalar())
        return {"ad": ad, "bas": bas, "bit": bit, "toplam_parca": len(ana), **r}

    def yol_bolumu_nokta(self, bas, bit):
        """Haritada aynı yol üzerinde tıklanan iki nokta arasındaki bölüm."""
        p0, p1 = self.en_yakin_parca(*bas), self.en_yakin_parca(*bit)
        ad = self.parcalar[p0]["ad"]
        if not ad:
            raise ValueError("Bu yolun adı yok; parçalarını tek tek tıklayarak kapatın.")
        if self.parcalar[p1]["ad"] != ad:
            diger = self.parcalar[p1]["ad"] or "adsız bir yol"
            raise ValueError(f"İkinci nokta {ad} üzerinde değil ({diger}). Aynı yol üzerinde bir noktaya tıklayın.")
        ana = [i for i, p in enumerate(self.parcalar) if p["ad"] == ad]
        uc = lambda p: (self.parcalar[p]["u"], self.parcalar[p]["v"])  # noqa: E731
        r = bolum.bolum(self.G, self.parcalar, ana, uc(p0), uc(p1), self._ortalar(),
                        dahil=sorted({p0, p1}))
        return {"ad": ad, "toplam_parca": len(ana), **r}

    def alan_kapat(self, lat, lon, yaricap_m):
        """Bir noktanın çevresindeki tüm yol parçaları (enkaz, kaza, çökme)."""
        parcalar = bolum.alan(self._ortalar(), lat, lon, yaricap_m)
        if not parcalar:
            raise ValueError(f"{int(yaricap_m)} m içinde yol yok; yarıçapı büyütün.")
        adlar = sorted({self.parcalar[p]["ad"] for p in parcalar if self.parcalar[p]["ad"]})
        return {"parcalar": parcalar, "yaricap_m": yaricap_m, "yollar": adlar}

    # ------------------------------------------------------------------ senaryo

    def senaryo(self, kapali, saat):
        anahtar = self.anahtar(kapali)
        once, sonra = self.sureler((), saat), self.sureler(anahtar, saat)
        s = senaryo_karsilastir(once, sonra, esik_dakika=config.ETKI_ESIGI_DK)
        ozet = {k: v for k, v in s.items() if not isinstance(v, (dict, set, list))}
        mahalleler = []
        if self.nufus:
            ozet["nufus"] = nufus_etkisi(once, sonra, self.nufus["dugum_nufus"], config.ETKI_ESIGI_DK)
            mahalleler = mahalle_etkisi(once, sonra, self.nufus["paylar"], self.nufus["mahalle_bilgi"],
                                        config.ETKI_ESIGI_DK)
        parca_sure = []
        for p in self.parcalar:
            a, b = sonra.get(p["u"]), sonra.get(p["v"])
            t = min(x for x in (a, b) if x is not None) if (a is not None or b is not None) else None
            parca_sure.append(None if t is None else round(t, 1))
        return temizle({"saat": saat, "kapali": anahtar, "ozet": ozet, "mahalleler": mahalleler,
                        "parca_sure": parca_sure})

    def saatlik(self, kapali):
        anahtar = self.anahtar(kapali)

        def ortalama(sureler):
            if self.nufus:
                w = {d: k for d, k in self.nufus["dugum_nufus"].items() if d in sureler}
                return sum(k * sureler[d] for d, k in w.items()) / max(sum(w.values()), 1)
            return sum(sureler.values()) / max(len(sureler), 1)

        satirlar = []
        for h in range(24):
            r = {"saat": h, "normal_dk": round(ortalama(self.sureler((), h)), 2)}
            if anahtar:
                r["senaryo_dk"] = round(ortalama(self.sureler(anahtar, h)), 2)
            satirlar.append(r)
        return satirlar

    # ------------------------------------------------------------------ canlı trafik

    def canli_durum(self):
        d = self.canli.durum()
        for o in d["olcumler"]:
            if o["kapali"]:
                o["parca"] = self.en_yakin_parca(*o["konum"])
        return temizle(d)

    def canli_yenile(self):
        self.canli.yenile(zorla=True)
        return self.canli_durum()
    # ------------------------------------------------------------------ senaryo kayıtları (FR-17)

    def senaryo_kaydet(self, ad, kapali, saat, aciklama=""):
        anahtar = self.anahtar(kapali)
        o = self.senaryo(anahtar, saat)["ozet"]
        nf = o.get("nufus") or {}
        kayit = {
            "ad": ad, "aciklama": aciklama, "saat": int(saat), "ilce": config.ILCE,
            "kapali": list(anahtar),
            "uclar": [[self.parcalar[p]["u"], self.parcalar[p]["v"]] for p in anahtar],
            "yollar": sorted({self.parcalar[p]["ad"] for p in anahtar if self.parcalar[p]["ad"]}),
            "ozet": {"ort_sure_dk": nf.get("ort_sure_sonra_dk", o.get("ortalama_sure_sonra_dk")),
                     "kopan_nufus": nf.get("kopan_nufus"), "uzayan_nufus": nf.get("uzayan_nufus"),
                     "kisi_dakika_kaybi": nf.get("kisi_dakika_kaybi"),
                     "kopan_kavsak": o.get("hastaneden_kopan_kavsak")},
        }
        return temizle(senaryo_kayit.kaydet(kayit))

    def senaryolar(self):
        return temizle(senaryo_kayit.listele())

    def senaryo_ac(self, kimlik):
        """Kaydı döner; kapalı yollar bugünkü yol ağının parça indekslerine çevrilir."""
        k = senaryo_kayit.getir(kimlik)
        if k is None:
            return None
        if not k.get("uclar"):  # yalnız indeksle kaydedilmiş eski kayıt
            return temizle({**k, "kapali": list(self.anahtar(k.get("kapali", []))), "bulunamayan": 0})
        indeks = {(min(p["u"], p["v"]), max(p["u"], p["v"])): i for i, p in enumerate(self.parcalar)}
        kapali, bulunamayan = set(), 0
        for u, v in k["uclar"]:
            i = indeks.get((min(u, v), max(u, v)))
            if i is None:
                bulunamayan += 1
            else:
                kapali.add(i)
        return temizle({**k, "kapali": sorted(kapali), "bulunamayan": bulunamayan})

    def senaryo_sil(self, kimlik):
        return senaryo_kayit.sil(kimlik)

    # ------------------------------------------------------------------ tahliye

    def tahliye(self, lat, lon, kapali, saat):
        if not self.toplanma:
            return {"rotalar": [], "sorun": "Toplanma alanı verisi yok."}
        bas = int(self.ox.distance.nearest_nodes(self.G, X=lon, Y=lat))
        rotalar = tahliye_rotalari(self.kapali_graf(self.anahtar(kapali)), bas, self.toplanma,
                                   rota_sayisi=3, agirlik=self.agirlik(saat))
        return temizle({
            "baslangic": self.nokta(bas),
            "rotalar": [{"hedef": r["hedef"], "dakika": r["dakika"],
                         "koordinatlar": [self.nokta(d) for d in r["dugumler"]]} for r in rotalar],
        })

    # ------------------------------------------------------------------ analizler

    def kritik_yollar(self, adet=10):
        if self.kritik is None:
            return {"var": False, "yollar": []}
        satirlar = []
        for s in self.kritik[:adet]:
            parca = self.yol_ara(s["yol"])
            satirlar.append({**{k: v for k, v in s.items() if k != "parca_sayisi"}, "parcalar": parca})
        return temizle({"var": True, "nufuslu": "kisi_dakika_kaybi" in self.kritik[0],
                        "trafik_carpani": config.TRAFIK_CARPANI, "yollar": satirlar})

    def simulasyon(self, oranlar, tekrar, saat):
        eg = dayaniklilik_egrisi(
            self.G, self.h_dugum, self.sureler((), saat), oranlar=[o / 100 for o in sorted(oranlar)],
            tekrar=tekrar, dugum_nufus=self.nufus["dugum_nufus"] if self.nufus else None,
            agirlik=self.agirlik(saat))
        return temizle(eg)

    # ------------------------------------------------------------------ planlama: toplanma

    def toplanma_kapasitesi(self, kapali):
        if not self.toplanma_bilgi:
            return {"var": False}
        sonuc = toplanma_kapasite_analizi(
            self.kapali_graf(self.anahtar(kapali)), self.toplanma_bilgi, self.agirliklar(),
            self.nufus["paylar"] if self.nufus else None, self.nufus["mahalle_bilgi"] if self.nufus else None)
        for r in sonuc["alanlar"]:
            r["konum"] = self.nokta(r["dugum"])
        return temizle({"var": True, "alan_bilgisi_var": self.toplanma_alanli,
                        "m2_kisi": config.TOPLANMA_M2_KISI, **sonuc})

    def toplanma_alanlari(self):
        return temizle([{"dugum": d, "ad": b["ad"], "alan_m2": round(b["alan_m2"]) if b["alan_m2"] else None,
                         "kaynak": b.get("alan_kaynak", "bilinmiyor")} for d, b in self.toplanma_bilgi.items()])

    def toplanma_alanlari_kaydet(self, satirlar):
        """Yalnız kullanıcının değiştirdiği (OSM'den farklı) büyüklükler kaydedilir; boş bırakılan OSM'ye döner."""
        yaz = []
        for s in satirlar:
            d, a = int(s["dugum"]), m2_sayisi(s.get("alan_m2"))
            if d not in self.toplanma_bilgi or not a:
                continue
            osm = self._toplanma_osm.get(d)
            if osm and abs(a - osm) < 0.5:
                continue
            yaz.append({"dugum": d, "ad": self.toplanma_bilgi[d]["ad"], "alan_m2": a})
        alan_dosyasi_yaz(yaz)
        self._alanlari_uygula()
        return self.toplanma_alanlari()

    # ------------------------------------------------------------------ planlama: hastane

    def hastane_bilgisi(self):
        dugumler = self.ox.distance.nearest_nodes(
            self.G, X=self.hastane_gdf.geometry.x.tolist(), Y=self.hastane_gdf.geometry.y.tolist())
        tablo = hastane_tablosu(self.hastane_gdf, dugumler, kapasite_dosyasi_oku())
        for d, ad in self.h_dugum.items():
            tablo.setdefault(d, {"ad": ad, "yatak": config.VARSAYILAN_YATAK, "kaynak": "varsayım"})
        return tablo

    def hastane_yataklari(self):
        return temizle([{"dugum": d, **b} for d, b in self.hastane_bilgisi().items()])

    def hastane_yataklari_kaydet(self, satirlar):
        kapasite_dosyasi_yaz([{"Hastane": s["ad"], "Yatak": s["yatak"]} for s in satirlar])
        return self.hastane_yataklari()

    def hastane_kapasitesi(self, kapali, saat, talep_yuzde, bos_yuzde, yataklar=None, talep_kaynagi="oran"):
        if not self.nufus:
            return {"var": False, "sorun": "Nüfus verisi gerekiyor."}
        talep = None
        if talep_kaynagi == "ibb":
            h = self.hasar_verisi()
            if not h or not h["ozet"]["yarali_var"]:
                raise ValueError("İBB deprem senaryosunda mahalle ağır yaralı tahmini bulunamadı.")
            talep = h["yarali_talep"]
        bilgi = self.hastane_bilgisi()
        for d, y in (yataklar or {}).items():
            if int(d) in bilgi:
                bilgi[int(d)] = {**bilgi[int(d)], "yatak": int(y)}
        anahtar = self.anahtar(kapali)
        w = self.agirlik(saat)
        sureler = self._hsure.al((anahtar, self._surum(saat)), lambda: hastane_sureleri(
            self.kapali_graf(anahtar), list(self.h_dugum), w))
        sonuc = hastane_kapasite_analizi(sureler, bilgi, self.nufus["dugum_nufus"], talep_yuzde / 100,
                                         bos_yuzde / 100, self.nufus["paylar"], self.nufus["mahalle_bilgi"],
                                         talep=talep)
        for r in sonuc["hastaneler"]:
            r["konum"] = self.nokta(r["dugum"])
        return temizle({"var": True, "talep_yuzde": talep_yuzde, "bos_yuzde": bos_yuzde,
                        "talep_kaynagi": ("İBB ağır yaralı tahmini" if talep is not None
                                          else "Nüfus oranı (varsayım)"),
                        **sonuc})

    # ------------------------------------------------------------------ planlama: afet

    def riskler(self):
        if self._risk is None:
            import pandas as pd
            binalar = pd.read_csv(config.BINA_DOSYASI) if os.path.exists(config.BINA_DOSYASI) else None
            self._risk = (kenar_riskleri(self.G, binalar), binalar is not None)
        return self._risk

    def risk_siniflari(self):
        riskler, bina_var = self.riskler()
        siniflar = {}
        for p in riskler:
            if p["risk"] >= 0.15:
                siniflar[self.kenar_parca[p["kenarlar"][0]]] = "yüksek" if p["risk"] >= 0.3 else "orta"
        return temizle({"bina_var": bina_var, "siniflar": siniflar})

    def afet(self, kapali, saat, siddet, tekrar, hasar_kullan=False):
        riskler, bina_var = self.riskler()
        n = self.nufus
        h = self.hasar_verisi() if hasar_kullan else None
        if hasar_kullan and not h:
            raise ValueError("İBB deprem senaryosu dosyası yok ya da mahalleler eşleşmedi "
                             f"(`{config.HASAR_DOSYASI}`).")
        if h:
            riskler = [{**p, "risk": min(0.95, p["risk"] * h["dugum_carpan"].get(p["kenarlar"][0][0], 1.0))}
                       for p in riskler]
        sonuc = afet_simulasyonu(
            self.kapali_graf(self.anahtar(kapali)), self.h_dugum, riskler, siddet=siddet, tekrar=tekrar,
            agirlik=self.agirlik(saat), dugum_nufus=n["dugum_nufus"] if n else None,
            paylar=n["paylar"] if n else None, mahalle_bilgi=n["mahalle_bilgi"] if n else None)
        sonuc.pop("kapanma_sikligi", None)
        return temizle({"bina_var": bina_var, "siddet": siddet, "saat": saat,
                        "hasar_kaynagi": hasar.kaynak_metni() if h else None, **sonuc})

    # ------------------------------------------------------------------ planlama: yer önerisi

    def yer_oneri(self, kapali, saat, tur, adet):
        anahtar = self.anahtar(kapali)
        Gk, agirlik = self.kapali_graf(anahtar), self.agirliklar()
        adaylar = aday_dugumler(self.G, agirlik)
        if tur == "acil":
            mevcut = dict(self.sureler(anahtar, saat))
            kesme = max(mevcut.values()) * 60
            ters, w = Gk.reverse(copy=False), self.agirlik(saat)

            def mesafe(c):
                return {d: s / 60 for d, s in nx.single_source_dijkstra_path_length(
                    ters, c, cutoff=kesme, weight=w).items()}
        else:
            if not self.toplanma_bilgi:
                return {"oneriler": [], "sorun": "Toplanma alanı verisi yok."}
            m_dk = config.YURUME_HIZI_KMH * 1000 / 60
            mes, _ = etiketli_dijkstra(Gk, list(self.toplanma_bilgi), "length", "yonsuz")
            mevcut = {d: v / m_dk for d, v in mes.items()}
            kesme_m = max(mes.values())

            def mesafe(c):
                return {d: v / m_dk for d, v in etiketli_dijkstra(Gk, [c], "length", "yonsuz", kesme=kesme_m)[0].items()}

        liste = yer_oner(mevcut, agirlik, adaylar, mesafe, adet=adet)
        for r in liste:
            r["konum"] = self.nokta(r["dugum"])
            pay = self.nufus["paylar"].get(r["dugum"]) if self.nufus else None
            m = max(pay, key=pay.get) if pay else None
            r["mahalle"] = self.nufus["mahalle_bilgi"][m][0] if m in (self.nufus or {}).get("mahalle_bilgi", {}) else None
        return temizle({"tur": tur, "oneriler": liste})

    # ------------------------------------------------------------------ İBB deprem senaryosu (hasar, yaralı)

    def hasar_verisi(self):
        """Dosya değişmedikçe bir kez okunur. Yoksa ya da eşleşmezse None."""
        if not self.nufus or not os.path.exists(config.HASAR_DOSYASI):
            return None
        damga = os.path.getmtime(config.HASAR_DOSYASI)
        if self._hasar is None or self._hasar[0] != damga:
            tablo = hasar.hasar_tablosu_oku(config.HASAR_DOSYASI, hasar.ilce_adi())
            eslesen, eslesmeyen = hasar.mahalle_esle(tablo, self.nufus["mahalle_bilgi"])
            veri = None
            if eslesen:
                carpan = hasar.mahalle_carpanlari(eslesen, self.nufus["mahalle_bilgi"])
                veri = {"ozet": hasar.ozet(eslesen, eslesmeyen), "mahalle_carpan": carpan,
                        "dugum_carpan": hasar.dugum_carpanlari(self.nufus["paylar"], carpan),
                        "yarali_talep": hasar.yarali_talebi(self.nufus["paylar"], eslesen,
                                                            self.nufus["mahalle_bilgi"])}
            self._hasar = (damga, veri)
        return self._hasar[1]

    def hasar_ozeti(self):
        try:
            h = self.hasar_verisi()
        except ValueError as e:
            return {"var": False, "sorun": str(e)}
        if not h:
            return {"var": False, "dosya": config.HASAR_DOSYASI}
        return {"var": True, "kaynak": hasar.kaynak_metni(), **h["ozet"]}

    # ------------------------------------------------------------------ yaya ağı

    def yaya(self):
        """Yaya ağı, en yakın düğüm bulucu ve toplanma alanlarının yaya düğümleri (bir kez kurulur)."""
        if self._yaya is None:
            with self._yaya_kilit:
                if self._yaya is None:
                    G_yaya = self._yaya_girdi
                    if self._dosyadan and os.path.exists(config.YAYA_GRAF_DOSYASI):
                        G_yaya = self.ox.load_graphml(config.YAYA_GRAF_DOSYASI)
                    Y = yaya_grafi(G_arac=self.G, G_yaya=G_yaya)
                    bulucu = NoktaBulucu(Y)
                    hedef, hedef_arac = {}, {}
                    for d, b in self.toplanma_bilgi.items():
                        n = d if not Y.graph["ayri_ag"] else bulucu.en_yakin(*self.nokta(d))[0]
                        hedef[n] = b["ad"] if n not in hedef else f"{hedef[n]} / {b['ad']}"
                        hedef_arac[n] = d
                    self._yaya = {"Y": Y, "bulucu": bulucu, "hedef": hedef, "hedef_arac": hedef_arac,
                                  "arac_yaya": {}}
        return self._yaya

    def _arac_yaya(self, dugumler):
        """Araç ağı kavşağı → (yaya düğümü, aradaki mesafe m)."""
        ya = self.yaya()
        if not ya["Y"].graph["ayri_ag"]:
            return {d: (d, 0.0) for d in dugumler if d in ya["Y"]}
        es = ya["arac_yaya"]
        for d in dugumler:
            if d not in es:
                es[d] = ya["bulucu"].en_yakin(self.G.nodes[d]["y"], self.G.nodes[d]["x"])
        return {d: es[d] for d in dugumler}

    def kapali_yaya(self, anahtar):
        ya = self.yaya()
        return self._yaya_kapali.al(anahtar, lambda: kapali_yaya_kenarlari(
            ya["Y"], [k for p in anahtar for k in self.parcalar[p]["kenarlar"]], self.G,
            config.YAYA_KAPATMA_MESAFESI_M))

    def hastane_etiketleri(self, anahtar, saat):
        """({kavsak: dk}, {kavsak: en yakın hastane}) önbellekli."""
        w = self.agirlik(saat)
        return self._etiket.al((anahtar, self._surum(saat)),
                               lambda: hizmet_alanlari(self.kapali_graf(anahtar), self.h_dugum, w))

    # ------------------------------------------------------------------ vatandaş

    def _profil(self, profil):
        p = config.YURUME_PROFILLERI.get(profil)
        if p is None:
            raise ValueError(f"Geçersiz yürüme profili: {profil}")
        return p

    def vatandas_rota(self, lat, lon, profil="standart", saat=None, kapali=None):
        """Bir noktadan en yakın toplanma alanlarına yürüyüş rotaları ve en yakın hastane.

        kapali verilmezse onaylanmış vatandaş bildirimlerindeki kapalı yollar kullanılır.
        """
        p = self._profil(profil)
        saat = config.VARSAYILAN_SAAT if saat is None else saat
        anahtar = self.anahtar(self.isletme_kapali() if kapali is None else kapali)
        ya = self.yaya()
        Y = ya["Y"]
        bas, uzak = ya["bulucu"].en_yakin(lat, lon)
        if uzak > 800:
            raise ValueError("Bu konum ilçenin yol ağının dışında. Haritada ilçe içinde bir nokta seçin.")
        hiz = p["hiz_kmh"] * 1000 / 60
        disari = operasyon.kullanilamaz(operasyon.alan_durumlari())  # dolu / kapalı işaretli alanlar
        hedefler = {n: ad for n, ad in ya["hedef"].items() if ya["hedef_arac"][n] not in disari}
        rotalar = yurume_rotalari(Y, bas, hedefler, self.kapali_yaya(anahtar), p["merdiven"], p["hiz_kmh"],
                                  baslangic_m=uzak)
        cikti = []
        for r in rotalar:
            d = ya["hedef_arac"][r["hedef_dugum"]]
            alan = self.toplanma_bilgi[d].get("alan_m2")
            mesafe = r["mesafe_m"] + uzak
            cikti.append({
                "hedef": r["hedef"], "mesafe_m": round(mesafe), "dakika": round(mesafe / hiz, 1),
                "merdiven": r["merdiven"], "alan_m2": round(alan) if alan else None,
                "kapasite_kisi": round(alan / config.TOPLANMA_M2_KISI) if alan else None,
                "hedef_konum": self.nokta(d), "koordinatlar": [[round(lat, 6), round(lon, 6)]] + r["koordinatlar"],
                "tarif": r["tarif"],
            })
        d_arac = int(self.ox.distance.nearest_nodes(self.G, X=lon, Y=lat))
        sure, etiket = self.hastane_etiketleri(anahtar, saat)
        h = etiket.get(d_arac)
        # Uyarılar: Türkçe metin + arayüzün başka dilde gösterebilmesi için kod
        uyarilar, kodlar = [], []
        if disari & set(self.toplanma_bilgi):
            n = len(disari & set(self.toplanma_bilgi))
            uyarilar.append(f"Yetkililerce dolu ya da kapalı bildirilen {n} toplanma alanı rotalara alınmadı.")
            kodlar.append({"kod": "alan_kullanilamaz", "n": n})
        if not Y.graph["merdiven_bilgisi"] and not p["merdiven"]:
            uyarilar.append("Yaya yolu verisi yüklenmediği için merdivenler bilinmiyor; rotada merdiven olabilir.")
            kodlar.append({"kod": "merdiven_bilinmiyor"})
        if not cikti:
            uyarilar.append("Açık bir yürüyüş yolu bulunamadı. "
                            "Yetkililerin yönlendirmesini bekleyin ve 112'yi arayın.")
            kodlar.append({"kod": "rota_yok"})
        if h is None:
            uyarilar.append("Bu noktadan araçla hiçbir hastaneye ulaşılamıyor.")
            kodlar.append({"kod": "hastane_yok"})
        return temizle({
            "profil": profil, "profil_ad": p["ad"], "hiz_kmh": p["hiz_kmh"],
            "merdiven_bilgisi": Y.graph["merdiven_bilgisi"],
            "baslangic": [round(lat, 6), round(lon, 6)], "baslangic_mesafe_m": round(uzak),
            "rotalar": cikti,
            "hastane": ({"ad": self.h_dugum[h], "dakika": round(sure[d_arac], 1), "konum": self.nokta(h)}
                        if h is not None else None),
            "kapali_parca_sayisi": len(anahtar), "saat": saat, "uyarilar": uyarilar, "uyari_kodlari": kodlar,
        })

    def vatandas_paketi(self):
        """Çevrimdışı kullanım için küçük paket: toplanma alanları, hastaneler, onaylı kapalı yollar."""
        yollar = json.loads(self.yollar_geojson())["features"]
        kapali = self.isletme_kapali()
        durum = operasyon.alan_durumlari()
        return temizle({
            "ilce": config.ILCE, "merkez": self.bilgi()["merkez"],
            "guncelleme": json_depo.simdi_iso(),
            "toplanma": [{"ad": b["ad"], "konum": self.nokta(d), "durum": durum.get(str(d), {}).get("durum", "acik"),
                          "alan_m2": round(b["alan_m2"]) if b.get("alan_m2") else None,
                          "kapasite_kisi": round(b["alan_m2"] / config.TOPLANMA_M2_KISI) if b.get("alan_m2") else None}
                         for d, b in self.toplanma_bilgi.items()],
            "hastaneler": [{"ad": ad, "konum": self.nokta(d)} for d, ad in self.h_dugum.items()],
            "kapali_yollar": {"type": "FeatureCollection", "features": [yollar[p] for p in kapali]},
            "profiller": {k: {"ad": v["ad"], "hiz_kmh": v["hiz_kmh"]} for k, v in config.YURUME_PROFILLERI.items()},
            "bildirim_turleri": bildirim_kayit.TURLER,
            "duyurular": operasyon.duyurular(),
            "tatbikat": operasyon.tatbikat_durumu()["aktif"],
            "anlik_uyari": anlik_uyari.acik_mi(),
            "anket_sorulari": geri_bildirim.SORULAR,
            "kvkk_iletisim": config.KVKK_ILETISIM or None,
            "veri_saklama": {"bildirim_istemci_sn": config.BILDIRIM_SINIRI[1]},
        })

    # ------------------------------------------------------------------ vatandaş bildirimleri

    def _parca_eslestir(self, uclar):
        indeks = getattr(self, "_uc_indeks", None)
        if indeks is None:
            indeks = self._uc_indeks = {(min(p["u"], p["v"]), max(p["u"], p["v"])): i
                                        for i, p in enumerate(self.parcalar)}
        u, v = uclar
        return indeks.get((min(u, v), max(u, v)))

    def bildirim_ekle(self, lat, lon, tur, aciklama="", foto=None, istemci="?", kuyruktan=False, mahsur=None):
        if not self._sinir.izin(istemci):
            raise ValueError("Çok sık bildirim gönderdiniz; birkaç dakika sonra tekrar deneyin.")
        p = self.en_yakin_parca(lat, lon)
        parca = self.parcalar[p]
        yakin = min(mesafe_m(lat, lon, self.G.nodes[d]["y"], self.G.nodes[d]["x"]) for d in (parca["u"], parca["v"]))
        orta = self._ortalar()[p]
        if orta is not None:
            yakin = min(yakin, mesafe_m(lat, lon, orta[0], orta[1]))
        if yakin > 250:
            raise ValueError("Bildirilen konum bir yola yakın değil; haritada kapalı yolun üzerine dokunun.")
        foto_bayt = bildirim_kayit.foto_coz(foto) if foto else None
        k = bildirim_kayit.ekle({"lat": lat, "lon": lon, "tur": tur, "aciklama": aciklama, "parca": p,
                                 "uclar": [parca["u"], parca["v"]], "yol_adi": parca["ad"],
                                 "kuyruktan": kuyruktan, "mahsur": mahsur}, foto_bayt)
        return self._bildirim_cikti(k)

    def _bildirim_cikti(self, k):
        p = self._parca_eslestir(k["uclar"])
        return temizle({**k, "parca": p, "tur_ad": bildirim_kayit.TURLER.get(k["tur"], k["tur"])})

    def bildirimler(self, durum=None):
        return [self._bildirim_cikti(k) for k in bildirim_kayit.listele(durum)]

    def bildirim_durum(self, kimlik, durum, karar_notu=""):
        k = bildirim_kayit.durum_degistir(kimlik, durum, karar_notu)
        return self._bildirim_cikti(k) if k else None

    def onayli_kapali(self):
        """Onaylanmış bildirimlerdeki kapalı yol parçaları (bugünkü indekslerle)."""
        ps = {self._parca_eslestir(k["uclar"]) for k in bildirim_kayit.listele("onaylandi")}
        return sorted(p for p in ps if p is not None)

    def bildirim_sayilari(self):
        say = {d: 0 for d in bildirim_kayit.DURUMLAR}
        for k in bildirim_kayit.listele():
            say[k.get("durum", "bekliyor")] = say.get(k.get("durum", "bekliyor"), 0) + 1
        return say

    # ------------------------------------------------------------------ kırılgan gruplar

    def kirilgan(self, kapali, saat):
        if not self.nufus:
            return {"var": False, "sorun": "Nüfus verisi gerekiyor."}
        if not self.toplanma_bilgi:
            return {"var": False, "sorun": "Toplanma alanı verisi yok."}
        anahtar = self.anahtar(kapali)
        ya = self.yaya()
        p = config.YURUME_PROFILLERI["yasli"]
        hiz = p["hiz_kmh"] * 1000 / 60
        metre, _ = yurume_mesafeleri(ya["Y"], list(ya["hedef"]), self.kapali_yaya(anahtar), p["merdiven"])
        es = self._arac_yaya(list(self.nufus["paylar"]))
        yurume = {d: (metre[n] + ek) / hiz for d, (n, ek) in es.items() if n in metre}
        yas = yas_tablosu_oku(config.YAS_DOSYASI) if os.path.exists(config.YAS_DOSYASI) else None
        sonuc = kirilgan_analizi(yurume, self.sureler(anahtar, saat), self.nufus["paylar"],
                                 self.nufus["mahalle_bilgi"], yas, config.KIRILGAN_YURUME_ESIGI_DK)
        sonuc["ozet"].update({"hiz_kmh": p["hiz_kmh"], "yaya_agi": ya["Y"].graph["ayri_ag"]})
        return temizle({"var": True, **sonuc})

    # ------------------------------------------------------------------ hastane bağımlılığı

    def hastane_bagimlilik(self, kapali, saat):
        anahtar = self.anahtar(kapali)
        w = self.agirlik(saat)

        def hesapla():
            satirlar = bagimlilik_tablosu(self.kapali_graf(anahtar), self.h_dugum, self.agirliklar(), w)
            for r in satirlar:
                r["konum"] = self.nokta(r["dugum"])
            return satirlar
        return temizle({"hastaneler": self._bagimlilik.al((anahtar, self._surum(saat)), hesapla),
                        "kopma_cezasi_dk": 30})

    def hastane_erisim_yollari(self, hastane, kapali, saat, adet=5):
        if hastane not in self.h_dugum:
            raise ValueError("Hastane bulunamadı.")
        anahtar = self.anahtar(kapali)
        tasinan = erisim_yollari(self.kapali_graf(anahtar), hastane, self.h_dugum, self.agirliklar(),
                                 self.agirlik(saat), self.kenar_parca)
        yollar = {}
        for p, kisi in tasinan:
            ad = self.parcalar[p]["ad"] or f"Adsız yol #{p}"
            y = yollar.setdefault(ad, {"yol": ad, "tasinan_kisi": 0.0, "parcalar": []})
            y["tasinan_kisi"] = max(y["tasinan_kisi"], kisi)  # aynı kişiler yolun ardışık parçalarından geçer
            y["parcalar"].append(p)
        liste = sorted(yollar.values(), key=lambda y: -y["tasinan_kisi"])[:adet]
        for y in liste:
            y["tasinan_kisi"] = round(y["tasinan_kisi"])
        return temizle({"hastane": self.h_dugum[hastane], "konum": self.nokta(hastane), "yollar": liste})

    # ------------------------------------------------------------------ pilot: geri bildirim, ölçüm, saha

    def geri_bildirim_ekle(self, cevap, istemci="?"):
        if not self._anket_siniri.izin(istemci):
            raise ValueError("Çok sık anket gönderdiniz; birkaç dakika sonra tekrar deneyin.")
        return geri_bildirim.ekle(cevap)

    def toplanma_durumlari(self):
        durum = operasyon.alan_durumlari()
        out = []
        for d, b in self.toplanma_bilgi.items():
            k = durum.get(str(d), {})
            out.append({"dugum": d, "ad": b["ad"], "konum": self.nokta(d), "durum": k.get("durum", "acik"),
                        "not": k.get("not", ""), "zaman": k.get("zaman")})
        return temizle(sorted(out, key=lambda a: (a["durum"] == "acik", a["ad"])))

    def alan_durum_degistir(self, dugum, durum, not_=""):
        if dugum not in self.toplanma_bilgi:
            raise KeyError(dugum)
        k = operasyon.alan_durum_yaz(dugum, durum, not_)
        return {"dugum": dugum, "ad": self.toplanma_bilgi[dugum]["ad"], **k}

    def pilot_ozeti(self):
        """Pilot ölçümleri: hız ve güvenilirlik (rota), bildirim süreçleri, kullanıcı geri bildirimi."""
        b = bildirim_kayit.listele()
        karar_dk = []
        for k in b:
            if k.get("karar_zamani") and k.get("olusturma"):
                fark = json_depo.zaman_coz(k["karar_zamani"]) - json_depo.zaman_coz(k["olusturma"])
                karar_dk.append(fark.total_seconds() / 60)
        karar_dk.sort()
        kararli = [k for k in b if k.get("durum") != "bekliyor"]
        durum = operasyon.alan_durumlari()
        return temizle({
            "olcum": self.olcum.ozet(),
            "bildirim": {
                "toplam": len(b), "bekleyen": len(b) - len(kararli),
                "onaylanan": sum(1 for k in b if k.get("durum") == "onaylandi"),
                "reddedilen": sum(1 for k in b if k.get("durum") == "reddedildi"),
                "fotografli": sum(1 for k in b if k.get("foto")),
                "cevrimdisi_kuyruktan": sum(1 for k in b if k.get("kuyruktan")),
                "karar_medyan_dk": round(karar_dk[len(karar_dk) // 2], 1) if karar_dk else None,
            },
            "geri_bildirim": geri_bildirim.ozet(geri_bildirim.listele()),
            "saha": {
                "dolu_alan": sum(1 for k in durum.values() if k.get("durum") == "dolu"),
                "kapali_alan": sum(1 for k in durum.values() if k.get("durum") == "kapali"),
                "aktif_duyuru": len(operasyon.duyurular()),
                "anlik_uyari_abone": anlik_uyari.abone_sayisi() if anlik_uyari.acik_mi() else 0,
                "ihtiyac_raporlu_alan": len(ihtiyac.son_durumlar()),
            },
            "arama_kurtarma": (lambda ak: {**ak["sayilar"], "atama_medyan_dk": ak["atama_medyan_dk"],
                                           "tamamlama_medyan_dk": ak["tamamlama_medyan_dk"]})(self.arama_kurtarma()),
        })

    # ------------------------------------------------------------------ saha: toplanma alanı ihtiyaçları

    def _kapasite(self, d):
        alan = self.toplanma_bilgi[d].get("alan_m2")
        return round(alan / config.TOPLANMA_M2_KISI) if alan else None

    def ihtiyac_bildir(self, dugum, kisi, ihtiyaclar, kirilgan=None, not_=""):
        """Görevli bildirimi. Kişi sayısı alanın kapasitesine ulaşırsa alan kendiliğinden "dolu" işaretlenir
        (vatandaş rotaları başka alana yönlenir); açmak yöneticinin kararıdır."""
        if dugum not in self.toplanma_bilgi:
            raise KeyError(dugum)
        k = ihtiyac.bildir(dugum, kisi, ihtiyaclar, kirilgan, not_)
        kap = self._kapasite(dugum)
        otomatik_dolu = False
        if kap and kisi >= kap and str(dugum) not in operasyon.alan_durumlari():
            operasyon.alan_durum_yaz(dugum, "dolu", "Görevli: kapasite doldu")
            otomatik_dolu = True
        return {**k, "dugum": dugum, "ad": self.toplanma_bilgi[dugum]["ad"], "kapasite_kisi": kap,
                "otomatik_dolu": otomatik_dolu}

    def ihtiyac_tablosu(self):
        sonlar = ihtiyac.son_durumlar()
        durum = operasyon.alan_durumlari()
        satirlar = []
        for d, b in self.toplanma_bilgi.items():
            s = sonlar.get(str(d))
            kap = self._kapasite(d)
            satirlar.append({
                "dugum": d, "ad": b["ad"], "konum": self.nokta(d), "durum": durum.get(str(d), {}).get("durum", "acik"),
                "kapasite_kisi": kap, "kisi": s["kisi"] if s else None, "kirilgan": s.get("kirilgan") if s else None,
                "doluluk": round(100 * s["kisi"] / kap) if s and kap else None,
                "ihtiyaclar": s["ihtiyaclar"] if s else {}, "not": s["not"] if s else "",
                "zaman": s["zaman"] if s else None, "aciliyet": ihtiyac.aciliyet(s),
            })
        satirlar.sort(key=lambda r: (r["zaman"] is None, -r["aciliyet"], -(r["doluluk"] or 0), r["ad"]))
        return temizle({"alanlar": satirlar, "ozet": ihtiyac.ozet(sonlar), "kategoriler": ihtiyac.KATEGORILER,
                        "duzeyler": ihtiyac.DUZEYLER})

    # ------------------------------------------------------------------ saha: arama-kurtarma

    def _yakin_nufus(self, lat, lon):
        if not self.nufus:
            return 0
        if self._nufus_bulucu is None:
            self._nufus_bulucu = NoktaBulucu(self.G)
        dn = self.nufus["dugum_nufus"]
        return sum(dn.get(d, 0) for d in self._nufus_bulucu.yaricap_icinde(lat, lon, arama_kurtarma.YAKIN_NUFUS_M))

    def arama_kurtarma(self, durum=None):
        """Enkaz bildirimleri öncelik sırasıyla; durum sayıları, ekipler, atama/tamamlama süreleri."""
        tum = arama_kurtarma.liste(bildirim_kayit.listele(), self._yakin_nufus)
        liste = [b for b in tum if b["ak_durum"] == durum] if durum else tum
        ek = ("oncelik", "gerekce", "yakin_bildirim", "yakin_nufus", "ak_durum", "ekip", "ak_gecmis")
        return temizle({
            "bildirimler": [self._bildirim_cikti(b) | {k: b[k] for k in ek} for b in liste],
            "sayilar": {k: sum(1 for b in tum if b["ak_durum"] == k) for k in bildirim_kayit.AK_DURUMLARI},
            "durumlar": bildirim_kayit.AK_DURUMLARI,
            "ekipler": sorted({b["ekip"] for b in tum if b.get("ekip")}),
            **arama_kurtarma.sureler(tum),
        })

    def arama_kurtarma_guncelle(self, kimlik, durum, ekip=None, not_=""):
        k = bildirim_kayit.ak_guncelle(kimlik, durum, ekip, not_)
        return self._bildirim_cikti(k) if k else None

    # ------------------------------------------------------------------ tatbikat (tek tıkla deprem senaryosu)

    def isletme_kapali(self):
        """Vatandaş rotalarında kapalı sayılan parçalar: onaylı bildirimler ve süren tatbikat."""
        t = operasyon.tatbikat_durumu()
        tat = {self._parca_eslestir(u) for u in t.get("uclar", [])} if t["aktif"] else set()
        return sorted((set(self.onayli_kapali()) | tat) - {None})

    def tatbikat_baslat(self, siddet=1.0, saat=None, dolu_alan=True, duyuru=True, uyari=True, tohum=None):
        """Afet modelinden bir deprem anı çeker, yolları kapatır; en yüklü toplanma alanını dolu işaretler,
        acil duyuru yayınlar ve isteğe bağlı telefonlara uyarı gönderir. bitir() hepsini geri alır."""
        if operasyon.tatbikat_durumu()["aktif"]:
            raise ValueError("Bir tatbikat zaten sürüyor; önce bitirin.")
        saat = config.VARSAYILAN_SAAT if saat is None else saat
        riskler, _ = self.riskler()
        h = self.hasar_verisi()
        rng = random.Random(tohum)
        kapali = set()
        for p in riskler:
            carpan = h["dugum_carpan"].get(p["kenarlar"][0][0], 1.0) if h else 1.0
            if rng.random() < min(0.95, siddet * p["risk"] * carpan):
                kapali.add(self.kenar_parca[p["kenarlar"][0]])
        kapali = sorted(kapali)
        etki = self.senaryo(kapali, saat)["ozet"]

        alan = None
        if dolu_alan and self.toplanma_bilgi:
            durum = operasyon.alan_durumlari()
            adaylar = [r for r in self.toplanma_kapasitesi(kapali)["alanlar"]
                       if str(r["dugum"]) not in durum and (r.get("Gelecek nüfus") or 0) > 0]
            if adaylar:
                r = max(adaylar, key=lambda r: ((r.get("Doluluk (%)") or 0), r.get("Gelecek nüfus") or 0))
                operasyon.alan_durum_yaz(r["dugum"], "dolu", "Tatbikat")
                alan = {"dugum": r["dugum"], "ad": self.toplanma_bilgi[r["dugum"]]["ad"]}

        yollar = sorted({self.parcalar[i]["ad"] for i in kapali if self.parcalar[i]["ad"]})
        metin = (f"TATBİKAT: Deprem tatbikatı başladı. {len(kapali)} yol kesimi kapalı kabul ediliyor"
                 + (f"; {alan['ad']} toplanma alanı dolu" if alan else "")
                 + ". Güvenli Yol sayfasındaki rotayı izleyin. Bu gerçek bir afet değildir.")
        d = operasyon.duyuru_ekle(metin, "acil", config.TATBIKAT_DUYURU_SAAT) if duyuru else None
        gonderilen = anlik_uyari.arka_planda_gonder("acil", metin) if (duyuru and uyari) else 0
        kayit = {"baslangic": json_depo.simdi_iso(), "siddet": siddet, "saat": saat, "parcalar": kapali,
                 "uclar": [[self.parcalar[i]["u"], self.parcalar[i]["v"]] for i in kapali],
                 "alan": alan, "duyuru_id": d["id"] if d else None}
        operasyon.tatbikat_kaydet(kayit)
        return temizle({**kayit, "aktif": True, "yol_adlari": yollar[:10], "yol_sayisi": len(yollar),
                        "etki": etki, "duyuru": d, "uyari_gonderilen": gonderilen})

    def tatbikat_durumu(self):
        t = operasyon.tatbikat_durumu()
        if not t["aktif"]:
            return t
        return temizle({**t, "parcalar": [p for p in (self._parca_eslestir(u) for u in t["uclar"]) if p is not None]})

    def tatbikat_bitir(self):
        """Tatbikatın yaptığı her şeyi geri alır (yönetici sonradan değiştirdiyse o alana dokunmaz)."""
        t = self.tatbikat_durumu()
        if not t["aktif"]:
            raise ValueError("Süren bir tatbikat yok.")
        alan = t.get("alan")
        if alan:
            simdi = operasyon.alan_durumlari().get(str(alan["dugum"]), {})
            if simdi.get("durum") == "dolu" and simdi.get("not") == "Tatbikat":
                operasyon.alan_durum_yaz(alan["dugum"], "acik")
        if t.get("duyuru_id"):
            operasyon.duyuru_sil(t["duyuru_id"])
        operasyon.tatbikat_temizle()
        return {"aktif": False, "acilan_parcalar": t["parcalar"]}

    # ------------------------------------------------------------------ yönetici özeti

    def yonetici_ozeti(self, kapali, saat, anahtar_api=None):
        anahtar = self.anahtar(kapali)
        s = self.senaryo(anahtar, saat)
        yollar = []
        for p in anahtar:
            ad = self.parcalar[p]["ad"]
            if ad and ad not in yollar:
                yollar.append(ad)
        kir = None
        if self.nufus and self.toplanma_bilgi:
            kir = self.kirilgan(anahtar, saat)["mahalleler"]
        g = gercekler(config.ILCE.split(",")[0], "canlı trafik" if saat == CANLI else f"{saat:02d}:00",
                      yollar, len(anahtar), s["ozet"].get("nufus"), s["mahalleler"],
                      self.kritik, kir, self.bildirim_sayilari())
        return temizle(ozet_uret(g, anahtar_api))
