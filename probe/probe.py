# 試抓官方免費資料來源,印出格式(只測試用)
import requests, io, json, time
import pandas as pd
UA = {"User-Agent": "Mozilla/5.0"}
def show(name, fn):
    print("=" * 20, name)
    try:
        fn()
    except Exception as e:
        print("FAIL", type(e).__name__, str(e)[:300])
    time.sleep(3)

def rev(host, mk, y, m):
    def f():
        u = f"https://{host}/nas/t21/{mk}/t21sc03_{y}_{m}_0.html"
        r = requests.get(u, headers=UA, timeout=40); r.encoding = "big5"
        print(u, r.status_code, len(r.text))
        ts = pd.read_html(io.StringIO(r.text))
        big = [t for t in ts if t.shape[0] > 5 and t.shape[1] >= 10]
        print("tables", len(ts), "big", len(big)); print(big[0].head(3).to_string()[:1500] if big else r.text[:500])
    return f
for host in ("mopsov.twse.com.tw", "mops.twse.com.tw"):
    show(f"月營收 {host} sii 113/10", rev(host, "sii", 113, 10))
show("月營收 otc 112/1", rev("mopsov.twse.com.tw", "otc", 112, 1))

def t163(kind, typek, y, s, host="mopsov.twse.com.tw"):
    def f():
        u = f"https://{host}/mops/web/ajax_{kind}"
        d = {"encodeURIComponent": 1, "step": 1, "firstin": 1, "off": 1, "isQuery": "Y", "TYPEK": typek, "year": str(y), "season": f"{s:02d}"}
        r = requests.post(u, data=d, headers=UA, timeout=60); r.encoding = "utf-8"
        print(u, r.status_code, len(r.text))
        ts = pd.read_html(io.StringIO(r.text))
        print("tables", len(ts), [t.shape for t in ts][:8])
        t = max(ts, key=lambda x: x.shape[0]); print(list(t.columns)[:25]); print(t.head(2).to_string()[:1200])
    return f
for k in ("t163sb04", "t163sb05", "t163sb20", "t163sb06"):
    show(f"季報彙總 {k} sii 113Q2", t163(k, "sii", 113, 2))
show("季報彙總 t163sb04 otc 112Q4", t163("t163sb04", "otc", 112, 4))

def js(u, params=None, n=600):
    def f():
        r = requests.get(u, params=params, headers=UA, timeout=40)
        print(u, r.status_code); t = r.text; print(t[:n])
    return f
show("本益比 上市", js("https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d", {"date": "20231201", "selectType": "ALL", "response": "json"}))
show("本益比 上櫃", js("https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate", {"date": "2023/12/01", "response": "json"}))
show("公司基本資料 上市", js("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", n=900))
show("公司基本資料 上櫃", js("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", n=900))
show("除權息結果 上市", js("https://www.twse.com.tw/rwd/zh/exRight/TWT49U", {"startDate": "20230101", "endDate": "20231231", "response": "json"}))
show("融券最後回補 上市 BFI84U?", js("https://www.twse.com.tw/rwd/zh/marginTrading/TWT85U", {"response": "json"}))
show("法說會 openapi", js("https://openapi.twse.com.tw/v1/opendata/t187ap46_L_6", n=400))
show("董監持股 openapi", js("https://openapi.twse.com.tw/v1/opendata/t187ap11_L", n=600))
show("MI_INDEX 2023-01-03", js("https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX", {"date": "20230103", "type": "ALLBUT0999", "response": "json"}, n=200))
show("TPEx dailyQuotes 2023/01/03", js("https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes", {"date": "2023/01/03", "id": "", "response": "json"}, n=300))
