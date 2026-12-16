"""Gelistirme denemeleri: (1) piyasa kaynakli toplam gol + son 3 mac formu girdisi, (2) yari omur / kisa-uzun karisim."""
import datetime as dt, itertools
import numpy as np
from scipy import stats, optimize
from model import *

maclar = maclari_oku()
AYAR_BAS, SINAMA_BAS, SON = dt.date(2023, 7, 1), dt.date(2024, 7, 1), dt.date.today()
CIZ = {"sut": 24.5, "isabet": 8.5, "sari": 3.5, "korner": 9.5}


def tahminler(bas, son, olcut, yariomur=365):
    cikti, gun = [], bas
    while gun < son:
        hafta = [m for m in maclar if gun <= m["tarih"] < gun + dt.timedelta(7) and not np.isnan(m[olcut]).any() and m["yarisma"] in ANA_LIGLER + KUPALAR]
        if hafta:
            model = Model(maclar, gun, olcut, yariomur, 5.0)
            cikti += [(m, model.beklenen(m["yarisma"], m["ev"], m["dep"], m["tarafsiz"]), model) for m in hafta]
        gun += dt.timedelta(7)
    return cikti


def gecmis_form(olcut):
    """Her mac icin iki takimin onceki 3 macindaki toplam (olcut) ortalamasi."""
    son, sonuc = {}, {}
    for i, m in enumerate(sorted(maclar, key=lambda x: x["tarih"])):
        if np.isnan(m[olcut]).any():
            continue
        f = []
        for t in (m["ev"], m["dep"]):
            l = son.get(t, [])[-3:]
            f.append(np.mean(l) if len(l) == 3 else np.nan)
        sonuc[id(m)] = f
        for t in (m["ev"], m["dep"]):
            son.setdefault(t, []).append(sum(m[olcut]))
    return sonuc


def piyasa_gol(m):
    """2,5 ustu piyasa olasiligindan ima edilen toplam gol (Poisson ters cozumu)."""
    q = piyasa(m["oran25"])
    if q is None or not 0.05 < q[0] < 0.95:
        return None
    return optimize.brentq(lambda lam: stats.poisson.sf(2, lam) - q[0], 0.3, 8)


def ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -np.log(p if y else 1 - p)


print("== 1) PIYASA GOLU + SON 3 MAC FORMU ==", flush=True)
for olcut, cizgi in CIZ.items():
    form = gecmis_form(olcut)
    ayar, test = tahminler(AYAR_BAS, SINAMA_BAS, olcut), tahminler(SINAMA_BAS, SON, olcut)
    ortgol = np.mean([sum(m["gol"]) for m in maclar if m["tarih"] < SINAMA_BAS and not np.isnan(m["gol"]).any()])

    def ozellik(m, b):
        top = sum(b)
        z1 = z2 = 0.0
        pg = piyasa_gol(m)
        if pg is not None:
            z1 = float(np.clip(np.log(pg / ortgol), -0.6, 0.6))  # mac normalden ne kadar golcu
        f = form.get(id(m), [np.nan, np.nan])
        if not np.isnan(f).any():
            z2 = float(np.clip(np.log(max(np.mean(f), 0.1) / top), -0.5, 0.5))
        return z1, z2

    fa = [ozellik(m, b) for m, b, _ in ayar]
    ft = [ozellik(m, b) for m, b, _ in test]

    def skor(veri, f, c1, c2):
        return np.mean([ll(mod.ust(sum(b) * np.exp(c1 * z1 + c2 * z2), cizgi), sum(m[olcut]) > cizgi) for (m, b, mod), (z1, z2) in zip(veri, f)])
    grid = [0, .1, .2, .3, .4]
    en = min(itertools.product(grid, grid), key=lambda c: skor(ayar, fa, *c))
    y_ = lambda veri: np.mean([sum(m[olcut]) > cizgi for m, _, _ in veri])
    isabet = lambda f, c1, c2: np.mean([(mod.ust(sum(b) * np.exp(c1 * z1 + c2 * z2), cizgi) > .5) == (sum(m[olcut]) > cizgi) for (m, b, mod), (z1, z2) in zip(test, f)])
    print(f"{olcut} (cizgi {cizgi}): secilen katsayilar {en}, test log-kayip once {skor(test, ft, 0, 0):.4f} sonra {skor(test, ft, *en):.4f} | isabet once %{100 * isabet(ft, 0, 0):.1f} sonra %{100 * isabet(ft, *en):.1f} | taban %{100 * max(y_(test), 1 - y_(test)):.1f} | n={len(test)}", flush=True)

print("\n== 2) YARI OMUR VE KISA-UZUN KARISIM (gol, 1X2) ==", flush=True)
def sonuc(m):
    a, b = m["gol"]; return 0 if a > b else 1 if a == b else 2
tum = {h: tahminler(SINAMA_BAS, SON, "gol", h) for h in (120, 180, 365, 540, 900)}
def lk(listeler, w):
    # w: {yariomur: agirlik} karisimi
    n = len(listeler[next(iter(w))]); top = 0
    for i in range(n):
        m = listeler[next(iter(w))][i][0]
        p = sum(a * mac_sonucu(skor_tablosu(*listeler[h][i][1]))[sonuc(m)] for h, a in w.items())
        top += -np.log(max(p, 1e-9))
    return top / n
for h in (120, 180, 365, 540, 900):
    print("yari omur", h, "log-kayip", round(lk(tum, {h: 1}), 4), flush=True)
for a, b in ((180, 540), (120, 900), (180, 900), (365, 900)):
    print("karisim", a, "+", b, round(lk(tum, {a: .5, b: .5}), 4), flush=True)
