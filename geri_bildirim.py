"""Vatandaş sayfasının kısa, anonim kullanıcı anketi (pilotta "kullanıcı geri bildirimi" ölçütü için).

Üç soru 1–5 arası puanlanır, isteğe bağlı kısa bir yorum yazılabilir. Ad, telefon, konum ya da IP
kaydedilmez; bağlam olarak yalnız seçilen yürüyüş profili, cihaz türü (telefon/bilgisayar) ve rotanın
gösterilip gösterilmediği tutulur.
"""

import threading
import uuid

import config
import json_depo

SORULAR = {
    "kolay": "Rotayı bulmak kolay mıydı?",
    "guven": "Gösterilen rotaya güvenir miydiniz?",
    "kullanir": "Gerçek bir afette bu sayfayı kullanır mıydınız?",
}
CIHAZLAR = ("telefon", "bilgisayar")
YORUM_EN_FAZLA = 500
_kilit = threading.Lock()


class GeriBildirimHatasi(ValueError):
    """Kullanıcıya gösterilecek doğrulama hatası."""


def _dosya(dosya):
    return dosya or config.GERI_BILDIRIM_DOSYASI


def ekle(cevap, dosya=None):
    """cevap: {"puanlar": {soru: 1..5}, "yorum", "profil", "cihaz", "rota_gosterildi"} → kayıt."""
    puanlar = {}
    for k, v in (cevap.get("puanlar") or {}).items():
        if k not in SORULAR:
            raise GeriBildirimHatasi("Bilinmeyen soru.")
        if v is None:
            continue
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5:
            raise GeriBildirimHatasi("Puanlar 1 ile 5 arasında olmalı.")
        puanlar[k] = v
    yorum = " ".join(str(cevap.get("yorum") or "").split())[:YORUM_EN_FAZLA]
    if not puanlar and not yorum:
        raise GeriBildirimHatasi("En az bir soruyu yanıtlayın ya da bir yorum yazın.")
    profil = cevap.get("profil")
    cihaz = cevap.get("cihaz")
    yeni = {
        "id": uuid.uuid4().hex[:12],
        "zaman": json_depo.simdi_iso(),
        "puanlar": puanlar,
        "yorum": yorum,
        "profil": profil if profil in config.YURUME_PROFILLERI else None,
        "cihaz": cihaz if cihaz in CIHAZLAR else None,
        "rota_gosterildi": bool(cevap.get("rota_gosterildi")),
    }
    with _kilit:
        json_depo.yaz(_dosya(dosya), json_depo.oku(_dosya(dosya), []) + [yeni])
    return yeni


def listele(dosya=None):
    """En yenisi başta (aynı saniyedekiler eklenme sırasının tersiyle)."""
    return sorted(json_depo.oku(_dosya(dosya), [])[::-1], key=lambda k: k.get("zaman", ""), reverse=True)


def sil(kimlik, dosya=None):
    with _kilit:
        kayitlar = json_depo.oku(_dosya(dosya), [])
        kalan = [k for k in kayitlar if k.get("id") != kimlik]
        if len(kalan) == len(kayitlar):
            return False
        json_depo.yaz(_dosya(dosya), kalan)
    return True


def ozet(kayitlar):
    """Soru başına yanıt sayısı, ortalama, 1–5 dağılımı, olumlu (4–5) oranı; profil, cihaz sayısı."""
    sorular = {}
    for k, metin in SORULAR.items():
        p = [r["puanlar"][k] for r in kayitlar if k in r.get("puanlar", {})]
        sorular[k] = {
            "soru": metin, "yanit": len(p),
            "ortalama": round(sum(p) / len(p), 2) if p else None,
            "dagilim": {str(i): p.count(i) for i in range(1, 6)},
            "olumlu_yuzde": round(100 * sum(1 for x in p if x >= 4) / len(p), 1) if p else None,
        }

    def say(alan):
        out = {}
        for r in kayitlar:
            out[r.get(alan) or "bilinmiyor"] = out.get(r.get(alan) or "bilinmiyor", 0) + 1
        return out

    return {
        "toplam": len(kayitlar),
        "yorumlu": sum(1 for r in kayitlar if r.get("yorum")),
        "sorular": sorular,
        "profil": say("profil"),
        "cihaz": say("cihaz"),
        "rota_gorup_yanitlayan": sum(1 for r in kayitlar if r.get("rota_gosterildi")),
    }
