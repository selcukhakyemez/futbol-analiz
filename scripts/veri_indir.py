"""Lig CSV'lerini (football-data.co.uk) ve UEFA kupa maclarini (ESPN) indirir.
Daha once indirilmis kupa maclari tekrar istenmez."""
import csv, datetime as dt, json, pathlib, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

KOK = pathlib.Path(__file__).resolve().parent.parent
HAM = KOK / "data" / "ham"
KUPA = KOK / "data" / "kupa"
HAM.mkdir(parents=True, exist_ok=True)
KUPA.mkdir(parents=True, exist_ok=True)
LIGLER = ["E0", "I1", "D1", "F1", "SP1", "T1",
          "E1", "I2", "D2", "F2", "SP2", "N1", "P1", "B1", "SC0", "G1"]
# Yalnizca skor ve oran iceren ulke dosyalari (tek dosyada butun sezonlar)
YENI_LIGLER = ["DNK", "NOR", "SWE", "SWZ", "AUT", "POL", "ROU", "FIN", "IRL"]
_BUGUN = dt.date.today()
_YIL = (_BUGUN.year if _BUGUN.month >= 7 else _BUGUN.year - 1) % 100
SEZONLAR = [f"{y:02d}{y + 1:02d}" for y in range(_YIL - 5, _YIL + 1)]
KUPALAR = ["uefa.champions", "uefa.europa", "uefa.europa.conf"]
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer"
ALANLAR = ["id", "tarih", "durum", "tarafsiz", "ev", "dep", "evgol", "depgol", "evkorner", "depkorner",
           "evsut", "depsut", "evisabet", "depisabet", "evsari", "depsari", "oran1", "oranx", "oran2"]


def indir(url, deneme=3):
    for i in range(deneme):
        try:
            istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(istek, timeout=60) as cevap:
                return cevap.read()
        except Exception:
            if i == deneme - 1:
                raise
            time.sleep(3 * (i + 1))


def ligleri_indir(bugun):
    guncel = SEZONLAR[-1]
    for lig in LIGLER:
        for sezon in SEZONLAR:
            yol = HAM / f"{lig}_{sezon}.csv"
            if sezon != guncel and yol.exists():
                continue
            try:
                yol.write_bytes(indir(f"https://www.football-data.co.uk/mmz4281/{sezon}/{lig}.csv"))
            except Exception as hata:  # eski kopya korunur
                print(f"indirilemedi {lig} {sezon}: {hata}")
            time.sleep(1)
    for lig in YENI_LIGLER:
        try:
            veri = indir(f"https://www.football-data.co.uk/new/{lig}.csv")
            if len(veri) > 1000:
                (HAM / f"{lig}_yeni.csv").write_bytes(veri)
        except Exception as hata:  # eski kopya korunur
            print(f"indirilemedi {lig}: {hata}")
        time.sleep(1)
    (HAM / "fixtures.csv").write_bytes(indir("https://www.football-data.co.uk/fixtures.csv"))


def ondalik(amerikan):
    try:
        a = float(amerikan)
    except (TypeError, ValueError):
        return ""
    if a == 0:
        return ""
    return round(1 + (a / 100 if a > 0 else 100 / -a), 3)


def ay_maclari(lig, ay):
    maclar = json.loads(indir(f"{ESPN}/{lig}/scoreboard?dates={ay:%Y%m}")).get("events", [])
    if len(maclar) < 100:
        return maclar
    hepsi, gun = [], ay
    while gun.month == ay.month:
        hepsi += json.loads(indir(f"{ESPN}/{lig}/scoreboard?dates={gun:%Y%m%d}")).get("events", [])
        gun += dt.timedelta(days=1)
    return hepsi


def mac_satiri(lig, olay):
    yarisma = olay["competitions"][0]
    takim = {t["homeAway"]: t for t in yarisma["competitors"]}
    satir = dict.fromkeys(ALANLAR, "")
    satir.update(id=olay["id"], tarih=olay["date"], durum=olay["status"]["type"]["name"],
                 tarafsiz=int(bool(yarisma.get("neutralSite"))),
                 ev=takim["home"]["team"]["displayName"], dep=takim["away"]["team"]["displayName"],
                 evgol=takim["home"].get("score", ""), depgol=takim["away"].get("score", ""))
    ozet = json.loads(indir(f"{ESPN}/{lig}/summary?event={olay['id']}"))
    for t in ozet.get("boxscore", {}).get("teams", []):
        on = "ev" if t.get("homeAway") == "home" or t.get("team", {}).get("id") == takim["home"]["team"]["id"] else "dep"
        ist = {s.get("name"): s.get("displayValue") for s in t.get("statistics", [])}
        for ad, alan in [("wonCorners", "korner"), ("totalShots", "sut"), ("shotsOnTarget", "isabet"), ("yellowCards", "sari")]:
            satir[on + alan] = ist.get(ad, "")
    oranlar = [o for o in ozet.get("pickcenter") or [] if o]
    if oranlar:
        o = oranlar[0]
        satir.update(oran1=ondalik((o.get("homeTeamOdds") or {}).get("moneyLine")),
                     oranx=ondalik((o.get("drawOdds") or {}).get("moneyLine")),
                     oran2=ondalik((o.get("awayTeamOdds") or {}).get("moneyLine")))
    return satir


def kupalari_indir(bugun):
    for lig in KUPALAR:
        yol = KUPA / f"{lig}.csv"
        eski = {}
        if yol.exists():
            with yol.open(encoding="utf-8") as f:
                eski = {m["id"]: m for m in csv.DictReader(f)}
        ay = dt.date(2021, 7, 1) if not eski else (bugun.replace(day=1) - dt.timedelta(days=20)).replace(day=1)
        yeni = []
        while ay <= bugun:
            for olay in ay_maclari(lig, ay):
                if olay["status"]["type"].get("completed") and olay["id"] not in eski:
                    yeni.append(olay)
            ay = (ay + dt.timedelta(days=32)).replace(day=1)

        def guvenli(olay):
            try:
                return mac_satiri(lig, olay)
            except Exception as hata:
                print(f"atlandi {lig} {olay['id']}: {hata}")

        with ThreadPoolExecutor(4) as havuz:
            for satir in havuz.map(guvenli, yeni):
                if satir:
                    eski[satir["id"]] = satir
        with yol.open("w", encoding="utf-8", newline="") as f:
            yazici = csv.DictWriter(f, ALANLAR)
            yazici.writeheader()
            yazici.writerows(sorted(eski.values(), key=lambda m: (m["tarih"], str(m["id"]))))
        print(f"{lig}: {len(eski)} mac ({len(yeni)} yeni)")


if __name__ == "__main__":
    bugun = dt.date.today()
    ligleri_indir(bugun)
    kupalari_indir(bugun)
