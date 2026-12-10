"""İlçenin yol ağını ve hastanelerini OpenStreetMap'ten indirip kaydeder.

Kullanım:  python veri_indir.py            (yol ağı, hastaneler, toplanma alanları, mahalleler)
           python veri_indir.py --bina     (konut binaları)    --yaya (yaya yol ağı, merdivenler)
Başka ilçe: ILCE_PROFILI=basaksehir python veri_indir.py
Bir kez çalıştırmak yeterli; sonraki adımlar kaydedilen dosyaları kullanır.
"""

import os
import shutil
import sys

import osmnx as ox

import config


def ilce_poligonu_tamponlu():
    """İlçe sınırını alır, etrafına tampon ekleyip WGS84 poligon olarak döner."""
    sinir = ox.geocode_to_gdf(config.ILCE)
    sinir_m = ox.projection.project_gdf(sinir)  # metre cinsinden projeksiyon
    tamponlu = sinir_m.buffer(config.TAMPON_METRE).to_crs("EPSG:4326")
    return sinir, tamponlu.iloc[0]


def yol_agini_indir(poligon):
    print("Yol ağı indiriliyor...")
    G = ox.graph_from_polygon(poligon, network_type=config.AG_TIPI)
    # Hız sınırı olmayan yollara yol tipine göre tahmini hız atar,
    # sonra her yol parçası için saniye cinsinden geçiş süresi hesaplar
    G = ox.routing.add_edge_speeds(G)
    G = ox.routing.add_edge_travel_times(G)
    print(f"  {G.number_of_nodes()} kavşak, {G.number_of_edges()} yol parçası")
    return G


def _noktalara_indir(gdf, varsayilan_ad, ekstra=()):
    """Alan/bina olarak çizilmiş yerleri tek bir noktaya indirir."""
    g_m = ox.projection.project_gdf(gdf)
    g_m["geometry"] = g_m.geometry.representative_point()
    g = g_m.to_crs("EPSG:4326")
    sutunlar = [c for c in ["name", *ekstra, "geometry"] if c in g.columns]
    g = g[sutunlar].reset_index(drop=True)
    if "name" not in g.columns:
        g["name"] = varsayilan_ad
    g["name"] = g["name"].fillna(varsayilan_ad)
    return g


def hastaneleri_indir(poligon):
    print("Hastaneler indiriliyor...")
    h = ox.features_from_polygon(poligon, tags={"amenity": "hospital"})
    h = _noktalara_indir(h, "İsimsiz hastane", ekstra=("beds",))
    if "beds" in h.columns:
        print(f"  {h['beds'].notna().sum()} hastanenin yatak sayısı OSM'de var")
    print(f"  {len(h)} hastane bulundu")
    return h


def toplanma_alanlarini_indir(poligon):
    """Afet toplanma alanları (OSM: emergency=assembly_point).

    Bulunamazsa yedek olarak parklar kullanılır.
    """
    print("Toplanma alanları indiriliyor...")
    try:
        t = ox.features_from_polygon(poligon, tags={"emergency": "assembly_point"})
        t = _alanli_noktalar(t, "Toplanma alanı")
        print(f"  {len(t)} toplanma alanı bulundu")
    except Exception:
        t = None
    if t is None or len(t) == 0:
        print("  Toplanma alanı etiketi bulunamadı, yedek olarak parklar kullanılıyor")
        t = ox.features_from_polygon(poligon, tags={"leisure": "park"})
        t = _alanli_noktalar(t, "Park")
        print(f"  {len(t)} park bulundu")
    bilinen = t["alan_m2"].notna().sum()
    print(f"  {bilinen} tanesinin alan büyüklüğü biliniyor (kapasite analizi için)")
    return t


ACIK_ALAN_ETIKETLERI = {
    "leisure": ["park", "pitch", "playground", "garden", "schoolyard", "recreation_ground"],
    "place": ["square"],
    "landuse": ["grass", "recreation_ground", "village_green"],
    "amenity": ["school", "kindergarten", "university", "college"],
}
NOKTA_ALAN_MESAFESI_M = 60


