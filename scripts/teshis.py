import json, datetime as dt
from veri_indir import ESPN, indir
def anahtarlar(o, yol="", derin=0, cikti=None):
    cikti = [] if cikti is None else cikti
    if isinstance(o, dict):
        for k, v in o.items():
            cikti.append(f"{yol}/{k}")
            if derin < 3: anahtarlar(v, f"{yol}/{k}", derin + 1, cikti)
    elif isinstance(o, list) and o and derin < 4:
        anahtarlar(o[0], yol + "[0]", derin + 1, cikti)
    return cikti
for slug in ("tur.1", "esp.1", "ita.1", "ger.1", "fra.1", "eng.1"):
    bugun = dt.date.today()
    for fark in range(0, 4):
        g = (bugun + dt.timedelta(fark)).strftime("%Y%m%d")
        try:
            sb = json.loads(indir(f"{ESPN}/{slug}/scoreboard?dates={g}"))
        except Exception as e:
            print(slug, g, "hata", e); continue
        if sb.get("events"):
            break
    if not sb.get("events"):
        print(slug, "mac yok"); continue
    e = sb["events"][0]
    print("==", slug, e["name"], e["date"], e["status"]["type"]["name"])
    try:
        s = json.loads(indir(f"{ESPN}/{slug}/summary?event={e['id']}"))
    except Exception as ex:
        print("summary hata", ex); continue
    print("ust anahtarlar:", list(s.keys()))
    for a in ("injuries", "rosters", "lineups", "keyEvents", "gameInfo"):
        if a in s:
            print(a, "->", json.dumps(s[a], ensure_ascii=False)[:700])
    print([k for k in anahtarlar(s) if "injur" in k.lower() or "suspen" in k.lower() or "status" in k.lower()][:15])
