"""Birlesik secenekler ve ilk yari tahminlerini 2024-07'den bugune haftalik yeniden egitimle sinar."""
import collections, datetime as dt
from model import *

maclar = maclari_oku()
SINAMA_BAS = dt.date(2024, 7, 1)
kova = collections.defaultdict(lambda: [0, 0.0, 0])          # kombine: (n, toplam p, tutan)
iy_kayip, iy_taban, iy_isabet, iy_n = [], [], [], 0
iy05 = [0, 0.0, 0]
htft = collections.defaultdict(lambda: [0, 0.0, 0])
gun = SINAMA_BAS
while gun < dt.date.today():
    hafta = [m for m in maclar if gun <= m["tarih"] < gun + dt.timedelta(7) and m["yarisma"] in ANA_LIGLER + KUPALAR
             and not np.isnan(m["gol"]).any()]
    if hafta:
        model = Model(maclar, gun, "gol", 365, 5.0)
        pay = iy_paylari([m for m in maclar if m["tarih"] < gun])
        egitim_iy = [m for m in maclar if m["tarih"] < gun and m["yarisma"] in ANA_LIGLER and not np.isnan(m["iy"]).any()]
        taban = np.bincount([0 if m["iy"][0] > m["iy"][1] else 1 if m["iy"][0] == m["iy"][1] else 2 for m in egitim_iy], minlength=3)
        taban = taban / taban.sum()
        for m in hafta:
            b = model.beklenen(m["yarisma"], m["ev"], m["dep"], m["tarafsiz"])
            tablo = skor_tablosu(*b)
            for parcalar, p in kombineler(tablo):
                if not 0.2 <= p <= 0.9:
                    continue
                aralik = f"{int(p * 20) * 5}-{int(p * 20) * 5 + 5}"
                tip = "cs" if len(parcalar) == 1 else parcalar[0][0] + "+" + parcalar[1][0]
                for anahtar in (aralik, "tum", tip):
                    x = kova[anahtar]; x[0] += 1; x[1] += p; x[2] += bool(tuttu("kombine", parcalar, m))
            if m["yarisma"] in ANA_LIGLER and not np.isnan(m["iy"]).any():
                iy, tam = yari_tablolari(*b, *pay)
                h, g = m["iy"]; gercek = "1" if h > g else "X" if h == g else "2"
                iy_kayip.append(-np.log(max(iy[gercek], 1e-9)))
                iy_taban.append(-np.log(taban[["1", "X", "2"].index(gercek)]))
                en = max("1X2", key=lambda k: iy[k]); iy_isabet.append(en == gercek); iy_n += 1
                iy05[0] += 1; iy05[1] += iy["05u"]; iy05[2] += (h + g > 0)
                son = "1" if m["gol"][0] > m["gol"][1] else "X" if m["gol"][0] == m["gol"][1] else "2"
                for (a, c), p in tam.items():
                    if p >= 0.12:
                        x = htft[f"{a}/{c}"]; x[0] += 1; x[1] += p; x[2] += (a == gercek and c == son)
    gun += dt.timedelta(7)

print("IY pay", iy_paylari(maclar))
print("IY maç", iy_n, "kayip model", round(float(np.mean(iy_kayip)), 4), "taban", round(float(np.mean(iy_taban)), 4),
      "favori isabeti", round(100 * float(np.mean(iy_isabet)), 1))
print("IY gol var: soylenen", round(100 * iy05[1] / iy05[0], 1), "gerceklesen", round(100 * iy05[2] / iy05[0], 1))
for k, (n, p, t) in sorted(htft.items()):
    print("IY/MS", k, n, "soylenen %", round(100 * p / n, 1), "gerceklesen %", round(100 * t / n, 1))
for k, (n, p, t) in sorted(kova.items()):
    print("kombine", k, n, "soylenen %", round(100 * p / n, 1), "gerceklesen %", round(100 * t / n, 1))
