"""Veri okuma ve tahmin modeli.
Her istatistik (gol, korner, sut, isabetli sut, sari kart) icin ayri bir Poisson modeli:
beklenen = yarisma ortalamasi + ic saha + (takim uretimi - rakibin engellemesi).
Yeni maclar eskilerden daha agir sayilir. Ligler arasi guc farki kupa maclarindan ogrenilir."""
import csv, datetime as dt, pathlib
import numpy as np
from scipy import optimize, sparse, stats

KOK = pathlib.Path(__file__).resolve().parent.parent
ANA_LIGLER = ["E0", "I1", "D1", "F1", "SP1", "T1"]
# Yeni yukselen ve kupaya gelen takimlarin gecmisi icin
EK_LIGLER = ["E1", "I2", "D2", "F2", "SP2", "N1", "P1", "B1", "SC0", "G1"]
LIGLER = ANA_LIGLER + EK_LIGLER
KUPALAR = ["uefa.champions", "uefa.europa", "uefa.europa.conf"]
OLCUTLER = ["gol", "korner", "sut", "isabet", "sari"]
FD = {"gol": ("FTHG", "FTAG"), "korner": ("HC", "AC"), "sut": ("HS", "AS"),
      "isabet": ("HST", "AST"), "sari": ("HY", "AY")}
# ESPN adi -> football-data adi
ADLAR = {"AC Milan": "Milan", "AFC Bournemouth": "Bournemouth", "AS Monaco": "Monaco", "AS Roma": "Roma",
         "Athletic Club": "Ath Bilbao", "Atlético Madrid": "Ath Madrid", "Bayer Leverkusen": "Leverkusen",
         "Borussia Dortmund": "Dortmund", "Brighton & Hove Albion": "Brighton", "Celta Vigo": "Celta",
         "Eintracht Frankfurt": "Ein Frankfurt", "FC Cologne": "FC Koln", "Internazionale": "Inter",
         "Istanbul Basaksehir": "Buyuksehyr", "Leicester City": "Leicester", "Manchester City": "Man City",
         "Manchester United": "Man United", "Newcastle United": "Newcastle", "Nottingham Forest": "Nott'm Forest",
         "Paris Saint-Germain": "Paris SG", "Rayo Vallecano": "Vallecano", "Real Betis": "Betis",
         "Real Sociedad": "Sociedad", "SC Freiburg": "Freiburg", "Stade Rennais": "Rennes",
         "TSG Hoffenheim": "Hoffenheim", "Tottenham Hotspur": "Tottenham", "VfB Stuttgart": "Stuttgart",
         "VfL Wolfsburg": "Wolfsburg", "West Ham United": "West Ham", "1. FC Heidenheim 1846": "Heidenheim",
         "1. FC Union Berlin": "Union Berlin"}


