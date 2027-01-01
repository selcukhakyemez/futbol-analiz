"""Onumuzdeki maclari bulur, tahminleri hesaplar ve docs/veri.json dosyasini yazar."""
import collections, csv, datetime as dt, json
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from model import *
from veri_indir import ESPN, ay_maclari, indir, ondalik

LIG_ESPN = {"E0": "eng.1", "I1": "ita.1", "D1": "ger.1", "F1": "fra.1", "SP1": "esp.1", "T1": "tur.1"}
# Yalnizca takim adlarini eslestirmek icin
EK_ESPN = {"E1": "eng.2", "I2": "ita.2", "D2": "ger.2", "F2": "fra.2", "SP2": "esp.2", "N1": "ned.1",
           "P1": "por.1", "B1": "bel.1", "SC0": "sco.1", "G1": "gre.1",
           "DNK": "den.1", "NOR": "nor.1", "SWE": "swe.1", "SWZ": "sui.1", "AUT": "aut.1",
           "ROU": "rou.1", "FIN": "fin.1", "IRL": "irl.1"}
# Ulke kupalari ve super kupalar (ESPN kisa adlari). Kullanilmayan ya da hatali ad sessizce atlanir (loga yazilir).
DIS_KUPA = {"eng.fa": "İngiltere FA Cup", "eng.league_cup": "İngiltere Lig Kupası", "eng.charity": "İngiltere Community Shield",
            "esp.copa_del_rey": "İspanya Kral Kupası", "esp.super_cup": "İspanya Süper Kupa",
            "ita.coppa_italia": "İtalya Kupası", "ita.super_cup": "İtalya Süper Kupa",
            "ger.dfb_pokal": "Almanya Kupası", "ger.super_cup": "Almanya Süper Kupa",
            "fra.coupe_de_france": "Fransa Kupası", "fra.super_cup": "Fransa Süper Kupa"}
# ESPN'de olmayan turnuvalar: maclar data/ozel_maclar.json dosyasindan elle girilir
# Kupa maclari, her iki takimin da verisi tam olan (az_veri bos) bu kadar sonuclanmis macla genel karneye katilir
KUPA_ESIGI = 100
OZEL_KUPA = {"tr.cup": "Türkiye Kupası", "tr.super_cup": "Türkiye Süper Kupa"}
YARISMA_ADI = {**DIS_KUPA, **OZEL_KUPA, "E0": "İngiltere Premier Lig", "I1": "İtalya Serie A", "D1": "Almanya Bundesliga",
               "F1": "Fransa Ligue 1", "SP1": "İspanya La Liga", "T1": "Süper Lig",
               "uefa.champions": "Şampiyonlar Ligi", "uefa.europa": "Avrupa Ligi",
               "uefa.europa.conf": "Konferans Ligi"}
TUM_CIZGILER = {"korner": 9.5, **CIZGILER}
IY_PAY = (0.45, 0.44)  # main() liglerden gunceller
ad_ = {"1": "1", "X": "X", "2": "2"}
SIMDI = dt.datetime.now(dt.timezone.utc)
BUGUN = SIMDI.date()
TR = dt.timezone(dt.timedelta(hours=3))
BUGUN_TR = SIMDI.astimezone(TR).date()


def olaylar(espn, sorgu):
    try:
        return json.loads(indir(f"{ESPN}/{espn}/scoreboard?dates={sorgu}")).get("events", [])
    except Exception as hata:
        print(f"skor tablosu alinamadi {espn} {sorgu}: {hata}")
        return []


def takimlar(olay):
    t = {x["homeAway"]: x for x in olay["competitions"][0]["competitors"]}
    return t["home"], t["away"]


