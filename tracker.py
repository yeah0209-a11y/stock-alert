# -*- coding: utf-8 -*-
"""
訊號追蹤(2026-12-07,使用者要求:不用告訴系統我買了什麼,
系統自己記住每一個發出的進場訊號,符合出場條件時通知)
=====================================================================
存在 data/signal_book.json。每晚:
  1. 把今天新的進場訊號記下來(同一策略同一檔還在追蹤中就不重複記)
  2. 用隔天開盤價補上「進場價」
  3. 檢查每一筆的出場條件,符合就列入「出場提醒」並結束追蹤

各策略出場規則(都照原作者):
  處置股做法一(小哥):+10% 停利;收盤跌破月線;出關日 9:00 開盤賣
  處置股做法三(小哥):當沖,進場當天收盤前回補(不另外提醒)
  開布林(小哥):離開上軌可部分停利(提醒一次);跌破月線、主力(法人)轉賣、月線走平下彎 → 出場
  寬通道下軌買(小哥):碰到上軌賣;主力(法人)轉賣;跌破進場那天的低點停損
  菲比斯(書上):進場後第 N 個交易日收盤賣
"""
import json
import safejson
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "data" / "signal_book.json"
KEEP_CLOSED = 120


def load():
    if BOOK.exists():
        try:
            return json.loads(BOOK.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"open": [], "closed": []}


