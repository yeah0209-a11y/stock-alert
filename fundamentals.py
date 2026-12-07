# -*- coding: utf-8 -*-
"""
基本面資料庫(只用官方免費資料,2026-12-07)
================================================
存在 data/fund/ :
  revenue/YYYYMM.csv   月營收(公開資訊觀測站 t21sc03,上市 sii + 上櫃 otc)
  q/YYYYQn.csv         季報彙總(公開資訊觀測站 t163sb04 損益、t163sb05 資產負債、t163sb20 現金流)
                       損益與現金流是「當年累計」數字,用的時候再算單季
  val/YYYYMM.csv       每月第一個交易日的本益比、殖利率、股價淨值比、股利(證交所 BWIBBU、櫃買 peQryDate)
  info.csv             公司產業別(證交所/櫃買 openapi)
單位:營收、財報是「千元」;股本也是千元。
"""
import io
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
FUND = ROOT / "data" / "fund"
UA = {"User-Agent": "Mozilla/5.0 (personal research)"}
MOPS = "https://mopsov.twse.com.tw"

REV_FROM = (2019, 1)        # 月營收從 2019/01 開始(612 淡季不淡要看 36 個月前)
Q_FROM = (2019, 1)          # 季報從 2019Q1 開始(722 要 12 季、605 要 4 年)


def _get(url, params=None, data=None, enc=None, tries=3, timeout=60):
    for i in range(tries):
        try:
            if data is not None:
                r = requests.post(url, data=data, headers=UA, timeout=timeout)
            else:
                r = requests.get(url, params=params, headers=UA, timeout=timeout)
            if enc:
                r.encoding = enc
            if r.status_code == 200 and len(r.text) > 200:
                return r
        except Exception as e:  # noqa: BLE001
            print(f"[重試 {i + 1}] {url} {type(e).__name__}")
        time.sleep(8 * (i + 1))
    return None


def _num(x):
    try:
        s = str(x).replace(",", "").strip()
        if s in ("", "--", "-", "nan", "None"):
            return None
        return float(s)
    except ValueError:
        return None


def _norm(c):
    if isinstance(c, tuple):
        c = c[-1]
    return re.sub(r"\s+", "", str(c))


# ======================================================================
# 月營收
# ======================================================================
def fetch_revenue(y, m):
    rows = []
    for mk in ("sii", "otc"):
        r = _get(f"{MOPS}/nas/t21/{mk}/t21sc03_{y - 1911}_{m}_0.html", enc="big5")
        if r is None:
            return None
        try:
            ts = pd.read_html(io.StringIO(r.text))
        except ValueError:
            return None
        for t in ts:
            if t.shape[1] < 10 or t.shape[0] < 1:
                continue
            cols = [_norm(c) for c in t.columns]
            if "當月營收" not in cols:
                continue
            for v in t.itertuples(index=False):
                code = str(v[0]).strip()
                if not re.fullmatch(r"\d{4}", code):
                    continue
                rows.append({"code": code, "name": str(v[1]).strip(), "rev": _num(v[2]), "rev_prev": _num(v[3]),
                             "rev_ly": _num(v[4]), "mom": _num(v[5]), "yoy": _num(v[6]),
                             "cum": _num(v[7]), "cum_ly": _num(v[8]), "cum_yoy": _num(v[9]), "market": mk})
        time.sleep(4)
    if len(rows) < 1000:
        return None
    return pd.DataFrame(rows).drop_duplicates("code")


def update_revenue(today: date, max_new=200, log=print):
    d = FUND / "revenue"
    d.mkdir(parents=True, exist_ok=True)
    y, m = REV_FROM
    got = 0
    while (y, m) < (today.year, today.month):
        p = d / f"{y}{m:02d}.csv"
        # 當月營收在下個月 10 日前公布;最近兩個月每天都重抓(公司會補報、更正)
        recent = (today.year * 12 + today.month) - (y * 12 + m) <= 2
        if (not p.exists() or recent) and got < max_new:
            df = fetch_revenue(y, m)
            if df is not None:
                df.to_csv(p, index=False)
                got += 1
            elif not recent:
                log(f"月營收 {y}/{m} 抓不到")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    log(f"月營收:更新 {got} 個月")


def load_revenue():
    frames = []
    for p in sorted((FUND / "revenue").glob("*.csv")):
        df = pd.read_csv(p, dtype={"code": str})
        df["ym"] = int(p.stem)
        frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


