"""Tahliye rotaları: bir noktadan en yakın toplanma alanına en iyi rota + alternatifleri.

Alternatif rota yöntemi (ceza yöntemi): bulunan rotanın yollarını "pahalı" yapıp
tekrar en kısa yolu ararız. Böylece birbirine benzemeyen yedek rotalar çıkar.
"""

import networkx as nx


def _yonlu_graf(G, agirlik="travel_time"):
    """MultiDiGraph -> DiGraph (paralel yollardan en hızlısı kalır)."""
    D = nx.DiGraph()
    D.add_nodes_from(G.nodes(data=True))
    for u, v, veri in G.edges(data=True):
        t = veri.get(agirlik, veri.get("travel_time", 1))
        if not D.has_edge(u, v) or t < D[u][v]["travel_time"]:
            D.add_edge(u, v, travel_time=t)
    return D


def tahliye_rotalari(G, baslangic, toplanma_dugum, rota_sayisi=3, ceza=4.0, trafik_carpani=1.0,
                     agirlik="travel_time"):
    """Başlangıç kavşağından toplanma alanlarına en iyi `rota_sayisi` rotayı bulur.

    G: (yolları kapatılmış olabilir) yol ağı
    agirlik: kenar süresi alanı ("travel_time" ya da saatlik "tt_8" gibi)
    toplanma_dugum: {dugum_id: ad}
    Dönüş: [{"dugumler": [...], "dakika": float, "hedef": ad}, ...]  (boşsa ulaşılamıyor)
    """
    D = _yonlu_graf(G, agirlik)
    hedefler = {d for d in toplanma_dugum if d in D}
    if baslangic not in D or not hedefler:
        return []

    # Tüm hedefleri tek bir sanal düğüme bağla: "en yakın toplanma alanı" tek aramada bulunur
    SANAL = "__hedef__"
    for h in hedefler:
        D.add_edge(h, SANAL, travel_time=0)

    rotalar, gorulen = [], set()
    for _ in range(rota_sayisi * 2):  # aynı rota tekrar çıkarsa birkaç deneme daha
        try:
            yol = nx.shortest_path(D, baslangic, SANAL, weight="travel_time")
        except nx.NetworkXNoPath:
            break
        yol = yol[:-1]  # sanal düğümü çıkar
        anahtar = tuple(yol)
        if anahtar not in gorulen:
            gorulen.add(anahtar)
            gercek_sn = sum(
                min(d.get(agirlik, d.get("travel_time", 1)) for d in G[a][b].values())
                for a, b in zip(yol, yol[1:])
            )
            rotalar.append({
                "dugumler": yol,
                "dakika": round(gercek_sn * trafik_carpani / 60, 1),
                "hedef": toplanma_dugum.get(yol[-1], "Toplanma alanı"),
            })
            if len(rotalar) == rota_sayisi:
                break
        # Bu rotanın yollarını cezalandır, bir sonraki arama farklı yol seçsin
        for a, b in zip(yol, yol[1:]):
            D[a][b]["travel_time"] *= ceza
    return rotalar
