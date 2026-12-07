"""Bir yolun yalnızca bir bölümünü ya da bir noktanın çevresini kapatmak.

Kapatma duyuruları genelde "X Caddesi'nin Y Sokak ile Z Caddesi arasındaki
bölümü" şeklindedir. Bu modül bir yolu kesen sokakları yol boyunca sıralar ve
iki kesişim arasındaki parçaları bulur. Çift şeritli caddelerde karşı şerit de
(aynı adlı, yola yakın parçalar) kapatılır.
"""
import math

import networkx as nx

KORIDOR_M = 40          # karşı şeridi yakalamak için yolun iki yanındaki genişlik
BAS, SON = "Yolun başı", "Yolun sonu"


def metre(lat1, lon1, lat2, lon2):
    """İki nokta arası yaklaşık mesafe (m); ilçe ölçeğinde yeterince doğru."""
    kx = 111320 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lon2 - lon1) * kx, (lat2 - lat1) * 110540)


def parca_ortasi(G, parca):
    u, v, k = parca["kenarlar"][0]
    geo = G[u][v][k].get("geometry")
    if geo is not None:
        n = geo.interpolate(0.5, normalized=True)
        return (n.y, n.x)
    a, b = G.nodes[u], G.nodes[v]
    return ((a["y"] + b["y"]) / 2, (a["x"] + b["x"]) / 2)


def yol_grafi(G, parcalar, idler):
    """Seçilen parçalardan yönsüz, uzunluk ağırlıklı küçük bir çizge."""
    H = nx.Graph()
    for i in idler:
        p = parcalar[i]
        u, v, k = p["kenarlar"][0]
        uzunluk = G[u][v][k].get("length")
        if not uzunluk or uzunluk != uzunluk:
            a, b = G.nodes[p["u"]], G.nodes[p["v"]]
            uzunluk = metre(a["y"], a["x"], b["y"], b["x"])
        H.add_edge(p["u"], p["v"], parca=i, length=float(uzunluk))
    return H


def _eksen(G, dugumler):
    """Düğümleri yolun ana doğrultusu üzerindeki konumlarına (m) göre ölçer."""
    lat0 = sum(G.nodes[d]["y"] for d in dugumler) / len(dugumler)
    lon0 = sum(G.nodes[d]["x"] for d in dugumler) / len(dugumler)
    kx = 111320 * math.cos(math.radians(lat0))
    xy = {d: ((G.nodes[d]["x"] - lon0) * kx, (G.nodes[d]["y"] - lat0) * 110540) for d in dugumler}
    sxx = sum(x * x for x, _ in xy.values())
    syy = sum(y * y for _, y in xy.values())
    sxy = sum(x * y for x, y in xy.values())
    aci = 0.5 * math.atan2(2 * sxy, sxx - syy)          # birinci temel bileşen
    ex, ey = math.cos(aci), math.sin(aci)
    if abs(ex) >= abs(ey) and ex < 0 or abs(ey) > abs(ex) and ey < 0:
        ex, ey = -ex, -ey                                # batıdan doğuya / güneyden kuzeye
    ham = {d: x * ex + y * ey for d, (x, y) in xy.items()}
    en_kucuk = min(ham.values())
    return {d: c - en_kucuk for d, c in ham.items()}


def kesisenler(G, parcalar, ana_idler):
    """Yolu kesen adlı sokaklar, yol boyunca sırayla.

    Döner: [{"ad", "konum_m", "dugumler"}], başta "Yolun başı", sonda "Yolun sonu".
    """
    H = yol_grafi(G, parcalar, ana_idler)
    ana = set(ana_idler)
    konum = _eksen(G, list(H.nodes))
    kesen = {}
    for i, p in enumerate(parcalar):
        if i in ana or not p["ad"]:
            continue
        for d in (p["u"], p["v"]):
            if d in H:
                kesen.setdefault(p["ad"], set()).add(d)
    satirlar = [{"ad": ad, "konum_m": round(min(konum[d] for d in ds)), "dugumler": sorted(ds)}
                for ad, ds in kesen.items()]
    satirlar.sort(key=lambda s: (s["konum_m"], s["ad"]))
    bas = min(konum, key=konum.get)
    son = max(konum, key=konum.get)
    uclar_bas = [d for d in H if konum[d] <= konum[bas] + KORIDOR_M]
    uclar_son = [d for d in H if konum[d] >= konum[son] - KORIDOR_M]
    return ([{"ad": BAS, "konum_m": 0, "dugumler": sorted(uclar_bas)}] + satirlar
            + [{"ad": SON, "konum_m": round(konum[son]), "dugumler": sorted(uclar_son)}])


def _nokta_dogru_mesafe(p, a, b):
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def bolum(G, parcalar, ana_idler, baslar, bitisler, ortalar, dahil=()):
    """`baslar` düğümlerinden birinden `bitisler`den birine yol boyunca en kısa bölüm.

    `dahil`: sonuca her durumda eklenecek parçalar (haritada tıklanan parçalar).
    Döner: {"parcalar", "uzunluk_m"}.
    """
    H = yol_grafi(G, parcalar, ana_idler)
    kaynak = [d for d in baslar if d in H]
    hedef = [d for d in bitisler if d in H]
    if not kaynak or not hedef:
        raise ValueError("Başlangıç ya da bitiş bu yol üzerinde değil.")
    mesafe, yollar = nx.multi_source_dijkstra(H, set(kaynak), weight="length")
    ulasilan = [d for d in hedef if d in mesafe]
    if not ulasilan:
        raise ValueError("Bu iki nokta arasında yol boyunca bağlantı bulunamadı.")
    son = min(ulasilan, key=mesafe.get)
    yol = yollar[son]
    secilen = {H[a][b]["parca"] for a, b in zip(yol, yol[1:])} | set(dahil)
    if not secilen:
        raise ValueError("Başlangıç ve bitiş aynı kavşak; farklı iki nokta seçin.")

    # karşı şerit: aynı adlı, seçilen bölüme koridor genişliğinden yakın parçalar
    dugumler = list(yol) + [d for i in dahil for d in (parcalar[i]["u"], parcalar[i]["v"])]
    lat0 = G.nodes[dugumler[0]]["y"]
    kx = 111320 * math.cos(math.radians(lat0))
    xy = lambda lat, lon: (lon * kx, lat * 110540)  # noqa: E731
    cizgiler = [(xy(G.nodes[a]["y"], G.nodes[a]["x"]), xy(G.nodes[b]["y"], G.nodes[b]["x"]))
                for a, b in zip(yol, yol[1:])]
    for i in dahil:
        p = parcalar[i]
        cizgiler.append((xy(G.nodes[p["u"]]["y"], G.nodes[p["u"]]["x"]),
                         xy(G.nodes[p["v"]]["y"], G.nodes[p["v"]]["x"])))
    for i in ana_idler:
        if i in secilen:
            continue
        o = xy(*ortalar[i])
        if any(_nokta_dogru_mesafe(o, a, b) <= KORIDOR_M for a, b in cizgiler):
            secilen.add(i)
    uzunluk = mesafe[son] + sum(H[parcalar[i]["u"]][parcalar[i]["v"]]["length"] for i in dahil)
    return {"parcalar": sorted(secilen), "uzunluk_m": round(uzunluk)}


def alan(ortalar, lat, lon, yaricap_m):
    """Bir noktanın `yaricap_m` çevresindeki tüm parçalar (enkaz, kaza, çökme)."""
    return [i for i, (y, x) in enumerate(ortalar) if metre(lat, lon, y, x) <= yaricap_m]
