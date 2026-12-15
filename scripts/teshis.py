"""Gecici: ESPN'de ilk yari skoru (linescores) var mi?"""
import json, datetime as dt
from veri_indir import ESPN, indir
for lig in ("tur.1", "eng.1", "uefa.champions"):
    for gun in range(1, 6):
        d = dt.date.today() - dt.timedelta(gun)
        olaylar = json.loads(indir(f"{ESPN}/{lig}/scoreboard?dates={d:%Y%m%d}")).get("events", [])
        biten = [o for o in olaylar if o["status"]["type"].get("completed")]
        if biten:
            o = biten[0]
            print(lig, d, o["id"], "scoreboard:", [(c["homeAway"], c.get("score"), c.get("linescores")) for c in o["competitions"][0]["competitors"]])
            ozet = json.loads(indir(f"{ESPN}/{lig}/summary?event={o['id']}"))
            print("   summary:", [(c["homeAway"], c.get("score"), c.get("linescores")) for c in ozet["header"]["competitions"][0]["competitors"]])
            print("   durum:", ozet["header"]["competitions"][0]["status"]["type"].get("name"))
            break
