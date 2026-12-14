"""Veri kaynaklarini dener, ham veriyi indirir ve kisa bir rapor yazar."""
import csv, io, json, pathlib, time, urllib.request

KOK = pathlib.Path(__file__).resolve().parent.parent
HAM = KOK / "data" / "ham"
HAM.mkdir(parents=True, exist_ok=True)
LIGLER = {"E0": "Ingiltere", "I1": "Italya", "D1": "Almanya", "F1": "Fransa", "SP1": "Ispanya", "T1": "Turkiye"}
SEZONLAR = ["2122", "2223", "2324", "2425", "2526", "2627"]
rapor = ["# Veri testi raporu", "", "## football-data.co.uk", "",
         "| Lig | Sezon | Mac | Korner | Sut | Oran |", "|---|---|---|---|---|---|"]


def indir(url):
    istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(istek, timeout=60) as cevap:
        return cevap.read()


def oku(veri):
    return list(csv.DictReader(io.StringIO(veri.decode("utf-8-sig", errors="replace"))))


for kod, ad in LIGLER.items():
    for sezon in SEZONLAR:
        try:
            veri = indir(f"https://www.football-data.co.uk/mmz4281/{sezon}/{kod}.csv")
            (HAM / f"{kod}_{sezon}.csv").write_bytes(veri)
            maclar = [m for m in oku(veri) if m.get("HomeTeam")]
            def dolu(*alanlar):
                return sum(all(m.get(a) for a in alanlar) for m in maclar)
            rapor.append(f"| {ad} | {sezon} | {len(maclar)} | {dolu('HC', 'AC')} | {dolu('HS', 'AS')} | {dolu('AvgH')} |")
        except Exception as hata:
            rapor.append(f"| {ad} | {sezon} | HATA: {hata} | | | |")
        time.sleep(1)

try:
    veri = indir("https://www.football-data.co.uk/fixtures.csv")
    (HAM / "fixtures.csv").write_bytes(veri)
    rapor += ["", f"Yaklasan mac dosyasi: {len(oku(veri))} satir"]
except Exception as hata:
    rapor += ["", f"Yaklasan mac dosyasi HATA: {hata}"]

rapor += ["", "## ESPN", ""]
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer"
DENEMELER = [(lig, aralik)
             for lig in ["uefa.champions", "uefa.europa", "uefa.europa.conf", "tur.1"]
             for aralik in ["20211101-20211110", "20261201-20261213", "20261214-20261220"]]
for lig, aralik in DENEMELER:
    try:
        maclar = json.loads(indir(f"{ESPN}/{lig}/scoreboard?dates={aralik}&limit=200")).get("events", [])
        satir = f"- {lig} {aralik}: {len(maclar)} mac"
        biten = [m for m in maclar if m.get("status", {}).get("type", {}).get("completed")]
        if biten:
            ozet = json.loads(indir(f"{ESPN}/{lig}/summary?event={biten[0]['id']}"))
            takim = (ozet.get("boxscore", {}).get("teams") or [{}])[0]
            istatistik = {s.get("name"): s.get("displayValue") for s in takim.get("statistics", [])}
            secim = {k: istatistik.get(k) for k in ["wonCorners", "totalShots", "shotsOnTarget", "yellowCards"]}
            satir += f"; ornek istatistik {secim}; oran bilgisi {'var' if ozet.get('pickcenter') or ozet.get('odds') else 'yok'}"
        elif maclar:
            oranli = sum(bool(m.get("competitions", [{}])[0].get("odds")) for m in maclar)
            satir += f"; oran bilgisi olan {oranli}"
        rapor.append(satir)
    except Exception as hata:
        rapor.append(f"- {lig} {aralik}: HATA {hata}")
    time.sleep(1)

(KOK / "data" / "test_raporu.md").write_text("\n".join(rapor) + "\n", encoding="utf-8")
print("\n".join(rapor))
