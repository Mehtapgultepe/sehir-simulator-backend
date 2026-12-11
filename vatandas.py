"""Vatandaş rotaları: bir noktadan en yakın toplanma alanlarına yürüyüş rotası.

Yaya ağı:
- `veri/yaya_agi.graphml` varsa (python veri_indir.py --yaya) yaya yolları, kaldırımlar ve
  merdivenler kullanılır; tekerlekli sandalye profili merdivenli parçalardan geçmez.
- Yoksa araç yol ağı iki yönlü yürünür (tek yön kuralı yayaya uygulanmaz); merdiven bilgisi yoktur.

Kapalı araç yolları yaya ağında da kapanır: aynı ağdan türetilmişse aynı kavşak çiftleri,
ayrı yaya ağında ise kapalı yolun YAYA_KAPATMA_MESAFESI_M yakınındaki yaya parçaları.

Her rota için yazılı, adım adım yürüme tarifi de üretilir (yol adları ve dönüş yönleri).
"""

import ast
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


def _ilk_deger(x):
    """OSM etiketi liste olabilir (graphml'de "['A', 'B']" metni olarak da gelir): ilk değer ya da None."""
    if isinstance(x, str) and x.startswith("["):
        try:
            x = ast.literal_eval(x)
        except (ValueError, SyntaxError):
            return x
    if isinstance(x, (list, tuple)):
        x = x[0] if x else None
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return str(x).strip() or None


def yaya_grafi(G_arac=None, G_yaya=None):
    """Yönsüz, sade (paralel kenarsız) yaya grafı.

    Kenar alanları: uzunluk (m), merdiven (bool), merdivensiz (m; parça yalnız merdivense None),
    geo ([[lat, lon], ...] çizim için; yoksa yok), ad (yol adı ya da None), tur (OSM highway).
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
        ad, tur = _ilk_deger(veri.get("name")), _ilk_deger(veri.get("highway"))
        if Y.has_edge(u, v):
            k = Y[u][v]
            if uz < k["uzunluk"]:
                k["uzunluk"], k["geo"], k["ad"], k["tur"] = uz, cizgi, ad or k["ad"], tur
            k["merdiven"] = k["merdiven"] and merdiven  # merdivensiz bir paralel yol varsa geçilebilir
            if not merdiven:
                k["merdivensiz"] = uz if k["merdivensiz"] is None else min(k["merdivensiz"], uz)
        else:
            Y.add_edge(u, v, uzunluk=uz, merdiven=merdiven, merdivensiz=None if merdiven else uz, geo=cizgi,
                       ad=ad, tur=tur)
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

    def yaricap_icinde(self, lat, lon, r_m):
        """r_m metre içindeki düğümler."""
        if self.agac is not None:
            i = self.agac.query_radius([[math.radians(lat), math.radians(lon)]], r=r_m / DUNYA_R)[0]
            return [self.dugumler[int(j)] for j in i]
        return [d for d, k in zip(self.dugumler, self.konum) if mesafe_m(lat, lon, *k) <= r_m]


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
                    rota_sayisi=3, ceza=4.0, baslangic_m=0.0):
    """Başlangıçtan toplanma alanlarına en iyi `rota_sayisi` yürüyüş rotası (ceza yöntemiyle alternatif).

    hedefler: {dugum: ad}. baslangic_m: tıklanan nokta ile yol ağı arasındaki mesafe (tarifin ilk adımı).
    Dönüş: [{"dugumler", "hedef_dugum", "hedef", "mesafe_m", "dakika", "merdiven", "koordinatlar", "tarif"}]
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
                "tarif": tarif(Y, yol, hedef[yol[-1]], baslangic_m),
            })
            if len(rotalar) == rota_sayisi:
                break
        for a, b in zip(yol, yol[1:]):
            D[a][b]["w"] *= ceza
    return sorted(rotalar, key=lambda r: r["dakika"])


# ------------------------------------------------------------ adım adım tarif

YOL_TURLERI = {"footway": "yaya yolu", "pedestrian": "yaya bölgesi", "steps": "merdiven", "path": "patika",
               "cycleway": "bisiklet yolu", "living_street": "yaya öncelikli sokak", "service": "servis yolu",
               "track": "toprak yol", "corridor": "geçit"}
KISA_PARCA_M = 15     # bundan kısa adsız parçalar ayrı adım olmaz (kaldırım geçişleri vb.)
DUZ_ACI, HAFIF_ACI, GERI_ACI = 30, 60, 150


def _yonlu_geo(Y, a, b):
    """a'dan b'ye giden kenarın nokta dizisi [[lat, lon], ...]."""
    pa = [Y.nodes[a]["y"], Y.nodes[a]["x"]]
    g = Y[a][b].get("geo") or [pa, [Y.nodes[b]["y"], Y.nodes[b]["x"]]]
    uzak = lambda p: (p[0] - pa[0]) ** 2 + (p[1] - pa[1]) ** 2  # noqa: E731
    return g if uzak(g[0]) <= uzak(g[-1]) else g[::-1]


def _aci(p, q):
    """p'den q'ya yön (kuzeyden saat yönünde derece) ya da aynı noktaysa None."""
    dy = q[0] - p[0]
    dx = (q[1] - p[1]) * math.cos(math.radians((p[0] + q[0]) / 2))
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return None
    return math.degrees(math.atan2(dx, dy))


