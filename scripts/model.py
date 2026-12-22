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
# Yalnizca gol ve oran iceren ulke ligleri (kupaya katilan takimlarin gecmisi icin)
YENI_LIGLER = ["DNK", "NOR", "SWE", "SWZ", "AUT", "POL", "ROU", "FIN", "IRL"]
LIGLER = ANA_LIGLER + EK_LIGLER + YENI_LIGLER
KUPALAR = ["uefa.champions", "uefa.europa", "uefa.europa.conf"]
OLCUTLER = ["gol", "korner", "sut", "isabet", "sari", "faul"]
FD = {"gol": ("FTHG", "FTAG"), "korner": ("HC", "AC"), "sut": ("HS", "AS"),
      "isabet": ("HST", "AST"), "sari": ("HY", "AY"), "faul": ("HF", "AF")}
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
         "1. FC Union Berlin": "Union Berlin", "FC Lugano": "Lugano", "FC Thun": "Thun",
         "KuPS Kuopio": "KuPS", "Universitatea Craiova": "U Craiova"}


def sayi(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def yeni_lig_oku(lig):
    """football-data 'new' dosyalari: Home, Away, HG, AG, tarih gun/ay/yil; yalnizca gol ve oran var."""
    yol = KOK / "data" / "ham" / f"{lig}_yeni.csv"
    if not yol.exists():
        return []
    bugun = dt.date.today()
    ilk = dt.date((bugun.year if bugun.month >= 7 else bugun.year - 1) - 5, 7, 1)
    cikti = []
    with yol.open(encoding="utf-8-sig", errors="replace") as f:
        for s in csv.DictReader(f):
            ev, dep = (s.get("Home") or s.get("HomeTeam") or "").strip(), (s.get("Away") or s.get("AwayTeam") or "").strip()
            hg, ag = sayi(s.get("HG", s.get("FTHG"))), sayi(s.get("AG", s.get("FTAG")))
            if not ev or not dep or np.isnan(hg) or np.isnan(ag):
                continue
            try:
                parca = s["Date"].split("/")
                tarih = dt.date(int(parca[2]) + (2000 if len(parca[2]) == 2 else 0), int(parca[1]), int(parca[0]))
            except (KeyError, ValueError, IndexError):
                continue
            if tarih < ilk:
                continue
            m = {"yarisma": lig, "tarih": tarih, "ev": ev, "dep": dep, "tarafsiz": False}
            for olcut in OLCUTLER:
                m[olcut] = (np.nan, np.nan)
            m["gol"] = (hg, ag)
            m["iy"] = (np.nan, np.nan)
            m["hakem"] = ""
            m["oran"] = tuple(sayi(s.get(k)) for k in ("AvgH", "AvgD", "AvgA"))
            if np.isnan(m["oran"]).any():
                m["oran"] = tuple(sayi(s.get(k)) for k in ("AvgCH", "AvgCD", "AvgCA"))
            m["kapanis"] = tuple(sayi(s.get(k)) for k in ("AvgCH", "AvgCD", "AvgCA"))
            m["oran25"] = (np.nan, np.nan)
            cikti.append(m)
    return cikti


def maclari_oku():
    maclar = []
    for lig in LIGLER:
        if lig in YENI_LIGLER:
            maclar += yeni_lig_oku(lig)
            continue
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
                    m["iy"] = (sayi(s.get("HTHG")), sayi(s.get("HTAG")))
                    m["hakem"] = (s.get("Referee") or "").strip()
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
                    m[olcut] = (sayi(s.get("ev" + olcut)), sayi(s.get("dep" + olcut)))
                m["oran"] = tuple(sayi(s[k]) for k in ("oran1", "oranx", "oran2"))
                m["kapanis"] = m["oran"]
                m["oran25"] = (np.nan, np.nan)
                m["iy"] = (np.nan, np.nan)
                m["hakem"] = ""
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


# Turkiye'deki resmi bahis sitelerinde bulunmayan pazarlar: analizde gosterilir, secim ve kuponlara girmez
BAHISTE_YOK = {"sut", "isabet"}
# Uzun sinamada (Temmuz 2024'ten beri) beklenenden cok az tutan secimler: bu liglerde "3,5 sari kart alti" secilmez
ZAYIF_SECIM = {"İspanya La Liga": {("sari", 1)}, "Süper Lig": {("sari", 1)}}


def en_iyi_uc(sonuc_p, ust25, kg, ust, atla=()):
    """Her pazardan olasi tarafi alir, en yuksek uc olasiligi dondurur.
    Korner sinamada cok zayif kaldigi icin listeye girmez."""
    i = int(np.argmax(sonuc_p))
    adaylar = [("ms", i, float(sonuc_p[i]))]
    for pazar, p in [("gol25", ust25), ("kg", kg), *[(k, ust[k]) for k in CIZGILER if k in ust and k not in BAHISTE_YOK]]:
        taraf = 0 if p >= 0.5 else 1
        if (pazar, taraf) in atla:
            continue
        adaylar.append((pazar, taraf, float(max(p, 1 - p))))
    return sorted(adaylar, key=lambda a: -a[2])[:3]


def _parca(pazar, k, deger):
    """Tek parcanin tuttugu (True/False) ya da bilinmedigi (None)."""
    a, b = deger["gol"]
    if pazar in ("ms", "cs"):
        return MS_SECIMLERI[k][1](a, b)
    if pazar == "gol":
        return GOL_SECIMLERI[k][1](a, b)
    if pazar == "isabet":  # maç toplami isabetli sut, k = en az kac (12+, 13+ ...)
        v = deger.get("isabet")
        if v is None or np.isnan(v).any():
            return None
        return sum(v) >= int(k)
    if pazar in ("tsut", "tisabet"):  # takim sutu / isabetli sutu, k = "ev:11" -> ev en az 11
        v = deger.get("sut" if pazar == "tsut" else "isabet")
        if v is None or np.isnan(v).any():
            return None
        taraf, n = k.split(":")
        return v[0 if taraf == "ev" else 1] >= int(n)
    if pazar == "tfaul":  # takim fauli, k = "ev:12"
        v = deger.get("faul")
        if v is None or np.isnan(v).any():
            return None
        taraf, n = k.split(":")
        return v[0 if taraf == "ev" else 1] >= int(n)
    if pazar == "korner":  # mac korneri, k = "9.5u" / "9.5a"
        v = deger.get("korner")
        if v is None or np.isnan(v).any():
            return None
        return (sum(v) > float(k[:-1])) == (k[-1] == "u")
    if pazar == "ms_tam":
        return {"1": a > b, "X": a == b, "2": a < b}[k]
    if pazar == "iy":
        iy = deger.get("iy")
        if iy is None or np.isnan(iy).any():
            return None
        h, g = iy
        return {"1": h > g, "X": h == g, "2": h < g, "05u": h + g > 0, "05a": h + g == 0}[k]
    return None


def tuttu(pazar, taraf, deger):
    """deger: {"gol": (ev, dep), "sut": (...), "iy": (ev, dep), ...}. Veri yoksa None.
    pazar == "kombine": taraf = [(parca_pazari, parca_secimi), ...]; hepsi tutmali."""
    if pazar == "kombine":
        sonuc = [_parca(p, k, deger) for p, k in taraf]
        if any(x is False for x in sonuc):
            return False
        return True if all(x is True for x in sonuc) else None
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



# ---- Ayni macta birlesik secenekler ve ilk yari ----
MS_SECIMLERI = {"1": ("ev", lambda i, j: i > j), "2": ("dep", lambda i, j: i < j),
                "1X": ("ev ya da beraberlik", lambda i, j: i >= j), "X2": ("deplasman ya da beraberlik", lambda i, j: i <= j),
                "12": ("beraberlik olmaz", lambda i, j: i != j)}
GOL_SECIMLERI = {"2.5u": ("2,5 gol üstü", lambda i, j: i + j > 2), "2.5a": ("2,5 gol altı", lambda i, j: i + j <= 2),
                 "1.5u": ("1,5 gol üstü", lambda i, j: i + j > 1),
                 "kgv": ("karşılıklı gol var", lambda i, j: i > 0 and j > 0), "kgy": ("karşılıklı gol yok", lambda i, j: i == 0 or j == 0)}


def kombineler(tablo):
    """Ayni macin skor tablosundan maç sonucu + gol birlesimlerinin ortak olasiligi.
    Dondurur: [(parcalar, olasilik)], parcalar = [(pazar, taraf), ...] ve `tuttu` ile degerlendirilir."""
    i, j = np.indices(tablo.shape)
    maske = lambda f: np.vectorize(f)(i, j)
    ms = {k: maske(f) for k, (_, f) in MS_SECIMLERI.items()}
    gol = {k: maske(f) for k, (_, f) in GOL_SECIMLERI.items()}
    sonuc = []
    for k, m in ms.items():
        if k in ("1X", "X2", "12"):
            sonuc.append(([("cs", k)], float(tablo[m].sum())))
        for g, gm in gol.items():
            sonuc.append(([("cs" if k in ("1X", "X2", "12") else "ms", k), ("gol", g)], float(tablo[m & gm].sum())))
    return sonuc


def kombine_adi(parcalar, ev, dep):
    """Bir birlesik secenegin okunabilir adi."""
    ad = []
    for pazar, k in parcalar:
        if pazar in ("ms", "cs"):
            ad.append({"1": f"{ev} kazanır", "2": f"{dep} kazanır", "1X": f"{ev} yenilmez", "X2": f"{dep} yenilmez",
                       "12": "Beraberlik olmaz"}[k])
        elif pazar == "gol":
            ad.append(GOL_SECIMLERI[k][0].capitalize() if False else GOL_SECIMLERI[k][0])
        elif pazar == "iy":
            ad.append({"1": f"İlk yarı {ev} önde", "X": "İlk yarı berabere", "2": f"İlk yarı {dep} önde",
                       "05u": "İlk yarıda gol var", "05a": "İlk yarı golsüz"}[k])
        elif pazar == "ms_tam":
            ad.append({"1": f"maç sonu {ev}", "X": "maç sonu beraberlik", "2": f"maç sonu {dep}"}[k])
    return " ve ".join(ad)


def yari_tablolari(ev_b, dep_b, pay_ev, pay_dep, n=7):
    """Ilk yari skorlari ve ilk yari/maç sonu sonuclari (iki yarida gol sayilari bagimsiz Poisson)."""
    h1 = np.outer(stats.poisson.pmf(range(n), ev_b * pay_ev), stats.poisson.pmf(range(n), dep_b * pay_dep))
    iy = {"1": float(np.tril(h1, -1).sum()), "X": float(np.trace(h1)), "2": float(np.triu(h1, 1).sum()),
          "05u": float(1 - h1[0, 0]), "05a": float(h1[0, 0])}
    h2e = stats.poisson.pmf(range(n), ev_b * (1 - pay_ev))
    h2d = stats.poisson.pmf(range(n), dep_b * (1 - pay_dep))
    ht_ft = {}
    for a in range(n):
        for b in range(n):
            if h1[a, b] < 1e-6:
                continue
            ilk = "1" if a > b else "X" if a == b else "2"
            for c in range(n):
                for d in range(n):
                    son = "1" if a + c > b + d else "X" if a + c == b + d else "2"
                    ht_ft[(ilk, son)] = ht_ft.get((ilk, son), 0.0) + h1[a, b] * h2e[c] * h2d[d]
    toplam = sum(ht_ft.values())
    return iy, {k: v / toplam for k, v in ht_ft.items()}


def iy_paylari(maclar):
    """Liglerde ilk yarida atilan gollerin payi (ev sahibi, deplasman)."""
    v = [m for m in maclar if m["yarisma"] in LIGLER and not np.isnan(m["iy"]).any() and not np.isnan(m["gol"]).any()]
    return (sum(m["iy"][0] for m in v) / sum(m["gol"][0] for m in v), sum(m["iy"][1] for m in v) / sum(m["gol"][1] for m in v))


_ORT_GOL = {}


def piyasa_gol(q25):
    """2,5 ustu piyasa olasiligindan ima edilen toplam gol (Poisson ters cozumu)."""
    if q25 is None or not 0.05 < q25[0] < 0.95:
        return None
    from scipy import optimize
    return optimize.brentq(lambda lam: stats.poisson.sf(2, lam) - q25[0], 0.3, 8)


def sut_duzeltmesi(maclar, ev, dep, model_toplam, q25, c1=0.2, c2=0.3):
    """Sinamada (2024-07'den bugune) sut ust/alt isabetini artiran duzeltme carpani:
    piyasanin ima ettigi toplam gol ve iki takimin son 3 macindaki sut ortalamasi."""
    if "g" not in _ORT_GOL:
        gol = [sum(x["gol"]) for x in maclar if not np.isnan(x["gol"]).any()]
        _ORT_GOL["g"] = float(np.mean(gol))
    z1 = z2 = 0.0
    pg = piyasa_gol(q25)
    if pg is not None:
        z1 = float(np.clip(np.log(pg / _ORT_GOL["g"]), -0.6, 0.6))
    ort = []
    for t in (ev, dep):
        son = sorted((x for x in maclar if t in (x["ev"], x["dep"]) and not np.isnan(x["sut"]).any()), key=lambda x: x["tarih"])[-3:]
        if len(son) == 3:
            ort.append(np.mean([sum(x["sut"]) for x in son]))
    if len(ort) == 2:
        z2 = float(np.clip(np.log(max(np.mean(ort), 0.1) / model_toplam), -0.5, 0.5))
    return float(np.exp(c1 * z1 + c2 * z2))


def _cift(*g):
    import itertools
    return {frozenset(c) for c in itertools.combinations(g, 2)}


# Derbi ve yakin rekabet maclari (football-data takim adlariyla). Sinamada bu maclarda sari kart
# beklentinin yaklasik %20 uzerinde gerceklesti (192 mac, 3 donemde de tutarli).
DERBI = (_cift("Fenerbahce", "Galatasaray", "Besiktas") | _cift("Trabzonspor", "Fenerbahce") | _cift("Trabzonspor", "Galatasaray") | _cift("Trabzonspor", "Besiktas")
         | _cift("Man United", "Man City") | _cift("Liverpool", "Everton") | _cift("Arsenal", "Tottenham") | _cift("Chelsea", "Tottenham") | _cift("Chelsea", "Arsenal")
         | _cift("Man United", "Liverpool") | _cift("West Ham", "Tottenham") | _cift("Real Madrid", "Barcelona") | _cift("Real Madrid", "Ath Madrid") | _cift("Barcelona", "Ath Madrid")
         | _cift("Sevilla", "Betis") | _cift("Ath Bilbao", "Sociedad") | _cift("Inter", "Milan") | _cift("Roma", "Lazio") | _cift("Juventus", "Torino") | _cift("Juventus", "Inter")
         | _cift("Juventus", "Milan") | _cift("Dortmund", "Schalke 04") | _cift("Bayern Munich", "Dortmund") | _cift("Hamburg", "Werder Bremen") | _cift("FC Koln", "M'gladbach")
         | _cift("Hertha", "Union Berlin") | _cift("Paris SG", "Marseille") | _cift("Lyon", "St Etienne") | _cift("Marseille", "Lyon") | _cift("Nice", "Monaco"))
DERBI_SARI = 1.2