# ======================================================================
# 季報彙總
# ======================================================================
IS_KEYS = {"rev": ["營業收入", "收益合計", "淨收益"], "gp": ["營業毛利（毛損）淨額", "營業毛利（毛損）"],
           "op": ["營業利益（損失）"], "ni": ["本期淨利（淨損）", "本期稅後淨利（淨損）"],
           "ni_parent": ["淨利（淨損）歸屬於母公司業主", "淨利（損）歸屬於母公司業主"],
           "eps": ["基本每股盈餘（元）"]}
BS_KEYS = {"ca": ["流動資產"], "ta": ["資產總計", "資產總額"], "cl": ["流動負債"], "ncl": ["非流動負債"],
           "tl": ["負債總計", "負債總額"], "cap": ["股本"], "eq_parent": ["歸屬於母公司業主之權益合計"],
           "eq": ["權益總計", "權益總額"], "bvps": ["每股參考淨值"]}
CF_KEYS = {"ocf": ["營業活動之淨現金流入（流出）"], "cash": ["期末現金及約當現金餘額"]}


def _t163(kind, typek, y, s, keys):
    r = _get(f"{MOPS}/mops/web/ajax_{kind}", data={"encodeURIComponent": 1, "step": 1, "firstin": 1, "off": 1,
                                                    "isQuery": "Y", "TYPEK": typek, "year": str(y - 1911),
                                                    "season": f"{s:02d}"}, enc="utf-8", timeout=90)
    if r is None:
        return None
    try:
        ts = pd.read_html(io.StringIO(r.text))
    except ValueError:
        return {} if "查無" in r.text or "查詢無資料" in r.text else None
    out = {}
    for t in ts:
        cols = [_norm(c) for c in t.columns]
        if "公司代號" not in cols:
            continue
        idx = {k: next((cols.index(n) for n in names if n in cols), None) for k, names in keys.items()}
        for v in t.itertuples(index=False):
            code = str(v[cols.index("公司代號")]).strip()
            if not re.fullmatch(r"\d{4}", code):
                continue
            row = out.setdefault(code, {})
            for k, i in idx.items():
                if i is not None and row.get(k) is None:
                    row[k] = _num(v[i])
    return out


def fetch_quarter(y, s):
    merged = {}
    for kind, keys in (("t163sb04", IS_KEYS), ("t163sb05", BS_KEYS), ("t163sb20", CF_KEYS)):
        for typek in ("sii", "otc"):
            part = _t163(kind, typek, y, s, keys)
            if part is None:
                return None
            for c, row in part.items():
                merged.setdefault(c, {"market": typek}).update(row)
            time.sleep(5)
    if len(merged) < 1000:
        return None
    df = pd.DataFrame.from_dict(merged, orient="index")
    df.index.name = "code"
    return df.reset_index()


def q_deadline(y, s):
    """季報最晚公布日(之後才能用,避免偷看未來):Q1 5/15、Q2 8/14、Q3 11/14、Q4 隔年 3/31"""
    return {1: date(y, 5, 15), 2: date(y, 8, 14), 3: date(y, 11, 14), 4: date(y + 1, 3, 31)}[s]


def update_quarterly(today: date, max_new=40, log=print):
    d = FUND / "q"
    d.mkdir(parents=True, exist_ok=True)
    y, s = Q_FROM
    got = 0
    while True:
        dl = q_deadline(y, s)
        start = {1: date(y, 4, 1), 2: date(y, 7, 1), 3: date(y, 10, 1), 4: date(y + 1, 1, 1)}[s]
        if start > today:
            break
        p = d / f"{y}Q{s}.csv"
        # 申報期間內(季末到截止日後 10 天)每天重抓,公司陸續公布
        in_window = start <= today <= dl + timedelta(days=10)
        if (not p.exists() or in_window) and got < max_new:
            df = fetch_quarter(y, s)
            if df is not None:
                df.to_csv(p, index=False)
                got += 1
            elif not in_window:
                log(f"季報 {y}Q{s} 抓不到")
        s += 1
        if s > 4:
            y, s = y + 1, 1
    log(f"季報:更新 {got} 季")