def sayi(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def maclari_oku():
    maclar = []
    for lig in LIGLER:
        for yol in sorted((KOK / "data" / "ham").glob(f"{lig}_*.csv")):
            with yol.open(encoding="utf-8-sig", errors="replace") as f:
                for s in csv.DictReader(f):
                    if not s.get("HomeTeam") or not s.get("FTHG"):
                        continue
                    yil = "%y" if len(s["Date"].split("/")[-1]) == 2 else "%Y"
                    m = {"yarisma": lig, "tarih": dt.datetime.strptime(s["Date"], f"%d/%m/{yil}").date(),
                         "ev": s["HomeTeam"].strip(), "dep": s["AwayTeam"].strip(), "tarafsiz": False}
                    for olcut, (a, b) in FD.items():
                        m[olcut] = (sayi(s.get(a)), sayi(s.get(b)))
                    m["oran"] = tuple(sayi(s.get(k)) for k in ("AvgH", "AvgD", "AvgA"))
                    m["kapanis"] = tuple(sayi(s.get(k)) for k in ("AvgCH", "AvgCD", "AvgCA"))
                    m["oran25"] = tuple(sayi(s.get(k)) for k in ("Avg>2.5", "Avg<2.5"))
                    maclar.append(m)
    for lig in KUPALAR:
        with (KOK / "data" / "kupa" / f"{lig}.csv").open(encoding="utf-8") as f:
            for s in csv.DictReader(f):
                if s["durum"] != "STATUS_FULL_TIME":  # uzatmaya giden maclar 90 dakikayi yansitmaz
                    continue
                m = {"yarisma": lig, "tarih": dt.date.fromisoformat(s["tarih"][:10]),
                     "ev": ADLAR.get(s["ev"], s["ev"]), "dep": ADLAR.get(s["dep"], s["dep"]),
                     "tarafsiz": s["tarafsiz"] == "1"}
                for olcut in OLCUTLER:
                    m[olcut] = (sayi(s["ev" + olcut]), sayi(s["dep" + olcut]))
                m["oran"] = tuple(sayi(s[k]) for k in ("oran1", "oranx", "oran2"))
                m["kapanis"] = m["oran"]
                m["oran25"] = (np.nan, np.nan)
                maclar.append(m)
    maclar.sort(key=lambda m: m["tarih"])
    return maclar


class Model:
    def __init__(self, maclar, tarih, olcut, yariomur=365, ceza=4.0, baslangic=None):
        egitim = [m for m in maclar if m["tarih"] < tarih and not np.isnan(m[olcut]).any()]
        lig = {}
        for m in egitim:
            if m["yarisma"] in LIGLER:
                lig[m["ev"]] = lig[m["dep"]] = m["yarisma"]
        self.takimlar = sorted({m[k] for m in egitim for k in ("ev", "dep")})
        self.no = {t: i for i, t in enumerate(self.takimlar)}
        self.lig = lig
        self.yarismalar = LIGLER + KUPALAR
        n, k, g = len(self.takimlar), len(self.yarismalar), len(LIGLER) + 1
        self.n, self.k, self.g = n, k, g
        satir, sutun, deger, y, w = [], [], [], [], []
        for m in egitim:
            agirlik = 0.5 ** ((tarih - m["tarih"]).days / yariomur)
            for yon, (a, b) in enumerate([("ev", "dep"), ("dep", "ev")]):
                r = len(y)
                for c, v in self._sutunlar(m["yarisma"], m[a], m[b], yon == 0, m["tarafsiz"]):
                    satir.append(r); sutun.append(c); deger.append(v)
                y.append(m[olcut][yon]); w.append(agirlik)
        boyut = 2 * k + 2 * n + 2 * g
        X = sparse.csr_matrix((deger, (satir, sutun)), shape=(len(y), boyut))
        y, w = np.array(y), np.array(w)
        cezalar = np.r_[np.zeros(k), np.full(k, 1.0), np.full(2 * n, ceza), np.full(2 * g, 1.0)]

        def kayip(b):
            eta = X @ b
            mu = np.exp(eta)
            return (w @ (mu - y * eta) + 0.5 * cezalar @ (b * b),
                    X.T @ (w * (mu - y)) + cezalar * b)

        b0 = np.zeros(boyut)
        b0[:k] = np.log(max(np.average(y, weights=w), 0.1))
        self.b = optimize.minimize(kayip, b0, jac=True, method="L-BFGS-B", options={"maxiter": 500}).x
        # Toplamlarin yayilimi (negatif binom): varyans = ort + alfa * ort^2
        mu = np.exp(X @ self.b)
        top_mu, top_y, top_w = mu[::2] + mu[1::2], y[::2] + y[1::2], w[::2]
        self.alfa = max(0.0, float(top_w @ ((top_y - top_mu) ** 2 - top_mu) / (top_w @ top_mu ** 2)))

    def _sutunlar(self, yarisma, takim, rakip, evde, tarafsiz):
        k, n, g = self.k, self.n, self.g
        c = self.yarismalar.index(yarisma)
        yield c, 1.0
        if evde and not tarafsiz:
            yield k + c, 1.0
        grup = lambda t: LIGLER.index(self.lig[t]) if t in self.lig else len(LIGLER)
        if takim in self.no:
            yield 2 * k + self.no[takim], 1.0
        if rakip in self.no:
            yield 2 * k + n + self.no[rakip], -1.0
        yield 2 * k + 2 * n + grup(takim), 1.0
        yield 2 * k + 2 * n + g + grup(rakip), -1.0

    def beklenen(self, yarisma, ev, dep, tarafsiz=False):
        return tuple(float(np.exp(sum(self.b[c] * v for c, v in self._sutunlar(yarisma, a, b, e, tarafsiz))))
                     for a, b, e in ((ev, dep, True), (dep, ev, False)))

    def ust(self, toplam_beklenen, cizgi):
        """Toplamin cizginin ustunde kalma olasiligi."""
        if self.alfa < 1e-6:
            return float(stats.poisson.sf(int(cizgi), toplam_beklenen))
        r = 1 / self.alfa
        return float(stats.nbinom.sf(int(cizgi), r, r / (r + toplam_beklenen)))


def skor_tablosu(ev_beklenen, dep_beklenen, rho=-0.06, ust_sinir=10):
    """Skor olasiliklari (dusuk skorlar icin Dixon-Coles duzeltmesi)."""
    t = np.outer(stats.poisson.pmf(range(ust_sinir + 1), ev_beklenen),
                 stats.poisson.pmf(range(ust_sinir + 1), dep_beklenen))
    t[0, 0] *= 1 - ev_beklenen * dep_beklenen * rho
    t[0, 1] *= 1 + ev_beklenen * rho
    t[1, 0] *= 1 + dep_beklenen * rho
    t[1, 1] *= 1 - rho
    return t / t.sum()


def mac_sonucu(tablo):
    """(ev, beraberlik, deplasman, 2.5 ust, karsilikli gol)"""
    i, j = np.indices(tablo.shape)
    return (float(tablo[i > j].sum()), float(tablo[i == j].sum()), float(tablo[i < j].sum()),
            float(tablo[i + j > 2].sum()), float(tablo[(i > 0) & (j > 0)].sum()))


def piyasa(oranlar):
    """Oranlardan kar payini cikararak olasilik."""
    if np.isnan(oranlar).any() or min(oranlar) <= 1:
        return None
    p = 1 / np.array(oranlar)
    return p / p.sum()


CIZGILER = {"sut": 24.5, "isabet": 8.5, "sari": 3.5}
SECIM_ADI = {"gol25": ("2,5 gol üstü", "2,5 gol altı"), "kg": ("Karşılıklı gol var", "Karşılıklı gol yok"),
             "sut": ("24,5 şut üstü", "24,5 şut altı"), "isabet": ("8,5 isabetli şut üstü", "8,5 isabetli şut altı"),
             "sari": ("3,5 sarı kart üstü", "3,5 sarı kart altı")}


def en_iyi_uc(sonuc_p, ust25, kg, ust):
    """Her pazardan olasi tarafi alir, en yuksek uc olasiligi dondurur.
    Korner sinamada cok zayif kaldigi icin listeye girmez."""
    i = int(np.argmax(sonuc_p))
    adaylar = [("ms", i, float(sonuc_p[i]))]
    for pazar, p in [("gol25", ust25), ("kg", kg), *[(k, ust[k]) for k in CIZGILER if k in ust]]:
        adaylar.append((pazar, 0 if p >= 0.5 else 1, float(max(p, 1 - p))))
    return sorted(adaylar, key=lambda a: -a[2])[:3]


def tuttu(pazar, taraf, deger):
    """deger: {"gol": (ev, dep), "sut": (...), ...}. Veri yoksa None."""
    if pazar in ("ms", "gol25", "kg"):
        a, b = deger["gol"]
        if pazar == "ms":
            return taraf == (0 if a > b else 1 if a == b else 2)
        ust_mu = a + b > 2.5 if pazar == "gol25" else a > 0 and b > 0
    else:
        if pazar not in deger or np.isnan(deger[pazar]).any():
            return None
        ust_mu = sum(deger[pazar]) > CIZGILER[pazar]
    return ust_mu == (taraf == 0)