def save(book):
    book["closed"] = book["closed"][-KEEP_CLOSED:]
    BOOK.write_text(safejson.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")


def _key(x):
    return f"{x['strat']}|{x['code']}"


def add_signals(book, today: date, cal, data):
    """把今天的進場訊號加進追蹤清單"""
    have = {_key(x) for x in book["open"]}
    nxt = str(cal.next(today))
    new = []
    for s in data.get("signals", []):
        if s["side"] == "short" and s.get("daytrade"):
            strat = "處置做法三"
        elif s["strategy"] == "做法一":
            strat = "處置做法一"
        else:
            continue
        new.append({"strat": strat, "code": s["code"], "name": s["name"], "side": s["side"],
                    "instrument": s.get("instrument"), "release": s.get("release"),
                    "daytrade": bool(s.get("daytrade"))})
    for x in data.get("bb_open", []):
        new.append({"strat": "開布林", "code": x["code"], "name": x["name"], "side": "long"})
    for x in data.get("bb_wide", []):
        new.append({"strat": "寬通道下軌", "code": x["code"], "name": x["name"], "side": "long", "stop_low": None})
    for k, v in (data.get("fubis") or {}).items():
        if not v.get("pass"):
            continue
        for h in v.get("hits", []):
            if h.get("new"):
                new.append({"strat": f"菲比斯{k}", "code": h["code"], "name": h["name"], "side": "long",
                            "days": v["days"], "exit_day": h["exit"]})
    added = []
    for x in new:
        x.update({"signal_date": str(today), "entry_date": nxt, "entry_price": None})
        if _key(x) in have:
            continue
        if x.get("daytrade"):
            continue          # 當沖:進場訊號裡已寫「當天收盤前回補」,不用追蹤
        book["open"].append(x)
        have.add(_key(x))
        added.append(x)
    return added


def check_exits(book, today: date, cal, P, inst):
    """P = scanners.panel(...) 最近 45 天;回傳今天的出場提醒"""
    if P is None:
        return []
    C, H, L = P["close"], P["high"], P["low"]
    d = pd.Timestamp(today)
    if d not in C.index:
        return []
    alerts, still = [], []
    ma = C.rolling(20).mean()
    sd = C.rolling(20).std(ddof=0)
    up = ma + 2 * sd
    days5 = sorted(inst)[-5:]

    def main5(code):
        if len(days5) < 5:
            return None
        return sum(sum(inst[k].get(code, [0, 0, 0])[:2]) for k in days5)

    nxt = cal.next(today)
    for x in book["open"]:
        c = x["code"]
        if c not in C.columns or pd.isna(C.at[d, c]):
            still.append(x)
            continue
        # 補進場價(隔天開盤)
        if x.get("entry_price") is None and date.fromisoformat(x["entry_date"]) <= today:
            ed = pd.Timestamp(x["entry_date"])
            if ed in C.index:
                v = P["open"].at[ed, c] if "open" in P else None
                x["entry_price"] = round(float(v) if v is not None and v > 0 else float(C.at[ed, c]), 2)
                if x["strat"] == "寬通道下軌":
                    x["stop_low"] = round(float(L.at[pd.Timestamp(x["signal_date"]), c]), 2) if pd.Timestamp(x["signal_date"]) in L.index else None
        if date.fromisoformat(x["entry_date"]) > today:
            still.append(x)
            continue
        cl, hi, m20 = float(C.at[d, c]), float(H.at[d, c]), float(ma.at[d, c])
        ent = x.get("entry_price")
        reason, when = None, "明天開盤賣出"
        s = x["strat"]
        if s == "處置做法一":
            rel = date.fromisoformat(x["release"]) if x.get("release") else None
            if ent and hi >= ent * 1.10:
                reason, when = f"盤中最高 {hi:g} 已達 +10% 停利價 {ent * 1.10:.2f}", "若有掛 +10% 限價單應已成交;沒掛的明天開盤賣"
            elif cl < m20:
                reason = f"收盤 {cl:g} 跌破月線 {m20:.2f}"
            elif rel and nxt >= rel:
                reason, when = f"{rel:%m/%d} 出關", f"{rel:%m/%d} 出關日 9:00~9:05 開盤賣出"
        elif s == "開布林":
            m0 = float(ma.iloc[-2][c]) if len(ma) > 1 else m20
            m5 = main5(c)
            if cl < m20:
                reason = f"收盤 {cl:g} 跌破月線 {m20:.2f}"
            elif m5 is not None and m5 < 0:
                reason = f"主力(外資+投信)5 日轉賣超 {round(m5 / 1000):,} 張"
            elif m20 <= m0:
                reason = "月線走平或下彎"
            elif not x.get("partial_sent") and cl < float(up.at[d, c]):
                alerts.append({**x, "reason": f"收盤 {cl:g} 跌回上軌 {float(up.at[d, c]):.2f} 內(離開上軌)",
                               "when": "可先賣一部分停利,其餘繼續抱(跌破月線或主力轉賣再全部出場)",
                               "partial": True, "close": cl,
                               "pnl": round((cl / ent - 1) * 100, 2) if ent else None})
                x["partial_sent"] = True
        elif s == "寬通道下軌":
            m5 = main5(c)
            u = float(up.at[d, c])
            if hi >= u:
                reason, when = f"盤中最高 {hi:g} 碰到上軌 {u:.2f}", "上軌附近賣出(明天開盤或掛上軌價)"
            elif m5 is not None and m5 < 0:
                reason = f"主力(外資+投信)5 日轉賣超 {round(m5 / 1000):,} 張"
            elif x.get("stop_low") and cl < x["stop_low"]:
                reason = f"收盤 {cl:g} 跌破進場前低 {x['stop_low']}"
        elif s.startswith("菲比斯"):
            ex = date.fromisoformat(x["exit_day"])
            if nxt >= ex:
                reason, when = f"持有滿 {x.get('days', 60)} 個交易日(書上規則)", f"{ex:%m/%d} 收盤前賣出"
        if reason:
            a = {**x, "reason": reason, "when": when, "close": cl, "exit_date": str(today),
                 "pnl": round((cl / ent - 1) * 100, 2) if ent else None}
            alerts.append(a)
            book["closed"].append(a)
        else:
            x["last_close"] = cl
            x["pnl"] = round((cl / ent - 1) * 100, 2) if ent else None
            still.append(x)
    book["open"] = still
    return alerts