def load_quarterly():
    """回傳長表:code, y, s, 累計值欄位…,以及單季值 *_q、可用日 avail"""
    frames = []
    for p in sorted((FUND / "q").glob("*.csv")):
        y, s = int(p.stem[:4]), int(p.stem[-1])
        df = pd.read_csv(p, dtype={"code": str})
        df["y"], df["s"] = y, s
        df["avail"] = pd.Timestamp(q_deadline(y, s) + timedelta(days=1))
        frames.append(df)
    if not frames:
        return pd.DataFrame()
    q = pd.concat(frames, ignore_index=True).sort_values(["code", "y", "s"])
    for k in ("rev", "gp", "op", "ni", "ni_parent", "eps", "ocf"):
        if k not in q.columns:
            q[k] = None
        prev = q.groupby(["code", "y"])[k].shift(1)
        q[k + "_q"] = q[k].where(q["s"] == 1, q[k] - prev)
    return q.reset_index(drop=True)


# ======================================================================
# 估值(每月一次快照)
# ======================================================================
TWSE_BWIBBU = "https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d"
TPEX_PE = "https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate"


def fetch_val(d: date):
    rows = []
    r = _get(TWSE_BWIBBU, params={"date": f"{d:%Y%m%d}", "selectType": "ALL", "response": "json"})
    js = r.json() if r is not None else {}
    if js.get("stat") != "OK":
        return None
    f = js["fields"]
    for v in js["data"]:
        x = dict(zip(f, v))
        close, yld = _num(x.get("收盤價")), _num(x.get("殖利率(%)"))
        rows.append({"code": str(x["證券代號"]).strip(), "pe": _num(x.get("本益比")), "pb": _num(x.get("股價淨值比")),
                     "yield": yld, "div": round(close * yld / 100, 4) if close and yld is not None else None,
                     "div_year": x.get("股利年度")})
    time.sleep(4)
    r = _get(TPEX_PE, params={"date": f"{d:%Y/%m/%d}", "response": "json"})
    js = r.json() if r is not None else {}
    for t in js.get("tables") or []:
        f = t.get("fields") or []
        for v in t.get("data") or []:
            x = dict(zip(f, v))
            rows.append({"code": str(x.get("股票代號", "")).strip(), "pe": _num(x.get("本益比")),
                         "pb": _num(x.get("股價淨值比")), "yield": _num(x.get("殖利率(%)")),
                         "div": _num(x.get("每股股利")), "div_year": x.get("股利年度")})
    df = pd.DataFrame(rows)
    df = df[df["code"].str.fullmatch(r"\d{4}")]
    return df if len(df) > 1000 else None


def update_val(today: date, cal, max_new=120, log=print):
    d = FUND / "val"
    d.mkdir(parents=True, exist_ok=True)
    y, m = REV_FROM
    got = 0
    while (y, m) <= (today.year, today.month):
        p = d / f"{y}{m:02d}.csv"
        first = date(y, m, 1)
        if first <= today and not p.exists() and got < max_new:
            # 月初幾天可能是假日(行事曆只有今年的假日)→ 往後試到抓到為止,最多 8 天
            for _ in range(8):
                if first > today:
                    break
                if first.weekday() < 5:
                    df = fetch_val(first)
                    if df is not None:
                        df.to_csv(p, index=False)
                        got += 1
                        break
                first += timedelta(days=1)
        m += 1
        if m > 12:
            y, m = y + 1, 1
    log(f"估值快照:更新 {got} 個月")


def fetch_val_today(today: date):
    """每天收盤後的本益比/殖利率(網站顯示今天的訊號用)"""
    return fetch_val(today)


# ======================================================================
# 公司資料(產業別)
# ======================================================================
def update_info(log=print):
    rows = []
    r = _get("https://openapi.twse.com.tw/v1/opendata/t187ap03_L")
    for x in (r.json() if r is not None else []):
        rows.append({"code": str(x.get("公司代號", "")).strip(), "industry": str(x.get("產業別", "")).strip(),
                     "found": x.get("成立日期"), "paid_cap": _num(x.get("實收資本額")), "market": "上市"})
    r = _get("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O")
    for x in (r.json() if r is not None else []):
        rows.append({"code": str(x.get("SecuritiesCompanyCode", "")).strip(),
                     "industry": str(x.get("SecuritiesIndustryCode", "")).strip(),
                     "found": x.get("DateOfIncorporation"), "paid_cap": _num(x.get("Paidin.Capital.NTDollars")),
                     "market": "上櫃"})
    df = pd.DataFrame(rows)
    if len(df) > 1000:
        FUND.mkdir(parents=True, exist_ok=True)
        df.to_csv(FUND / "info.csv", index=False)
        log(f"公司資料:{len(df)} 家")


def load_info():
    p = FUND / "info.csv"
    return pd.read_csv(p, dtype={"code": str, "industry": str}) if p.exists() else pd.DataFrame()