def _alanli_noktalar(gdf, varsayilan_ad):
    """Noktaya indirir ama her yerin m² büyüklüğünü 'alan_m2' sütununda saklar.

    - Alan olarak çizilmiş yer: kendi büyüklüğü.
    - Sadece nokta olarak işaretlenmiş yer (İstanbul'da toplanma alanları çoğunlukla böyle):
      içinde ya da 60 m yakınında bulunduğu açık alanın (park, meydan, okul bahçesi…)
      büyüklüğü. Okul alanı binaları da içerdiği için kapasiteyi biraz fazla gösterebilir.
    """
    import geopandas as gpd

    g_m = ox.projection.project_gdf(gdf)
    alan_mi = g_m.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
    alan = g_m.geometry.area.where(alan_mi).reset_index(drop=True)

    if (~alan_mi).any():
        try:
            from shapely.geometry import box

            kutu = box(*gdf.to_crs("EPSG:4326").total_bounds).buffer(0.002)
            acik = ox.features_from_polygon(kutu, tags=ACIK_ALAN_ETIKETLERI)
            acik = acik[acik.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
            acik_m = acik.to_crs(g_m.crs)[["geometry"]].reset_index(drop=True)
            acik_m["acik_alan"] = acik_m.geometry.area
            noktalar = gpd.GeoDataFrame(
                {"sira": range(len(g_m))},
                geometry=g_m.geometry.representative_point().values, crs=g_m.crs,
            )[(~alan_mi).values]
            j = gpd.sjoin_nearest(noktalar, acik_m, how="left",
                                  max_distance=NOKTA_ALAN_MESAFESI_M)
            # Birden çok açık alan eşleşirse en büyüğünü al (park içindeki küçük oyun alanı yerine park)
            j = j.sort_values("acik_alan", ascending=False).drop_duplicates("sira")
            for sira, a in zip(j["sira"], j["acik_alan"]):
                if a == a:  # NaN değil
                    alan[sira] = a
            print(f"  Nokta olarak işaretli {int((~alan_mi).sum())} yerden "
                  f"{int(j['acik_alan'].notna().sum())} tanesi bir açık alanla eşleşti")
        except Exception as e:
            print(f"  Açık alan eşleştirmesi yapılamadı ({type(e).__name__}); bu noktaların alanı bilinmiyor")

    nokta = _noktalara_indir(gdf, varsayilan_ad)
    nokta["alan_m2"] = alan.values.round(0)
    nokta.loc[nokta["alan_m2"] < 1, "alan_m2"] = None
    return nokta


def mahalleleri_indir(sinir):
    """İlçedeki mahalle sınırları (OSM: admin_level=8).

    Sınır bulunamazsa yedek olarak mahalle merkez noktaları (place=neighbourhood/quarter).
    """
    print("Mahalle sınırları indiriliyor...")
    ilce = sinir.geometry.iloc[0]
    m = None
    # Türkiye'de mahalleler OSM'de genelde admin_level=8; yoksa diğer seviyeleri dene
    for seviye in ("8", "9", "10", "7"):
        try:
            aday = ox.features_from_polygon(ilce, tags={"admin_level": seviye})
        except Exception as e:  # o seviyede hiç kayıt yoksa osmnx hata verir
            print(f"  admin_level={seviye}: bulunamadı ({type(e).__name__})")
            continue
        aday = aday[aday.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
        if "name" not in aday.columns:
            continue
        # Sadece ilçenin içinde kalanlar (komşu ilçenin sınıra değen mahallelerini at)
        aday = aday[aday.geometry.representative_point().within(ilce)]
        print(f"  admin_level={seviye}: {len(aday)} alan")
        if len(aday) >= 3:
            m = aday
            break
    if m is None or len(m) == 0:
        print("  Mahalle sınırı bulunamadı, mahalle noktaları kullanılıyor")
        m = ox.features_from_polygon(ilce, tags={"place": ["neighbourhood", "quarter", "suburb"]})
        m = m[m.geometry.geom_type == "Point"]
    m = m[m["name"].notna()].reset_index(drop=True)
    m = m[["name", "geometry"]].rename(columns={"name": "ad"})
    print(f"  {len(m)} mahalle bulundu")
    return m


KONUT_DISI = {
    "commercial", "retail", "industrial", "warehouse", "office", "school", "university",
    "college", "kindergarten", "hospital", "mosque", "church", "synagogue", "religious",
    "public", "civic", "government", "garage", "garages", "parking", "carport", "service",
    "kiosk", "roof", "hangar", "train_station", "transportation", "stadium", "sports_hall",
    "sports_centre", "construction", "shed", "hut", "greenhouse", "hotel", "supermarket",
    "fire_station", "police", "toilets", "bunker", "ruins", "farm_auxiliary", "pavilion",
    "grandstand", "boathouse", "military", "museum", "library", "theatre", "cinema",
}


def binalari_indir(sinir):
    """İlçedeki konut binaları -> veri/binalar.csv (x, y, agirlik = taban alanı × kat)."""
    import pandas as pd

    print("Binalar indiriliyor (birkaç dakika sürebilir)...")
    ilce = sinir.geometry.iloc[0]
    b = ox.features_from_polygon(ilce, tags={"building": True})
    b = b[b.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
    toplam = len(b)
    tip = b["building"].astype(str).str.lower()
    b = b[~tip.isin(KONUT_DISI)]

    b_m = ox.projection.project_gdf(b)
    alan = b_m.geometry.area
    if "building:levels" in b.columns:
        kat = pd.to_numeric(b["building:levels"].astype(str).str.extract(r"(\d+)")[0], errors="coerce")
    else:
        kat = pd.Series(float("nan"), index=b.index)
    bilinen = kat.notna().sum()
    varsayilan = float(kat.median()) if bilinen else config.VARSAYILAN_KAT
    kat = kat.fillna(varsayilan).clip(1, 40)

    nokta = b_m.geometry.representative_point().to_crs("EPSG:4326")
    df = pd.DataFrame({"x": nokta.x.values, "y": nokta.y.values,
                       "alan": alan.values.round(1), "kat": kat.values,
                       "agirlik": (alan * kat).values.round(1)})
    df = df[df.alan >= 20]  # çok küçük yapıları (kulübe vb.) at
    df.to_csv(config.BINA_DOSYASI, index=False)
    print(f"  {toplam} binadan {len(df)} konut binası alındı; "
          f"{bilinen} binada kat bilgisi vardı (diğerlerine {varsayilan:g} kat varsayıldı)")
    print("Kaydedildi:", config.BINA_DOSYASI)


def yaya_agini_indir(poligon):
    """Yaya yol ağı: merdivenler (highway=steps), yaya yolları ve kaldırımlar dahil.

    Vatandaş rotalarında tekerlekli sandalye profili merdivenli yolları kullanmaz.
    """
    print("Yaya yol ağı indiriliyor...")
    Y = ox.graph_from_polygon(poligon, network_type="walk")
    merdiven = sum(1 for *_, v in Y.edges(data=True) if "steps" in str(v.get("highway", "")))
    print(f"  {Y.number_of_nodes()} kavşak, {Y.number_of_edges()} yol parçası, {merdiven} merdivenli parça")
    return Y


def profil_dosyalarini_kopyala():
    """İlçe profilindeki hazır tabloları (mahalle nüfusu vb.) veri klasörüne kopyalar (yoksa)."""
    if not config.PROFIL_KLASORU:
        return
    for ad in sorted(os.listdir(config.PROFIL_KLASORU)):
        hedef = os.path.join(config.VERI_KLASORU, ad)
        if ad.endswith(".csv") and not os.path.exists(hedef):
            shutil.copyfile(os.path.join(config.PROFIL_KLASORU, ad), hedef)
            print("Profilden kopyalandı:", hedef)


def main():
    os.makedirs(config.VERI_KLASORU, exist_ok=True)
    print(f"İlçe: {config.ILCE} · Veri klasörü: {config.VERI_KLASORU}")
    profil_dosyalarini_kopyala()
    sinir, poligon = ilce_poligonu_tamponlu()

    # Sadece yaya yol ağını indirmek için:  python veri_indir.py --yaya
    if "--yaya" in sys.argv:
        ox.save_graphml(yaya_agini_indir(poligon), config.YAYA_GRAF_DOSYASI)
        print("Kaydedildi:", config.YAYA_GRAF_DOSYASI)
        return

    # Sadece konut binalarını indirmek için:  python veri_indir.py --bina
    if "--bina" in sys.argv:
        binalari_indir(sinir)
        return

    # Sadece hastaneleri (yatak sayılarıyla) indirmek için:  python veri_indir.py --hastane
    if "--hastane" in sys.argv:
        hastaneleri_indir(poligon).to_file(config.HASTANE_DOSYASI, driver="GeoJSON")
        print("Kaydedildi:", config.HASTANE_DOSYASI)
        return

    # Sadece toplanma alanlarını indirmek için:  python veri_indir.py --toplanma
    if "--toplanma" in sys.argv:
        toplanma_alanlarini_indir(poligon).to_file(config.TOPLANMA_DOSYASI, driver="GeoJSON")
        print("Kaydedildi:", config.TOPLANMA_DOSYASI)
        return

    # Sadece mahalle sınırlarını indirmek için:  python veri_indir.py --mahalle
    if "--mahalle" in sys.argv:
        mahalleleri_indir(sinir).to_file(config.MAHALLE_DOSYASI, driver="GeoJSON")
        print("Kaydedildi:", config.MAHALLE_DOSYASI)
        return

    G = yol_agini_indir(poligon)
    hastaneler = hastaneleri_indir(poligon)
    toplanma = toplanma_alanlarini_indir(poligon)
    mahalleler = mahalleleri_indir(sinir)

    ox.save_graphml(G, config.GRAF_DOSYASI)
    hastaneler.to_file(config.HASTANE_DOSYASI, driver="GeoJSON")
    toplanma.to_file(config.TOPLANMA_DOSYASI, driver="GeoJSON")
    mahalleler.to_file(config.MAHALLE_DOSYASI, driver="GeoJSON")
    sinir.to_file(config.SINIR_DOSYASI, driver="GeoJSON")
    print("Kaydedildi:", config.VERI_KLASORU)


if __name__ == "__main__":
    main()
