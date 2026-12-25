"""실행: python -m monitor.run --job morning|evening|yahoo|reconcile [--start YYYY-MM-DD --end YYYY-MM-DD] [--skip-yahoo]

2026-12-11부터(IM-57) 아침·저녁 수집은 Claude Code 프로젝트의 예약 작업이 이 스크립트를 직접 돌린다
(아침은 --skip-yahoo). Yahoo는 Anthropic 클라우드 IP에서 429로 막혀, 예약 작업이 GitHub Actions에
'yahoo' 작업을 실행 요청(workflow_dispatch)하고 out/yahoo 결과를 받아 함께 기록한다.

결과(저장소에 커밋됨)
  out/<job>/latest.csv                후보 행(시트, A~R 18열, 기록 단계가 읽는 파일 — 실행마다 덮어씀, 이전 결과는 git 이력)
  out/<job>/latest.json               실행 요약(행 수·오류·경고)
  out_local/<job>/latest.csv          공개하지 않는 지표(PRIVATE_IDS) 행 — .gitignore, 실행한 환경에만 남음(IM-69)
오류가 하나라도 있으면 종료 코드 1 → 워크플로가 GitHub Issue를 연다.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys

from . import indicators as I
from .timeutil import ET, KST, now_kst

HEADER = ["시트"] + I.COLS
SINCE = {"MAC-003": "2026-12-03", "MAC-020": "2026-12-01", "MAC-031": "2026-12-01"}

JOBS = {
    # 아침: FRED 일간·유동성·NFCI + 전날 원/달러(ECOS 아침 재시도와 같은 역할)
    "morning": ("fred_daily", "fred_liquidity", "nfci", "ecos_usdkrw", "nyfed_rmp", "yahoo_month_end", "fred_ppi", "ecos_cd_month", "trendforce_spot", "yahoo_sp500tr", "yahoo_daily", "fred_month"),
    # 저녁: 그날 원/달러(ECOS 게시가 늦으면 다음 아침이 받음)
    "evening": ("ecos_usdkrw", "trendforce_spot", "getdeploying"),
    "getdeploying": ("getdeploying",),  # GPU 임대료만 접근 시험(IM-70)
    "reconcile": ("fred_daily", "fred_liquidity", "nfci", "ecos_usdkrw"),
    "reconcile2": ("nyfed_rmp", "yahoo_month_end", "fred_ppi", "ecos_cd_month"),
    "liquidity": ("fred_liquidity",),  # 유동성 지표만 긴 구간 백필(MAC-072 등)
    "rates": ("fred_daily",),  # FRED 일간 금리 긴 구간 백필(MAC-073·074 등)
    # Yahoo만(MAC-017·MAC-032~044·MAC-080) — Claude 클라우드 IP는 Yahoo 429(2026-12-11 시험)라 GitHub Actions에서 실행 요청으로 돈다
    "yahoo": ("yahoo_month_end", "yahoo_sp500tr", "yahoo_daily"),
    "eia860m": ("eia860m",),        # 미국 배터리 저장 설비(월 1회, 기준월 --start/--end) — 발표캘린더 BAT-013·014 행이 부름(IM-68)
    "ppi_hist": ("ppi_hist",),      # GRID-014 과거 값(세션 백필)
    "fred_month": ("fred_month",),  # 월·분기 거시지표만 접근 시험·복구 전용(IM-65) — 상태 파일을 morning과 같이 쓰므로 평소에는 돌리지 않는다
    # 일별 가격지수(MAC-032·MAC-080) 긴 구간 백필 — 세션이 --start/--end로(IM-62)
    "yahoo_daily": ("yahoo_daily",),
}
# 공개 저장소에 올리지 않는 지표(IM-69, 사용자 결정 2026-12-25): 값은 out_local/<job>/latest.csv(.gitignore)에만 쓰고,
# 예약 작업이 그 파일을 읽어 비공개 지표 DB에 기록한다. latest.json에는 행 수만 남는다.
PRIVATE_IDS = {"SEMI-001", "SEMI-002", "SEMI-049", "SEMI-050"}  # 049·050 = GPU 임대료(IM-70)
YAHOO_FUNCS = {"yahoo_month_end", "yahoo_sp500tr", "yahoo_daily"}


def write_csv(path: str, rows) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(r.as_list() for r in rows)


def recent_only(rows, start: dt.date):
    """L 날짜가 창 시작일보다 뒤인 행만(창 첫날 공개분은 앞선 실행들이 이미 냈음)."""
    return [r for r in rows if (getattr(r, "seen", "") or r.L)[:10] > f"{start}"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True, choices=JOBS)
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--days", type=int, default=10, help="관측 창(일). 빠진 날짜를 다음 실행이 채우는 범위(P-IM-04)")
    ap.add_argument("--out", default="out")
    ap.add_argument("--skip-yahoo", action="store_true", help="Yahoo 수집 함수를 빼고 실행(Claude 클라우드에서 — 'yahoo' 작업이 Actions에서 따로)")
    ap.add_argument("--only", help="쉼표로 구분한 지표ID만 결과에 남김(긴 백필 결과 파일을 작게 — IM-53)")
    a = ap.parse_args(argv)

    today_kst = dt.datetime.now(tz=KST).date()
    today_et = dt.datetime.now(tz=ET).date()
    end = dt.date.fromisoformat(a.end) if a.end else today_kst
    start = dt.date.fromisoformat(a.start) if a.start else end - dt.timedelta(days=a.days)

    # IM-51: 직전 실행에서 이미 본 FRED 일간 관측값은 그때의 L·M을 유지(처음 보인 시점)
    prev_path = os.path.join(a.out, a.job, "latest.csv")
    I.FIRST_SEEN = a.job == "morning"
    if a.job == "morning" and os.path.exists(prev_path):
        with open(prev_path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                # 새 규칙으로 만든 행만 이어받는다(이전 규칙의 추정 L을 끌고 오지 않게)
                if r.get("A") in {x[1] for x in I.FRED_DAILY} and "(IM-51)" in r.get("R", ""):
                    I.PREV[(r["A"], r["C"])] = (r["L"], r["M"])

    res = I.Result()
    for name in JOBS[a.job]:
        if a.skip_yahoo and name in YAHOO_FUNCS:
            continue
        fn = getattr(I, name)
        if name == "nfci":
            fn(start, end, today_et, res)
        else:
            fn(start, end, res)

    # 일별 운영 시작일 이전 날짜는 만들지 않는다(그 앞은 월말 백필 범위 — M1 1(b), IM-38)
    if a.job != "reconcile":
        res.rows = [r for r in res.rows if r.C >= SINCE.get(r.A, "")]
    # 정기 실행(아침·저녁)은 관측 창 안에서 '새로 공개된' 행만 후보로 낸다: L(공개 시점) 날짜가 창 시작일 뒤인 행.
    # 지난달 월말 지수·전월 PPI·지난 RMP 기간처럼 매일 같은 값이 다시 나오던 행이, 오래전에 기록돼
    # 중복 확인 범위(끝 500행) 밖에 있는 기존 행과 겹쳐 다시 쓰이는 것을 막는다(2026-12-10, IM-49 후속).
    # 기록값·L은 그대로 — 후보 범위만 줄임. 창(10일)보다 오래 빠진 값은 세션이 reconcile로 채운다.
    if a.job in ("morning", "evening", "yahoo"):
        res.rows = recent_only(res.rows, start)
    if a.only:
        keep = set(a.only.split(","))
        res.rows = [r for r in res.rows if r.A in keep]
    n = now_kst()
    for r in res.rows:
        r.N = n

    os.makedirs(os.path.join(a.out, a.job), exist_ok=True)
    # 작업마다 결과 파일은 latest.csv 하나만 두고 덮어쓴다 — 실행마다 새 파일을 만들지 않음(이전 결과는 git 이력).
    # 예전 방식으로 생긴 실행 시각 파일(YYYYMMDD_HHMM.csv)은 실행 때 지운다(사용자 지시 2026-12-10, IM-53).
    for d in os.listdir(a.out):
        dd = os.path.join(a.out, d)
        if os.path.isdir(dd):
            for fn in os.listdir(dd):
                if re.fullmatch(r"\d{8}_\d{4}\.csv", fn):
                    os.remove(os.path.join(dd, fn))
    rows = sorted(res.rows, key=lambda r: (r.sheet, r.A, r.C, r.E, r.L))
    write_csv(os.path.join(a.out, a.job, "latest.csv"), [r for r in rows if r.A not in PRIVATE_IDS])
    if any(fn in ("trendforce_spot", "getdeploying") for fn in JOBS[a.job]):
        write_csv(os.path.join(a.out + "_local", a.job, "latest.csv"), [r for r in rows if r.A in PRIVATE_IDS])
    summary = {"job": a.job, "run_kst": n, "start": f"{start}", "end": f"{end}", "rows": len(res.rows),
               "skip_yahoo": a.skip_yahoo, "by_id": {}, "errors": res.errors, "warnings": res.warnings}
    for r in res.rows:
        summary["by_id"][r.A] = summary["by_id"].get(r.A, 0) + 1
    with open(os.path.join(a.out, a.job, "latest.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if res.errors else 0


if __name__ == "__main__":
    sys.exit(main())
