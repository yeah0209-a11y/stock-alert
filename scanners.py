# -*- coding: utf-8 -*-
"""
全市場每日資料庫 + 三個掃描策略(2026-12-07 v5 整合)
================================================================
1. 每日資料庫  data/daily/YYYY/YYYYMMDD.csv.gz
   每天收盤後把上市+上櫃所有股票(含 ETF)的開高低收量存一份,缺的日子自動從證交所/櫃買補抓。
   這就是「自己的歷史資料庫」,之後所有策略都從這裡算。

2. 權證小哥「開布林」(CMoney 小哥專欄 2021/03《選股=夾娃娃 布林通道一翹就賺》,條件照原文):
   買股票的兩個條件:籌碼有主力 + 股價經過整理、布林帶寬窄往上翹(斜率 1% 以上)
   (1) 帶寬窄(5% 以下):容易突破,開布林買進,離開上軌可部分停利
   (2) 帶寬寬(20% 以上):主力買超時下軌是好買點;主力賣超時上軌是賣點
   月線斜率 0.4% 以上、股價在上通道與月線間震盪 = 多頭(顯示,不當進場條件)
   ※ 主力:免費資料用「外資+投信近 5 日買超」代替(使用者 2026-12-07 決定),畫面上會標明

3. 權證小哥「上上下下」(哥有籌必爆 S2 第 5 集):大戶上、主力上、散戶下、融資下
   大戶 = 400 張以上、散戶 = 100 張以下(集保每週);主力用法人代替;
   散戶減少但融資增加 / 大戶增加融資也增加 → 主力融資(不算壞事)
   只顯示四項的方向與數字,不自創分數。範圍:20 日均量 ≥500 張或有個股期。

4. 0050 布林下緣爆量(使用者自己的策略,見《0050布林下緣爆量_做法B回測紀錄》)
   收盤 < 布林下緣(20 日, 2σ)且 成交量 ≥ 前 20 日均量 2 倍 → 隔天開盤買小型0050期貨
"""
import gzip
import io
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
STORE = ROOT / "data" / "daily"

TWSE_MI_INDEX = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
TPEX_DAILY = "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes"

KEEP_DAYS = 45          # 資料庫至少要有幾個交易日(布林 20 日 + 斜率 + 帶寬歷史)
MAX_FETCH_PER_RUN = 30  # 一次最多補抓幾天(避免被證交所擋)

# ---- 開布林(小哥原文數字)----
BB_N, BB_K = 20, 2
BW_NARROW = 0.05        # 帶寬窄:5% 以下
BW_WIDE = 0.20          # 帶寬寬:20% 以上
UP_TILT = 0.01          # 上軌往上翹:斜率 1% 以上
MA_SLOPE_BULL = 0.004   # 月線斜率 0.4% 以上 = 多頭

# ---- 上上下下 ----
CHIP_MIN_VOL = 500      # 20 日均量 ≥500 張(或有個股期)

# ---- 0050 ----
ETF_CODE = "0050"
ETF_VOL_X = 2.0
ETF_COOLDOWN_DAYS = 30  # 使用者:上次訊號後 30 天內不重複買


def _f(x):
    try:
        v = float(str(x).replace(",", "").strip())
        return v
    except (TypeError, ValueError):
        return None


# ======================================================================
# 每日資料庫
# ======================================================================
def day_path(d: date) -> Path:
    return STORE / f"{d:%Y}" / f"{d:%Y%m%d}.csv.gz"


