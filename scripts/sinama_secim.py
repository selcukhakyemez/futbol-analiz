"""En iyi uc secimin gecmiste ne siklikla tuttugunu olcer (2024-07'den bugune, haftalik yeniden egitim)."""
import collections, datetime as dt
from model import *

maclar = maclari_oku()
sayac = collections.defaultdict(lambda: [0, 0, 0.0])
gun = dt.date(2024, 7, 1)
while gun < dt.date.today():
    hafta = [m for m in maclar if gun <= m["tarih"] < gun + dt.timedelta(7) and m["yarisma"] in ANA_LIGLER + KUPALAR]
    if hafta:
        md = {o: Model(maclar, gun, o, 365, 5.0) for o in OLCUTLER}
        for m in hafta:
            b = {o: md[o].beklenen(m["yarisma"], m["ev"], m["dep"], m["tarafsiz"]) for o in OLCUTLER}
            s = mac_sonucu(skor_tablosu(*b["gol"]))
            q, q25 = piyasa(m["oran"]), piyasa(m["oran25"])
            ust = {k: md[k].ust(sum(b[k]), c) for k, c in CIZGILER.items()}
            for sira, (pazar, taraf, p) in enumerate(en_iyi_uc(q if q is not None else s[:3],
                    q25[0] if q25 is not None else s[3], s[4], ust), 1):
                r = tuttu(pazar, taraf, m)
                if r is None:
                    continue
                for anahtar in (f"sira {sira}", f"pazar {pazar}", "tum"):
                    x = sayac[anahtar]; x[0] += 1; x[1] += r; x[2] += p
    gun += dt.timedelta(7)
for k, (n, d, p) in sorted(sayac.items()):
    print(f"{k}: {n} secim, soylenen %{100 * p / n:.1f}, gerceklesen %{100 * d / n:.1f}")
