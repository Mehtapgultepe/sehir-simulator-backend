import os as _os, sys as _sys
_KOK = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path[:0] = [_os.path.join(_KOK, "tests", "_stub"), _KOK]
_os.chdir(_KOK)
import sys, os, networkx as nx
from nufus import normalize, eslestir, nufus_tablosu_oku, dugum_nufus_hesapla, nufus_etkisi, mahalle_etkisi

# 1) Gerçek dosya okunuyor mu, toplam doğru mu
t = nufus_tablosu_oku("veri/mahalle_nufus.csv")
assert len(t) == 21 and sum(v[1] for v in t.values()) == 458573, (len(t), sum(v[1] for v in t.values()))

# 2) OSM'deki muhtemel adların hepsi eşleşiyor mu
osm = ["19 Mayıs Mahallesi","Acıbadem Mahallesi","Bostancı Mahallesi","Caddebostan Mahallesi",
"Caferağa Mahallesi","Dumlupınar Mahallesi","Eğitim Mahallesi","Erenköy Mahallesi","Fenerbahçe Mahallesi",
"Feneryolu Mahallesi","Fikirtepe Mahallesi","Göztepe Mahallesi","Hasanpaşa Mahallesi","Koşuyolu Mahallesi",
"Kozyatağı Mahallesi","Merdivenköy Mahallesi","Osmanağa Mahallesi","Rasimpaşa Mahallesi",
"Sahrayı Cedit Mahallesi","Suadiye Mahallesi","Zühtüpaşa Mahallesi"]
eslesen = {o: eslestir(o, set(t)) for o in osm}
yok = [o for o,e in eslesen.items() if e is None]
assert not yok, yok
assert len(set(eslesen.values())) == 21, "iki mahalle aynı satıra eşleşti"
assert eslestir("İstanbul Mah.", set(t)) is None
print("Ad eşleştirme: 21/21 OK; örnek:", normalize("SAHRAYICEDİT"), normalize("Sahrayı Cedit Mahallesi"), normalize("19.May"))

# 3) Nüfus dağıtımı ve etki
dm = {1:"Göztepe Mahallesi",2:"Göztepe Mahallesi",3:"Göztepe Mahallesi",4:"Koşuyolu Mahallesi",5:"Bilinmeyen Mahallesi",6:"Koşuyolu Mahallesi"}
once = {1:2.0,2:3.0,3:4.0,4:5.0,5:1.0}   # 6 baştan ulaşılamıyor -> nüfus almamalı
dn, bilgi, esz = dugum_nufus_hesapla(dm, t, set(once))
assert esz == ["Bilinmeyen Mahallesi"]
assert abs(dn[1]-38335/3)<1e-6 and dn[4]==6648 and 6 not in dn
sonra = {1:2.0,2:6.0,4:5.0,5:1.0}         # 2 uzadı (+3), 3 koptu
nf = nufus_etkisi(once, sonra, dn, 1)
print(nf)
assert nf["uzayan_nufus"] == round(38335/3) and nf["kopan_nufus"] == round(38335/3)
assert nf["kisi_dakika_kaybi"] == round(38335/3*3 + 38335/3*30)
mt = mahalle_etkisi(once, sonra, {d: {dm[d]: k} for d, k in dn.items()}, bilgi, 1)
for r in mt: print(r)
assert mt[0]["Mahalle"] == "Göztepe" and mt[0]["Nüfus"] == 38335
assert mt[0]["Hastaneye ort. süre (dk)"] == 3.0 and mt[0]["Senaryoda (dk)"] == 4.0
k = [r for r in mt if r["Mahalle"]=="Koşuyolu"][0]
assert k["Fark (dk)"] == 0 and k["Hastaneden kopan nüfus"] == 0
print("NÜFUS TESTLERİ GEÇTİ")
