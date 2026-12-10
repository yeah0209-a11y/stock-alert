# -*- coding: utf-8 -*-
"""菲比斯 14 策略回測(2023/01 ~ 最近),結果寫到 docs/fubis_bt.json(網站與每晚通知讀這個檔)"""
import json
from datetime import date, datetime, timedelta, timezone

import fetch_data as F_
import fubis as FB
import instdb
import strategy as S

TW = timezone(timedelta(hours=8))
today = datetime.now(TW).date()
cal = S.Calendar(F_.load_holidays())
P = FB.load_prices(cal, today)
F = FB.build_features(P, instdb.load("2022-06-01"))
sigs = FB.conditions(F)
sigs["333"] = FB.fix_333(F, sigs["333"])
out = {"updated": str(today), "period": f"2023-01-01 ~ {today}", "rule": "至少 30 筆、勝率 ≥ 50%、扣成本後平均 > 0 才通過", "strats": {}}
for k, sg in sigs.items():
    t = FB.backtest(sg, F, FB.STRATS[k]["days"], date(2023, 1, 1), today)
    s = FB.summarize(t)
    years = {}
    if len(t):
        t["year"] = [d.year for d in t["entry"]]
        for y, g in t.groupby("year"):
            years[str(y)] = FB.summarize(g)
    out["strats"][k] = {**s, "pass": FB.passes(s), "years": years,
                        "recent": t.tail(10).astype(str).to_dict("records") if len(t) else []}
    print(k, FB.STRATS[k]["name"], s, "通過" if FB.passes(s) else "未通過", years)
import safejson
open("docs/fubis_bt.json", "w", encoding="utf-8").write(safejson.dumps(out, ensure_ascii=False, indent=1))
