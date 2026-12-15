"""Yeni veri denemeleri: dinlenme gunu, hakem, kapanis orani. Ayar 2023-24'te, sinama 2024-07'den sonra."""
import datetime as dt
import numpy as np
from scipy import optimize
from model import *

maclar = maclari_oku()
AYAR_BAS, SINAMA_BAS, SON = dt.date(2023, 7, 1), dt.date(2024, 7, 1), dt.date.today()


def tahminler(bas, son, olcut, yariomur=365, ceza=5.0):
    cikti, gun = [], bas
    while gun < son:
        hafta = [m for m in maclar if gun <= m["tarih"] < gun + dt.timedelta(7) and not np.isnan(m[olcut]).any() and m["yarisma"] in ANA_LIGLER + KUPALAR]
        if hafta:
            model = Model(maclar, gun, olcut, yariomur, ceza)
            cikti += [(m, model.beklenen(m["yarisma"], m["ev"], m["dep"], m["tarafsiz"]), model) for m in hafta]
        gun += dt.timedelta(7)
    return cikti


def sonuc(m):
    a, b = m["gol"]
    return 0 if a > b else 1 if a == b else 2


# dinlenme gunu: takimin onceki macindan (herhangi bir yarisma) bu yana gecen gun
son_mac, dinlenme, yogun = {}, {}, {}
gecmis = {}
for i, m in enumerate(maclar):
    for t in (m["ev"], m["dep"]):
        d = (m["tarih"] - son_mac[t]).days if t in son_mac else 14
        l = gecmis.setdefault(t, [])
        yogun[(i, t)] = sum((m["tarih"] - x).days <= 14 for x in l[-6:])
        dinlenme[(i, t)] = min(max(d, 2), 10)
    for t in (m["ev"], m["dep"]):
        son_mac[t] = m["tarih"]
        gecmis[t].append(m["tarih"])
idx = {id(m): i for i, m in enumerate(maclar)}

print("modeller kuruluyor...", flush=True)
ayar = tahminler(AYAR_BAS, SINAMA_BAS, "gol")
test = tahminler(SINAMA_BAS, SON, "gol")


def ll(m, b, f=0.0, k=0.0):
    e1, e2 = b[0] * np.exp(k * f), b[1] * np.exp(-k * f)
    return -np.log(max(mac_sonucu(skor_tablosu(e1, e2))[sonuc(m)], 1e-9))


print("\n== 1) DINLENME GUNU ==")
def ozellik(m, mod):
    i = idx[id(m)]
    if mod == "dinlenme":
        return np.log(dinlenme[(i, m["ev"])]) - np.log(dinlenme[(i, m["dep"])])
    return (yogun[(i, m["dep"])] - yogun[(i, m["ev"])]) / 3
for mod in ("dinlenme", "yogun"):
    fa = [ozellik(m, mod) for m, _, _ in ayar]
    en = min([0, .02, .04, .06, .08, .1], key=lambda k: np.mean([ll(m, b, f, k) for (m, b, _), f in zip(ayar, fa)]))
    ft = [ozellik(m, mod) for m, _, _ in test]
    on = np.mean([ll(m, b) for m, b, _ in test]); so = np.mean([ll(m, b, f, en) for (m, b, _), f in zip(test, ft)])
    print(mod, "secilen katsayi", en, "sinama log-kayip once", round(on, 4), "sonra", round(so, 4), "(dusuk iyi)")

print("\n== 2) HAKEM (sari kart) ==")
tk = tahminler(AYAR_BAS, SON, "sari")
taban = {y: np.mean([sum(m["sari"]) > 3.5 for m in maclar if m["tarih"] < SINAMA_BAS and m["yarisma"] == y and not np.isnan(m["sari"]).any()]) for y in LIGLER + KUPALAR}


def hakem_sinama(k):
    toplam = {}
    sonuc_ = []
    for m, b, model in sorted(tk, key=lambda x: x[0]["tarih"]):
        h = m["hakem"]
        g, e = toplam.get(h, (0.0, 0.0))
        oran = (g + k) / (e + k) if h else 1.0
        bek = sum(b) * oran
        p = model.ust(bek, 3.5); p0 = model.ust(sum(b), 3.5); y = sum(m["sari"]) > 3.5
        if h:
            toplam[h] = (g + sum(m["sari"]), e + sum(b))
        sonuc_.append((m["tarih"], p, p0, y))
    return sonuc_
for k in (5, 10, 20, 40):
    r = hakem_sinama(k)
    a = [x for x in r if x[0] < SINAMA_BAS]
    print("k", k, "ayar brier", round(np.mean([(p - y) ** 2 for _, p, _, y in a]), 4), "vs hakemsiz", round(np.mean([(p0 - y) ** 2 for _, _, p0, y in a]), 4))
kb = min((5, 10, 20, 40), key=lambda k: np.mean([(p - y) ** 2 for t_, p, _, y in hakem_sinama(k) if t_ < SINAMA_BAS]))
r = [x for x in hakem_sinama(kb) if x[0] >= SINAMA_BAS]
print("secilen k", kb, "SINAMA brier hakemli", round(np.mean([(p - y) ** 2 for _, p, _, y in r]), 4), "hakemsiz", round(np.mean([(p0 - y) ** 2 for _, _, p0, y in r]), 4),
      "isabet", round(100 * np.mean([(p > .5) == y for _, p, _, y in r]), 1), round(100 * np.mean([(p0 > .5) == y for _, _, p0, y in r]), 1), "mac", len(r))

print("\n== 3) KAPANIS ORANI ==")
from model import piyasa
def agirlik_sec(anahtar):
    v = [(np.array(mac_sonucu(skor_tablosu(*b))[:3]), piyasa(m[anahtar]), sonuc(m)) for m, b, _ in ayar if piyasa(m[anahtar]) is not None]
    return min(np.linspace(0, 1, 21), key=lambda a: np.mean([-np.log(max((a * p + (1 - a) * q)[i], 1e-9)) for p, q, i in v]))
for anahtar in ("oran", "kapanis"):
    a = agirlik_sec(anahtar)
    v = [(np.array(mac_sonucu(skor_tablosu(*b))[:3]), piyasa(m[anahtar]), sonuc(m)) for m, b, _ in test if piyasa(m[anahtar]) is not None and m["yarisma"] in ANA_LIGLER]
    f = lambda g: round(float(np.mean([-np.log(max(g(p, q)[i], 1e-9)) for p, q, i in v])), 4)
    acc = lambda g: round(100 * float(np.mean([np.argmax(g(p, q)) == i for p, q, i in v])), 1)
    print(anahtar, "model agirligi", a, "mac", len(v), "| log-kayip model", f(lambda p, q: p), "piyasa", f(lambda p, q: q), "karisim", f(lambda p, q: a * p + (1 - a) * q),
          "| isabet model", acc(lambda p, q: p), "piyasa", acc(lambda p, q: q), "karisim", acc(lambda p, q: a * p + (1 - a) * q))