def ad_eslestir(maclar):
    """ESPN ve football-data takim adlarini ayni gun ve ayni skordan eslestirir."""
    oylar = collections.defaultdict(collections.Counter)
    ilk = dt.date(BUGUN.year if BUGUN.month >= 7 else BUGUN.year - 1, 7, 1)
    for lig, espn in {**LIG_ESPN, **EK_ESPN}.items():
        dizin = collections.defaultdict(list)
        for m in maclar:
            if m["yarisma"] == lig and m["tarih"] >= ilk - dt.timedelta(365):
                dizin[(m["tarih"], int(m["gol"][0]), int(m["gol"][1]))].append(m)
        ay = ilk - dt.timedelta(92)  # sezon basinda onceki sezonun sonu da kullanilir
        while ay <= BUGUN:
            for o in olaylar(espn, f"{ay:%Y%m}"):
                if not o["status"]["type"].get("completed"):
                    continue
                ev, dep = takimlar(o)
                anahtar = (dt.date.fromisoformat(o["date"][:10]), int(ev["score"]), int(dep["score"]))
                adaylar = dizin.get(anahtar, [])
                for m in adaylar:
                    oylar[ev["team"]["displayName"]][m["ev"]] += 1 / len(adaylar)
                    oylar[dep["team"]["displayName"]][m["dep"]] += 1 / len(adaylar)
            ay = (ay.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    return {espn_adi: sayac.most_common(1)[0][0] for espn_adi, sayac in oylar.items()}


def lig_oranlari():
    """football-data yaklasan mac dosyasindaki ortalama oranlar."""
    oranlar = {}
    yol = KOK / "data" / "ham" / "fixtures.csv"
    with yol.open(encoding="utf-8-sig", errors="replace") as f:
        for s in csv.DictReader(f):
            oranlar[(s.get("Div"), (s.get("HomeTeam") or "").strip(), (s.get("AwayTeam") or "").strip())] = (
                tuple(sayi(s.get(k)) for k in ("AvgH", "AvgD", "AvgA")),
                tuple(sayi(s.get(k)) for k in ("Avg>2.5", "Avg<2.5")))
    return oranlar


def espn_orani(espn, kimlik):
    try:
        secim = [o for o in json.loads(indir(f"{ESPN}/{espn}/summary?event={kimlik}")).get("pickcenter") or [] if o]
        o = secim[0]
        return tuple(sayi(ondalik((o.get(k) or {}).get("moneyLine"))) for k in ("homeTeamOdds", "drawOdds", "awayTeamOdds"))
    except Exception:
        return (np.nan,) * 3


def takim_ozeti(maclar, takim):
    son = [m for m in maclar if takim in (m["ev"], m["dep"])][-10:]
    form, sayilar = [], collections.defaultdict(list)
    for m in son:
        i = 0 if m["ev"] == takim else 1
        form.append("G" if m["gol"][i] > m["gol"][1 - i] else "B" if m["gol"][0] == m["gol"][1] else "M")
        for olcut in OLCUTLER:
            if not np.isnan(m[olcut]).any():
                sayilar[olcut].append((m[olcut][i], m[olcut][1 - i]))
    ort = {k: [round(float(np.mean([a for a, _ in v])), 1), round(float(np.mean([b for _, b in v])), 1)]
           for k, v in sayilar.items()}
    return {"form": "".join(form[-5:]), "ort": ort, "mac": len(son)}


def aralarinda(maclar, ev, dep):
    son = [m for m in maclar if {m["ev"], m["dep"]} == {ev, dep}][-5:]
    return [f"{m['tarih']:%d.%m.%Y} {m['ev']} {int(m['gol'][0])}-{int(m['gol'][1])} {m['dep']}" for m in reversed(son)]


def yorumla(mac):
    ev, dep, c = mac["ev"], mac["dep"], []
    p = mac["piyasa"] or mac["model"]
    kaynak = "oranlara göre" if mac["piyasa"] else "modele göre"
    en = int(np.argmax(p))
    if en == 1 or max(p) < 0.45:
        c.append(f"Dengeli bir maç: {kaynak} net bir favori yok.")
    else:
        derece = "açık favori" if p[en] >= 0.65 else "favori"
        c.append(f"{[ev, '', dep][en]} {kaynak} {derece} (%{round(100 * p[en])}).")
    if mac["piyasa"]:
        fark = [m - q for m, q in zip(mac["model"], mac["piyasa"])]
        i = int(np.argmax(np.abs(fark)))
        if abs(fark[i]) >= 0.08:
            secenek = [f"{ev} galibiyetine", "beraberliğe", f"{dep} galibiyetine"][i]
            c.append(f"Model {secenek} piyasadan {'daha yüksek' if fark[i] > 0 else 'daha düşük'} şans veriyor. "
                     "Geçmiş sınamada bu farklar kazanç getirmedi.")
    toplam = sum(mac["beklenen"]["gol"])
    if toplam >= 3.0:
        c.append(f"Gollü geçmesi beklenir (ortalama {toplam:.1f} gol).")
    elif toplam <= 2.3:
        c.append(f"Az gollü geçebilir (ortalama {toplam:.1f} gol).")
    s = mac["beklenen"].get("sut")
    if s and abs(s[0] - s[1]) >= 5:
        c.append(f"Şutta {ev if s[0] > s[1] else dep} tarafının belirgin üstün olması beklenir.")
    if mac["az_veri"]:
        c.append(f"Dikkat: {', '.join(mac['az_veri'])} için elde az maç var, tahmin zayıf.")
    return " ".join(c)


TURKCE = {"Besiktas": "Beşiktaş", "Fenerbahce": "Fenerbahçe", "Goztepe": "Göztepe", "Caykur Rizespor": "Çaykur Rizespor",
          "Eyupspor": "Eyüpspor", "Genclerbirligi": "Gençlerbirliği", "Kasimpasa": "Kasımpaşa",
          "Goztep": "Göztepe", "Corum": "Çorum", "Istanbul Basaksehir": "Başakşehir", "Gaziantep FK": "Gaziantep FK", "Erzurum BB": "Erzurumspor"}


def secimler(mac, oran, oran25, ust):
    """En iyi uc secim: olasilik ve oran. Gercek oran yoksa 1/olasilik (adil oran)."""
    p = mac["piyasa"] or mac["model"]
    p25 = mac["ust25_piyasa"] if mac["ust25_piyasa"] is not None else mac["ust25"]
    liste = []
    for pazar, taraf, olasilik in en_iyi_uc(p, p25, mac["kg"], ust, ZAYIF_SECIM.get(mac["yarisma"], ())):
        gercek = None
        if pazar == "ms":
            ad = [f"{mac['ev']} kazanır", "Beraberlik", f"{mac['dep']} kazanır"][taraf]
            gercek = oran[taraf] if mac["piyasa"] else None
        else:
            ad = SECIM_ADI[pazar][taraf]
            if pazar == "gol25" and mac["ust25_piyasa"] is not None:
                gercek = oran25[taraf]
        gercek = None if gercek is None or np.isnan(gercek) else float(gercek)
        liste.append({"pazar": pazar, "taraf": taraf, "ad": ad, "p": round(olasilik, 3),
                      "oran": round(gercek or 1 / olasilik, 2), "gercek_oran": gercek is not None})
    return liste


def mac_istatistigi(espn, kimlik):
    """Biten macin sut, isabetli sut ve sari kart sayilari (secimleri degerlendirmek icin)."""
    sonuc = {}
    try:
        takim = json.loads(indir(f"{ESPN}/{espn}/summary?event={kimlik}"))["boxscore"]["teams"]
        takim = sorted(takim, key=lambda t: t.get("homeAway") != "home")  # ev sahibi once
        ist = [{s.get("name"): s.get("displayValue") for s in t.get("statistics", [])} for t in takim]
        for ad, alan in (("totalShots", "sut"), ("shotsOnTarget", "isabet"), ("yellowCards", "sari"), ("wonCorners", "korner"), ("foulsCommitted", "faul")):
            sonuc[alan] = [sayi(x.get(ad)) for x in ist]
    except Exception as hata:
        print(f"istatistik alinamadi {kimlik}: {hata}")
    return sonuc


def eksikleri_tamamla(maclar, adlar):
    """CSV dosyasina henuz girmemis son lig maclarini ESPN'den ekler."""
    eklenen = 0
    for lig, espn in LIG_ESPN.items():
        var = [(m["tarih"], m["ev"], m["dep"]) for m in maclar if m["yarisma"] == lig]
        gorulen = {}
        for fark in range(-14, 0):
            for o in olaylar(espn, f"{BUGUN + dt.timedelta(fark):%Y%m%d}"):
                gorulen[o["id"]] = o
        for kimlik, o in gorulen.items():
            if o["status"]["type"]["name"] != "STATUS_FULL_TIME":
                continue
            ev_t, dep_t = takimlar(o)
            ev = adlar.get(ev_t["team"]["displayName"], ev_t["team"]["displayName"])
            dep = adlar.get(dep_t["team"]["displayName"], dep_t["team"]["displayName"])
            tarih = dt.date.fromisoformat(o["date"][:10])
            if any(e == ev and d == dep and abs((t - tarih).days) <= 2 for t, e, d in var):
                continue
            ist = mac_istatistigi(espn, kimlik)
            yok = (np.nan, np.nan)
            maclar.append({"yarisma": lig, "tarih": tarih, "ev": ev, "dep": dep, "tarafsiz": False,
                           "gol": (float(ev_t["score"]), float(dep_t["score"])),
                           **{k: tuple(ist.get(k, yok)) for k in ("korner", "sut", "isabet", "sari", "faul")},
                           "oran": (np.nan,) * 3, "kapanis": (np.nan,) * 3, "oran25": yok, "kaynak": "espn"})
            eklenen += 1
    maclar.sort(key=lambda m: m["tarih"])
    return eklenen


def csv_ile_duzelt(maclar, arsiv, adlar):
    """ESPN ikinci sariyla atilan oyuncunun sarilarini saymiyor; football-data sayiyor (sinamada 31 macta tam 2 sari fark).
    CSV'de mac varsa sari kart sayisi ondan alinir; iki kaynak baska turlu ayrisirsa mac 'tutarsiz' isaretlenir.
    Dondurur: {mac_id: "duzeltildi" | "tutarsiz"}"""
    idx = collections.defaultdict(list)
    for m in maclar:
        if m["yarisma"] in LIG_ESPN and m.get("kaynak") != "espn":
            idx[(m["yarisma"], m["ev"], m["dep"])].append(m)
    sonuc = {}
    for kimlik, x in arsiv.items():
        if x.get("lig") not in LIG_ESPN or "yellowCards" not in x.get("ist", {}):
            continue
        ev, dep = adlar.get(x["ev"], x["ev"]), adlar.get(x["dep"], x["dep"])
        t = dt.date.fromisoformat(x["zaman"][:10])
        aday = [m for m in idx.get((x["lig"], ev, dep), []) if abs((m["tarih"] - t).days) <= 2 and not np.isnan(m["sari"]).any()]
        if not aday:
            continue
        csv_s = [float(v) for v in aday[0]["sari"]]
        espn_s = [float(v) for v in x["ist"]["yellowCards"]]
        fark = [c - e for c, e in zip(csv_s, espn_s)]
        if fark == [0, 0]:
            continue
        if all(0 <= f <= 2 for f in fark):
            x["ist"]["yellowCards"] = [str(int(v)) for v in csv_s]
            x["duzeltme"] = "sari"
            sonuc[kimlik] = "duzeltildi"
        else:
            x["duzeltme"] = "tutarsiz"
            sonuc[kimlik] = "tutarsiz"
    return sonuc


def sari_yenile(secimler, skor, ist, durum):
    """Sari kart seciminin tuttu degerini duzeltilmis sayilarla yeniden hesaplar."""
    for x in secimler:
        if x.get("pazar") != "sari":
            continue
        if durum == "tutarsiz":
            x["tuttu"] = None
        else:
            r = tuttu("sari", x["taraf"], {"gol": skor, "sari": [sayi(v) for v in ist["yellowCards"]]})
            x["tuttu"] = None if r is None else bool(r)


def tam_istatistik(espn, kimlik):
    """Macin ESPN'deki butun istatistikleri: {ad: [ev, dep]}."""
    try:
        takim = json.loads(indir(f"{ESPN}/{espn}/summary?event={kimlik}"))["boxscore"]["teams"]
        takim = sorted(takim, key=lambda t: t.get("homeAway") != "home")
        ev, dep = [{s["name"]: s.get("displayValue") for s in t.get("statistics", [])} for t in takim]
        return {ad: [ev[ad], dep.get(ad)] for ad in ev}
    except Exception as hata:
        print(f"tam istatistik alinamadi {kimlik}: {hata}")
        return {}


def istatistik_arsivi():
    """Bu sezon biten maclarin butun istatistiklerini data/istatistik.json dosyasinda biriktirir."""
    yol = KOK / "data" / "istatistik.json"
    arsiv = json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {}
    ilk = dt.date(BUGUN.year if BUGUN.month >= 7 else BUGUN.year - 1, 7, 1)
    yeni = []
    for lig, espn in [*LIG_ESPN.items(), *[(k, v) for k, v in EK_ESPN.items() if k not in YENI_LIGLER], *[(k, k) for k in KUPALAR]]:
        ay = ilk
        while ay <= BUGUN:
            try:
                maclar = ay_maclari(espn, ay)
            except Exception as hata:
                print(f"ay alinamadi {espn} {ay:%Y%m}: {hata}")
                maclar = []
            yeni += [(lig, espn, o) for o in maclar if o["id"] not in arsiv and o["status"]["type"].get("completed")]
            ay = (ay + dt.timedelta(days=32)).replace(day=1)
    with ThreadPoolExecutor(4) as havuz:
        for (lig, espn, o), ist in zip(yeni, havuz.map(lambda x: tam_istatistik(x[1], x[2]["id"]), yeni)):
            if ist:
                ev, dep = takimlar(o)
                if lig in EK_ESPN:  # ek liglerden yalnizca takim tarzinda kullanilan olculer saklanir
                    ist = {k: v for k, v in ist.items() if k in TARZ_ALANLARI}
                arsiv[o["id"]] = {"zaman": o["date"], "lig": lig, "ev": ev["team"]["displayName"],
                                  "dep": dep["team"]["displayName"],
                                  "skor": [int(ev["score"]), int(dep["score"])], "ist": ist}
    yol.write_text(json.dumps(arsiv, ensure_ascii=False), encoding="utf-8")
    print("istatistik arsivi:", len(arsiv), "mac,", len(yeni), "yeni istek")
    return arsiv


TARZ_ALANLARI = {"possessionPct", "totalPasses", "accuratePasses", "totalShots", "shotsOnTarget", "wonCorners",
                 "foulsCommitted", "yellowCards", "totalTackles"}
TARZ = [("top", "Topla oynama %"), ("pas", "Pas sayısı"), ("pasisabet", "Pas isabeti %"), ("sut", "Şut"),
        ("isabet", "İsabetli şut"), ("korner", "Korner"), ("rsut", "Rakibe verdiği şut"),
        ("risabet", "Rakibe verdiği isabetli şut"), ("faul", "Faul"), ("sari", "Sarı kart"), ("kapma", "Top kapma girişimi")]


def mac_degerleri(m, i):
    """Arsivdeki bir macta i tarafinin (0 ev, 1 deplasman) tarz olculeri."""
    def al(ad, taraf=i):
        return sayi(m["ist"].get(ad, [None, None])[taraf])
    pas = al("totalPasses")
    return {"top": al("possessionPct"), "pas": pas, "pasisabet": 100 * al("accuratePasses") / pas if pas > 0 else np.nan,
            "sut": al("totalShots"), "isabet": al("shotsOnTarget"), "korner": al("wonCorners"),
            "rsut": al("totalShots", 1 - i), "risabet": al("shotsOnTarget", 1 - i), "faul": al("foulsCommitted"),
            "sari": al("yellowCards"), "kapma": al("totalTackles")}


def ortalama(satirlar):
    sonuc = {}
    for k, _ in TARZ:
        v = [x[k] for x in satirlar if not np.isnan(x[k])]
        sonuc[k] = round(float(np.mean(v)), 1) if v else None
    return sonuc


def takim_tarzlari(arsiv):
    """Her takimin son 10 mac ortalamasi, ic saha ve deplasman ortalamalari ve ligi."""
    maclar, ligler = collections.defaultdict(list), collections.defaultdict(collections.Counter)
    for m in sorted(arsiv.values(), key=lambda m: m["zaman"]):
        for i, taraf in enumerate(("ev", "dep")):
            d = mac_degerleri(m, i)
            if d["top"] > 0:  # istatistigi bos gelen maclar sayilmaz
                maclar[m[taraf]].append((i, d))
                if m["lig"] not in KUPALAR:
                    ligler[m[taraf]][m["lig"]] += 1
    return {t: {"mac": min(len(v), 10), "son": ortalama([d for _, d in v[-10:]]),
                "yer": [ortalama([d for i, d in v if i == yer]) for yer in (0, 1)],
                "yer_mac": [sum(i == yer for i, _ in v) for yer in (0, 1)],
                "lig": ligler[t].most_common(1)[0][0] if ligler[t] else None} for t, v in maclar.items()}


OZELLIKLER = [("top", "topa sahip olmayı çok seviyor", "topu rakibe bırakıp savunmada bekliyor", "topla oynama"),
              ("sut", "çok şut üretiyor", "hücumda az şut üretiyor", "şut üretimi"),
              ("rsut", "savunmada rakibine çok şut veriyor", "savunmada rakibine az şut veriyor", "rakibe verdiği şut"),
              ("faul", "sert oynuyor, çok faul yapıyor", "temiz oynuyor, az faul yapıyor", "faul"),
              ("korner", "çok korner kazanıyor", "az korner kazanıyor", "korner"),
              ("pasisabet", "pas isabeti çok yüksek", "pas isabeti düşük", "pas isabeti")]


def sira_orani(tarz, hepsi, k):
    """Takimin kendi liginin takimlari arasindaki yeri (0 en dusuk, 1 en yuksek)."""
    x = tarz["son"][k]
    if x is None:
        return None
    ayni = [t for t in hepsi.values() if t["mac"] >= 5 and t["son"][k] is not None and tarz["lig"] and t["lig"] == tarz["lig"]]
    if len(ayni) < 8:
        ayni = [t for t in hepsi.values() if t["mac"] >= 5 and t["son"][k] is not None]
    return sum(d["son"][k] < x for d in ayni) / len(ayni)


def tarz_cumlesi(tarz, hepsi):
    """Takimin kendi liginde en belirgin 2-3 ozelligini sayilarla anlatir."""
    puan = []
    for k, yuksek, dusuk, _ in OZELLIKLER:
        o = sira_orani(tarz, hepsi, k)
        if o is not None and abs(o - 0.5) >= 0.25:
            puan.append((abs(o - 0.5), (yuksek if o > 0.5 else dusuk) + f" ({tarz['son'][k]:g}{'%' if k in ('top', 'pasisabet') else ''})"))
    puan.sort(reverse=True)
    return ", ".join(m for _, m in puan[:3]) or "belirgin bir uç özelliği yok, ligin ortalamasına yakın oynuyor"


def karsilastirma(e, k, ev, dep):
    """Iki takimin ortalamalarini birbiriyle kiyaslayan maca ozel cumleler."""
    cum = []
    def fark(a, esik):
        x, y = e["son"].get(a), k["son"].get(a)
        return (x, y, x - y) if x is not None and y is not None and abs(x - y) >= esik else None
    t = fark("top", 6)
    if t:
        cum.append(f"Topa hâkimiyette {ev if t[2] > 0 else dep} önde (%{t[0]:g} – %{t[1]:g}).")
    s_ = fark("sut", 3)
    if s_:
        cum.append(f"Şut üretiminde {ev if s_[2] > 0 else dep} daha güçlü ({s_[0]:g} – {s_[1]:g}).")
    for taraf, rakip, ad in ((e, k, ev), (k, e, dep)):
        uret, ver = taraf["son"].get("sut"), rakip["son"].get("rsut")
        if uret is not None and ver is not None and rakip["son"].get("sut") is not None and uret >= 14 and ver >= 14:
            cum.append(f"{ad} bol şut üretiyor, rakibin savunması da çok şut veriyor: {ad} için şut sayısı yüksek gelebilir.")
    f = fark("faul", 3)
    if f:
        cum.append(f"{ev if f[2] > 0 else dep} daha sert oynuyor (faul {f[0]:g} – {f[1]:g}), kart sayısı artabilir.")
    return cum or ["İki takımın oyun tarzı birbirine yakın, belirgin bir üstünlük yok."]


def tarz_karsilastir(mac, ev_adi, dep_adi, tarzlar):
    ikisi = []
    for yer, (ad, gosterilen) in enumerate(((ev_adi, mac["ev"]), (dep_adi, mac["dep"]))):
        t = tarzlar.get(ad)
        if not t:
            ikisi.append({"mac": 0, "yer_mac": 0, "son": {}, "yer": {}, "metin": f"{gosterilen}: bu sezon için veri yok."})
            continue
        metin = (f"{gosterilen}: {tarz_cumlesi(t, tarzlar)}." if t["mac"] >= 5
                 else f"{gosterilen}: tarzını söylemek için maç sayısı az ({t['mac']}).")
        ikisi.append({"mac": t["mac"], "yer_mac": t["yer_mac"][yer], "son": t["son"], "yer": t["yer"][yer], "metin": metin})
    cum = karsilastirma(*ikisi, mac["ev"], mac["dep"]) if all(x["mac"] >= 5 for x in ikisi) else []
    return {"olculer": TARZ, "takimlar": ikisi, "karsilastirma": cum}


FPL_ADLARI = {"Man Utd": "Man United", "Spurs": "Tottenham"}
FPL_DURUM = {"i": "Sakat", "s": "Cezalı", "d": "Şüpheli"}


def eksik_oyuncular():
    """Ingiltere Premier Lig sakat, cezali ve supheli oyunculari (resmi Fantasy Premier League verisi)."""
    try:
        veri = json.loads(indir("https://fantasy.premierleague.com/api/bootstrap-static/"))
    except Exception as hata:
        print(f"sakat listesi alinamadi: {hata}")
        return {}
    takim = {t["id"]: FPL_ADLARI.get(t["name"], t["name"]) for t in veri["teams"]}
    liste = collections.defaultdict(list)
    for o in veri["elements"]:
        if o["status"] in FPL_DURUM:
            liste[takim[o["team"]]].append({"ad": o["web_name"], "durum": FPL_DURUM[o["status"]],
                                            "sans": o.get("chance_of_playing_next_round"),
                                            "dakika": o.get("minutes", 0), "not": o.get("news", "")})
    for kisiler in liste.values():
        kisiler.sort(key=lambda k: -k["dakika"])  # cok oynayanlar once
    return dict(liste)


def siradaki_maclar(liste):
    """Onumuzdeki 8 gunde maci olmayan yarismalarin bir sonraki mac tarihi."""
    var = {m["yarisma"] for m in liste}
    sonuc = {}
    for lig, espn in [*LIG_ESPN.items(), *[(k, k) for k in KUPALAR], *[(k, k) for k in DIS_KUPA]]:
        if YARISMA_ADI[lig] in var:
            continue
        ay = BUGUN.replace(day=1)
        for _ in range(4):
            tarihler = [o["date"] for o in olaylar(espn, f"{ay:%Y%m}")
                        if o["status"]["type"].get("state") == "pre" and o["date"][:10] >= BUGUN.isoformat()]
            if tarihler:
                sonuc[YARISMA_ADI[lig]] = min(tarihler)
                break
            ay = (ay + dt.timedelta(days=32)).replace(day=1)
    return sonuc


def yuvarla(x):
    return [round(float(v), 3) for v in x]


def tahmin(o, yarisma, espn, modeller, maclar, adlar, sayac, oranlar):
    ev_t, dep_t = takimlar(o)
    kimlik = o["id"]
    ev_adi, dep_adi = ev_t["team"]["displayName"], dep_t["team"]["displayName"]
    ev, dep = adlar.get(ev_adi, ev_adi), adlar.get(dep_adi, dep_adi)
    tarafsiz = bool(o["competitions"][0].get("neutralSite"))
    oran, oran25 = oranlar.get((yarisma, ev, dep), ((np.nan,) * 3, (np.nan,) * 2))
    if np.isnan(oran).any() and espn != "ozel":
        oran = espn_orani(espn, kimlik)
    mod_lig = yarisma
    if yarisma in DIS_KUPA or yarisma in OZEL_KUPA:  # kupanin kendi gecmisi yok: ev sahibinin (yoksa deplasmanin) lig duzeyiyle modellenir
        lig = modeller["gol"].lig
        mod_lig = lig.get(ev) or lig.get(dep) or "E0"
    beklenen = {k: md.beklenen(mod_lig, ev, dep, tarafsiz) for k, md in modeller.items()}
    tablo = skor_tablosu(*beklenen["gol"])
    sonuclar = mac_sonucu(tablo)
    skorlar = sorted(((float(tablo[i, j]), f"{i}-{j}") for i in range(6) for j in range(6)), reverse=True)[:3]
    q, q25 = piyasa(oran), piyasa(oran25)
    gosterilen = (TURKCE.get(ev_adi, ev_adi), TURKCE.get(dep_adi, dep_adi))
    kombine = sorted(((p, pc) for pc, p in kombineler(tablo) if 0.2 <= p <= 0.85 and len(pc) == 2), key=lambda x: -x[0])[:8]
    iy, htft = yari_tablolari(*beklenen["gol"], *IY_PAY)
    mac = {"id": kimlik, "zaman": o["date"], "yarisma": YARISMA_ADI[yarisma],
           "ev": TURKCE.get(ev_adi, ev_adi), "dep": TURKCE.get(dep_adi, dep_adi),
           "model": yuvarla(sonuclar[:3]), "piyasa": yuvarla(q) if q is not None else None,
           "oran": [round(float(v), 2) for v in oran] if q is not None else None,
           "oran25": [round(float(v), 2) for v in oran25] if q25 is not None else None,
           "ust25": round(sonuclar[3], 3), "ust25_piyasa": round(float(q25[0]), 3) if q25 is not None else None,
           "kg": round(sonuclar[4], 3), "skorlar": [[s, round(p, 3)] for p, s in skorlar],
           "beklenen": {k: [round(v, 1) for v in b] for k, b in beklenen.items()},
           "ust": {k: [c, round(modeller[k].ust(sum(beklenen[k]) * (sut_duzeltmesi(maclar, ev, dep, sum(beklenen[k]), q25) if k == "sut" else DERBI_SARI if (k == "sari" and frozenset((ev, dep)) in DERBI) else 1.0), c), 3)]
                   for k, c in TUM_CIZGILER.items()},
           "ev_ozet": takim_ozeti(maclar, ev), "dep_ozet": takim_ozeti(maclar, dep),
           "aralarinda": aralarinda(maclar, ev, dep),
           "derbi": frozenset((ev, dep)) in DERBI,
           "isabet_ust": {str(n): round(isabet_olasiligi(modeller["isabet"], sum(beklenen["isabet"]), n), 3) for n in (12, 13, 14, 15)},
           "takim_sut": takim_olasiliklari(modeller["sut"], beklenen["sut"], range(5, 21), 0.88),
           "takim_isabet": takim_olasiliklari(modeller["isabet"], beklenen["isabet"], range(2, 10), 1.0),
           "takim_faul": takim_olasiliklari(modeller["faul"], beklenen["faul"], range(7, 19), 0.95),
           "korner_ust": {str(c): round(kucult(modeller["korner"].ust(sum(beklenen["korner"]), c), 0.8), 3) for c in (8.5, 9.5, 10.5, 11.5)},
           "az_veri": [a for a, t in ((ev_adi, ev), (dep_adi, dep)) if sayac[t] < 20],
           "kombine": [{"ad": kombine_adi(pc, *gosterilen), "p": round(p, 3), "parcalar": pc} for p, pc in kombine],
           "iy": {"ms": [round(iy[k], 3) for k in "1X2"], "gol05": round(iy["05u"], 3),
                  "htft": [{"ad": f"İY {ad_[a]} / MS {ad_[c]}", "p": round(p, 3), "parcalar": [["iy", a], ["ms_tam", c]]}
                           for (a, c), p in sorted(htft.items(), key=lambda x: -x[1])[:5]]}}
    mac["secimler"] = secimler(mac, oran, oran25, {k: v[1] for k, v in mac["ust"].items()})
    mac["yorum"] = yorumla(mac)
    return mac


def mac_ayrintisi(espn, kimlik, olay):
    """Biten macin ilk yari skoru ve gol/kart olaylari (kaynakta varsa)."""
    cikti = {"iy": None, "olaylar": [], "surum": 3}
    try:
        ozet = json.loads(indir(f"{ESPN}/{espn}/summary?event={kimlik}"))
        yar = ozet["header"]["competitions"][0]
        t = {c["homeAway"]: c for c in yar["competitors"]}
        try:
            cikti["iy"] = [int(float(t[y]["linescores"][0]["displayValue"])) for y in ("home", "away")]
        except Exception:
            pass
        ev_id = str(t["home"]["team"]["id"]) if "id" in t["home"]["team"] else str(t["home"].get("id"))
        detay = yar.get("details") or (olay.get("competitions") or [{}])[0].get("details") or []
        # oyuncu adlari: anahtar olaylar (keyEvents) ve sahne detaylari arasinda dakikaya gore eslestirilir
        adlar_dk = {}
        for ke in ozet.get("keyEvents") or []:
            kisiler = [(p.get("athlete") or {}).get("displayName") for p in (ke.get("participants") or [])]
            kisiler = [k for k in kisiler if k]
            if kisiler:
                adlar_dk.setdefault(((ke.get("clock") or {}).get("displayValue", ""), (ke.get("type") or {}).get("type", "")[:4]), kisiler[0])
        for d in detay:
            tur = "gol" if d.get("scoringPlay") else "kirmizi" if d.get("redCard") else "sari" if d.get("yellowCard") else None
            if not tur:
                continue
            kisi = ((d.get("participants") or [{}])[0].get("athlete") or {}).get("displayName") or (d.get("athletesInvolved") or [{}])[0].get("displayName") or ""
            if not kisi:
                dk0 = (d.get("clock") or {}).get("displayValue", "")
                kisi = next((v for (dk, tp), v in adlar_dk.items() if dk == dk0), "")
            takim = "ev" if str(d.get("team", {}).get("id")) == ev_id else "dep"
            ek = "pen" if d.get("penaltyKick") else "kk" if d.get("ownGoal") else ""
            cikti["olaylar"].append({"dk": (d.get("clock") or {}).get("displayValue", ""), "tur": tur, "oyuncu": kisi, "takim": takim, "ek": ek, "tip": (d.get("type") or {}).get("text", "") if tur != "gol" else ""})
    except Exception as hata:
        print(f"mac ayrintisi alinamadi {kimlik}: {hata}")
    return cikti


def dunun_kontrolu(maclar, adlar, oranlar, gecmis, arsiv, dun=None, hazir=None):
    """Dun (Turkiye saati) oynanan maclar. Kayitli tahmin yoksa yalnizca dunden onceki veriyle hesaplanir."""
    tr = dt.timezone(dt.timedelta(hours=3))
    dun = dun or SIMDI.astimezone(tr).date() - dt.timedelta(1)
    hazir = hazir or {}
    onceki = [m for m in maclar if m["tarih"] < dun]
    modeller = {}
    sayac = collections.Counter(t for m in onceki for t in (m["ev"], m["dep"]))
    csv_oran = {(m["yarisma"], m["ev"], m["dep"]): (m["oran"], m["oran25"]) for m in maclar if m["tarih"] >= dun - dt.timedelta(1)}
    liste = []
    for yarisma, espn in [*LIG_ESPN.items(), *[(k, k) for k in KUPALAR], *[(k, k) for k in DIS_KUPA]]:
        gorulen = {}
        for fark in (-1, 0, 1):
            for o in olaylar(espn, f"{dun + dt.timedelta(fark):%Y%m%d}"):
                gorulen[o["id"]] = o
        for kimlik, o in gorulen.items():
            baslama = dt.datetime.fromisoformat(o["date"].replace("Z", "+00:00"))
            if o["status"]["type"]["name"] != "STATUS_FULL_TIME" or baslama.astimezone(tr).date() != dun:
                continue
            if kimlik in hazir and hazir[kimlik].get("surum") == 3:  # onceden hesaplanmis, yeniden indirilmez
                liste.append(hazir[kimlik]); continue
            ev_t, dep_t = takimlar(o)
            skor = [int(ev_t["score"]), int(dep_t["score"])]
            kayit = gecmis.get(kimlik)
            if kayit and kayit.get("secimler"):
                p, secim, sonradan = kayit["p"], [dict(x) for x in kayit["secimler"]], False
            else:
                if not modeller:
                    modeller = {k: Model(onceki, dun, k, yariomur=365, ceza=5.0) for k in OLCUTLER}
                mac = tahmin(o, yarisma, espn, modeller, onceki, adlar, sayac, {**oranlar, **csv_oran})
                p, secim, sonradan = mac["piyasa"] or mac["model"], mac["secimler"], True
            deger = {"gol": skor, **mac_istatistigi(espn, kimlik)}
            for x in secim:
                sonuc = tuttu(x["pazar"], x["taraf"], deger)
                x["tuttu"] = None if sonuc is None else bool(sonuc)
            gercek = 0 if skor[0] > skor[1] else 1 if skor[0] == skor[1] else 2
            ev_adi, dep_adi = ev_t["team"]["displayName"], dep_t["team"]["displayName"]
            ayrinti = mac_ayrintisi(espn, kimlik, o)
            liste.append({"id": kimlik, "iy": ayrinti["iy"], "olaylar": ayrinti["olaylar"], "surum": 3,
                          "zaman": o["date"], "yarisma": YARISMA_ADI[yarisma], "ev": TURKCE.get(ev_adi, ev_adi),
                          "dep": TURKCE.get(dep_adi, dep_adi), "skor": skor, "p": p, "secimler": secim,
                          "favori_tuttu": int(np.argmax(p)) == gercek, "sonradan": sonradan,
                          "ist": arsiv.get(kimlik, {}).get("ist", {})})
    liste.sort(key=lambda m: m["zaman"])
    degerli = [x for g in liste for x in g["secimler"] if x["tuttu"] is not None]
    return {"tarih": dun.isoformat(), "maclar": liste, "favori": [sum(g["favori_tuttu"] for g in liste), len(liste)],
            "secim": [sum(x["tuttu"] for x in degerli), len(degerli)]}


def sonuclari_guncelle(maclar, adlar, oranlar, gecmis, arsiv):
    """Bugun, dun ve son 5 gunde eksik kalan gunlerin sonuclari; data/sonuclar.json'da birikir (14 gun)."""
    yol = KOK / "data" / "sonuclar.json"
    kayit = json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {}
    bugun = SIMDI.astimezone(TR).date()
    for fark in range(6):
        gun = bugun - dt.timedelta(fark)
        anahtar = gun.isoformat()
        if fark > 1 and anahtar in kayit and all(m.get("surum") == 3 for m in kayit[anahtar]["maclar"]):
            continue  # eski gunler bir kez hesaplanir
        hazir = {m["id"]: m for m in kayit.get(anahtar, {}).get("maclar", []) if "id" in m}
        try:
            kayit[anahtar] = dunun_kontrolu(maclar, adlar, oranlar, gecmis, arsiv, gun, hazir)
        except Exception as hata:
            print(f"sonuclar {anahtar} hesaplanamadi: {hata}")
    for g in sorted(kayit)[:-14]:
        del kayit[g]
    yol.write_text(json.dumps(kayit, ensure_ascii=False), encoding="utf-8")
    return {g: v for g, v in kayit.items() if v["maclar"]}


def isabet_olasiligi(model, toplam, n):
    """Maç toplami en az n isabetli sut. Sinamada ortalamada tutarli, ama %30 ustu tahminler 4-14 puan fazla
    cikti; bu yuzden ust uc kirpilir."""
    p = model.ust(toplam, n - 0.5)
    return p if p < 0.30 else 0.30 + (p - 0.30) * 0.6


def kucult(p, f):
    """Olasiligi 0,5'e dogru f kadar ceker (sinamada uc olasiliklar abartili ciktigi icin)."""
    return 0.5 + (p - 0.5) * f


def takim_olasiliklari(model, beklenen, aralik, f):
    """Her takimin en az n sut (ya da isabetli sut) yapma olasiligi: {"ev": {n: p}, "dep": {n: p}}."""
    return {t: {str(n): round(kucult(model.ust(b, n - 0.5), f), 3) for n in aralik} for t, b in zip(("ev", "dep"), beklenen)}


def adaylar(mac):
    """Bir macin kupona girebilecek butun secenekleri (Turkiye'deki bahis sitelerinde olmayan sut pazarlari haric)."""
    p = mac["piyasa"] or mac["model"]
    liste = []
    for i, ad in enumerate([f"{mac['ev']} kazanır", "Beraberlik", f"{mac['dep']} kazanır"]):
        gercek = mac["oran"] is not None
        liste.append(("ms", i, ad, float(p[i]), mac["oran"][i] if gercek else 1 / p[i], gercek))
    p25 = mac["ust25_piyasa"] if mac["ust25_piyasa"] is not None else mac["ust25"]
    for pazar, ust in [("gol25", p25), ("kg", mac["kg"]), *[(k, mac["ust"][k][1]) for k in CIZGILER if k in mac["ust"] and k not in BAHISTE_YOK]]:
        for taraf, olasilik in ((0, ust), (1, 1 - ust)):
            if (pazar, taraf) in ZAYIF_SECIM.get(mac["yarisma"], ()):
                continue
            gercek = pazar == "gol25" and mac.get("oran25") is not None and mac["ust25_piyasa"] is not None
            oran = mac["oran25"][taraf] if gercek else 1 / olasilik
            liste.append((pazar, taraf, SECIM_ADI[pazar][taraf], float(olasilik), oran, gercek))
    gosterilen = (mac["ev"], mac["dep"])
    for n, p in (mac.get("isabet_ust") or {}).items():
        if p >= 0.10:
            liste.append(("kombine", [["isabet", n]], f"{n}+ isabetli şut (maç toplamı)", float(p), 1 / p, False))
    for tur, anahtar, etiket in (("tsut", "takim_sut", "şut"), ("tisabet", "takim_isabet", "isabetli şut"), ("tfaul", "takim_faul", "faul")):
        for t, adi in (("ev", mac["ev"]), ("dep", mac["dep"])):
            for n, p in (mac.get(anahtar) or {}).get(t, {}).items():
                if 0.10 <= p <= 0.77:  # çok kesin seçimlerin oranı değersiz
                    liste.append(("kombine", [[tur, f"{t}:{n}"]], f"{adi} {n}+ {etiket}", float(p), 1 / p, False))
    for c, p in (mac.get("korner_ust") or {}).items():
        for taraf, olasilik, ad in (("u", p, f"{c.replace('.', ',')} korner üstü"), ("a", 1 - p, f"{c.replace('.', ',')} korner altı")):
            liste.append(("kombine", [["korner", c + taraf]], ad, float(olasilik), 1 / olasilik, False))
    for k in mac.get("kombine", []):
        liste.append(("kombine", k["parcalar"], k["ad"], k["p"], 1 / k["p"], False))
    iy = mac.get("iy")
    if iy:
        tekler = [("1", iy["ms"][0]), ("X", iy["ms"][1]), ("2", iy["ms"][2]), ("05u", iy["gol05"]), ("05a", 1 - iy["gol05"])]
        for k, p in tekler:
            liste.append(("kombine", [["iy", k]], kombine_adi([("iy", k)], *gosterilen), p, 1 / p, False))
        for k in iy["htft"]:
            liste.append(("kombine", k["parcalar"], k["ad"], k["p"], 1 / k["p"], False))
    return liste


def neden(mac, pazar, taraf):  # kombine icin taraf = parca listesi
    """Secimin gerekcesini maçin kendi verilerinden yazar."""
    b, ev, dep = mac["beklenen"], mac["ev"], mac["dep"]
    if pazar == "kombine":
        if taraf[0][0] in ("tsut", "tisabet", "tfaul"):
            t, n = taraf[0][1].split(":")
            i = 0 if t == "ev" else 1
            ad, anahtar = {"tsut": ("şut", "sut"), "tisabet": ("isabetli şut", "isabet"), "tfaul": ("faul", "faul")}[taraf[0][0]]
            return (f"{ev if i == 0 else dep} için beklenen {ad} {b[anahtar][i]:.1f}; {n} ve üzeri aranıyor. "
                    "Olasılık modelden, bahis oranı yoktur (adil oran). Geçmiş sınamada uç olasılıklar abartılı çıktığı için yumuşatıldı.")
        if taraf[0][0] == "korner":
            return (f"Maç için beklenen toplam korner {sum(b['korner']):.1f}. Olasılık modelden, bahis oranı yoktur. "
                    "Korner tahmini zayıf kaldığı için uçlar yumuşatıldı; güvenilirliği düşük bir seçimdir.")
        if taraf[0][0] == "isabet":
            return (f"Maç için beklenen toplam isabetli şut {sum(b['isabet']):.1f}; {taraf[0][1]} ve üzeri nadir bir sonuçtur. "
                    "Olasılık modelden, bahis oranı yoktur; yüksek tahminler geçmişte biraz abartılı çıktığı için kırpıldı.")
        if any(p == "iy" for p, _ in taraf):
            return (f"Beklenen goller {ev} {b['gol'][0]:.1f}, {dep} {b['gol'][1]:.1f}; golların yaklaşık %45'i ilk yarıda atılıyor. "
                    "İlk yarı olasılığı lig verisinden tahmin edilir, bahis oranı yoktur.")
        return (f"Aynı maçın skor olasılıklarından hesaplandı. Beklenen goller {ev} {b['gol'][0]:.1f}, {dep} {b['gol'][1]:.1f}. "
                f"Son 5 maç: {ev} {mac['ev_ozet']['form'] or '–'}, {dep} {mac['dep_ozet']['form'] or '–'}.")
    form = f"Son 5 maç: {ev} {mac['ev_ozet']['form'] or '–'}, {dep} {mac['dep_ozet']['form'] or '–'}."
    if pazar == "ms":
        kaynak = "oranlar" if mac["piyasa"] else "model"
        return f"Olasılık {kaynak}tan, modelin hesabı %{round(100 * mac['model'][taraf])}. {form}"
    ad = {"gol25": "gol", "kg": "gol", "sut": "şut", "isabet": "isabetli şut", "sari": "sarı kart"}[pazar]
    toplam = sum(b[{"kg": "gol"}.get(pazar, pazar if pazar != "gol25" else "gol")])
    cizgi = {"gol25": "2,5", "sut": "24,5", "isabet": "8,5", "sari": "3,5"}.get(pazar)
    if pazar == "kg":
        return (f"Beklenen goller {ev} {b['gol'][0]:.1f}, {dep} {b['gol'][1]:.1f}. " + form)
    return f"Maç için beklenen toplam {ad} {toplam:.1f} (çizgi {cizgi}). " + form


def kupon_sec(adaylar_listesi, kullanilan, sirala, kosul, en_cok=5):
    """Kosula uyan secenekleri sirala'ya gore dizer, her maçtan en fazla birini alir."""
    secilen, maclar, pazarlar = [], set(), collections.Counter()
    for mac, a in sorted(((m, a) for m, aa in adaylar_listesi for a in aa if kosul(a)), key=lambda x: sirala(x[1])):
        if mac["id"] in maclar or mac["id"] in kullanilan or pazarlar[a[0]] >= 2:  # ayni pazardan en fazla 2 secim
            continue
        maclar.add(mac["id"])
        pazarlar[a[0]] += 1
        secilen.append((mac, a))
        if len(secilen) == en_cok:
            break
    return secilen


def kuponlari_yap(liste, kapsam="3gun"):
    """Baslamamis maclardan uc ornek kupon: kapsam "3gun" (bugun ve sonraki 3 gun) veya "bugun" (yalniz bugun)."""
    son_gun = BUGUN_TR + dt.timedelta(0 if kapsam == "bugun" else 3)
    ek = " · bugün" if kapsam == "bugun" else ""
    uygun = [m for m in liste if not m.get("durum") and dt.datetime.fromisoformat(m["zaman"].replace("Z", "+00:00")) > SIMDI
             and dt.datetime.fromisoformat(m["zaman"].replace("Z", "+00:00")).astimezone(TR).date() <= son_gun and not m["az_veri"]]
    tum = [(m, adaylar(m)) for m in uygun]
    planlar = [("Az riskli", "Her maçtan olasılığı en yüksek seçim.", lambda a: -a[3], lambda a: a[3] >= 0.62),
               ("Orta riskli", "Olasılığı makul, oranı biraz daha yüksek seçimler.", lambda a: -a[3], lambda a: 0.52 <= a[3] < 0.66 and a[4] >= 1.45),
               ("Riskli", "Olasılığı düşük ama oranı yüksek seçimler.", lambda a: -a[3], lambda a: (a[0] in ("ms", "gol25", "kg") or (a[0] == "kombine" and a[1][0][0] in ("isabet", "tsut", "tisabet", "tfaul", "korner"))) and 0.28 <= a[3] < 0.50 and a[4] >= 2.0)]
    kullanilan, kuponlar = set(), []
    for ad, aciklama, sirala, kosul in planlar:
        secilen = kupon_sec(tum, kullanilan, sirala, kosul)
        if not secilen:
            kuponlar.append({"ad": ad + ek, "kapsam": kapsam, "aciklama": aciklama, "havuz": len(uygun), "secimler": []})
            continue
        kuponlar.append({"ad": ad + ek, "kapsam": kapsam, "aciklama": aciklama, "havuz": len(uygun),
                         "olasilik": round(float(np.prod([a[3] for _, a in secilen])), 4),
                         "oran": round(float(np.prod([a[4] for _, a in secilen])), 2),
                         "gercek_oran": all(a[5] for _, a in secilen),
                         "secimler": [{"zaman": m["zaman"], "yarisma": m["yarisma"], "ev": m["ev"], "dep": m["dep"],
                                       "ad": a[2], "p": round(a[3], 3), "oran": round(float(a[4]), 2), "gercek_oran": a[5],
                                       "id": m["id"], "espn": m.get("espn"), "pazar": a[0], "taraf": a[1],
                                       "neden": neden(m, a[0], a[1])} for m, a in secilen]})
    return kuponlar


def mac_sonucu_al(espn, kimlik):
    """Biten (90 dakikada biten) macin skoru ve istatistikleri; bitmediyse None."""
    try:
        ozet = json.loads(indir(f"{ESPN}/{espn}/summary?event={kimlik}"))
        yarisma = ozet["header"]["competitions"][0]
        if yarisma["status"]["type"].get("name") != "STATUS_FULL_TIME":
            return None
        t = {c["homeAway"]: c for c in yarisma["competitors"]}
        sonuc = {"gol": [int(t["home"]["score"]), int(t["away"]["score"])], **mac_istatistigi(espn, kimlik)}
        try:  # ilk yari: linescores[0] = ilk yarida atilan goller
            sonuc["iy"] = [int(float(t[y]["linescores"][0]["displayValue"])) for y in ("home", "away")]
        except Exception:
            pass
        return sonuc
    except Exception as hata:
        print(f"kupon sonucu alinamadi {kimlik}: {hata}")
        return None


def kupon_durumu(kupon):
    sonuclar = [x.get("tuttu") for x in kupon["secimler"]]
    if any(t is False for t in sonuclar):
        return "kaybetti"
    return "kazandi" if sonuclar and all(t is True for t in sonuclar) else "bekliyor"


def kuponlari_kaydet(liste):
    """Gunun kuponlarini sabah ilk calismada dondurur (data/kuponlar.json) ve biten maclari degerlendirir."""
    yol = KOK / "data" / "kuponlar.json"
    kayit = json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {}
    gun = BUGUN_TR.isoformat()
    if gun not in kayit:
        yeni = kuponlari_yap(liste) + kuponlari_yap(liste, "bugun")
        if any(k["secimler"] for k in yeni):  # hic mac yokken bos kayit dondurulmaz
            kayit[gun] = yeni
    elif not any(k.get("kapsam") == "bugun" for k in kayit[gun]) and SIMDI.astimezone(TR).hour < 12:
        ek = kuponlari_yap(liste, "bugun")  # bu ozellik sonradan eklendi: sabah ise bir kez tamamlanir
        if any(k["secimler"] for k in ek):
            kayit[gun] += ek
    onbellek = {}
    for tarih, kuponlar in kayit.items():
        for k in kuponlar:
            for x in k["secimler"]:
                if x.get("tuttu") is not None or not x.get("espn"):
                    continue
                baslama = dt.datetime.fromisoformat(x["zaman"].replace("Z", "+00:00"))
                if not dt.timedelta(hours=2, minutes=30) < SIMDI - baslama < dt.timedelta(days=6):
                    continue
                if x["id"] not in onbellek:
                    onbellek[x["id"]] = mac_sonucu_al(x["espn"], x["id"])
                deger = onbellek[x["id"]]
                if deger:
                    x["skor"] = deger["gol"]
                    t = tuttu(x["pazar"], x["taraf"], deger)
                    if t is not None:
                        x["tuttu"] = bool(t)
    yol.write_text(json.dumps(kayit, ensure_ascii=False), encoding="utf-8")
    ozet, gecmis_liste = {}, []
    for tarih in sorted(kayit, reverse=True):
        for k in kayit[tarih]:
            if not k["secimler"]:
                continue
            durum = kupon_durumu(k)
            o = ozet.setdefault(k["ad"], {"kupon": 0, "kazanan": 0, "secim": 0, "tutan": 0, "p": 0.0})
            if durum != "bekliyor":
                o["kupon"] += 1
                o["kazanan"] += durum == "kazandi"
            for x in k["secimler"]:
                if x.get("tuttu") is not None:
                    o["secim"] += 1
                    o["tutan"] += x["tuttu"]
                    o["p"] += x["p"]
            gecmis_liste.append({"tarih": tarih, "ad": k["ad"], "durum": durum, "olasilik": k["olasilik"], "oran": k["oran"],
                                 "tutan": sum(x.get("tuttu") is True for x in k["secimler"]), "toplam": len(k["secimler"]),
                                 "gercek_oran": k["gercek_oran"],
                                 "secimler": [{"ev": x["ev"], "dep": x["dep"], "ad": x["ad"], "p": x["p"], "oran": x["oran"],
                                               "tuttu": x.get("tuttu"), "skor": x.get("skor"), "zaman": x["zaman"]} for x in k["secimler"]]})
    for o in ozet.values():
        o["p"] = round(o["p"] / o["secim"], 3) if o["secim"] else None
    return {"tarih": gun if gun in kayit else None, "bugun": kayit.get(gun, kuponlari_yap(liste) + kuponlari_yap(liste, "bugun")),
            "karne": {"ozet": ozet, "gecmis": gecmis_liste[:40]}}


def main():
    maclar = maclari_oku()
    global IY_PAY
    IY_PAY = iy_paylari(maclar)
    adlar = {**ADLAR, **ad_eslestir(maclar)}
    # Kupa maclarindaki adlar da ayni sozlukle birlestirilir
    for m in maclar:
        if m["yarisma"] in KUPALAR:
            m["ev"], m["dep"] = adlar.get(m["ev"], m["ev"]), adlar.get(m["dep"], m["dep"])
    print("ESPN'den tamamlanan mac:", eksikleri_tamamla(maclar, adlar))
    onceki_maclar = list(maclar)  # elle girilen kupa sonuclarindan once (mac oncesi tahmin icin)
    ozel_yolu = KOK / "data" / "ozel_maclar.json"
    ozel_liste = json.loads(ozel_yolu.read_text(encoding="utf-8")) if ozel_yolu.exists() else []
    yok = (np.nan, np.nan)
    for om in ozel_liste:
        if om.get("skor"):
            e = om.get("ist") or {}
            tam = not om.get("uzatma")
            sayilar = lambda ad: tuple(sayi(x) for x in e[ad]) if tam and ad in e else yok
            maclar.append({"yarisma": "T1", "tarih": dt.date.fromisoformat(om["zaman"][:10]), "ev": om["ev"], "dep": om["dep"], "tarafsiz": om.get("tarafsiz", False),
                           "gol": (float(om["skor"][0]), float(om["skor"][1])), "korner": sayilar("wonCorners"), "sut": sayilar("totalShots"),
                           "isabet": sayilar("shotsOnTarget"), "sari": sayilar("yellowCards"), "faul": sayilar("foulsCommitted"),
                           "iy": tuple(float(x) for x in om["iy"]) if om.get("iy") else yok,
                           "oran": (np.nan,) * 3, "kapanis": (np.nan,) * 3, "oran25": yok})
    maclar.sort(key=lambda m: m["tarih"])
    modeller = {o: Model(maclar, BUGUN + dt.timedelta(1), o, yariomur=365, ceza=5.0) for o in OLCUTLER}
    sayac = collections.Counter(t for m in maclar for t in (m["ev"], m["dep"]))
    oranlar = lig_oranlari()

    gecmis_yolu = KOK / "data" / "tahmin_gecmisi.json"
    gecmis = json.loads(gecmis_yolu.read_text(encoding="utf-8")) if gecmis_yolu.exists() else {}

    sakatlar = eksik_oyuncular()
    arsiv = istatistik_arsivi()
    duzeltilen = csv_ile_duzelt(maclar, arsiv, adlar)
    if duzeltilen:
        (KOK / "data" / "istatistik.json").write_text(json.dumps(arsiv, ensure_ascii=False), encoding="utf-8")
    print("sari kart kontrolu (football-data):", collections.Counter(duzeltilen.values()))
    tarzlar = takim_tarzlari(arsiv)
    kilitli_yolu = KOK / "data" / "kilitli.json"
    kilitli = json.loads(kilitli_yolu.read_text(encoding="utf-8")) if kilitli_yolu.exists() else {}
    liste = []
    for yarisma, espn in [*LIG_ESPN.items(), *[(k, k) for k in KUPALAR], *[(k, k) for k in DIS_KUPA]]:
        gorulen = {}
        for fark in range(-3, 9):
            for o in olaylar(espn, f"{BUGUN + dt.timedelta(fark):%Y%m%d}"):
                gorulen[o["id"]] = o
        for kimlik, o in gorulen.items():
            ev_t, dep_t = takimlar(o)
            durum = o["status"]["type"]
            if durum.get("completed") and kimlik in gecmis and durum["name"] == "STATUS_FULL_TIME":
                kayit = gecmis[kimlik]
                if "skor" not in kayit:
                    kayit["skor"] = [int(ev_t["score"]), int(dep_t["score"])]
                    deger = {"gol": kayit["skor"], **mac_istatistigi(espn, kimlik)}
                    for x in kayit.get("secimler", []):
                        r = tuttu(x["pazar"], x["taraf"], deger)
                        x["tuttu"] = None if r is None else bool(r)
            baslama = dt.datetime.fromisoformat(o["date"].replace("Z", "+00:00"))
            if baslama.astimezone(TR).date() < BUGUN_TR or baslama > SIMDI + dt.timedelta(8):
                continue
            if durum.get("state") != "pre":  # oynaniyor veya bitti: kilitli (mac oncesi) tahmin gosterilir
                mac = kilitli.get(kimlik)
                if mac is None:
                    continue
                mac = {**mac, "durum": "bitti" if durum.get("completed") else "basladi",
                       "skor": [int(ev_t["score"]), int(dep_t["score"])]}
                liste.append(mac)
                continue
            mac = tahmin(o, yarisma, espn, modeller, maclar, adlar, sayac, oranlar)
            if yarisma == "E0" and sakatlar:
                adi = [adlar.get(t["team"]["displayName"], t["team"]["displayName"]) for t in (ev_t, dep_t)]
                mac["eksikler"] = [sakatlar.get(a, []) for a in adi]
            mac["tarz"] = tarz_karsilastir(mac, ev_t["team"]["displayName"], dep_t["team"]["displayName"], tarzlar)
            mac["espn"] = espn
            liste.append(mac)
            kilitli[kimlik] = mac
            gecmis[kimlik] = {"zaman": o["date"], "ev": mac["ev"], "dep": mac["dep"], "secimler": mac["secimler"], "yarisma": YARISMA_ADI[yarisma],
                              "p": mac["piyasa"] or mac["model"], "ust25": mac["ust25"], "az_veri": mac["az_veri"],
                              "eksikler": mac.get("eksikler")}

    ozel_sonuclar = {}
    onceki_modeller = {}
    for om in ozel_liste:
        kimlik, baslama = om["id"], dt.datetime.fromisoformat(om["zaman"].replace("Z", "+00:00"))
        skor = om.get("skor")
        o = {"id": kimlik, "date": om["zaman"],
             "status": {"type": {"state": "post" if skor else "pre", "completed": bool(skor), "name": "STATUS_FULL_TIME" if skor else "STATUS_SCHEDULED"}},
             "competitions": [{"neutralSite": om.get("tarafsiz", False), "competitors": [
                 {"homeAway": "home", "team": {"displayName": om["ev"]}, "score": skor[0] if skor else 0},
                 {"homeAway": "away", "team": {"displayName": om["dep"]}, "score": skor[1] if skor else 0}]}]}
        ev_t, dep_t = takimlar(o)
        if skor:
            e = om.get("ist") or {}
            deger = {"gol": skor}
            if not om.get("uzatma"):  # uzatmali macta istatistikler 90 dakikayi asar: yalniz gole bagli secimler degerlendirilir
                for ad, alan in (("totalShots", "sut"), ("shotsOnTarget", "isabet"), ("yellowCards", "sari"), ("wonCorners", "korner"), ("foulsCommitted", "faul")):
                    if ad in e:
                        deger[alan] = [sayi(x) for x in e[ad]]
            if om.get("iy"):
                deger["iy"] = om["iy"]
            kayit = gecmis.get(kimlik)
            sonradan = False
            if not kayit or not kayit.get("secimler"):  # mac oncesi tahmin kaydi yok: mac oncesi verilerle hesaplanir
                if not onceki_modeller:
                    onceki_modeller = {k: Model(onceki_maclar, BUGUN, k, yariomur=365, ceza=5.0) for k in OLCUTLER}
                mac = tahmin(o, om["yarisma"], "ozel", onceki_modeller, onceki_maclar, adlar, collections.Counter(t for m in onceki_maclar for t in (m["ev"], m["dep"])), oranlar)
                kayit = {"zaman": om["zaman"], "ev": mac["ev"], "dep": mac["dep"], "secimler": mac["secimler"], "yarisma": YARISMA_ADI[om["yarisma"]],
                         "p": mac["piyasa"] or mac["model"], "ust25": mac["ust25"], "az_veri": mac["az_veri"], "eksikler": None}
                sonradan = True  # karneye sayilmaz: gecmise yazilmaz
            if not sonradan:
                kayit["skor"] = list(skor)
            for x in kayit["secimler"]:
                s = tuttu(x["pazar"], x["taraf"], deger)
                x["tuttu"] = None if s is None else bool(s)
            gercek = 0 if skor[0] > skor[1] else 1 if skor[0] == skor[1] else 2
            gun = baslama.astimezone(TR).date().isoformat()
            ozel_sonuclar.setdefault(gun, []).append({
                "id": kimlik, "iy": om.get("iy"), "olaylar": om.get("olaylar", []), "surum": 3, "zaman": om["zaman"], "yarisma": YARISMA_ADI[om["yarisma"]],
                "ev": TURKCE.get(om["ev"], om["ev"]), "dep": TURKCE.get(om["dep"], om["dep"]), "skor": list(skor), "p": kayit["p"], "secimler": kayit["secimler"],
                "favori_tuttu": int(np.argmax(kayit["p"])) == gercek, "sonradan": sonradan, "ist": om.get("ist") or {}, **({"not": om["not"]} if om.get("not") else {})})
        if baslama.astimezone(TR).date() < BUGUN_TR or baslama > SIMDI + dt.timedelta(8):
            continue
        if baslama <= SIMDI or skor:  # basladi ya da bitti: kilitli (mac oncesi) tahmin gosterilir
            mac = kilitli.get(kimlik)
            if mac is not None:
                liste.append({**mac, "durum": "bitti" if skor else "basladi", **({"skor": list(skor)} if skor else {})})
            continue
        mac = tahmin(o, om["yarisma"], "ozel", modeller, maclar, adlar, sayac, oranlar)
        mac["tarz"] = tarz_karsilastir(mac, om["ev"], om["dep"], tarzlar)
        mac["espn"] = None
        liste.append(mac)
        kilitli[kimlik] = mac
        gecmis[kimlik] = {"zaman": om["zaman"], "ev": mac["ev"], "dep": mac["dep"], "secimler": mac["secimler"], "yarisma": YARISMA_ADI[om["yarisma"]],
                          "p": mac["piyasa"] or mac["model"], "ust25": mac["ust25"], "az_veri": mac["az_veri"], "eksikler": None}

    for kimlik, durum in duzeltilen.items():
        if kimlik in gecmis and "skor" in gecmis[kimlik]:
            sari_yenile(gecmis[kimlik].get("secimler", []), gecmis[kimlik]["skor"], arsiv[kimlik]["ist"], durum)

    # Kupa maclari (verisi eksik) ayri izlenir; yeterli veriyle sonuclanan kupa maci KUPA_ESIGI'ne ulasinca genel karneye katilir
    kupa_adlari = {*DIS_KUPA.values(), *OZEL_KUPA.values()}
    kupa_biten = [g for g in gecmis.values() if "skor" in g and g.get("yarisma") in kupa_adlari]
    kupa_tam = [g for g in kupa_biten if "az_veri" in g and not g["az_veri"]]
    kupa_dahil = len(kupa_tam) >= KUPA_ESIGI
    biten = [g for g in gecmis.values() if "skor" in g and (g.get("yarisma") not in kupa_adlari or (kupa_dahil and g in kupa_tam))]
    biten.sort(key=lambda g: g["zaman"], reverse=True)
    kupa_secimler = [x for g in kupa_biten for x in g.get("secimler", []) if x.get("tuttu") is not None]
    kupa_ozet = {"toplam": len(kupa_biten), "isabet": sum(int(np.argmax(g["p"])) == (0 if g["skor"][0] > g["skor"][1] else 1 if g["skor"][0] == g["skor"][1] else 2) for g in kupa_biten),
                 "secim_toplam": len(kupa_secimler), "secim_isabet": sum(bool(x["tuttu"]) for x in kupa_secimler),
                 "veri_tam": len(kupa_tam), "esik": KUPA_ESIGI, "dahil": kupa_dahil}
    isabet = sum(int(np.argmax(g["p"])) == (0 if g["skor"][0] > g["skor"][1] else 1 if g["skor"][0] == g["skor"][1] else 2)
                 for g in biten)
    degerli = [x for g in biten for x in g.get("secimler", []) if x.get("tuttu") is not None]
    gunluk = collections.defaultdict(lambda: {"mac": 0, "fav": 0, "secim": 0, "secim_tuttu": 0})
    for g in biten:
        gun = dt.datetime.fromisoformat(g["zaman"].replace("Z", "+00:00")).astimezone(TR).date().isoformat()
        d = gunluk[gun]
        d["mac"] += 1
        d["fav"] += int(int(np.argmax(g["p"])) == (0 if g["skor"][0] > g["skor"][1] else 1 if g["skor"][0] == g["skor"][1] else 2))
        for x in g.get("secimler", []):
            if x.get("tuttu") is not None:
                d["secim"] += 1
                d["secim_tuttu"] += int(bool(x["tuttu"]))
    gunluk = [{"gun": k, **v} for k, v in sorted(gunluk.items())]
    liste.sort(key=lambda m: (m["zaman"], m["yarisma"]))
    kupon_kaydi = kuponlari_kaydet(liste)
    sonuclar = sonuclari_guncelle(maclar, adlar, oranlar, gecmis, arsiv)
    for g in sonuclar.values():
        for m in g["maclar"]:
            durum = duzeltilen.get(m.get("id"))
            if durum:
                m["ist"] = {**m.get("ist", {}), "yellowCards": arsiv[m["id"]]["ist"]["yellowCards"]}
                sari_yenile(m["secimler"], m["skor"], arsiv[m["id"]]["ist"], durum)
                if durum == "tutarsiz":
                    m["not"] = "Sarı kart sayısı kaynaklar arasında tutarsız; sarı kart seçimi değerlendirmeye alınmadı."
    for gun, girdiler in ozel_sonuclar.items():  # elle girilen kupa maclari Sonuclar sekmesine eklenir
        g = sonuclar.setdefault(gun, {"tarih": gun, "maclar": [], "favori": [0, 0], "secim": [0, 0]})
        ids = {x["id"] for x in girdiler}
        g["maclar"] = sorted([m for m in g["maclar"] if m.get("id") not in ids] + girdiler, key=lambda m: m["zaman"])
        g["favori"] = [sum(bool(m["favori_tuttu"]) for m in g["maclar"]), len(g["maclar"])]
        gun_secimleri = [x for m in g["maclar"] for x in m["secimler"] if x.get("tuttu") is not None]
        g["secim"] = [sum(bool(x["tuttu"]) for x in gun_secimleri), len(gun_secimleri)]
    (KOK / "docs").mkdir(exist_ok=True)
    (KOK / "docs" / "veri.json").write_text(json.dumps(
        {"guncelleme": SIMDI.isoformat(timespec="minutes"), "maclar": liste,
         "dun": sonuclar.get((BUGUN_TR - dt.timedelta(1)).isoformat()),
         "sonuclar": sonuclar,
         "sirada": siradaki_maclar(liste), "kuponlar": kupon_kaydi["bugun"], "kupon_tarihi": kupon_kaydi["tarih"],
         "kupon_karne": kupon_kaydi["karne"],
         "karne": {"kupa": kupa_ozet, "toplam": len(biten), "isabet": isabet, "son": [{"zaman": g["zaman"], "ev": g["ev"], "dep": g["dep"], "skor": g["skor"], "yarisma": g.get("yarisma"), "secimler": [{"ad": x["ad"], "tuttu": x.get("tuttu")} for x in g.get("secimler", [])]} for g in biten], "gunluk": gunluk,
                   "secim_toplam": len(degerli), "secim_isabet": sum(x["tuttu"] for x in degerli)}},
        ensure_ascii=False, allow_nan=False), encoding="utf-8")
    gecmis_yolu.write_text(json.dumps(gecmis, ensure_ascii=False), encoding="utf-8")
    sinir = (SIMDI - dt.timedelta(3)).isoformat()
    kilitli_yolu.write_text(json.dumps({k: m for k, m in kilitli.items() if m["zaman"] > sinir}, ensure_ascii=False), encoding="utf-8")
    print(f"{len(liste)} mac yazildi, {len(adlar)} takim adi, {len(biten)} sonuclanan tahmin")
    taninmayan = sorted({a for m in liste for a in m["az_veri"]})
    print("az verili:", taninmayan)


if __name__ == "__main__":
    main()
