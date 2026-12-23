"""원천 조회. 같은 사이트 요청은 순차로 1초 이상 간격(C0 3절 P-IM-01), 연속 3회 오류면 그 사이트 중단(P-IM-02)."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (compatible; IM-Monitor/1.0; +https://github.com/linkpond/im-monitor)"
_last_call: dict[str, float] = {}
_errors: dict[str, int] = {}


class SourceError(RuntimeError):
    pass


def get(url: str, timeout: int = 30) -> str:
    host = urllib.parse.urlparse(url).netloc
    if _errors.get(host, 0) >= 3:
        raise SourceError(f"{host}: 연속 3회 오류로 이번 실행 중단(P-IM-02)")
    wait = 1.1 - (time.time() - _last_call.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
        _errors[host] = 0
        return body
    except (urllib.error.URLError, TimeoutError) as e:
        _errors[host] = _errors.get(host, 0) + 1
        raise SourceError(f"{url}: {e}") from e
    finally:
        _last_call[host] = time.time()


# ---------- FRED ----------

def fred_csv(series: str, start: dt.date, end: dt.date) -> list[tuple[dt.date, str]]:
    """fredgraph.csv 관측값. 값 '.'(휴장)은 뺀다."""
    url = (f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
           f"&cosd={start:%Y-%m-%d}&coed={end:%Y-%m-%d}")
    text = get(url)
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or len(rows[0]) < 2:
        raise SourceError(f"FRED {series}: CSV 형식이 예상과 다름: {text[:200]!r}")
    out = []
    for r in rows[1:]:
        if len(r) < 2 or r[1] in (".", ""):
            continue
        try:
            float(r[1])
        except ValueError as e:
            raise SourceError(f"FRED {series}: 숫자가 아닌 값 {r[:2]}") from e
        out.append((dt.date.fromisoformat(r[0]), r[1]))
    return out


_UPD = re.compile(r"Updated:?\s*([A-Z][a-z]{2} \d{1,2}, \d{4},? \d{1,2}:\d{2} [AP]M C[SD]T)")
last_updated_snippet: dict[str, str] = {}


def fred_updated(series: str) -> str | None:
    """시리즈 페이지의 'Updated' 원문(예 'Dec 8, 2026 3:16 PM CST'). 못 찾으면 None(주변 글자를 last_updated_snippet에 남김)."""
    import html as _h
    page = get(f"https://fred.stlouisfed.org/series/{series}")
    text = re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", page)))
    m = _UPD.search(text)
    if m:
        return m.group(1).replace(",  ", ", ").strip()
    i = text.find("Updated")
    last_updated_snippet[series] = text[max(0, i - 80): i + 120] if i >= 0 else f"'Updated' 없음, 길이 {len(page)}"
    return None


def parse_fred_updated(text: str) -> dt.datetime:
    """'Dec 8, 2026 3:16 PM CST' → 시카고 시각 datetime."""
    from .timeutil import CT
    t = dt.datetime.strptime(text.rsplit(" ", 1)[0].replace(",", ""), "%b %d %Y %I:%M %p")
    return t.replace(tzinfo=CT)


def alfred_value(series: list[str], vintage: dt.date, obs: dt.date) -> dict[str, str]:
    """ALFRED 빈티지 vintage에서 관측일 obs의 값. 시리즈별 {id: 값}. 없으면 빈 dict."""
    ids = ",".join(series)
    vd = ",".join([f"{vintage:%Y-%m-%d}"] * len(series))
    url = (f"https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={ids}&vintage_date={vd}"
           f"&cosd={obs:%Y-%m-%d}&coed={obs:%Y-%m-%d}")
    text = get(url)
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or len(rows) < 2:
        return {}
    head, out = rows[0], {}
    for r in rows[1:]:
        if r and r[0] == f"{obs:%Y-%m-%d}":
            for i, h in enumerate(head[1:], 1):
                sid = h.split("_")[0]
                if i < len(r) and r[i] not in (".", "", "#N/A"):
                    out[sid] = r[i]
    return out


# ---------- ECOS ----------

def ecos_daily(stat: str, item: str, start: dt.date, end: dt.date) -> list[tuple[dt.date, str]]:
    """ECOS 공개 'sample' 키(한 번에 10행). 기간을 10행 이하로 나눠 조회한다(현행 M1 1(d)와 같은 경로)."""
    out: list[tuple[dt.date, str]] = []
    s = start
    while s <= end:
        e = min(end, s + dt.timedelta(days=9))
        url = (f"https://ecos.bok.or.kr/api/StatisticSearch/sample/json/kr/1/10/{stat}/D/"
               f"{s:%Y%m%d}/{e:%Y%m%d}/{item}")
        data = json.loads(get(url))
        if "StatisticSearch" in data:
            for r in data["StatisticSearch"].get("row", []):
                out.append((dt.datetime.strptime(r["TIME"], "%Y%m%d").date(), r["DATA_VALUE"]))
        elif data.get("RESULT", {}).get("CODE") not in ("INFO-200",):  # INFO-200 = 해당 자료 없음
            raise SourceError(f"ECOS {stat}: {data}")
        s = e + dt.timedelta(days=1)
    return sorted(set(out))
