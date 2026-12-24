"""Sik guncelleme kapisi: takip edilen bir mac oynaniyorsa, 3 saat icinde basladiysa veya 40 dakika icinde
baslayacaksa 'evet' yazar. Sonucu GITHUB_OUTPUT dosyasina birakir."""
import datetime as dt, json, os
from pathlib import Path
from rapor import BUGUN, DIS_KUPA, KUPALAR, LIG_ESPN, SIMDI, olaylar, takimlar  # noqa: F401


def var_mi():
    for espn in [*LIG_ESPN.values(), *KUPALAR, *DIS_KUPA]:
        for gun in (BUGUN - dt.timedelta(1), BUGUN, BUGUN + dt.timedelta(1)):
            for o in olaylar(espn, f"{gun:%Y%m%d}"):
                baslama = dt.datetime.fromisoformat(o["date"].replace("Z", "+00:00"))
                durum = o["status"]["type"].get("state")
                if durum == "in" or (durum != "pre" and SIMDI - dt.timedelta(hours=3) < baslama <= SIMDI) \
                        or (durum == "pre" and baslama - SIMDI < dt.timedelta(minutes=40)):
                    return True
    return False


def eski_mi(saat=4):
    """docs/veri.json son `saat` saatten once mi guncellendi (zamanlayici atladiysa yakalamak icin)."""
    try:
        son = json.loads((Path(__file__).resolve().parent.parent / "docs" / "veri.json").read_text(encoding="utf-8"))["guncelleme"]
        return SIMDI - dt.datetime.fromisoformat(son) > dt.timedelta(hours=saat)
    except Exception:
        return True


if __name__ == "__main__":
    if os.environ.get("EVENT_SCHEDULE") == "7,37 3-9 * * *" and os.environ.get("KAPI_TEST") != "1":
        sonuc = "evet" if eski_mi() else "hayir"
        print("kapi (sabah yedegi):", sonuc)
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"calis={sonuc}\n")
        raise SystemExit
    zorunlu = os.environ.get("EVENT_SCHEDULE") != "7,37 10-23 * * *" or os.environ.get("KAPI_TEST") == "1"
    sonuc = "evet" if zorunlu or var_mi() else "hayir"
    if os.environ.get("KAPI_TEST") == "1":
        sonuc = "evet" if var_mi() else "hayir"
    print("kapi:", sonuc)
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"calis={sonuc}\n")
