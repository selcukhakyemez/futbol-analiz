"""Mac sonucu (1X2): piyasa ve model olasiliklari kalibre mi? Kalibrasyon ve harman sinamasi."""
import datetime as dt
import numpy as np
from model import *
maclar = maclari_oku()
BAS, SON = dt.date(2024, 7, 1), dt.date.today()
r, gun = [], BAS
while gun < SON:
    hafta = [m for m in maclar if gun <= m["tarih"] < gun + dt.timedelta(7) and m["yarisma"] in ANA_LIGLER and not np.isnan(m["gol"]).any()]
    if hafta:
        md = Model(maclar, gun, "gol", 365, 5.0)
        for m in hafta:
            q = piyasa(m["oran"])
            if q is None: continue
            pm = np.array(mac_sonucu(skor_tablosu(*md.beklenen(m["yarisma"], m["ev"], m["dep"], m["tarafsiz"])))[:3])
            s = 0 if m["gol"][0] > m["gol"][1] else 1 if m["gol"][0] == m["gol"][1] else 2
            r.append((m["yarisma"], q, pm, s))
    gun += dt.timedelta(7)
print("mac sayisi", len(r))
def bant(ad, ps, ys, lo=.3):
    ps, ys = np.array(ps), np.array(ys, float)
    print(f"\n{ad}: ort tahmin {ps.mean():.3f} gercek {ys.mean():.3f} n={len(ps)}")
    for a, b in [(.3,.4),(.4,.5),(.5,.6),(.6,.7),(.7,.8),(.8,1.01)]:
        k = (ps >= a) & (ps < b)
        if k.sum() >= 20: print(f"  %{a*100:.0f}-{b*100:.0f}: tahmin {ps[k].mean()*100:.1f} gercek {ys[k].mean()*100:.1f} n={k.sum()}")
def en_iyi(kay, w):
    out = []
    for lig, q, pm, s in kay:
        p = w * q + (1 - w) * pm
        i = int(np.argmax(p)); out.append((lig, p[i], i == s))
    return out
for w in (1.0, 0.0, 0.5):
    e = en_iyi(r, w)
    bant(f"en iyi secim, piyasa agirligi {w}", [x[1] for x in e], [x[2] for x in e])
    print("  log-kayip", -np.mean([np.log(max(x[1],1e-6)) if x[2] else 0 for x in e]))
e = en_iyi(r, 1.0)
print("\nLige gore (piyasa, en iyi secim)")
for lig in sorted({x[0] for x in e}):
    s = [x for x in e if x[0] == lig]
    print(f"  {lig}: n={len(s)} tahmin {np.mean([x[1] for x in s]):.3f} gercek {np.mean([x[2] for x in s]):.3f}")
# kalibrasyon: dogrusal duzeltme (logit egimi)
ps = np.array([x[1] for x in e]); ys = np.array([x[2] for x in e], float)
from scipy.optimize import minimize_scalar
def kayip(a):
    z = np.log(ps/(1-ps)) * a
    p = 1/(1+np.exp(-z)); return -np.mean(ys*np.log(p)+(1-ys)*np.log(1-p))
print("\nlogit egimi:", minimize_scalar(kayip, bounds=(.3, 1.5), method="bounded").x)
