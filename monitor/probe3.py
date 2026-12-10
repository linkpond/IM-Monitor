"""FreeSIS 접근 시험(IM-54): 금융투자협회 종합통계 신용융자·예탁금·미수금(MAC-026~028)을
GitHub Actions에서 받을 수 있는지. 결과 out/probe3/latest.json.

경로(장부 데이터소스 DS-M26): 화면을 연 뒤 같은 출처에 POST /meta/getMetaDataList.do,
본문 {dmSearch:{tmpV40:'1000000', tmpV41:'1', tmpV1:'D', tmpV45:시작, tmpV46:끝, OBJ_NM:'STATSCU0100000060BO'|'...0070BO'}}.
쿠키가 필요한지 보려고 '화면 먼저 연 뒤'와 '바로 POST' 두 가지를 모두 시험한다.
"""
from __future__ import annotations

import datetime as dt
import http.cookiejar
import json
import os
import time
import urllib.request

BASE = "https://freesis.kofia.or.kr"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
OUT: dict = {}


def opener(with_cookies: bool):
    hs = [urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())] if with_cookies else []
    o = urllib.request.build_opener(*hs)
    o.addheaders = [("User-Agent", UA), ("Accept-Language", "ko-KR,ko;q=0.9")]
    return o


def post(o, obj: str, start: str, end: str) -> dict:
    body = json.dumps({"dmSearch": {"tmpV40": "1000000", "tmpV41": "1", "tmpV1": "D",
                                    "tmpV45": start, "tmpV46": end, "OBJ_NM": obj}}).encode()
    req = urllib.request.Request(BASE + "/meta/getMetaDataList.do", data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=UTF-8",
                                          "Accept": "application/json, text/javascript, */*",
                                          "X-Requested-With": "XMLHttpRequest",
                                          "Origin": BASE, "Referer": BASE + "/"})
    with o.open(req, timeout=30) as r:
        raw = r.read()
        status = r.status
    txt = raw.decode("utf-8", "replace")
    try:
        js = json.loads(txt)
    except ValueError:
        return {"status": status, "json": False, "head": txt[:300]}
    rows = js.get("ds1") or []
    rows = sorted(rows, key=lambda x: x.get("TMPV1", ""))
    return {"status": status, "json": True, "keys": list(js)[:10], "n": len(rows),
            "first": rows[0] if rows else None, "last": rows[-1] if rows else None}


def rec(name, fn):
    try:
        OUT[name] = {"ok": True, **fn()}
    except Exception as e:  # noqa: BLE001
        OUT[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:400]}
    time.sleep(1.5)


def main() -> int:
    end = dt.date.today()
    start = end - dt.timedelta(days=20)
    s, e = f"{start:%Y%m%d}", f"{end:%Y%m%d}"

    # ① 화면을 먼저 연 뒤(쿠키) POST
    o = opener(True)
    rec("main_page", lambda: (lambda r: {"status": r.status, "len": len(r.read())})(o.open(BASE + "/", timeout=30)))
    rec("cookie_060", lambda: post(o, "STATSCU0100000060BO", s, e))
    rec("cookie_070", lambda: post(o, "STATSCU0100000070BO", s, e))
    # ② 쿠키 없이 바로 POST
    o2 = opener(False)
    if OUT["main_page"]["ok"]:
        rec("nocookie_060", lambda: post(o2, "STATSCU0100000060BO", s, e))
    # ③ 과거 구간(월말 대조용 — 2026-10-30·11-30 전후)
    if OUT["main_page"]["ok"] or OUT["cookie_060"]["ok"]:
        rec("cookie_070_hist", lambda: post(o, "STATSCU0100000070BO", "20261028", "20261102"))

    # ④ 원인 구분: DNS·TCP 연결(443·80)과 같은 협회 다른 호스트
    import socket

    def tcp(host, port):
        ip = socket.gethostbyname(host)
        t0 = time.time()
        with socket.create_connection((ip, port), timeout=10):
            return {"ip": ip, "ms": int((time.time() - t0) * 1000)}
    rec("tcp_freesis_443", lambda: tcp("freesis.kofia.or.kr", 443))
    rec("tcp_freesis_80", lambda: tcp("freesis.kofia.or.kr", 80))
    rec("tcp_kofia_443", lambda: tcp("www.kofia.or.kr", 443))
    rec("tcp_ecos_443", lambda: tcp("ecos.bok.or.kr", 443))

    os.makedirs("out/probe3", exist_ok=True)
    with open("out/probe3/latest.json", "w", encoding="utf-8") as f:
        json.dump({"run_utc": dt.datetime.utcnow().isoformat(timespec="seconds"), "range": [s, e], **OUT},
                  f, ensure_ascii=False, indent=1)
    print(json.dumps(OUT, ensure_ascii=False, indent=1)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
