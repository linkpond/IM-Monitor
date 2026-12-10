"""T10YIE 게시 시점 확인(IM-55): ALFRED 빈티지에서 관측일 d의 값이 같은 날(d) 빈티지에 이미 있는지.
있으면 관측일 당일 게시. 비교로 DFII10·DGS10도 본다. 결과 out/probe4/latest.json."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 IM-Monitor probe"}


def val(sid: str, vintage: dt.date, obs: dt.date):
    u = (f"https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={sid}&vintage_date={vintage:%Y-%m-%d}"
         f"&cosd={obs:%Y-%m-%d}&coed={obs:%Y-%m-%d}")
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
        rows = list(csv.reader(io.StringIO(r.read().decode())))
    time.sleep(1.2)
    for row in rows[1:]:
        if row and row[0] == f"{obs:%Y-%m-%d}":
            return row[1]
    return None


def main() -> int:
    out = {}
    d = dt.date.today() - dt.timedelta(days=1)
    days = []
    while len(days) < 12:
        if d.weekday() < 5:
            days.append(d)
        d -= dt.timedelta(days=1)
    for sid in ("T10YIE", "DFII10", "DGS10"):
        res = []
        for o in days:
            try:
                res.append({"obs": f"{o}", "same_day_vintage": val(sid, o, o)})
            except Exception as e:  # noqa: BLE001
                res.append({"obs": f"{o}", "error": str(e)[:120]})
        out[sid] = res
    os.makedirs("out/probe4", exist_ok=True)
    json.dump(out, open("out/probe4/latest.json", "w"), indent=1)
    print(json.dumps(out)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
