"""Servis katmanı: veriyi bir kez yükler, hesapları önbellekle yapar.

FastAPI'den bağımsızdır; böylece testlerde doğrudan kullanılabilir.
Yol parçası (parça) = bir yolun iki yönü birlikte. Arayüz parçaları indeksleriyle tanır.
"""

import json
import math
import os
import threading
from collections import OrderedDict

import networkx as nx

import bolum
import config
import senaryo_kayit
from afet import afet_simulasyonu, kenar_riskleri
from canli_trafik import CanliTrafik
from erisim import (erisim_sureleri, etiketli_dijkstra, hastane_dugumleri, isimle_yol_bul,
                    senaryo_karsilastir, yollari_kapat)
from hastane import (hastane_sureleri, hastane_tablosu, kapasite_analizi as hastane_kapasite_analizi,
                     kapasite_dosyasi_oku, kapasite_dosyasi_yaz)
from nufus import mahalle_etkisi, nufus_etkisi, nufus_yukle
from simulasyon import dayaniklilik_egrisi
from tahliye import tahliye_rotalari
from toplanma import (alan_dosyasi_oku, alan_dosyasi_yaz, kapasite_analizi as toplanma_kapasite_analizi,
                      m2_sayisi, toplanma_bilgisi)
from trafik import agirlik_adi, saatlik_sureleri_ekle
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
    def __init__(self, G=None, hastane_gdf=None, toplanma_gdf=None, kritik=None, nufus=None, canli_getir=None):
        """Parametresiz: veri/ klasöründen yükler. Parametreli: testler için hazır veri."""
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

    def hastane_kapasitesi(self, kapali, saat, talep_yuzde, bos_yuzde, yataklar=None):
        if not self.nufus:
            return {"var": False, "sorun": "Nüfus verisi gerekiyor."}
        bilgi = self.hastane_bilgisi()
        for d, y in (yataklar or {}).items():
            if int(d) in bilgi:
                bilgi[int(d)] = {**bilgi[int(d)], "yatak": int(y)}
        anahtar = self.anahtar(kapali)
        w = self.agirlik(saat)
        sureler = self._hsure.al((anahtar, self._surum(saat)), lambda: hastane_sureleri(
            self.kapali_graf(anahtar), list(self.h_dugum), w))
        sonuc = hastane_kapasite_analizi(sureler, bilgi, self.nufus["dugum_nufus"], talep_yuzde / 100,
                                         bos_yuzde / 100, self.nufus["paylar"], self.nufus["mahalle_bilgi"])
        for r in sonuc["hastaneler"]:
            r["konum"] = self.nokta(r["dugum"])
        return temizle({"var": True, "talep_yuzde": talep_yuzde, "bos_yuzde": bos_yuzde, **sonuc})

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

    def afet(self, kapali, saat, siddet, tekrar):
        riskler, bina_var = self.riskler()
        n = self.nufus
        sonuc = afet_simulasyonu(
            self.kapali_graf(self.anahtar(kapali)), self.h_dugum, riskler, siddet=siddet, tekrar=tekrar,
            agirlik=self.agirlik(saat), dugum_nufus=n["dugum_nufus"] if n else None,
            paylar=n["paylar"] if n else None, mahalle_bilgi=n["mahalle_bilgi"] if n else None)
        sonuc.pop("kapanma_sikligi", None)
        return temizle({"bina_var": bina_var, "siddet": siddet, "saat": saat, **sonuc})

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
