"""Denemeler: (1) derbi etkisi, (2) takima ozel ev/deplasman avantaji, (3) favori/underdog iken performans farki."""
import datetime as dt, itertools, collections
import numpy as np
from model import *

maclar = maclari_oku()
AYAR_BAS, SINAMA_BAS, SON = dt.date(2023, 7, 1), dt.date(2024, 7, 1), dt.date.today()
isimler = {m["ev"] for m in maclar} | {m["dep"] for m in maclar}

def cift(*g):
    return {frozenset(c) for c in itertools.combinations(g, 2)}
DERBI = (cift("Fenerbahce", "Galatasaray", "Besiktas") | cift("Trabzonspor", "Fenerbahce") | cift("Trabzonspor", "Galatasaray") | cift("Trabzonspor", "Besiktas")
         | cift("Man United", "Man City") | cift("Liverpool", "Everton") | cift("Arsenal", "Tottenham") | cift("Chelsea", "Tottenham") | cift("Chelsea", "Arsenal")
         | cift("Man United", "Liverpool") | cift("West Ham", "Tottenham") | cift("Real Madrid", "Barcelona") | cift("Real Madrid", "Ath Madrid") | cift("Barcelona", "Ath Madrid")
         | cift("Sevilla", "Betis") | cift("Ath Bilbao", "Sociedad") | cift("Inter", "Milan") | cift("Roma", "Lazio") | cift("Juventus", "Torino") | cift("Juventus", "Inter")
         | cift("Juventus", "Milan") | cift("Dortmund", "Schalke 04") | cift("Bayern Munich", "Dortmund") | cift("Hamburg", "Werder Bremen") | cift("Koln", "M'gladbach")
         | cift("Hertha", "Union Berlin") | cift("Paris SG", "Marseille") | cift("Lyon", "St Etienne") | cift("Marseille", "Lyon") | cift("Nice", "Monaco"))
eksik = {t for c in DERBI for t in c if t not in isimler}
print("derbi listesinde veride bulunmayan takim adlari:", sorted(eksik))

def tahminler(bas, son, olcut):
    cikti, gun = [], bas
    while gun < son:
        hafta = [m for m in maclar if gun <= m["tarih"] < gun + dt.timedelta(7) and not np.isnan(m[olcut]).any() and m["yarisma"] in ANA_LIGLER + KUPALAR]
        if hafta:
            model = Model(maclar, gun, olcut, 365, 5.0)
            cikti += [(m, model.beklenen(m["yarisma"], m["ev"], m["dep"], m["tarafsiz"])) for m in hafta]
        gun += dt.timedelta(7)
    return sorted(cikti, key=lambda x: x[0]["tarih"])

print("\n== 1) DERBI: gerceklesen / beklenen toplam (2023-07'den bugune) ==", flush=True)
for olcut in ("gol", "sari", "korner", "sut", "isabet"):
    r = tahminler(AYAR_BAS, SON, olcut)
    d = [(sum(m[olcut]), sum(b)) for m, b in r if frozenset((m["ev"], m["dep"])) in DERBI and m["yarisma"] in ANA_LIGLER]
    n = [(sum(m[olcut]), sum(b)) for m, b in r if frozenset((m["ev"], m["dep"])) not in DERBI and m["yarisma"] in ANA_LIGLER]
    a = np.array(d); oran = a[:, 0].sum() / a[:, 1].sum()
    se = np.std(a[:, 0] - oran * a[:, 1], ddof=1) / np.sqrt(len(a)) / a[:, 1].mean()
    on = np.array(n); print(f"{olcut}: derbi {len(a)} mac, gerceklesen/beklenen {oran:.3f} (±{se:.3f}); derbi disi {on[:,0].sum()/on[:,1].sum():.3f}", flush=True)

print("\n== 2 ve 3) gol modeli, 1X2 log-kayip (dusuk iyi) ==", flush=True)
r = tahminler(AYAR_BAS, SON, "gol")
def sonuc(m):
    a, b = m["gol"]; return 0 if a > b else 1 if a == b else 2
def ll(m, e1, e2):
    return -np.log(max(mac_sonucu(skor_tablosu(e1, e2))[sonuc(m)], 1e-9))
def calistir(ozellik_fn, c, k):
    """ozellik_fn(m, e1, e2, durum) -> x; durum kronolojik olarak guncellenir. Ayar ve sinama log-kayiplari."""
    durum = collections.defaultdict(lambda: [0.0, 0])
    a_, t_ = [], []
    for m, (e1, e2) in r:
        x = ozellik_fn(m, e1, e2, durum, k)
        l = ll(m, e1 * np.exp(c * x), e2 * np.exp(-c * x))
        (a_ if m["tarih"] < SINAMA_BAS else t_).append(l)
        ozellik_fn.guncelle(m, e1, e2, durum)
    return np.mean(a_), np.mean(t_)
def sapma(durum, anahtar, k):
    s, n = durum[anahtar]; return s / (n + k)
def ev_dep(m, e1, e2, durum, k):
    return (sapma(durum, ("ev", m["ev"]), k) - sapma(durum, ("dep", m["dep"]), k)) / 2
def ev_dep_g(m, e1, e2, durum):
    gf = (m["gol"][0] - m["gol"][1]) - (e1 - e2)
    durum[("ev", m["ev"])][0] += gf; durum[("ev", m["ev"])][1] += 1
    durum[("dep", m["dep"])][0] += -gf; durum[("dep", m["dep"])][1] += 1
ev_dep.guncelle = ev_dep_g
def fav(m, e1, e2, durum, k):
    # evsahibi favori mi? favori / underdog sapmalari ayri izlenir
    f1 = e1 >= e2
    sev = sapma(durum, ("fav" if f1 else "und", m["ev"]), k); sdp = sapma(durum, ("und" if f1 else "fav", m["dep"]), k)
    return (sev - sdp) / 2
def fav_g(m, e1, e2, durum):
    f1 = e1 >= e2; gf = (m["gol"][0] - m["gol"][1]) - (e1 - e2)
    for anahtar, v in ((("fav" if f1 else "und", m["ev"]), gf), (("und" if f1 else "fav", m["dep"]), -gf)):
        durum[anahtar][0] += v; durum[anahtar][1] += 1
fav.guncelle = fav_g
temel = calistir(lambda *a: 0.0, 0, 1) if False else None
base_a = np.mean([ll(m, e1, e2) for m, (e1, e2) in r if m["tarih"] < SINAMA_BAS]); base_t = np.mean([ll(m, e1, e2) for m, (e1, e2) in r if m["tarih"] >= SINAMA_BAS])
print(f"temel model: ayar {base_a:.4f} sinama {base_t:.4f}")
for ad, fn in (("takima ozel ev/deplasman", ev_dep), ("favori/underdog performansi", fav)):
    en = min(itertools.product((0.1, 0.2, 0.4, 0.6), (5, 10, 20)), key=lambda ck: calistir(fn, *ck)[0])
    a, t = calistir(fn, *en)
    print(f"{ad}: secilen (katsayi, yumusatma) {en}, ayar {a:.4f} (temel {base_a:.4f}), SINAMA {t:.4f} (temel {base_t:.4f}), fark {t - base_t:+.4f}", flush=True)