def _uzunluk_yazi(m):
    if m >= 1000:
        return f"{m / 1000:.1f} km".replace(".", ",")
    return f"{max(10, int(round(m / 10.0)) * 10)} m"


def _buyuk_harfle(s):
    """Türkçe ilk harf büyütme (i → İ)."""
    return ({"i": "İ", "ı": "I"}.get(s[0]) or s[0].upper()) + s[1:] if s else s


def _etiket(ad, tur):
    return ad or YOL_TURLERI.get(tur or "", "isimsiz yol")


def _birlestir(on, arka):
    """Ardışık iki grubu tek grupta toplar (önceki grubun adı ve türü kalır)."""
    return {**on, "uz": on["uz"] + arka["uz"], "son": arka["son"], "merdiven": on["merdiven"] or arka["merdiven"]}


def _gruplar(Y, yol):
    """Ardışık kenarları aynı yol adına / türüne göre gruplar; kısa adsız parçaları komşusuna katar."""
    gruplar = []
    for a, b in zip(yol, yol[1:]):
        e = Y[a][b]
        g = _yonlu_geo(Y, a, b)
        yeni = {"etiket": _etiket(e.get("ad"), e.get("tur")), "adli": bool(e.get("ad")), "ad": e.get("ad"),
                "tur": e.get("tur"), "uz": e["uzunluk"], "ilk": g, "son": g,
                "merdiven": e["merdiven"] or e.get("tur") == "steps"}
        if gruplar and gruplar[-1]["etiket"] == yeni["etiket"]:
            gruplar[-1] = _birlestir(gruplar[-1], yeni)
        else:
            gruplar.append(yeni)
    i = 0
    while len(gruplar) > 1 and i < len(gruplar):
        s = gruplar[i]
        if s["uz"] >= KISA_PARCA_M or s["adli"] or s["merdiven"]:
            i += 1
            continue
        if i > 0:
            gruplar[i - 1] = _birlestir(gruplar[i - 1], s)
        else:
            gruplar[1] = {**_birlestir(s, gruplar[1]), **{k: gruplar[1][k] for k in ("etiket", "adli", "ad", "tur")}}
        del gruplar[i]
        # kısa parça kalkınca aynı yolun iki parçası yan yana gelebilir
        if 0 < i < len(gruplar) and gruplar[i - 1]["etiket"] == gruplar[i]["etiket"]:
            gruplar[i - 1] = _birlestir(gruplar[i - 1], gruplar[i])
            del gruplar[i]
    return gruplar


def _govde(s):
    m = _uzunluk_yazi(s["uz"])
    if s["etiket"] == "merdiven":
        return f"merdivenleri kullanarak {m} ilerleyin"
    ek = " (merdivenli)" if s["merdiven"] else ""
    return f"{s['etiket']} boyunca {m} yürüyün{ek}" if s["adli"] else f"{s['etiket']} üzerinden {m} yürüyün{ek}"


def _donus(fark):
    if fark is None or abs(fark) < DUZ_ACI:
        return "duz", "Düz devam edin"
    taraf, yon = ("sağa", "sag") if fark > 0 else ("sola", "sol")
    if abs(fark) >= GERI_ACI:
        return "geri", "Geri dönün"
    if abs(fark) < HAFIF_ACI:
        return f"hafif_{yon}", f"Hafif {taraf} dönün"
    return yon, f"{taraf.capitalize()} dönün"


def tarif(Y, yol, hedef_ad, baslangic_m=0.0):
    """Yürüme tarifi. Her adım: {"yon": basla|duz|sag|sol|hafif_sag|hafif_sol|geri|var, "tip": yaklas|yol|var,
    "metin" (Türkçe), "mesafe_m"}; "yol" adımlarında arayüzün başka dilde yazabilmesi için "ad" (yol adı ya
    da None), "yol_turu" (OSM highway, adsız yollar için) ve "merdiven" de vardır."""
    adimlar = []
    if baslangic_m >= 25:
        metin = f"Önce en yakın yola çıkın (yaklaşık {_uzunluk_yazi(baslangic_m)})."
        adimlar.append({"yon": "basla", "tip": "yaklas", "metin": metin, "mesafe_m": round(baslangic_m)})
    onceki = None
    for s in _gruplar(Y, yol):
        govde = _govde(s)
        ek = {"tip": "yol", "ad": s["ad"] if s["adli"] else None, "yol_turu": None if s["adli"] else s["tur"],
              "merdiven": bool(s["merdiven"]), "mesafe_m": round(s["uz"])}
        if onceki is None:
            adimlar.append({"yon": "basla", "metin": f"{_buyuk_harfle(govde)}.", **ek})
        else:
            a1 = _aci(onceki["son"][-2], onceki["son"][-1])
            a2 = _aci(s["ilk"][0], s["ilk"][1])
            fark = None if a1 is None or a2 is None else (a2 - a1 + 180) % 360 - 180
            yon, soz = _donus(fark)
            adimlar.append({"yon": yon, "metin": f"{soz}, {govde}.", **ek})
        onceki = s
    adimlar.append({"yon": "var", "tip": "var", "metin": f"{hedef_ad} toplanma alanına vardınız.", "mesafe_m": 0})
    return adimlar
