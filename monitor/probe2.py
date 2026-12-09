"""3차 후보 접근 시험(IM-50): TrendForce DRAM 현물, ycharts SPXTR, 산업부 수출입 PDF. 결과 out/probe2/latest.json."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.request

from . import sources as S

OUT = {}


def rec(name, fn):
    try:
        OUT[name] = {"ok": True, **fn()}
    except Exception as e:  # noqa: BLE001
        OUT[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:500]}


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def trendforce():
    html = S.get("https://www.trendforce.com/price/dram/dram_spot")
    t = _text(html)
    i = t.find("DDR4 8Gb (1Gx8) 3200")
    j = t.find("DDR5 16Gb (2Gx8) 4800/5600")
    k = t.find("Last Update")
    return {"len": len(html), "last_update": t[k:k + 60] if k >= 0 else None,
            "ddr4_row": t[i:i + 160] if i >= 0 else None, "ddr5_row": t[j:j + 160] if j >= 0 else None}


def ycharts():
    html = S.get("https://ycharts.com/indices/%5ESPXTR")
    t = _text(html)
    m = re.search(r"(\d{1,3}(?:,\d{3})*\.\d{2})\s*[-+]?\d", t)
    k = t.find("USD |")
    return {"len": len(html), "first_number": m.group(1) if m else None,
            "usd_snippet": t[max(0, k - 80):k + 40] if k >= 0 else None, "head": t[:300]}


def motir_pdf():
    url = ("https://www.motir.go.kr/attach/down/095a2dda9c864e1d90d751f7668a1117/"
           "1c518cc2b46be58447d92230951193ec/778bdbf5db9ced7c8fd52756c00bf0cd")
    req = urllib.request.Request(url, headers={"User-Agent": S.UA})
    data = urllib.request.urlopen(req, timeout=60).read()
    out = {"bytes": len(data), "is_pdf": data[:4] == b"%PDF"}
    if out["is_pdf"]:
        open("/tmp/m.pdf", "wb").write(data)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pypdf"], check=True)
        from pypdf import PdfReader
        txt = "\n".join((p.extract_text() or "") for p in PdfReader("/tmp/m.pdf").pages[:12])
        i = txt.find("화장품")
        out["has_text"] = len(txt)
        out["cosmetic_snippets"] = [txt[m.start() - 60:m.start() + 120] for m in re.finditer("화장품", txt)][:4]
        b = txt.find("보도시점")
        out["press_time"] = txt[b:b + 40] if b >= 0 else None
    return out


def motir_list():
    # 보도자료 목록에서 PDF 주소를 찾을 수 있는지(주소가 해시라 목록 접근이 관건)
    import urllib.parse
    out = {}
    for u in ("https://www.motir.go.kr/kor/article/ATCL3f49a5a8c",
              "https://www.motir.go.kr/kor/article/ATCL3f49a5a8c?searchCondition=all&searchKeyword=" + urllib.parse.quote("수출입 동향")):
        html = S.get(u)
        t = _text(html)
        links = re.findall(r'href="([^"]*(?:article|attach)[^"]*)"', html)[:15]
        titles = [m.group(0)[:80] for m in re.finditer(r"\d{4}년 \d{1,2}월 수출입[^<]{0,40}", t)][:5]
        out[u[-40:]] = {"len": len(html), "titles": titles, "links": links}
    return out


def yahoo_sp500tr():
    u = "https://query1.finance.yahoo.com/v8/finance/chart/%5ESP500TR?range=1y&interval=1d"
    d = json.loads(S.get(u))["chart"]["result"][0]
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    rows = [(dt.datetime.fromtimestamp(t, ny).date().isoformat(), c) for t, c in
            zip(d["timestamp"], d["indicators"]["quote"][0]["close"])]
    return {"n": len(rows), "rows": rows, "meta": {k: d["meta"].get(k) for k in ("exchangeTimezoneName", "regularMarketTime", "regularMarketPrice")}}


def main() -> int:
    if os.environ.get("PROBE_ONLY") == "sp500tr":
        rec("Yahoo ^SP500TR (MAC-017 대안)", yahoo_sp500tr)
        os.makedirs("out/probe2", exist_ok=True)
        json.dump(OUT, open("out/probe2/sp500tr.json", "w", encoding="utf-8"), ensure_ascii=False)
        return 0
    rec("TrendForce DRAM 현물 (SEMI-001·002)", trendforce)
    rec("ycharts ^SPXTR (MAC-017)", ycharts)
    rec("산업부 PDF 12-01분 (COS-002)", motir_pdf)
    rec("산업부 보도자료 목록 (COS-002 PDF 주소 찾기)", motir_list)
    os.makedirs("out/probe2", exist_ok=True)
    OUT["_run"] = dt.datetime.now(dt.timezone.utc).isoformat()
    json.dump(OUT, open("out/probe2/latest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
