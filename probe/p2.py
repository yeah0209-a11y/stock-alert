import requests, json
UA={"User-Agent":"Mozilla/5.0"}
def t(name,u,p=None,n=700):
    print("=====",name)
    try:
        r=requests.get(u,params=p,headers=UA,timeout=40); print(r.status_code,len(r.text)); print(r.text[:n])
    except Exception as e: print("FAIL",e)
t("openapi notice","https://openapi.twse.com.tw/v1/announcement/notice")
t("openapi notetrans","https://openapi.twse.com.tw/v1/announcement/notetrans",n=300)
t("rwd notice","https://www.twse.com.tw/rwd/zh/announcement/notice",{"querytype":"1","stockNo":"","selectType":"","startDate":"20261207","endDate":"20261207","sortKind":"STKNO","response":"json"},n=1200)
t("tpex attention www","https://www.tpex.org.tw/www/zh-tw/bulletin/attention",{"date":"2026/12/07","response":"json"},n=1200)
t("tpex openapi attention","https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information",n=800)
t("tpex openapi notice2","https://www.tpex.org.tw/openapi/v1/tpex_trading_attention_information",n=800)
