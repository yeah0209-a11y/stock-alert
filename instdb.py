# -*- coding: utf-8 -*-
"""三大法人每日買賣超歷史(證交所 T86 + 櫃買),存 data/inst/YYYY/YYYYMMDD.csv.gz(單位:股)"""
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DIR = ROOT / "data" / "inst"
TWSE_T86 = "https://www.twse.com.tw/rwd/zh/fund/T86"
TPEX_INST = "https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade"


def _n(x):
    try:
        return int(str(x).replace(",", "").strip() or 0)
    except ValueError:
        return 0


def path(d):
    return DIR / f"{d:%Y}" / f"{d:%Y%m%d}.csv.gz"


def fetch(d, get_json):
    day, tw, tp = {}, False, False
    js = get_json(TWSE_T86, "twse_t86", params={"date": f"{d:%Y%m%d}", "selectType": "ALLBUT0999", "response": "json"})
    if isinstance(js, dict) and js.get("stat") == "OK":
        f = js.get("fields") or []
        try:
            i_fi = next(i for i, x in enumerate(f) if "外陸資買賣超" in x)
            i_it = next(i for i, x in enumerate(f) if x.startswith("投信買賣超"))
            i_tot = next(i for i, x in enumerate(f) if "三大法人" in x)
            for r in js.get("data") or []:
                c = str(r[0]).strip()
                if re.fullmatch(r"\d{4}", c):
                    day[c] = (_n(r[i_fi]), _n(r[i_it]), _n(r[i_tot]))
            tw = len(day) > 300
        except StopIteration:
            pass
    time.sleep(2)
    for _ in range(3):
        t = get_json(TPEX_INST, "tpex_inst", params={"type": "Daily", "sect": "EW", "date": f"{d:%Y/%m/%d}", "response": "json"})
        if isinstance(t, dict) and t.get("tables"):
            for r in (t["tables"][0].get("data") or []):
                c = str(r[0]).strip()
                if re.fullmatch(r"\d{4}", c) and len(r) > 23:
                    day[c] = (_n(r[4]), _n(r[13]), _n(r[23]))
            tp = True
            break
        time.sleep(5)
    return day if (tw and tp) else None


def backfill(start, end, cal, get_json, log=print):
    got = tried = 0
    d = start
    while d <= end:
        if cal.is_trading(d) and not path(d).exists():
            tried += 1
            day = fetch(d, get_json)
            if day:
                p = path(d)
                p.parent.mkdir(parents=True, exist_ok=True)
                pd.DataFrame([(c, *v) for c, v in day.items()], columns=["code", "fi", "it", "tot"]).to_csv(p, index=False, compression="gzip")
                got += 1
            time.sleep(2)
            if tried % 50 == 0:
                log(f"  法人回補 {d} 成功 {got}/{tried}")
        d += timedelta(days=1)
    log(f"法人回補:成功 {got} 天(嘗試 {tried})")


def load(start=None):
    out = {}
    for p in sorted(DIR.glob("*/*.csv.gz")):
        d = p.name[:8]
        k = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        if start and k < str(start):
            continue
        df = pd.read_csv(p, dtype={"code": str})
        out[k] = {r.code: [r.fi, r.it, r.tot] for r in df.itertuples()}
    return out
