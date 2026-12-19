"""Faul: modelin faul icin de dogru olasilik verip vermedigini sinar (tahmin ile gerceklesen)."""
import datetime as dt
import numpy as np
from scipy import stats
import model
model.FD["faul"] = ("HF", "AF")
model.OLCUTLER.append("faul")
model.KUPALAR.clear()
from model import *
maclar = maclari_oku()
BAS, SON = dt.date(2024, 7, 1), dt.date.today()
r, gun = [], BAS
while gun < SON:
    hafta = [m for m in maclar if gun <= m["tarih"] < gun + dt.timedelta(7) and not np.isnan(m.get("faul", (np.nan,))).any() and m["yarisma"] in ANA_LIGLER]
    if hafta:
        md = Model(maclar, gun, "faul", 365, 5.0)
        r += [(m, md.beklenen(m["yarisma"], m["ev"], m["dep"], m["tarafsiz"]), md) for m in hafta]
    gun += dt.timedelta(7)
def rapor(ad, s):
    p = np.array([x[0] for x in s]); y = np.array([x[1] for x in s], float)
    print(f"\n{ad} (n={len(p)}) ortalama {y.mean():.3f}")
    for lo, hi in [(0,.1),(.1,.2),(.2,.3),(.3,.4),(.4,.5),(.5,.6),(.6,.7),(.7,.8),(.8,1.01)]:
        k = (p >= lo) & (p < hi)
        if k.sum() >= 30: print(f"  tahmin %{lo*100:.0f}-{hi*100:.0f}: ort %{p[k].mean()*100:.1f} gercek %{y[k].mean()*100:.1f} n={k.sum()}")
    print("  log-kayip", -np.mean(y*np.log(np.clip(p,1e-6,1))+(1-y)*np.log(np.clip(1-p,1e-6,1))), "taban", -np.mean(y*np.log(y.mean())+(1-y)*np.log(1-y.mean())))
print("ortalama mac faul:", np.mean([sum(m["faul"]) for m, _, _ in r]), "takim:", np.mean([m["faul"][0] for m, _, _ in r]))
for c in (20.5, 22.5, 24.5, 26.5):
    rapor(f"mac faul {c}", [(md.ust(sum(b), c), sum(m["faul"]) > c) for m, b, md in r])
rapor("takim faul 10.5/12.5/14.5", [(md.ust(b[i], c), m["faul"][i] > c) for m, b, md in r for i in (0, 1) for c in (10.5, 12.5, 14.5)])
