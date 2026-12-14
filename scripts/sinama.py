"""Geriye donuk sinama: her hafta model yalnizca o gune kadarki maclarla yeniden kurulur."""
import datetime as dt, json, sys
import numpy as np
from model import *

maclar = maclari_oku()


def tahminler(bas, son, olcut, yariomur, ceza):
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


def logkayip(p, i):
    return -np.log(max(p[i], 1e-9))


AYAR_BAS, SINAMA_BAS, SON = dt.date(2023, 7, 1), dt.date(2024, 7, 1), dt.date.today()

# 1) Ayarlar yalnizca 2023-24 sezonunda secilir
denemeler = {}
for yariomur in (180, 365, 730):
    for ceza in (2.0, 5.0, 10.0):
        t = tahminler(AYAR_BAS, SINAMA_BAS, "gol", yariomur, ceza)
        denemeler[(yariomur, ceza)] = (np.mean([logkayip(mac_sonucu(skor_tablosu(*b))[:3], sonuc(m)) for m, b, _ in t]), t)
(yariomur, ceza), (_, ayar) = min(denemeler.items(), key=lambda x: x[1][0])
karisim = {}
for a in np.linspace(0, 1, 21):
    karisim[a] = np.mean([logkayip(a * np.array(mac_sonucu(skor_tablosu(*b))[:3]) + (1 - a) * piyasa(m["oran"]), sonuc(m))
                          for m, b, _ in ayar if piyasa(m["oran"]) is not None])
agirlik = float(min(karisim, key=karisim.get))
print("secilen yariomur", yariomur, "ceza", ceza, "model agirligi", agirlik)

# 2) Sinama: 2024-07'den bugune (ayar secerken hic bakilmadi)
t = tahminler(SINAMA_BAS, SON, "gol", yariomur, ceza)


def ozet(secim):
    veri = [(m, np.array(mac_sonucu(skor_tablosu(*b))), piyasa(m["oran"])) for m, b, _ in t if secim(m)]
    veri = [(m, p, q) for m, p, q in veri if q is not None]
    taban = np.bincount([sonuc(m) for m, _, _ in ayar], minlength=3) / len(ayar)
    satir = {"mac": len(veri)}
    for ad, fn in [("taban", lambda p, q: taban), ("model", lambda p, q: p[:3]), ("piyasa", lambda p, q: q),
                   ("karisim", lambda p, q: agirlik * p[:3] + (1 - agirlik) * q)]:
        o = [(fn(p, q), sonuc(m)) for m, p, q in veri]
        satir[ad] = (round(100 * np.mean([np.argmax(x) == i for x, i in o]), 1), round(float(np.mean([logkayip(x, i) for x, i in o])), 4))
    # guven dilimleri (model favorisi)
    for alt, ust in [(0, .45), (.45, .55), (.55, .65), (.65, 1.01)]:
        d = [(p[:3].max(), np.argmax(p[:3]) == sonuc(m)) for m, p, q in veri if alt <= p[:3].max() < ust]
        if d:
            satir[f"guven {alt}-{ust}"] = (len(d), round(100 * float(np.mean([x for x, _ in d])), 1), round(100 * float(np.mean([y for _, y in d])), 1))
    # deger bahsi denemesi: model olasiligi x oran > 1.05 olan secime 1 birim
    for esik in (1.05, 1.15):
        kazanc = [m["oran"][i] - 1 if sonuc(m) == i else -1 for m, p, q in veri for i in range(3) if p[i] * m["oran"][i] > esik]
        satir[f"deger>{esik}"] = (len(kazanc), round(100 * float(np.mean(kazanc)), 1) if kazanc else 0)
    g = [(p[3], m["gol"][0] + m["gol"][1] > 2.5, m["oran25"]) for m, p, q in veri if not np.isnan(m["oran25"]).any()]
    if g:
        satir["2.5 model/piyasa isabet"] = (round(100 * float(np.mean([(x > .5) == y for x, y, _ in g])), 1),
                                            round(100 * float(np.mean([(o[0] < o[1]) == y for _, y, o in g])), 1))
    return satir


gruplar = {"tum": lambda m: True, "ligler": lambda m: m["yarisma"] in ANA_LIGLER, "kupalar": lambda m: m["yarisma"] in KUPALAR}
gruplar.update({lig: (lambda l: lambda m: m["yarisma"] == l)(lig) for lig in ANA_LIGLER})
for ad, secim in gruplar.items():
    print(ad, ozet(secim))

for olcut, cizgi in [("korner", 9.5), ("isabet", 8.5), ("sari", 3.5), ("sut", 24.5)]:
    tt = tahminler(SINAMA_BAS, SON, olcut, yariomur, ceza)
    once = [m for m in maclar if m["tarih"] < SINAMA_BAS and not np.isnan(m[olcut]).any()]
    taban = {y: np.mean([sum(m[olcut]) > cizgi for m in once if m["yarisma"] == y]) for y in LIGLER + KUPALAR}
    veri = [(model.ust(sum(b), cizgi), taban[m["yarisma"]], sum(m[olcut]) > cizgi, sum(b), sum(m[olcut])) for m, b, model in tt]
    p, q, y, bek, ger = map(np.array, zip(*veri))
    emin = np.abs(p - .5) > .15
    print(olcut, cizgi, "mac", len(y), "isabet model/taban", round(100 * np.mean((p > .5) == y), 1), round(100 * np.mean((q > .5) == y), 1),
          "brier", round(float(np.mean((p - y) ** 2)), 4), round(float(np.mean((q - y) ** 2)), 4),
          "emin", int(emin.sum()), round(100 * np.mean((p > .5)[emin] == y[emin]), 1) if emin.any() else "-",
          "ort hata", round(float(np.mean(np.abs(bek - ger))), 2), "korelasyon", round(float(np.corrcoef(bek, ger)[0, 1]), 3))
