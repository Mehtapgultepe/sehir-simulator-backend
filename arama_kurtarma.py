"""Arama-kurtarma koordinasyonu: enkaz bildirimlerini önceliklendirme.

Öncelik puanı açık kurallarla hesaplanır ve gerekçeleriyle gösterilir
(yetkili neden bu sırada olduğunu görür):
- Bildiren "enkaz altında kalan olabilir" dediyse +50, bilmiyorsa +15
- Aynı yerden (60 m) gelen her başka bildirim +10 (en fazla +30): tek kişinin hatasına karşı doğrulama
- Çevrede (150 m) yaşayan nüfus: her 250 kişi +1 (en fazla +20)
- Fotoğraflı +5, yetkili onaylı +5
Sıralama: önce durum (yeni → atandı → müdahalede → tamamlandı), sonra puan, eşitse en eski bildirim.
"""

import math

YAKIN_BILDIRIM_M = 60
YAKIN_NUFUS_M = 150
SIRA = {"yeni": 0, "atandi": 1, "mudahalede": 2, "tamamlandi": 3}


def _mesafe_m(a, b):
    r = 6371000
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def oncelik(b, yakin_bildirim, yakin_nufus):
    """(puan, [gerekçe]) — b: bildirim kaydı."""
    puan, neden = 0, []
    m = b.get("mahsur")
    if m == "evet":
        puan += 50
        neden.append("Enkaz altında kalan olabilir (+50)")
    elif m != "hayir":
        puan += 15
        neden.append("Enkaz altında kalan olup olmadığı bilinmiyor (+15)")
    if yakin_bildirim:
        ek = min(30, 10 * yakin_bildirim)
        puan += ek
        neden.append(f"Aynı yerden {yakin_bildirim} bildirim daha (+{ek})")
    if yakin_nufus:
        ek = min(20, int(yakin_nufus // 250))
        if ek:
            puan += ek
            neden.append(f"Çevrede yaklaşık {int(round(yakin_nufus, -1))} kişi yaşıyor (+{ek})")
    if b.get("foto"):
        puan += 5
        neden.append("Fotoğraflı (+5)")
    if b.get("durum") == "onaylandi":
        puan += 5
        neden.append("Yetkili onayladı (+5)")
    return puan, neden


def liste(bildirimler, yakin_nufus_fn=None):
    """Enkaz bildirimleri (reddedilenler hariç) öncelik bilgisiyle, sıralı."""
    enkaz = [b for b in bildirimler if b.get("tur") == "enkaz" and b.get("durum") != "reddedildi"]
    cikti = []
    for b in enkaz:
        nokta = (b["lat"], b["lon"])
        yakin = sum(1 for o in enkaz if o is not b and _mesafe_m(nokta, (o["lat"], o["lon"])) <= YAKIN_BILDIRIM_M)
        nufus = yakin_nufus_fn(b["lat"], b["lon"]) if yakin_nufus_fn else 0
        puan, neden = oncelik(b, yakin, nufus)
        cikti.append({**b, "ak_durum": b.get("ak_durum") or "yeni", "ekip": b.get("ekip", ""),
                      "ak_gecmis": b.get("ak_gecmis") or [], "oncelik": puan, "gerekce": neden,
                      "yakin_bildirim": yakin, "yakin_nufus": round(nufus)})
    return sorted(cikti, key=lambda b: (SIRA[b["ak_durum"]], -b["oncelik"], b["olusturma"]))


def sureler(liste_):
    """Atama ve tamamlama süreleri (dk, ortanca): bildirimden ilk 'atandı'ya ve ilk 'tamamlandı'ya."""
    from json_depo import zaman_coz

    def ortanca(x):
        x = sorted(x)
        return round(x[len(x) // 2], 1) if x else None

    atama, bitis = [], []
    for b in liste_:
        bas = zaman_coz(b["olusturma"])
        for hedef, top in (("atandi", atama), ("tamamlandi", bitis)):
            a = next((g for g in b.get("ak_gecmis", []) if g["durum"] == hedef), None)
            if a:
                top.append((zaman_coz(a["zaman"]) - bas).total_seconds() / 60)
    return {"atama_medyan_dk": ortanca(atama), "tamamlama_medyan_dk": ortanca(bitis)}
