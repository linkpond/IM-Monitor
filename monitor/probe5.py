"""접근 시험(시험 대기 지표, 2026-12-11, Stock Trading Plan S0 요청): 전체 이력을 한 번 받아 결과 폴더에 둔다.
지표 DB에는 기록하지 않는다(시험 통과·사용처 확정 뒤 운영 전환 때 따로 적재).

- FRED VIXCLS(VIX), VXVCLS(VIX3M) 일간 전체 → out/probe5/fred_<id>.csv
- 상장 BDC 월말 종가(Yahoo 월봉, 분할 미조정 close) → out/probe5/bdc_price.csv
- 상장 BDC 주당 순자산(SEC XBRL us-gaap NetAssetValuePerShare, 공시일 filed 포함) → out/probe5/bdc_nav.csv
- 레버리지론 ETF BKLN 월말 종가 → bdc_price.csv에 같이(티커 BKLN)
요약 out/probe5/latest.json
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import time
import urllib.request

UA = {"User-Agent": "linkpond research linkpond@users.noreply.github.com", "Accept-Encoding": "identity", "Host": ""}
OUT = "out/probe5"
BDC = ["ARCC", "MAIN", "FSK", "PSEC", "GBDC", "OBDC", "BXSL", "HTGC", "TSLX", "OCSL", "GAIN", "PFLT", "SLRC", "BBDC", "CGBD", "NMFC"]
ETF = ["BKLN", "BIZD"]


def get(url: str, headers=None, timeout: int = 60) -> str:
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode()


def fred(sid: str) -> dict:
    txt = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd=1990-01-01")
    rows = list(csv.reader(io.StringIO(txt)))
    with open(f"{OUT}/fred_{sid}.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)
    vals = [r for r in rows[1:] if len(r) > 1 and r[1] not in ("", ".")]
    return {"rows": len(vals), "first": vals[0][0] if vals else None, "last": vals[-1] if vals else None}


def yahoo_monthly(t: str) -> list[list]:
    end = int(time.time())
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?period1=0&period2={end}&interval=1mo&includeAdjustedClose=true"
    j = json.loads(get(u, headers={"User-Agent": "Mozilla/5.0"}))
    r = j["chart"]["result"][0]
    ts = r.get("timestamp") or []
    q = r["indicators"]["quote"][0]
    adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or [None] * len(ts)
    out = []
    for i, s in enumerate(ts):
        c = q["close"][i]
        if c is None:
            continue
        d = dt.datetime.utcfromtimestamp(s).date()
        out.append([t, d.isoformat(), round(c, 4), None if adj[i] is None else round(adj[i], 4)])
    return out


def sec_nav(tickers: list[str]) -> tuple[list[list], dict]:
    m = json.loads(get("https://www.sec.gov/files/company_tickers.json"))
    cik = {v["ticker"]: int(v["cik_str"]) for v in m.values()}
    rows, info = [], {}
    for t in tickers:
        if t not in cik:
            info[t] = "CIK 없음"
            continue
        u = f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik[t]:010d}/us-gaap/NetAssetValuePerShare.json"
        try:
            j = json.loads(get(u))
        except Exception as e:  # noqa: BLE001
            info[t] = f"오류 {str(e)[:80]}"
            time.sleep(0.3)
            continue
        n = 0
        for unit, facts in j.get("units", {}).items():
            for f in facts:
                if f.get("form") not in ("10-Q", "10-K", "10-Q/A", "10-K/A"):
                    continue
                rows.append([t, f.get("end"), f.get("val"), f.get("filed"), f.get("form"), f.get("fy"), f.get("fp"), unit])
                n += 1
        info[t] = n
        time.sleep(0.3)
    return rows, info


def nav_only() -> int:
    s = json.load(open(f"{OUT}/latest.json")) if os.path.exists(f"{OUT}/latest.json") else {}
    tries = {}
    for ua in ("linkpond research linkpond@users.noreply.github.com",
               "Mozilla/5.0 (compatible; linkpond-research/1.0; +mailto:linkpond@users.noreply.github.com)"):
        UA["User-Agent"] = ua
        UA.pop("Host", None)
        try:
            nav, ninfo = sec_nav(BDC)
            with open(f"{OUT}/bdc_nav.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["ticker", "period_end", "nav_per_share", "filed", "form", "fy", "fp", "unit"])
                w.writerows(nav)
            tries[ua] = ninfo
            break
        except Exception as e:  # noqa: BLE001
            tries[ua] = {"error": str(e)[:160]}
    s["nav_retry"] = tries
    json.dump(s, open(f"{OUT}/latest.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(tries, ensure_ascii=False)[:2000])
    return 0


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    if os.environ.get("PROBE_ONLY") == "nav" or True:
        return nav_only()
    s: dict = {"run": dt.datetime.utcnow().isoformat() + "Z"}
    for sid in ("VIXCLS", "VXVCLS"):
        try:
            s[sid] = fred(sid)
        except Exception as e:  # noqa: BLE001
            s[sid] = {"error": str(e)[:160]}
    price, pinfo = [], {}
    for t in BDC + ETF:
        try:
            r = yahoo_monthly(t)
            price += r
            pinfo[t] = {"n": len(r), "first": r[0][1] if r else None}
        except Exception as e:  # noqa: BLE001
            pinfo[t] = {"error": str(e)[:120]}
        time.sleep(0.5)
    with open(f"{OUT}/bdc_price.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ticker", "month", "close", "adjclose"])
        w.writerows(price)
    s["price"] = pinfo
    try:
        nav, ninfo = sec_nav(BDC)
        with open(f"{OUT}/bdc_nav.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["ticker", "period_end", "nav_per_share", "filed", "form", "fy", "fp", "unit"])
            w.writerows(nav)
        s["nav"] = ninfo
    except Exception as e:  # noqa: BLE001
        s["nav"] = {"error": str(e)[:160]}
    json.dump(s, open(f"{OUT}/latest.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(s, ensure_ascii=False)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