def save_day(d: date, rows: dict):
    """rows = {代號: {name, open, high, low, close, volume(股)}}"""
    if not rows:
        return
    df = pd.DataFrame.from_dict(rows, orient="index")
    df.index.name = "code"
    cols = [c for c in ("name", "open", "high", "low", "close", "volume") if c in df.columns]
    p = day_path(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    df[cols].to_csv(buf)
    with gzip.open(p, "wt", encoding="utf-8") as f:   # gzip 不寫入時間 → 同內容不會產生 git 差異
        f.write(buf.getvalue())


def load_day(d: date):
    p = day_path(d)
    if not p.exists():
        return None
    return pd.read_csv(p, dtype={"code": str}, compression="gzip").set_index("code")


def fetch_day(d: date, get_json):
    """從證交所 MI_INDEX + 櫃買 dailyQuotes 抓某一天的全部收盤資料"""
    rows = {}
    js = get_json(TWSE_MI_INDEX, "twse_mi_index",
                  params={"date": f"{d:%Y%m%d}", "type": "ALLBUT0999", "response": "json"})
    if isinstance(js, dict) and js.get("stat") == "OK":
        for t in js.get("tables") or []:
            f = t.get("fields") or []
            if "指數" in f and "收盤指數" in f:          # 加權指數(算 Beta、大盤用),代號記成 IX0001
                for r in t.get("data") or []:
                    if str(r[0]).strip() == "發行量加權股價指數":
                        rows["IX0001"] = {"name": "加權指數", "open": None, "high": None, "low": None,
                                          "close": _f(r[f.index("收盤指數")]), "volume": 0}
            if "證券代號" in f and "收盤價" in f:
                ix = {k: f.index(k) for k in ("證券代號", "證券名稱", "成交股數", "開盤價", "最高價", "最低價", "收盤價") if k in f}
                for r in t.get("data") or []:
                    c = str(r[ix["證券代號"]]).strip()
                    close = _f(r[ix["收盤價"]])
                    if not re.fullmatch(r"\d{4}", c) or not close:
                        continue
                    rows[c] = {"name": str(r[ix["證券名稱"]]).strip(), "open": _f(r[ix["開盤價"]]),
                               "high": _f(r[ix["最高價"]]), "low": _f(r[ix["最低價"]]),
                               "close": close, "volume": _f(r[ix["成交股數"]]) or 0}
    tw_ok = len(rows) > 500
    tp = None
    for _ in range(3):      # 櫃買常常逾時 → 最多試 3 次
        tp = get_json(TPEX_DAILY, "tpex_daily", params={"date": f"{d:%Y/%m/%d}", "id": "", "response": "json"})
        if isinstance(tp, dict) and tp.get("tables"):
            break
        time.sleep(5)
    if isinstance(tp, dict):
        for t in tp.get("tables") or []:
            f = [str(x).strip() for x in (t.get("fields") or [])]
            if "代號" not in f or "收盤" not in f:
                continue
            def col(*names):
                return next((f.index(n) for n in names if n in f), None)
            i_c, i_n, i_cl = col("代號"), col("名稱"), col("收盤")
            i_o, i_h, i_l, i_v = col("開盤"), col("最高"), col("最低"), col("成交股數", "成交股數(股)")
            for r in t.get("data") or []:
                c = str(r[i_c]).strip()
                close = _f(r[i_cl])
                if not re.fullmatch(r"\d{4}", c) or not close or c in rows:
                    continue
                rows[c] = {"name": str(r[i_n]).strip() if i_n is not None else "",
                           "open": _f(r[i_o]) if i_o is not None else None,
                           "high": _f(r[i_h]) if i_h is not None else None,
                           "low": _f(r[i_l]) if i_l is not None else None,
                           "close": close, "volume": (_f(r[i_v]) if i_v is not None else 0) or 0}
    tp_ok = isinstance(tp, dict) and bool(tp.get("tables"))
    if not tp_ok:
        log_missing_tpex.append(str(d))
    return rows if (tw_ok and tp_ok) else {}      # 上櫃沒抓到就不存,下次再補(避免資料庫缺上櫃)


log_missing_tpex = []


NODATA = STORE / "_nodata.txt"     # 抓過但沒有資料的日子(颱風假、過年等),不再重抓
KEEP_FILE_DAYS = 1600              # 資料庫保留約 4 年多(菲比斯策略回測要用)


def _nodata():
    return set(NODATA.read_text().split()) if NODATA.exists() else set()


def _mark_nodata(d):
    STORE.mkdir(parents=True, exist_ok=True)
    with open(NODATA, "a") as f:
        f.write(f"{d:%Y%m%d}\n")


def backfill(start: date, end: date, cal, get_json, max_days=2000, log=print):
    """補抓 start~end 之間缺的交易日(一次性回補歷史用)"""
    nd, d, got, tried = _nodata(), start, 0, 0
    while d <= end and tried < max_days:
        if cal.is_trading(d) and not day_path(d).exists() and f"{d:%Y%m%d}" not in nd:
            tried += 1
            rows = fetch_day(d, get_json)
            if rows:
                save_day(d, rows)
                got += 1
            elif d < date.today() - timedelta(days=3):
                _mark_nodata(d)
            time.sleep(3)
            if tried % 50 == 0:
                log(f"  回補進度 {d} 成功 {got}/{tried}")
        d += timedelta(days=1)
    log(f"股價回補 {start}~{end}:成功 {got} 天(嘗試 {tried})")


def update_store(today: date, today_rows: dict, cal, get_json, log=print):
    """存今天,並補抓最近 KEEP_DAYS 個交易日裡缺的日子"""
    full = fetch_day(today, get_json)       # 證交所 MI_INDEX(含加權指數);抓不到才用 STOCK_DAY_ALL
    if full:
        save_day(today, full)
    elif today_rows:
        save_day(today, today_rows)
    days, d = [], cal.prev(today)
    while len(days) < KEEP_DAYS - 1:
        days.append(d)
        d = cal.prev(d)
    nd = _nodata()
    missing = [d for d in sorted(days) if not day_path(d).exists() and f"{d:%Y%m%d}" not in nd]
    fetched = 0
    for d in missing[-MAX_FETCH_PER_RUN:]:
        rows = fetch_day(d, get_json)
        if rows:
            save_day(d, rows)
            fetched += 1
        elif d < today - timedelta(days=3):
            _mark_nodata(d)
        time.sleep(3)
    if missing:
        log(f"資料庫:缺 {len(missing)} 天,這次補了 {fetched} 天")
    # 刪掉很舊的檔
    for p in STORE.glob("*/*.csv.gz"):
        try:
            if (today - date(int(p.name[:4]), int(p.name[4:6]), int(p.name[6:8]))).days > KEEP_FILE_DAYS:
                p.unlink()
        except ValueError:
            pass


def panel(today: date, cal, n=KEEP_DAYS):
    """回傳最近 n 個交易日的 (close, high, low, volume, names) 寬表,index=日期,columns=代號"""
    frames, d = [], today
    for _ in range(n):
        df = load_day(d)
        if df is not None:
            df = df.copy()
            df["date"] = pd.Timestamp(d)
            frames.append(df)
        d = cal.prev(d)
    if not frames:
        return None
    allf = pd.concat(frames).reset_index()
    names = allf.sort_values("date").groupby("code")["name"].last().to_dict()
    def wide(col):
        return allf.pivot_table(index="date", columns="code", values=col, aggfunc="last").sort_index()
    return {"close": wide("close"), "open": wide("open"), "high": wide("high"), "low": wide("low"),
            "volume": wide("volume"), "names": names}


# ======================================================================
# 共用:法人(代替主力)
# ======================================================================
def inst_sum(inst, code, ndays=5, idx=(0, 1)):
    """最近 ndays 天 外資+投信 買賣超(股);資料不足回傳 None"""
    days = sorted(inst)[-ndays:]
    if len(days) < ndays:
        return None
    return sum(sum(inst[k].get(code, [0, 0, 0])[i] for i in idx) for k in days)


# ======================================================================
# 開布林
# ======================================================================
def scan_bollinger(P, today: date, inst, ssf=()):
    out_open, out_wide = [], []
    if P is None:
        return out_open, out_wide
    c = P["close"]
    if len(c) < BB_N + 2 or c.index[-1].date() != today:
        return out_open, out_wide
    ma = c.rolling(BB_N).mean()
    sd = c.rolling(BB_N).std(ddof=0)
    up, lo = ma + BB_K * sd, ma - BB_K * sd
    bw = (up - lo) / ma
    vol = P["volume"]
    for code in c.columns:
        if code.startswith("00") or not code.isdigit():          # ETF、指數不算(小哥講的是個股)
            continue
        cl, u, l, m = c[code].iloc[-1], up[code].iloc[-1], lo[code].iloc[-1], ma[code].iloc[-1]
        u0, m0, bw0, bw1 = up[code].iloc[-2], ma[code].iloc[-2], bw[code].iloc[-2], bw[code].iloc[-1]
        if any(pd.isna(x) for x in (cl, u, l, m, u0, m0, bw0, bw1)) or m <= 0:
            continue
        main5 = inst_sum(inst, code, 5)
        if main5 is None:
            continue
        tilt = u / u0 - 1
        slope = m / m0 - 1
        low_today = P["low"][code].iloc[-1]
        v_lot = (vol[code].iloc[-1] or 0) / 1000
        base = {"code": code, "name": P["names"].get(code, ""), "close": round(float(cl), 2),
                "upper": round(float(u), 2), "lower": round(float(l), 2), "ma20": round(float(m), 2),
                "bw_prev": round(float(bw0) * 100, 2), "bw": round(float(bw1) * 100, 2),
                "tilt": round(tilt * 100, 2), "ma_slope": round(slope * 100, 2),
                "bull": bool(slope >= MA_SLOPE_BULL), "main5": round(main5 / 1000),
                "vol_lot": round(v_lot), "ssf": code in ssf}
        # (1) 帶寬窄 → 開布林:整理後帶寬 ≤5%,上軌翹 ≥1%,收盤站上上軌,主力(法人)買超
        if bw0 <= BW_NARROW and tilt >= UP_TILT and cl > u and main5 > 0:
            out_open.append({**base,
                             "entry": "明天開盤附近買進(開布林)",
                             "exit": "離開上軌(收盤跌回上軌內)可部分停利;跌破月線、主力轉賣、月線走平下彎就出場",
                             "stop": f"收盤跌破月線 {m:.2f} 出場(小哥:跌破月線就出場)"})
        # (2) 帶寬寬 → 主力買超,下軌是好買點
        elif bw1 >= BW_WIDE and main5 > 0 and not pd.isna(low_today) and low_today <= l:
            out_wide.append({**base,
                             "entry": f"寬通道、主力(法人)買超,今天碰到下軌 {l:.2f} → 下軌附近是買點",
                             "exit": f"上軌 {u:.2f} 附近、或主力轉賣超時賣出",
                             "stop": "跌破前低或主力轉賣就出場"})
    out_open.sort(key=lambda x: (-x["main5"] / max(x["vol_lot"], 1)))
    out_wide.sort(key=lambda x: (-x["main5"] / max(x["vol_lot"], 1)))
    return out_open, out_wide


# ======================================================================
# 上上下下
# ======================================================================
def scan_chip4(P, inst, chip_cache, ssf=()):
    pos, neg = [], []
    t_big = chip_cache.get("tdcc", {})
    t_small = chip_cache.get("tdcc_small", {})
    marg = chip_cache.get("margin", {})
    wk = sorted(t_big)
    wk_s = sorted(t_small)
    md = sorted(marg)
    idays = sorted(inst)
    if len(wk) < 2 or len(md) < 2 or len(idays) < 5 or P is None:
        return pos, neg, {"weeks": len(wk), "small_weeks": len(wk_s), "margin_days": len(md), "inst_days": len(idays)}
    vol20 = P["volume"].iloc[-20:].mean() / 1000
    for code in P["close"].columns:
        if code.startswith("00") or not code.isdigit():
            continue
        if not (code in ssf or (vol20.get(code, 0) or 0) >= CHIP_MIN_VOL):
            continue
        if code not in t_big[wk[-1]] or code not in t_big[wk[-2]]:
            continue
        big = t_big[wk[-1]][code] - t_big[wk[-2]][code]
        small = None
        if len(wk_s) >= 2 and code in t_small[wk_s[-1]] and code in t_small[wk_s[-2]]:
            small = t_small[wk_s[-1]][code] - t_small[wk_s[-2]][code]
        main = sum(sum(inst[k].get(code, [0, 0, 0])[:2]) for k in idays) / 1000
        m_have = [d for d in md if code in marg[d]]
        if len(m_have) < 2:
            continue
        mg = marg[m_have[-1]][code] - marg[m_have[0]][code]
        tag = ""
        if mg > 0 and ((small is not None and small < 0) or big > 0):
            tag = "主力融資"
        row = {"code": code, "name": P["names"].get(code, ""), "close": round(float(P["close"][code].iloc[-1]), 2),
               "big_chg": round(big, 2), "big": t_big[wk[-1]][code],
               "small_chg": None if small is None else round(small, 2),
               "main": round(main), "main_days": len(idays),
               "margin_chg": int(mg), "margin_days": len(m_have) - 1, "tag": tag, "ssf": code in ssf,
               "vol20": round(float(vol20.get(code, 0) or 0))}
        small_down = small is None or small < 0     # 散戶資料還在累積時先不看這項
        small_up = small is None or small > 0
        if big > 0 and main > 0 and small_down and (mg < 0 or tag):
            pos.append(row)
        elif big < 0 and main < 0 and small_up and mg > 0:
            neg.append(row)
    key = lambda x: -(abs(x["main"]) / max(x["vol20"], 1))
    pos.sort(key=key)
    neg.sort(key=key)
    return pos, neg, {"weeks": len(wk), "small_weeks": len(wk_s), "margin_days": len(md), "inst_days": len(idays),
                      "week_from": wk[-2], "week_to": wk[-1]}


# ======================================================================
# 0050 布林下緣爆量
# ======================================================================
def scan_0050(P, today: date, last_signal):
    if P is None or ETF_CODE not in P["close"].columns:
        return {"ok": False, "msg": "資料庫還沒有 0050 的資料(累積中)"}
    c = P["close"][ETF_CODE].dropna()
    v = P["volume"][ETF_CODE].dropna()
    if len(c) < BB_N + 1 or len(v) < BB_N + 1 or c.index[-1].date() != today:
        return {"ok": False, "msg": f"0050 歷史資料只有 {len(c)} 天,需要 {BB_N + 1} 天(累積中)"}
    ma = c.rolling(BB_N).mean().iloc[-1]
    sd = c.rolling(BB_N).std(ddof=0).iloc[-1]
    lower = ma - BB_K * sd
    vavg = v.iloc[-(BB_N + 1):-1].mean()
    vx = float(v.iloc[-1] / vavg) if vavg else 0
    close = float(c.iloc[-1])
    cool = None
    if last_signal:
        days = (today - date.fromisoformat(last_signal)).days
        if days < ETF_COOLDOWN_DAYS:
            cool = ETF_COOLDOWN_DAYS - days
    hit = close < lower and vx >= ETF_VOL_X
    return {"ok": True, "date": str(today), "close": round(close, 2), "lower": round(float(lower), 2),
            "ma20": round(float(ma), 2), "vol_x": round(vx, 2), "below": bool(close < lower),
            "signal": bool(hit and cool is None), "blocked_by_cooldown": bool(hit and cool is not None),
            "cooldown_left": cool, "last_signal": last_signal,
            "rule": f"收盤 < 布林下緣(20日,2σ) 且 成交量 ≥ 前20日均量 {ETF_VOL_X:g} 倍;上次訊號後 {ETF_COOLDOWN_DAYS} 天內不重複",
            "action": "明天 8:45 開盤買小型0050期貨(SRF),口數依你的加碼規則;長期持有、每月轉倉"}
