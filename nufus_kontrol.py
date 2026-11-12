"""Nüfus verisi neden görünmüyor? Adım adım kontrol eder.

Kullanım:  python nufus_kontrol.py
"""

import os

import config
from nufus import eslestir, normalize, nufus_tablosu_oku


def main():
    print("1) Dosyalar")
    for p in (config.GRAF_DOSYASI, config.HASTANE_DOSYASI, config.NUFUS_DOSYASI, config.MAHALLE_DOSYASI,
              config.BINA_DOSYASI, config.TRAFIK_DOSYASI):
        print(f"   {'VAR ' if os.path.exists(p) else 'YOK '} {p}")

    if not os.path.exists(config.NUFUS_DOSYASI):
        print("\n=> Nüfus dosyası yok. Zip'i proje klasörüne tekrar açın (veri/mahalle_nufus.csv gelmeli).")
        return
    tablo = nufus_tablosu_oku(config.NUFUS_DOSYASI)
    print(f"\n2) Nüfus dosyası: {len(tablo)} mahalle, toplam {sum(v[1] for v in tablo.values()):,} kişi")

    if not os.path.exists(config.MAHALLE_DOSYASI):
        print("\n=> Mahalle sınırları yok. Çalıştırın:  python veri_indir.py --mahalle")
        return

    import geopandas as gpd
    import osmnx as ox

    from nufus import dugum_mahalle_ata

    mah = gpd.read_file(config.MAHALLE_DOSYASI)
    print(f"\n3) Mahalle dosyası: {len(mah)} kayıt, geometri: {sorted(set(mah.geometry.geom_type))}")
    print("   Adlar:", ", ".join(map(str, mah["ad"].tolist()[:30])))

    print("\n4) OSM adı -> nüfus dosyası eşleşmesi")
    for ad in mah["ad"]:
        e = eslestir(ad, set(tablo))
        print(f"   {'OK  ' if e else 'YOK '} {ad!s:<35} -> {tablo[e][0] if e else '(eşleşmedi: ' + normalize(ad) + ')'}")

    G = ox.load_graphml(config.GRAF_DOSYASI)
    dm = dugum_mahalle_ata(G, mah)
    print(f"\n5) Kavşak atama: {len(dm)} / {G.number_of_nodes()} kavşak bir mahalleye atandı")
    say = {}
    for m in dm.values():
        say[m] = say.get(m, 0) + 1
    for m, n in sorted(say.items(), key=lambda x: -x[1])[:30]:
        print(f"   {m!s:<35} {n} kavşak")


if __name__ == "__main__":
    main()
