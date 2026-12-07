# -*- coding: utf-8 -*-
"""
一次性回補歷史資料(在 GitHub 上手動執行「回補歷史資料」)
  python bootstrap.py fund     → 公司資料、月營收(2019~)、季報(2019~)、每月估值快照
  python bootstrap.py prices   → 每日股價(2022/01 ~ 今天)
可以重複執行:已經有的檔案會跳過,只補缺的。
"""
import sys
from datetime import date, datetime, timedelta, timezone

import fetch_data as F
import fundamentals as FD
import scanners as SC
import strategy as S
from datetime import date as _d

TW = timezone(timedelta(hours=8))
today = datetime.now(TW).date()
cal = S.Calendar(F.load_holidays())
what = sys.argv[1] if len(sys.argv) > 1 else "fund"

if what == "fund":
    FD.update_info()
    FD.update_revenue(today, max_new=500)
    FD.update_val(today, cal, max_new=500)
    FD.update_quarterly(today, max_new=100)
elif what == "inst":
    import instdb
    instdb.backfill(date(2022, 6, 1), today - timedelta(days=1), cal, F.get_json)
elif what == "prices":
    y = int(sys.argv[2]) if len(sys.argv) > 2 else None
    s, e = (date(y, 1, 1), min(date(y, 12, 31), today - timedelta(days=1))) if y else (date(2022, 1, 3), today - timedelta(days=1))
    SC.backfill(s, e, cal, F.get_json)
print("errors:", F.errors[:10])
