# -*- coding: utf-8 -*-
"""
菲比斯《菲式思考》第 5 章:XQ 內建策略(官方免費資料可做的 14 個)
=======================================================================
條件照書上原文(見 Project 文件《菲比斯_菲式思考第5章_XQ策略條件原文》);
書上沒寫清楚、要靠解讀的地方,寫在每個策略的 note 欄位,網站上會顯示。

共同規則(書上):訊號出現 → 進場,持有 N 個交易日出場(大多 60 天),不設停損停利。
我們的回測:訊號隔天開盤買、第 N 個交易日收盤賣;同一檔股票持有中不重複進場;
扣國泰 2.8 折手續費(買賣各 0.1425%×0.28)+ 證交稅 0.3%。
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd

import fundamentals as FD
import scanners as SC

FEE = 0.001425 * 0.28
TAX = 0.003

STRATS = {
    "105": {"name": "營收動能高於同業平均", "days": 60, "book": "1951 筆 / 勝率 54.13% / 平均 +3.18%(優化版)",
            "rule": "近三月營收年增率 > 同產業平均;月營收年增率 > 20%;月增率 > 20%;收盤價 < 100;連續兩季 EPS 成長",
            "note": "「近三月年增率合計」用三個月營收加總的年增率;同產業用證交所/櫃買產業別;EPS 成長用單季比上一季"},
    "118": {"name": "低價小股本營收創新高", "days": 60, "book": "1448 筆 / 57.73% / +3.07%(優化版)",
            "rule": "收盤價 < 20;股本 < 20 億;月營收創 36 個月新高;成交量 > 20 日均量 2.5 倍", "note": ""},
    "318": {"name": "創百日新高距低點不遠", "days": 60, "book": "5165 筆 / 56.19% / +0.10%",
            "rule": "收盤創 100 日新高,且 100 日內最高收盤 ≤ 最低收盤 × 1.14",
            "note": "依書上 XQ 程式碼解讀(p.271)"},
    "322": {"name": "漲勢落後同業", "days": 60, "book": "2011 筆 / 57.38% / +0.24%(優化版)",
            "rule": "同業股價指標 20 日趨勢上升;同業 5 日漲幅 > 5%;收盤價 < 近 5 日平均;收盤價 < 70;股本 < 20 億",
            "note": "同業股價指標 = 同產業股票等權平均(XQ 指標我們拿不到,自己算);20 日趨勢上升 = 指標高於 20 天前"},
    "333": {"name": "長時間未破底後創新高(+出量)", "days": 60, "book": "285 筆 / 62.11% / +5.59%(加出量)",
            "rule": "前 90 日盤整區間漲幅 ≤ 25% 且今天收盤突破區間最高;股本 < 40 億;ROE > 25% 或 連續三年現金股利 > 2 元;成交量 > 20 日均量 2.5 倍",
            "note": "「未破底區間 90、盤整區間漲幅上限 25」解讀為前 90 個交易日高低差 ≤ 25%;「出量」依 p.277~278 推定為量 > 20 日均量 2.5 倍;ROE 用近四季淨利 ÷ 權益"},
    "612": {"name": "淡季不淡", "days": 60, "book": "502 筆 / 57.17% / +1.14%(優化版)",
            "rule": "12、24、36 個月前同月的月增率都 < −5%,本月月增率 > 0;連續五日外資買超 > 0;收盤價 < 70", "note": ""},
    "617": {"name": "可能恢復信用交易", "days": 30, "book": "289 筆 / 53.98%(優化版,30 天期)",
            "rule": "每股淨值 9~10 元;營益率 > 0;月營收月增率 > 5%;近三月月增率平均 > 5%", "note": ""},
    "706": {"name": "PEG < 1", "days": 60, "book": "35066 筆 / 54.02% / +0.02%",
            "rule": "本益比 ÷ 稅後淨利成長率 < 1(兩者都 > 0)",
            "note": "本益比 = 收盤 ÷ 近四季 EPS;稅後淨利成長率 = 最新一季淨利比去年同季"},
    "712": {"name": "皮式價值型成長股", "days": 60, "book": "7989 筆 / 57.03% / +0.15%",
            "rule": "8 項符合 7 項以上:ROA>0、連兩季 ROA 成長、營業現金流>0、長期負債<前兩季平均、流動比率>前兩季平均、毛利率>前兩季平均、資產週轉率>前兩季平均、營業現金流>淨利",
            "note": "長期負債用非流動負債;「近兩季平均」用前兩季;單季數字"},
    "715": {"name": "盈餘加速成長", "days": 60, "book": "2452 筆 / 55.46% / +2.00%(優化版)",
            "rule": "連續兩個月營收年增率 > 1%;連續三季營業利益成長;收盤價 < 70;股本 < 20 億",
            "note": "營業利益成長用單季比上一季"},
    "718": {"name": "現金快速累積中", "days": 60, "book": "368 筆 / 54.08% / +3.37%(優化版)",
            "rule": "連續四季現金及約當現金增加 5% 以上;月營收月增率 > 20%;連續兩季 EPS 成長", "note": ""},
    "722": {"name": "表現突出的成長股", "days": 60, "book": "1654 筆 / 54.59% / +0.29%",
            "rule": "累計營收年增率 > 0;近 4 季、近 12 季 EPS 成長 > 0;殖利率 > 3%;市值前 750;成交量前 750;Beta 最低 400;當日漲幅前 400",
            "note": "EPS 平均成長用最新單季 EPS 比 4 季前 / 12 季前;Beta 用 250 日對加權指數"},
    "805": {"name": "本業由虧轉盈且持續好轉", "days": 60, "book": "960 筆 / 55.10% / +2.07%",
            "rule": "營益率:前兩季 < 0、上季 > 0、本季 > 上季;本月與上月營收月增率都 > 0", "note": "依書上 XQ 程式碼(p.316)"},
    "807": {"name": "低價股營收創新高", "days": 60, "book": "2797 筆 / 57.45% / +1.37%(優化版)",
            "rule": "月營收年增率 > 20%;收盤價 < 20;連續兩季 EPS 成長", "note": ""},
}


# ======================================================================
# 資料準備
# ======================================================================
def load_prices(cal, end: date, start: date = date(2021, 12, 1)):
    frames, d = [], end
    while d >= start:
        df = SC.load_day(d)
        if df is not None:
            df = df.copy()
            df["date"] = pd.Timestamp(d)
            frames.append(df)
        d -= timedelta(days=1)
    allf = pd.concat(frames).reset_index()
    out = {k: allf.pivot_table(index="date", columns="code", values=k, aggfunc="last").sort_index()
           for k in ("open", "high", "low", "close", "volume")}
    out["names"] = allf.sort_values("date").groupby("code")["name"].last().to_dict()
    return out


def rev_ym_for(d):
    """d 這天能用到的最新月營收月份(每月 10 日前公布 → 11 日起可用)"""
    y, m = d.year, d.month - (1 if d.day >= 11 else 2)
    while m <= 0:
        y, m = y - 1, m + 12
    return y * 100 + m


def build_features(P, inst):
    dates = P["close"].index
    codes = [c for c in P["close"].columns if c.isdigit() and not c.startswith("00")]
    C, O, V = P["close"][codes], P["open"][codes], P["volume"][codes]
    F = {"close": C, "open": O}

    # ---------- 月營收(月 × 股)----------
    R = FD.load_revenue()
    piv = {k: R.pivot_table(index="ym", columns="code", values=k, aggfunc="last").reindex(columns=codes)
           for k in ("rev", "rev_ly", "mom", "yoy", "cum_yoy")}
    yms = sorted(piv["rev"].index)
    rev = piv["rev"]
    mf = {
        "yoy": piv["yoy"], "mom": piv["mom"], "cum_yoy": piv["cum_yoy"],
        "yoy_prev": piv["yoy"].shift(1), "mom_prev": piv["mom"].shift(1),
        "mom3avg": piv["mom"].rolling(3).mean(),
        "rev_hi12": rev >= rev.rolling(12, min_periods=12).max(),
        "rev_hi36": rev >= rev.rolling(36, min_periods=36).max(),
        "yoy3": rev.rolling(3).sum() / piv["rev_ly"].rolling(3).sum() - 1,
        "mom_12": piv["mom"].shift(12), "mom_24": piv["mom"].shift(24), "mom_36": piv["mom"].shift(36),
    }
    ym_daily = [rev_ym_for(d.date()) for d in dates]

    def m2d(df):
        x = df.reindex(ym_daily)
        x.index = dates
        return x
    for k, v in mf.items():
        F["r_" + k] = m2d(v.astype(float))

    # ---------- 季報(季 × 股)----------
    Q = FD.load_quarterly()
    Q["qi"] = Q["y"] * 4 + Q["s"] - 1
    qis = sorted(Q["qi"].unique())

    def qp(k):
        if k not in Q.columns:
            return pd.DataFrame(np.nan, index=qis, columns=codes)
        x = Q.pivot_table(index="qi", columns="code", values=k, aggfunc="last", dropna=False)
        return x.reindex(index=qis, columns=codes).astype(float)
    eps_q, op_q, rev_q, ni_q = qp("eps_q"), qp("op_q"), qp("rev_q"), qp("ni_q")
    gp_q, ocf_q = qp("gp_q"), qp("ocf_q")
    cash, ta, ca, cl, ncl, cap = qp("cash"), qp("ta"), qp("ca"), qp("cl"), qp("ncl"), qp("cap")
    eq = qp("eq_parent").fillna(qp("eq"))
    bvps = qp("bvps")
    opm = op_q / rev_q
    roa = ni_q / ((ta + ta.shift(1)) / 2)
    cr, gm, turn = ca / cl, gp_q / rev_q, rev_q / ta
    avg2 = lambda x: (x.shift(1) + x.shift(2)) / 2
    pit = sum([(roa > 0), (roa > roa.shift(1)) & (roa.shift(1) > roa.shift(2)), (ocf_q > 0), (ncl < avg2(ncl)),
               (cr > avg2(cr)), (gm > avg2(gm)), (turn > avg2(turn)), (ocf_q > ni_q)])
    qf = {
        "eps2up": (eps_q > eps_q.shift(1)) & (eps_q.shift(1) > eps_q.shift(2)),
        "op3up": (op_q > op_q.shift(1)) & (op_q.shift(1) > op_q.shift(2)) & (op_q.shift(2) > op_q.shift(3)),
        "cash4up": ((cash >= cash.shift(1) * 1.05) & (cash.shift(1) >= cash.shift(2) * 1.05)
                    & (cash.shift(2) >= cash.shift(3) * 1.05) & (cash.shift(3) >= cash.shift(4) * 1.05)),
        "turnaround": (opm.shift(2) < 0) & (opm.shift(1) > 0) & (opm > opm.shift(1)),
        "opm": opm, "bvps": bvps, "cap": cap, "pit": pit,
        "eps4": eps_q.rolling(4, min_periods=4).sum(),
        "ni_yoy": (ni_q / ni_q.shift(4) - 1).where(ni_q.shift(4) > 0) * 100,
        "eps_g4": eps_q > eps_q.shift(4), "eps_g12": eps_q > eps_q.shift(12),
        "roe4": ni_q.rolling(4, min_periods=4).sum() / eq,
    }
    # 每天能用到的最新一季:季報截止日 +1 天之後
    qavail = Q.groupby("qi")["avail"].first().sort_index()
    q_daily = [qavail[qavail <= d].index.max() if (qavail <= d).any() else np.nan for d in dates]

    def q2d(df):
        x = df.reindex(q_daily)
        x.index = dates
        return x
    for k, v in qf.items():
        F["q_" + k] = q2d(v.astype(float))
    F["cap"] = F["q_cap"]          # 股本(千元)

    # ---------- 估值快照(殖利率、股利)----------
    vals = []
    for p in sorted((FD.FUND / "val").glob("*.csv")):
        df = pd.read_csv(p, dtype={"code": str})
        df["ym"] = int(p.stem)
        vals.append(df)
    if vals:
        Vv = pd.concat(vals)
        div = Vv.pivot_table(index="ym", columns="code", values="div", aggfunc="last").reindex(columns=codes)
        vm = [d.year * 100 + d.month for d in dates]
        dv = div.reindex(vm)
        dv.index = dates
        F["yield"] = dv / C * 100
        # 連續三年現金股利 > 2 元:各股利年度取一個值
        dy = Vv.dropna(subset=["div_year"]).copy()
        dy["div_year"] = pd.to_numeric(dy["div_year"], errors="coerce")
        byyear = dy.groupby(["code", "div_year"])["div"].max().unstack()
        F["_div_by_year"] = byyear
    # ---------- 技術面 ----------
    F["vol_x20"] = V / V.rolling(20).mean().shift(1)
    F["ma5"] = C.rolling(5).mean()
    F["hi100"] = C.rolling(100).max()
    F["lo100"] = C.rolling(100).min()
    F["hi90_prev"] = C.rolling(90).max().shift(1)
    F["lo90_prev"] = C.rolling(90).min().shift(1)
    F["ret1"] = C / C.shift(1) - 1
    # Beta(250 日)
    if "IX0001" in P["close"].columns:
        mk = P["close"]["IX0001"].pct_change()
        r = C.pct_change()
        cov = r.rolling(250, min_periods=200).cov(mk)
        F["beta"] = cov.div(mk.rolling(250, min_periods=200).var(), axis=0)
    # 產業指數(等權)
    info = FD.load_info()
    ind = info.set_index("code")["industry"].reindex(codes) if len(info) else pd.Series(index=codes, dtype=object)
    F["industry"] = ind
    r = C.pct_change().clip(-0.11, 0.11)
    idx = {}
    for g, cs in ind.dropna().groupby(ind.dropna()).groups.items():
        idx[g] = (1 + r[list(cs)].mean(axis=1).fillna(0)).cumprod()
    ind_up20 = pd.DataFrame(index=dates, columns=codes, dtype=float)
    ind_5d = pd.DataFrame(index=dates, columns=codes, dtype=float)
    for g, cs in ind.dropna().groupby(ind.dropna()).groups.items():
        s = idx[g]
        up = (s > s.shift(20)).astype(float)
        g5 = s / s.shift(5) - 1
        for c in cs:
            ind_up20[c] = up
            ind_5d[c] = g5
    F["ind_up20"], F["ind_5d"] = ind_up20, ind_5d
    # 產業三個月營收年增率平均
    y3 = F["r_yoy3"]
    ind_y3 = pd.DataFrame(index=dates, columns=codes, dtype=float)
    for g, cs in ind.dropna().groupby(ind.dropna()).groups.items():
        ind_y3[list(cs)] = np.repeat(y3[list(cs)].mean(axis=1).values[:, None], len(cs), axis=1)
    F["ind_yoy3"] = ind_y3
    # 外資連續五日買超
    if inst:
        fi = pd.DataFrame({pd.Timestamp(k): {c: v[0] for c, v in d.items()} for k, d in inst.items()}).T
        fi = fi.reindex(index=dates, columns=codes)
        F["fi5pos"] = (fi > 0).astype(float).rolling(5).sum() == 5
    F["mktcap_rank"] = (C * F["cap"]).rank(axis=1, ascending=False)
    F["vol_rank"] = V.rank(axis=1, ascending=False)
    F["ret_rank"] = F["ret1"].rank(axis=1, ascending=False)
    if "beta" in F:
        F["beta_rank"] = F["beta"].rank(axis=1, ascending=True)
    return F


def three_year_div(F, codes, d):
    by = F.get("_div_by_year")
    if by is None or len(by.columns) < 3:
        return pd.Series(False, index=codes)
    ys = [c for c in by.columns if c <= d.year - 1912][-3:]       # 民國年
    if len(ys) < 3:
        return pd.Series(False, index=codes)
    return (by[ys] > 2).all(axis=1).reindex(codes).fillna(False)


# ======================================================================
# 各策略的條件(回傳 日期 × 股票 的 True/False)
# ======================================================================
def conditions(F):
    C = F["close"]
    g = lambda k: F.get(k, pd.DataFrame(np.nan, index=C.index, columns=C.columns))
    cap = g("cap")
    out = {}
    out["105"] = (g("r_yoy3") > g("ind_yoy3")) & (g("r_yoy") > 20) & (g("r_mom") > 20) & (C < 100) & (g("q_eps2up") == 1)
    out["118"] = (C < 20) & (cap < 2_000_000) & (g("r_rev_hi36") == 1) & (g("vol_x20") > 2.5)
    out["318"] = (C >= g("hi100")) & (g("hi100") <= g("lo100") * 1.14)
    out["322"] = (g("ind_up20") == 1) & (g("ind_5d") > 0.05) & (C < g("ma5")) & (C < 70) & (cap < 2_000_000)
    base333 = (g("hi90_prev") <= g("lo90_prev") * 1.25) & (C > g("hi90_prev")) & (cap < 4_000_000) & (g("vol_x20") > 2.5)
    out["333"] = base333          # ROE / 股利條件在 apply 時另外處理(股利要逐年判斷)
    out["612"] = ((g("r_mom_12") < -5) & (g("r_mom_24") < -5) & (g("r_mom_36") < -5) & (g("r_mom") > 0)
                  & (g("fi5pos") == 1) & (C < 70))
    out["617"] = (g("q_bvps") >= 9) & (g("q_bvps") < 10) & (g("q_opm") > 0) & (g("r_mom") > 5) & (g("r_mom3avg") > 5)
    pe = C / g("q_eps4")
    out["706"] = (pe > 0) & (g("q_ni_yoy") > 0) & (pe / g("q_ni_yoy") < 1)
    out["712"] = g("q_pit") >= 7
    out["715"] = (g("r_yoy") > 1) & (g("r_yoy_prev") > 1) & (g("q_op3up") == 1) & (C < 70) & (cap < 2_000_000)
    out["718"] = (g("q_cash4up") == 1) & (g("r_mom") > 20) & (g("q_eps2up") == 1)
    out["722"] = ((g("r_cum_yoy") > 0) & (g("q_eps_g4") == 1) & (g("q_eps_g12") == 1) & (g("yield") > 3)
                  & (g("mktcap_rank") <= 750) & (g("vol_rank") <= 750) & (g("beta_rank") <= 400) & (g("ret_rank") <= 400))
    out["805"] = (g("q_turnaround") == 1) & (g("r_mom") > 0) & (g("r_mom_prev") > 0)
    out["807"] = (g("r_yoy") > 20) & (C < 20) & (g("q_eps2up") == 1)
    return {k: v.fillna(False).astype(bool) for k, v in out.items()}


def fix_333(F, sig):
    """333 的「ROE > 25% 或 連續三年現金股利 > 2 元」"""
    roe_ok = F["q_roe4"] > 0.25
    s = sig & roe_ok
    for d in sig.index[sig.any(axis=1)]:
        dv = three_year_div(F, sig.columns, d.date())
        s.loc[d] = s.loc[d] | (sig.loc[d] & dv)
    return s


# ======================================================================
# 回測
# ======================================================================
def backtest(sig, F, days, start, end):
    C, O = F["close"], F["open"]
    idx = C.index
    pos = {c: -1 for c in sig.columns}        # 持有到哪一天(index)
    trades = []
    sig = sig.loc[(idx >= pd.Timestamp(start)) & (idx <= pd.Timestamp(end))]
    for d in sig.index[sig.any(axis=1)]:
        i = idx.get_loc(d)
        if i + days >= len(idx):
            break
        for c in sig.columns[sig.loc[d].values]:
            if i <= pos[c]:
                continue
            ein, eout = idx[i + 1], idx[i + days]
            buy, sell = O.at[ein, c], C.at[eout, c]
            if not (buy > 0 and sell > 0):
                continue
            r = sell * (1 - FEE - TAX) / (buy * (1 + FEE)) - 1
            trades.append({"code": c, "signal": d.date(), "entry": ein.date(), "exit": eout.date(), "ret": r})
            pos[c] = i + days
    return pd.DataFrame(trades)


def summarize(t):
    if t is None or len(t) == 0:
        return {"n": 0}
    return {"n": int(len(t)), "win": round(float((t["ret"] > 0).mean() * 100), 1),
            "avg": round(float(t["ret"].mean() * 100), 2), "median": round(float(t["ret"].median() * 100), 2),
            "worst": round(float(t["ret"].min() * 100), 1), "best": round(float(t["ret"].max() * 100), 1)}


def passes(s):
    """上 LINE 的門檻(2023 以後):至少 30 筆、勝率 ≥ 50%、扣成本後平均報酬 > 0"""
    return s.get("n", 0) >= 30 and s.get("win", 0) >= 50 and s.get("avg", -1) > 0


# ======================================================================
# 每晚:今天的訊號
# ======================================================================
def today_hits(F, sigs, today, cal, P):
    d = pd.Timestamp(today)
    out = {}
    for k, sig in sigs.items():
        if d not in sig.index:
            out[k] = []
            continue
        codes = sig.columns[sig.loc[d].values]
        i = sig.index.get_loc(d)
        prev = sig.iloc[i - 1] if i > 0 else None
        rows = []
        exit_day = today
        for _ in range(STRATS[k]["days"]):
            exit_day = cal.next(exit_day)
        for c in codes:
            cl = F["close"].at[d, c]
            if pd.isna(cl):          # 今天沒成交(暫停交易等)→ 不列
                continue
            rows.append({"code": c, "name": P["names"].get(c, ""), "close": round(float(cl), 2),
                         "entry": str(cal.next(today)), "exit": str(exit_day),
                         "new": bool(prev is None or not prev.get(c, False))})
        rows.sort(key=lambda x: (not x["new"], x["code"]))
        out[k] = rows
    return out
