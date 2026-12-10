"""Pilot ölçümleri: vatandaş sayfasının hızı ve güvenilirliği (anonim sayaçlar).

Her rota isteği için yalnızca süre (ms), sonuç (başarılı / başarısız), seçilen profil ve bulunan
rotanın yürüyüş süresi tutulur; konum ya da kişi bilgisi tutulmaz. Sayaçlar bellekte güncellenir ve
en çok `yazma_araligi` saniyede bir dosyaya yazılır (çökme olursa son birkaç saniye kaybolabilir).
"""

import threading
import time

import json_depo

SON_SURE_SAYISI = 2000  # medyan / p95 için saklanan son yanıt süresi sayısı


def _bos():
    return {
        "baslangic": json_depo.simdi_iso(),
        "rota": {"istek": 0, "basarili": 0, "rotasiz": 0, "hata": 0, "profil": {},
                 "sureler_ms": [], "yurume_dk_toplam": 0.0},
        "paket": 0,
    }


def _yuzdelik(sirali, oran):
    if not sirali:
        return None
    return sirali[min(len(sirali) - 1, int(round(oran * (len(sirali) - 1))))]


class Olcumler:
    def __init__(self, dosya, yazma_araligi=10.0):
        self.dosya, self.aralik = dosya, yazma_araligi
        self.kilit = threading.Lock()
        v = json_depo.oku(dosya, {})
        self.veri = v if {"baslangic", "rota", "paket"} <= set(v) else _bos()
        self._son_yazma = None  # ilk değişiklik hemen yazılır

    def _kaydet(self, zorla=False):
        simdi = time.monotonic()
        if zorla or self._son_yazma is None or simdi - self._son_yazma >= self.aralik:
            json_depo.yaz(self.dosya, self.veri)
            self._son_yazma = simdi

    def rota(self, sure_ms, sonuc, profil=None, yurume_dk=None):
        """sonuc: "basarili" (rota bulundu), "rotasiz" (açık yol yok) ya da "hata" (ör. ilçe dışı nokta)."""
        with self.kilit:
            r = self.veri["rota"]
            r["istek"] += 1
            r[sonuc] = r.get(sonuc, 0) + 1
            if profil:
                r["profil"][profil] = r["profil"].get(profil, 0) + 1
            r["sureler_ms"] = (r["sureler_ms"] + [round(sure_ms, 1)])[-SON_SURE_SAYISI:]
            if yurume_dk is not None:
                r["yurume_dk_toplam"] += yurume_dk
            self._kaydet()

    def paket(self):
        with self.kilit:
            self.veri["paket"] += 1
            self._kaydet()

    def sifirla(self):
        with self.kilit:
            self.veri = _bos()
            self._kaydet(zorla=True)

    def kapat(self):
        with self.kilit:
            self._kaydet(zorla=True)

    def ozet(self):
        with self.kilit:
            r = self.veri["rota"]
            s = sorted(r["sureler_ms"])
            return {
                "baslangic": self.veri["baslangic"],
                "rota_istegi": r["istek"],
                "rota_basarili": r["basarili"],
                "rota_bulunamadi": r["rotasiz"],
                "rota_hata": r["hata"],
                "basari_yuzde": round(100 * r["basarili"] / r["istek"], 1) if r["istek"] else None,
                "yanit_medyan_ms": _yuzdelik(s, 0.5),
                "yanit_p95_ms": _yuzdelik(s, 0.95),
                "ort_yurume_dk": round(r["yurume_dk_toplam"] / r["basarili"], 1) if r["basarili"] else None,
                "profil": dict(r["profil"]),
                "paket_indirme": self.veri["paket"],
            }
