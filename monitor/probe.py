"""2차 후보 소스 접근 시험(IM-50). 결과는 out/probe/latest.json — 지표 DB에 쓰지 않는다."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys

from . import sources as S

OUT = {}


def rec(name, fn):
    try:
        OUT[name] = {"ok": True, **fn()}
    except Exception as e:  # noqa: BLE001 — 시험이라 모든 오류를 기록
        OUT[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:500]}


def twse_monthly():
    body = S.get("https://openapi.twse.com.tw/v1/opendata/t187ap05_L")
    data = json.loads(body)
    pick = [r for r in data if r.get("公司代號") in ("2330", "2303")]
    return {"rows_total": len(data), "keys": list(data[0].keys()) if data else [], "pick": pick}


def nyfed_rmp():
    url = ("https://www.newyorkfed.org/markets/domestic-market-operations/monetary-policy-implementation/"
           "treasury-securities/treasury-securities-operational-details")
    html = S.get(url)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    hits = [m.start() for m in re.finditer(r"reserve management", text, re.I)]
    return {"len": len(html), "hits": len(hits),
            "snippets": [text[max(0, i - 300): i + 200] for i in hits[:3]],
            "has_table": "Monthly Operation" in text}


def nyfed_api():
    # 공개 시장 운영 API(키 없음) — 최근 국채 매입 운영 결과
    body = S.get("https://markets.newyorkfed.org/api/tsy/all/results/summary/last/5.json")
    d = json.loads(body)
    return {"sample": json.dumps(d)[:1500]}


def yahoo():
    res = {}
    for sym in ("^KS11", "^N225", "^BSESN"):
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym.replace('^', '%5E')}?range=1mo&interval=1d"
        try:
            d = json.loads(S.get(u))["chart"]["result"][0]
            ts = d["timestamp"][-3:]
            cl = d["indicators"]["quote"][0]["close"][-3:]
            res[sym] = {"tz": d["meta"].get("exchangeTimezoneName"),
                        "last": [(dt.datetime.utcfromtimestamp(t).isoformat(), c) for t, c in zip(ts, cl)],
                        "regularMarketTime": d["meta"].get("regularMarketTime")}
        except Exception as e:  # noqa: BLE001
            res[sym] = {"error": f"{type(e).__name__}: {e}"[:300]}
    return res


def fred_ppi():
    obs = S.fred_csv("PCU335311335311", dt.date(2026, 7, 1), dt.date(2026, 12, 31))
    v = S.alfred_value(["PCU335311335311"], dt.date(2026, 11, 13), dt.date(2026, 10, 1))
    return {"obs": [(str(a), b) for a, b in obs], "alfred_2026-11-13_for_2026-10": v,
            "updated": S.fred_updated("PCU335311335311")}


def ecos_cd():
    body = S.get("https://ecos.bok.or.kr/api/StatisticSearch/sample/json/kr/1/10/721Y001/M/202606/202611/2010000")
    return {"sample": body[:1200]}


def main() -> int:
    rec("TWSE openapi t187ap05_L (SEMI-021 2330, SEMI-041 2303)", twse_monthly)
    rec("NY Fed 운영 세부 페이지 (MAC-061)", nyfed_rmp)
    rec("NY Fed markets API (MAC-061 보조)", nyfed_api)
    rec("Yahoo chart (MAC-032~044)", yahoo)
    rec("FRED·ALFRED PCU335311335311 (GRID-001)", fred_ppi)
    rec("ECOS 721Y001 월 (MAC-019)", ecos_cd)
    os.makedirs("out/probe", exist_ok=True)
    OUT["_run"] = dt.datetime.now(dt.timezone.utc).isoformat()
    with open("out/probe/latest.json", "w", encoding="utf-8") as f:
        json.dump(OUT, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v.get("ok") for k, v in OUT.items() if isinstance(v, dict)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
