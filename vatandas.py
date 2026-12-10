"""Vatandaş rotaları: bir noktadan en yakın toplanma alanlarına yürüyüş rotası.

Yaya ağı:
- `veri/yaya_agi.graphml` varsa (python veri_indir.py --yaya) yaya yolları, kaldırımlar ve
  merdivenler kullanılır; tekerlekli sandalye profili merdivenli parçalardan geçmez.
- Yoksa araç yol ağı iki yönlü yürünür (tek yön kuralı yayaya uygulanmaz); merdiven bilgisi yoktur.

Kapalı araç yolları yaya ağında da kapanır: aynı ağdan türetilmişse aynı kavşak çiftleri,
ayrı yaya ağında ise kapalı yolun YAYA_KAPATMA_MESAFESI_M yakınındaki yaya parçaları.
"""

import math

import networkx as nx

DUNYA_R = 6371000.0
SANAL = "__hedef__"


def mesafe_m(lat1, lon1, lat2, lon2):
    """İki nokta arası kuş uçuşu mesafe (metre, haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * DUNYA_R * math.asin(math.sqrt(a))


def _merdiven_mi(veri):
    return "steps" in str(veri.get("highway", ""))


def yaya_grafi(G_arac=None, G_yaya=None):
    """Yönsüz, sade (paralel kenarsız) yaya grafı.

    Kenar alanları: uzunluk (m), merdiven (bool), merdivensiz (m; parça yalnız merdivense None),
    geo ([[lat, lon], ...] çizim için; yoksa yok).
    """
    kaynak = G_yaya if G_yaya is not None else G_arac
    Y = nx.Graph()
    for d, veri in kaynak.nodes(data=True):
        Y.add_node(d, x=float(veri["x"]), y=float(veri["y"]))
    for u, v, veri in kaynak.edges(data=True):
        if u == v:
            continue
        uz = float(veri.get("length") or mesafe_m(Y.nodes[u]["y"], Y.nodes[u]["x"],
                                                  Y.nodes[v]["y"], Y.nodes[v]["x"]))
        merdiven = G_yaya is not None and _merdiven_mi(veri)
        geo = veri.get("geometry")
        cizgi = [[round(y, 6), round(x, 6)] for x, y in geo.coords] if geo is not None else None
        if Y.has_edge(u, v):
            k = Y[u][v]
            if uz < k["uzunluk"]:
                k["uzunluk"], k["geo"] = uz, cizgi
            k["merdiven"] = k["merdiven"] and merdiven  # merdivensiz bir paralel yol varsa geçilebilir
            if not merdiven:
                k["merdivensiz"] = uz if k["merdivensiz"] is None else min(k["merdivensiz"], uz)
        else:
            Y.add_edge(u, v, uzunluk=uz, merdiven=merdiven, merdivensiz=None if merdiven else uz, geo=cizgi)
    Y.graph["merdiven_bilgisi"] = G_yaya is not None
    Y.graph["ayri_ag"] = G_yaya is not None
    return Y


class NoktaBulucu:
    """En yakın düğüm (haversine BallTree; sklearn yoksa düz arama)."""

    def __init__(self, Y):
        self.dugumler = list(Y.nodes)
        self.konum = [(Y.nodes[d]["y"], Y.nodes[d]["x"]) for d in self.dugumler]
        try:
            from sklearn.neighbors import BallTree

            self.agac = BallTree([[math.radians(a), math.radians(b)] for a, b in self.konum],
                                 metric="haversine")
        except ImportError:  # pragma: no cover - sklearn requirements.txt'te var
            self.agac = None

    def en_yakin(self, lat, lon):
        """(dugum, mesafe_m)"""
        if self.agac is not None:
            d, i = self.agac.query([[math.radians(lat), math.radians(lon)]], k=1)
            return self.dugumler[int(i[0][0])], float(d[0][0]) * DUNYA_R
        i = min(range(len(self.konum)), key=lambda j: mesafe_m(lat, lon, *self.konum[j]))
        return self.dugumler[i], mesafe_m(lat, lon, *self.konum[i])


def kapali_yaya_kenarlari(Y, kapali_arac_kenarlari, G_arac, yakinlik_m=12.0):
    """Kapalı araç yollarının yaya ağındaki karşılığı: [(u, v), ...].

    Aynı ağdan türetilmişse kavşak çiftleri birebir; ayrı yaya ağında, kapalı yol boyunca 10 m'de bir
    alınan noktaların `yakinlik_m` yakınından geçen yaya parçaları (orta noktasına göre).
    """
    if not kapali_arac_kenarlari:
        return []
    if not Y.graph.get("ayri_ag"):
        return list({(min(u, v), max(u, v)) for u, v, *_ in kapali_arac_kenarlari if Y.has_edge(u, v)})

    from sklearn.neighbors import BallTree

    noktalar = []
    for u, v, *k in kapali_arac_kenarlari:
        veri = G_arac[u][v][k[0]] if k else min(G_arac[u][v].values(), key=lambda e: e.get("length", 0))
        geo = veri.get("geometry")
        cizgi = list(geo.coords) if geo is not None else [
            (G_arac.nodes[u]["x"], G_arac.nodes[u]["y"]), (G_arac.nodes[v]["x"], G_arac.nodes[v]["y"])]
        for (x1, y1), (x2, y2) in zip(cizgi, cizgi[1:]):
            n = max(1, int(mesafe_m(y1, x1, y2, x2) // 10))
            noktalar += [(y1 + (y2 - y1) * i / n, x1 + (x2 - x1) * i / n) for i in range(n + 1)]
    agac = BallTree([[math.radians(a), math.radians(b)] for a, b in noktalar], metric="haversine")

    kenarlar, ortalar = [], []
    for u, v, veri in Y.edges(data=True):
        if veri.get("geo"):
            g = veri["geo"]
            orta = g[len(g) // 2] if len(g) > 2 else [(g[0][0] + g[-1][0]) / 2, (g[0][1] + g[-1][1]) / 2]
        else:
            orta = [(Y.nodes[u]["y"] + Y.nodes[v]["y"]) / 2, (Y.nodes[u]["x"] + Y.nodes[v]["x"]) / 2]
        kenarlar.append((u, v))
        ortalar.append([math.radians(orta[0]), math.radians(orta[1])])
    if not ortalar:
        return []
    sayi = agac.query_radius(ortalar, r=yakinlik_m / DUNYA_R, count_only=True)
    return [e for e, s in zip(kenarlar, sayi) if s > 0]


def _agirlik_alani(merdiven_serbest):
    return "uzunluk" if merdiven_serbest else "merdivensiz"


def _calisma_grafi(Y, kapali_yaya, merdiven_serbest):
    """Kapalı ve (profil gereği) kullanılamayan parçaları çıkarılmış, ağırlığı 'w' olan graf kopyası."""
    alan = _agirlik_alani(merdiven_serbest)
    kapali = {(min(u, v), max(u, v)) for u, v in kapali_yaya}
    D = nx.Graph()
    D.add_nodes_from(Y.nodes(data=True))
    for u, v, veri in Y.edges(data=True):
        w = veri.get(alan)
        if w is None or (min(u, v), max(u, v)) in kapali:
            continue
        D.add_edge(u, v, w=w)
    return D


def yurume_mesafeleri(Y, hedefler, kapali_yaya=(), merdiven_serbest=True):
    """Her düğümden en yakın hedefe yürüme mesafesi (m) ve hangi hedef: ({dugum: m}, {dugum: hedef})."""
    D = _calisma_grafi(Y, kapali_yaya, merdiven_serbest)
    kaynaklar = [h for h in hedefler if h in D]
    if not kaynaklar:
        return {}, {}
    mesafe, yollar = nx.multi_source_dijkstra(D, kaynaklar, weight="w")
    return mesafe, {d: yol[0] for d, yol in yollar.items()}


def _cizgi(Y, yol):
    """Düğüm dizisinden çizim koordinatları (kenar geometrisi varsa onu izler)."""
    nokta = lambda d: [round(Y.nodes[d]["y"], 6), round(Y.nodes[d]["x"], 6)]  # noqa: E731
    out = [nokta(yol[0])]
    for a, b in zip(yol, yol[1:]):
        g = Y[a][b].get("geo")
        if g and len(g) > 2:
            ara = g if (abs(g[0][0] - out[-1][0]) + abs(g[0][1] - out[-1][1])) <= \
                (abs(g[-1][0] - out[-1][0]) + abs(g[-1][1] - out[-1][1])) else g[::-1]
            out += ara[1:-1]
        out.append(nokta(b))
    return out


def yurume_rotalari(Y, baslangic, hedefler, kapali_yaya=(), merdiven_serbest=True, hiz_kmh=4.0,
                    rota_sayisi=3, ceza=4.0):
    """Başlangıçtan toplanma alanlarına en iyi `rota_sayisi` yürüyüş rotası (ceza yöntemiyle alternatif).

    hedefler: {dugum: ad}. Dönüş: [{"dugumler", "hedef_dugum", "hedef", "mesafe_m", "dakika",
    "merdiven", "koordinatlar"}]
    """
    D = _calisma_grafi(Y, kapali_yaya, merdiven_serbest)
    hedef = {d: ad for d, ad in hedefler.items() if d in D}
    if baslangic not in D or not hedef:
        return []
    for h in hedef:
        D.add_edge(h, SANAL, w=0.0)
    hiz = hiz_kmh * 1000 / 60  # m/dk
    rotalar, gorulen = [], set()
    for _ in range(rota_sayisi * 3):
        try:
            yol = nx.shortest_path(D, baslangic, SANAL, weight="w")[:-1]
        except nx.NetworkXNoPath:
            break
        if tuple(yol) not in gorulen:
            gorulen.add(tuple(yol))
            uz = sum(Y[a][b]["uzunluk" if merdiven_serbest else "merdivensiz"] for a, b in zip(yol, yol[1:]))
            rotalar.append({
                "dugumler": yol,
                "hedef_dugum": yol[-1],
                "hedef": hedef[yol[-1]],
                "mesafe_m": round(uz),
                "dakika": round(uz / hiz, 1),
                "merdiven": any(Y[a][b]["merdiven"] for a, b in zip(yol, yol[1:])),
                "koordinatlar": _cizgi(Y, yol),
            })
            if len(rotalar) == rota_sayisi:
                break
        for a, b in zip(yol, yol[1:]):
            D[a][b]["w"] *= ceza
    return sorted(rotalar, key=lambda r: r["dakika"])
