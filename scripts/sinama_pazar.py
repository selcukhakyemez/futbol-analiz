"""Yeni pazarlar: takim sutu, takim isabetli sutu, mac korneri. Tahmin edilen olasilik ile gerceklesen oran."""
import datetime as dt
import numpy as np
from scipy import stats
from model import *
maclar = maclari_oku()
BAS, SON = dt.date(2024, 7, 1), dt.date.today()
def tahminler(olcut):
    cikti, gun = [], BAS
    while gun < SON:
        hafta = [m for m in maclar if gun <= m["tarih"] < gun + dt.timedelta(7) and not np.isnan(m[olcut]).any() and m["yarisma"] in ANA_LIGLER]
        if hafta:
            md = Model(maclar, gun, olcut, 365, 5.0)
            cikti += [(m, md.beklenen(m["yarisma"], m["ev"], m["dep"], m["tarafsiz"]), md) for m in hafta]
        gun += dt.timedelta(7)
    return cikti
def rapor(ad, satirlar):
    p = np.array([s[0] for s in satirlar]); y = np.array([s[1] for s in satirlar], float)
    print(f"\n{ad}  (n={len(p)})")
    for lo, hi in [(0, .1), (.1, .2), (.2, .3), (.3, .4), (.4, .5), (.5, .6), (.6, .7), (.7, .8), (.8, 1.01)]:
        k = (p >= lo) & (p < hi)
        if k.sum() >= 30:
            print(f"  tahmin %{lo*100:.0f}-{hi*100:.0f}: ort. tahmin %{p[k].mean()*100:.1f}  gerceklesen %{y[k].mean()*100:.1f}  n={k.sum()}")
for olcut, cizgiler in (("sut", (8.5, 10.5, 12.5, 14.5)), ("isabet", (3.5, 4.5, 5.5, 6.5))):
    r = tahminler(olcut)
    for mod in ("nb", "poisson"):
        s = []
        for m, b, md in r:
            for i in (0, 1):
                for c in cizgiler:
                    p = float(stats.poisson.sf(int(c), b[i])) if mod == "poisson" else md.ust(b[i], c)
                    s.append((p, m[olcut][i] > c))
        rapor(f"takim {olcut} ({mod}), cizgiler {cizgiler}", s)
r = tahminler("korner")
for c in (8.5, 9.5, 10.5, 11.5):
    rapor(f"mac korner {c}", [(md.ust(sum(b), c), sum(m["korner"]) > c) for m, b, md in r])
