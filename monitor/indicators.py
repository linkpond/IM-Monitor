"""지표별 행 만들기 — 모니터 C0 4절 18열 형식, 발표일시(L) 규칙은 M1 1(b)·1(d)·1(h)와 같다.

이 모듈은 '후보 행'만 만든다. 지표 DB에 이미 있는지(중복 확인, C0 5절)는 기록 단계(Claude)가 판단한다.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from . import sources as S
from .timeutil import CT, ET, KST, local_to_kst, next_us_business_day, nfci_release_date, tz_abbr, is_us_business_day

Q = "모니터 스크립트"
COLS = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R"]


@dataclass
class Row:
    sheet: str
    A: str
    C: str
    D: str
    E: str
    F: str
    J: str
    K: str
    L: str
    M: str
    O: str
    P: str
    R: str
    N: str = ""
    H: str = "단일"
    I: str = ""
    B: str = "—"
    seen: str = ""  # 처음 본 실행 날짜(fred_month) — 있으면 관측 창을 L 대신 이 날짜로 본다. 결과 CSV에는 쓰지 않음

    def as_list(self) -> list[str]:
        return [self.sheet, self.A, self.B, self.C, self.D, self.E, self.F, "", self.H, self.I, self.J, self.K,
                self.L, self.M, self.N, self.O, self.P, Q, self.R]


@dataclass
class Result:
    rows: list[Row] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _num(v: str) -> str:
    float(v)  # 숫자가 아니면 ValueError
    return v


# ---------- FRED 일간 시장가격 (M1 1(b)) ----------

FRED_DAILY = [
    # id, 지표ID, J, K, 추정 게시 시각(시카고). 앞에 '='이 붙으면 관측일 당일 게시(휴일이면 다음 영업일), 없으면 다음 영업일
    ("DGS10", "MAC-002", "", "%", "15:16"),
    ("DCOILWTICO", "MAC-020", "USD", "1", "15:16"),
    ("BAMLH0A0HYM2", "MAC-031", "", "%", "09:30"),
    ("DFII10", "MAC-074", "", "%", "15:16"),   # 10년 실질금리(TIPS), H.15 — DGS10과 같은 게시(IM-53)
    ("BAMLC0A0CM", "MAC-003", "", "%", "09:30"),   # 투자등급 회사채 OAS — MAC-031과 같은 ICE 게시(재개 2026-12-25, IM-68)
    ("T10YIE", "MAC-073", "", "%", "=16:02"),  # 10년 기대 인플레이션. 관측일 당일 16:02 CT 게시(ALFRED 같은 날 빈티지 12일 중 10일 — IM-55, 2026-12-10 승인)
]


# 직전 실행 결과의 (지표ID, 기준기간) → (L, M). run.py가 out/<job>/latest.csv에서 채운다(IM-51).
PREV: dict[tuple[str, str], tuple[str, str]] = {}
# 정기 아침 실행만 '처음 보인 시점'을 안다. 과거 창 대조(reconcile)는 최신 관측값에만 Updated를 쓴다.
FIRST_SEEN = False


def fred_pub(d: dt.date, spec: str) -> tuple[dt.date, str]:
    """추정 게시일·시각(시카고). spec '=HH:MM'은 관측일 당일(영업일이 아니면 다음 영업일), 'HH:MM'은 다음 영업일."""
    if spec.startswith("="):
        return (d if is_us_business_day(d) else next_us_business_day(d)), spec[1:]
    return next_us_business_day(d), spec


def fred_daily_L(d: dt.date, hhmm: str, upd_ct: "dt.datetime | None",
                 prev: "tuple[str, str] | None", have_prev_run: bool) -> tuple[str, str]:
    """FRED 일간 지표 발표일시(IM-51, 2026-12-10 승인).

    L = max(추정 게시 시각, 관측값이 처음 보인 실행의 FRED Updated 시각). ALFRED가 관측값의
    최초 게시 시점(realtime_start)을 쓰는 방식과 같다 — 일주일치가 한꺼번에 게시되는 시리즈
    (DCOILWTICO 등)에서 L이 실제 게시보다 이르게 잡히지 않게 한다.
    - 직전 실행에 이미 있던 관측값: 그때의 L·M을 그대로(처음 보인 시점 유지).
    - 새로 보인 관측값: 추정과 현재 Updated 중 늦은 쪽. Updated가 늦고 직전 실행이 있으면 M '시각'
      (직전 실행과 이번 실행 사이에 게시됨), 직전 실행 기록이 없으면 상한값이라 M '추정'.
    """
    est = local_to_kst(*fred_pub(d, hhmm), CT)
    if prev:
        return prev
    if upd_ct:
        u = upd_ct.astimezone(KST).strftime("%Y-%m-%d %H:%M")
        if u > est:
            return u, ("시각" if have_prev_run else "추정")
        if u == est:
            return u, "시각"
    return est, "추정"


def fred_daily(start: dt.date, end: dt.date, res: Result) -> None:
    have_prev = bool(PREV)
    for sid, aid, J, K, hhmm in FRED_DAILY:
        try:
            obs = S.fred_csv(sid, start, end)
            upd = S.fred_updated(sid)
        except S.SourceError as e:
            res.errors.append(f"{aid} {sid}: {e}")
            continue
        if not upd:
            res.warnings.append(f"{aid} {sid}: 시리즈 페이지 Updated 표기를 못 찾음 — 새 관측값은 추정 시각. 주변: {S.last_updated_snippet.get(sid, '')}")
        upd_ct = S.parse_fred_updated(upd) if upd else None
        last = obs[-1][0] if obs else None
        for d, v in obs:
            prev = PREV.get((aid, f"{d}"))
            # 과거 구간을 나눠 받을 때 구간 끝 관측값에 현재 Updated가 붙지 않게, 끝일이 최근 10일 안일 때만(IM-53)
            recent_end = (dt.date.today() - end).days <= 10
            u = upd_ct if (FIRST_SEEN or (d == last and recent_end)) else None
            L, M = fred_daily_L(d, hhmm, u, prev, have_prev)
            pub, hm = fred_pub(d, hhmm)
            est = local_to_kst(pub, hm, CT)
            if prev:
                why = "직전 실행에서 처음 보인 시점 유지"
            elif L == est:
                why = f"게시 시각 추정(IM-15): {'관측일 당일' if hhmm.startswith('=') else '다음 영업일'} {hm} {tz_abbr(pub, CT)}"
            else:
                why = "처음 보인 실행의 FRED Updated(추정보다 늦음)"
            R = (f"FRED Updated {upd}. " if upd else "") + f"L = max(추정, 처음 보인 Updated)(IM-51) — {why}"
            res.rows.append(Row("일간", aid, f"{d}", "시장가격", "확정", _num(v), J, K, L, M,
                                "DS-M01", f"https://fred.stlouisfed.org/series/{sid}", R))


# ---------- 유동성 (M1 1(h)) ----------

def fred_liquidity(start: dt.date, end: dt.date, res: Result) -> None:
    # MAC-051 SOFR — 다음 미국 영업일 08:00 ET
    try:
        obs, upd = S.fred_csv("SOFR", start, end), S.fred_updated("SOFR")
        for d, v in obs:
            pub = next_us_business_day(d)
            R = (f"FRED Updated {upd}. " if upd else "") + f"L = 다음 미국 영업일 08:00 ET({tz_abbr(pub, ET)})"
            res.rows.append(Row("일간", "MAC-051", f"{d}", "시장가격", "확정", _num(v), "", "%",
                                local_to_kst(pub, "08:00", ET), "추정", "DS-M01",
                                "https://fred.stlouisfed.org/series/SOFR", R))
    except S.SourceError as e:
        res.errors.append(f"MAC-051 SOFR: {e}")

    # MAC-050 IORB — 값이 바뀐 적용일만(직전 관측과 다를 때)
    try:
        obs = S.fred_csv("IORB", start - dt.timedelta(days=120), end)
        for (d0, v0), (d, v) in zip(obs, obs[1:]):
            if d >= start and float(v) != float(v0):
                res.rows.append(Row("일간", "MAC-050", f"{d}", "시장가격", "확정", _num(v), "", "%", f"{d}",
                                    "추정", "DS-M01", "https://fred.stlouisfed.org/series/IORB",
                                    "FRED IORB(지준 부리금리, 2021-07-29~). 값이 바뀐 적용일만 기록 — 다음 변경 전까지 같은 값. "
                                    "L = 적용일(FOMC 사전 발표). FOMC 결정일은 기록 단계에서 확인"))
    except S.SourceError as e:
        res.errors.append(f"MAC-050 IORB: {e}")

    # MAC-052 역레포 — 수요일 값만, 당일 13:15 ET
    try:
        for d, v in S.fred_csv("RRPONTSYD", start, end):
            if d.weekday() == 2:
                res.rows.append(Row("일간", "MAC-052", f"{d}", "통계", "확정", _num(v), "USD", "십억",
                                    local_to_kst(d, "13:15", ET), "추정", "DS-M01",
                                    "https://fred.stlouisfed.org/series/RRPONTSYD",
                                    "FRED RRPONTSYD(연준 익일물 역레포 잔액, 원 출처 뉴욕 연준). 수요일 값만 기록. L = 당일 13:15 ET"))
    except S.SourceError as e:
        res.errors.append(f"MAC-052 RRPONTSYD: {e}")

    # MAC-072 상설 레포(SRF) 사용액 — 영업일 전부(0 포함), 당일 13:45 ET(오후 운영 마감 뒤 결과 게시)
    try:
        for d, v in S.fred_csv("RPONTTLD", start, end):
            if d >= dt.date(2021, 7, 29):
                res.rows.append(Row("일간", "MAC-072", f"{d}", "통계", "확정", _num(v), "USD", "십억",
                                    local_to_kst(d, "13:45", ET), "추정", "DS-M01",
                                    "https://fred.stlouisfed.org/series/RPONTTLD",
                                    "FRED RPONTTLD(연준 익일물 레포 = 상설 레포 운영 SRF 오전·오후 합, 국채·기관채·MBS 담보 합, "
                                    "원 출처 뉴욕 연준). 2021-07-29 SRF 시작일부터. L = 당일 13:45 ET(오후 운영 마감)"))
    except S.SourceError as e:
        res.errors.append(f"MAC-072 RPONTTLD: {e}")

    # MAC-054 TGA·MAC-055 지준 — 수요일 관측, 다음 날(목) 16:30 ET(H.4.1)
    for sid, aid, note in (("WTREGEN", "MAC-054", "재무부 일반계정 TGA, H.4.1 수요일 잔액"),
                           ("WRESBAL", "MAC-055", "예금기관 지준 잔고, H.4.1 주 평균, 수요일 끝 주")):
        try:
            obs, upd = S.fred_csv(sid, start, end), S.fred_updated(sid)
            upd_ct = S.parse_fred_updated(upd) if upd else None
            last = obs[-1][0] if obs else None
            for d, v in obs:
                rel = d + dt.timedelta(days=1)
                if not is_us_business_day(rel):
                    rel = next_us_business_day(rel)
                R = f"FRED {sid}({note}). L = H.4.1 게시일 16:30 ET"
                if d == last and upd_ct and upd_ct.date() != rel and upd_ct.date() > d:
                    rel = upd_ct.date()
                    R += f" — FRED Updated {upd} 날짜 사용"
                res.rows.append(Row("주기_MAC", aid, f"{d}", "통계", "확정", _num(v), "USD", "백만",
                                    local_to_kst(rel, "16:30", ET), "추정", "DS-M01",
                                    f"https://fred.stlouisfed.org/series/{sid}", R))
        except S.SourceError as e:
            res.errors.append(f"{aid} {sid}: {e}")


# ---------- NFCI·ANFCI (M1 1(h), IM-46 형식) ----------

NFCI = (("NFCI", "MAC-059"), ("ANFCI", "MAC-060"))


def nfci(start: dt.date, end: dt.date, today_et: dt.date, res: Result) -> None:
    ids = [s for s, _ in NFCI]
    aid = dict(NFCI)
    # ① 첫 발표치: 관측 금요일 F의 값 = F 다음 게시일(수, 공휴일 주 목) 빈티지의 값
    f = start + dt.timedelta(days=(4 - start.weekday()) % 7)
    while f <= end:
        v = nfci_release_date(f)
        now_et = dt.datetime.now(ET)
        if v < now_et.date() or (v == now_et.date() and now_et.strftime("%H:%M") >= "09:00"):
            try:
                vals = S.alfred_value(ids, v, f)
                if not vals:
                    res.warnings.append(f"NFCI ①: 빈티지 {v}에 {f} 관측이 없음(게시일 추정이 다를 수 있음)")
                for sid, val in vals.items():
                    res.rows.append(Row("주기_MAC", aid[sid], f"{f}", "통계", "확정", _num(val), "", "지수",
                                        local_to_kst(v, "08:30", ET), "추정", "DS-M01",
                                        f"https://alfred.stlouisfed.org/series?seid={sid}",
                                        f"IM-46 형식 ① 첫 발표치(ALFRED 빈티지 {v}). L = 빈티지 날짜 08:30 ET"))
            except S.SourceError as e:
                res.errors.append(f"NFCI ① {f}: {e}")
        f += dt.timedelta(days=7)

    # ② 매월 마지막 빈티지의 52주(364일) 전 값 — 끝난 달만
    m = dt.date(start.year, start.month, 1)
    while m <= end:
        nxt = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        if nxt > today_et:
            break
        fr = [x for x in (m - dt.timedelta(days=14) + dt.timedelta(days=i) for i in range(50))
              if x.weekday() == 4 and m <= nfci_release_date(x) < nxt]
        if fr:
            f_last = max(fr)
            v = nfci_release_date(f_last)
            d = f_last - dt.timedelta(days=364)
            try:
                for sid, val in S.alfred_value(ids, v, d).items():
                    res.rows.append(Row("주기_MAC", aid[sid], f"{d}", "통계", "개정", _num(val), "", "지수",
                                        local_to_kst(v, "08:30", ET), "추정", "DS-M01",
                                        f"https://alfred.stlouisfed.org/series?seid={sid}",
                                        f"IM-46 형식 ② 빈티지 {v}의 52주 전 값"))
            except S.SourceError as e:
                res.errors.append(f"NFCI ② {m:%Y-%m}: {e}")
        m = nxt


# ---------- 원/달러 (M1 1(d), M2) ----------

def ecos_usdkrw(start: dt.date, end: dt.date, res: Result) -> None:
    try:
        for d, v in S.ecos_daily("731Y003", "0000003", start, end):
            res.rows.append(Row("일간", "MAC-001", f"{d}", "시장가격", "확정", _num(v), "KRW", "1",
                                f"{d} 15:30", "추정", "DS-22", "https://ecos.bok.or.kr/",
                                "ECOS 731Y003/0000003"))
    except (S.SourceError, ValueError, KeyError) as e:
        res.errors.append(f"MAC-001 ECOS: {e}")


# ---------- 2차(2026-12-09 사용자 승인, IM-50) ----------

def _prev_us_business_day(d: dt.date) -> dt.date:
    p = d - dt.timedelta(days=1)
    while not is_us_business_day(p):
        p -= dt.timedelta(days=1)
    return p


RMP_URL = ("https://www.newyorkfed.org/markets/domestic-market-operations/monetary-policy-implementation/"
           "treasury-securities/treasury-securities-operational-details")


def nyfed_rmp(start: dt.date, end: dt.date, res: Result) -> None:
    """MAC-061 RMP 월간 계획액. C = 기간 시작 월, L = 기간 시작 전 미국 영업일(백필 IM-47과 같은 기준, 날짜만)."""
    import html as _h
    import re
    try:
        page = S.get(RMP_URL)
    except S.SourceError as e:
        res.errors.append(f"MAC-061: {e}")
        return
    text = re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", page)))
    pat = re.compile(r"(\d{1,2}/\d{1,2}/\d{4}) - (\d{1,2}/\d{1,2}/\d{4}) The Desk plans to conduct (.*?) over the noted monthly period")
    found = 0
    for s, e, plan in pat.findall(text):
        sd = dt.datetime.strptime(s, "%m/%d/%Y").date()
        if not (start - dt.timedelta(days=40) <= sd <= end + dt.timedelta(days=40)):
            continue
        found += 1
        if sd < dt.date(2025, 12, 12) and not re.search(r"reserve management", plan, re.I):
            found -= 1
            continue  # RMP 시작(2025-12-12 기간) 전 계획 문장 — 대상 아님
        if re.search(r"no reserve management purchases", plan, re.I):
            F, H, I = "0", "단일", "no reserve management purchases"
        else:
            m = re.search(r"((?:an additional )?approximately \$([\d.]+) billion in reserve management purchases)", plan, re.I)
            if not m:
                res.errors.append(f"MAC-061: 계획 문장에서 RMP 금액을 못 읽음 — {plan[:200]}")
                continue
            F, H, I = m.group(2), "약", m.group(1)
        rv = re.search(r"approximately \$([\d.]+) billion in reinvestment purchases", plan)
        R = (f"IM-47 형식. 기간 {s} - {e}" + (f". 재투자 매입 약 ${rv.group(1)} billion" if rv else "")
             + ". L = 기간 시작 전 미국 영업일(백필과 같은 기준, 날짜만)")
        row = Row("주기_MAC", "MAC-061", f"{sd:%Y-%m}", "가이던스", "확정", _num(F), "USD", "십억",
                  f"{_prev_us_business_day(sd)}", "추정", "DS-M35", RMP_URL, R)
        row.H, row.I = H, I
        res.rows.append(row)
    if not found:
        res.errors.append("MAC-061: 페이지에서 계획 기간 문장을 하나도 못 찾음(형식 변경 가능)")


# 지표ID, Yahoo 심볼, 거래소 시간대, 마감 시각(지표 DB 기존 행 R과 같음)
INDICES = [
    ("MAC-032", "^KS11", "Asia/Seoul", "15:30"), ("MAC-033", "^N225", "Asia/Tokyo", "15:30"),
    ("MAC-034", "^TWII", "Asia/Taipei", "13:30"), ("MAC-035", "^GDAXI", "Europe/Berlin", "17:45"),
    ("MAC-036", "^FTSE", "Europe/London", "16:35"), ("MAC-037", "^HSI", "Asia/Hong_Kong", "16:10"),
    ("MAC-038", "^STI", "Asia/Singapore", "17:15"), ("MAC-039", "^FCHI", "Europe/Paris", "17:35"),
    ("MAC-040", "^STOXX50E", "Europe/Berlin", "17:50"), ("MAC-041", "^SSMI", "Europe/Zurich", "17:35"),
    ("MAC-042", "^AXJO", "Australia/Sydney", "16:15"), ("MAC-043", "^GSPTSE", "America/Toronto", "16:15"),
    ("MAC-044", "^BSESN", "Asia/Kolkata", "15:35"),
]


MONTH_END_HOLD_DAYS = 3   # IM-73: 마지막 평일 행이 없을 때 새 달 현지 3일까지 기다린다
MONTH_END_LATE_DAYS = 10  # IM-73: 기다렸다 내는 후보는 10일 창을 벗어나도 새 달 현지 10일까지 낸다


def last_weekday(y: int, m: int) -> dt.date:
    d = (dt.date(y, m, 28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def yahoo_month_end(start: dt.date, end: dt.date, res: Result) -> None:
    """MAC-032~044 해외 지수 월말 거래일 종가(끝난 달만). L = 거래소 마감 시각 → KST, M 추정.

    IM-73(사용자 승인 2027-01-01): 그달 마지막 평일의 종가가 없으면 하루 전 값을 월말로 내지 않는다.
    행은 있는데 종가가 비었으면(null) 후보 없이 warnings만, 행이 아예 없으면(휴장일 수 있음) 새 달 3일까지 기다렸다가 낸다.
    """
    import json
    from zoneinfo import ZoneInfo
    p1 = int(dt.datetime(start.year, start.month, 1).timestamp()) - 86400 * 7
    p2 = int(dt.datetime.combine(end, dt.time()).timestamp()) + 86400 * 2
    for aid, sym, tzname, close in INDICES:
        if aid in DAILY_IDS:
            continue  # 2026-12-21 IM-62: 일별로 기록하는 지표는 yahoo_daily가 낸다(같은 행 중복 후보 방지)
        tz = ZoneInfo(tzname)
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym.replace('^', '%5E')}"
               f"?period1={p1}&period2={p2}&interval=1d")
        try:
            d = json.loads(S.get(url))["chart"]["result"][0]
            ts, cl = d["timestamp"], d["indicators"]["quote"][0]["close"]
        except (S.SourceError, KeyError, IndexError, TypeError, ValueError) as e:
            res.errors.append(f"{aid} {sym}: {e}")
            continue
        today_local = dt.datetime.now(tz).date()
        by_month: dict[tuple[int, int], tuple[dt.date, float]] = {}
        empty: set[dt.date] = set()
        for t, c in zip(ts, cl):
            day = dt.datetime.fromtimestamp(t, tz).date()
            if c is None:
                empty.add(day)
                continue
            by_month[(day.year, day.month)] = max(by_month.get((day.year, day.month), (day, c)), (day, c))
        for (y, m), (day, c) in sorted(by_month.items()):
            if (y, m) >= (today_local.year, today_local.month):
                continue  # 끝나지 않은 달
            lw, late = last_weekday(y, m), False
            if day < lw:
                prev = today_local.replace(day=1) - dt.timedelta(days=1)
                just_ended = (y, m) == (prev.year, prev.month)
                if lw < start and not (just_ended and today_local.day <= MONTH_END_LATE_DAYS):
                    continue  # 창 밖
                if lw in empty:
                    res.warnings.append(f"{aid} {sym}: {y}-{m:02d} 마지막 평일 {lw} 종가가 비어 있음(Yahoo 응답 null) — 월말 후보 보류(IM-73)")
                    continue
                if just_ended and today_local.day <= MONTH_END_HOLD_DAYS:
                    res.warnings.append(f"{aid} {sym}: {y}-{m:02d} 마지막 평일 {lw} 행이 응답에 없음(휴장일 수 있음) — 월말 후보 보류, 새 달 {MONTH_END_HOLD_DAYS + 1}일부터 냄(IM-73)")
                    continue
                late = just_ended and today_local.day <= MONTH_END_LATE_DAYS
            if day < start and not late:
                continue  # 창 밖
            res.rows.append(Row("일간", aid, f"{day}", "시장가격", "확정", f"{c:.2f}", "", "pt",
                                local_to_kst(day, close, tz), "추정", "DS-M20",
                                f"https://finance.yahoo.com/quote/{sym.replace('^', '%5E')}/history/",
                                f"Yahoo chart API {sym} 월말 거래일 종가(스크립트). L = 거래소 마감({tzname} {close}) 추정"))


# ---------- 2026-12-21 IM-62(Stock Trading Plan 요청, 사용자 승인 18:42): 일별 가격지수 종가 ----------
# 지표ID, Yahoo 심볼, 거래소 시간대, 당일 값을 내기 시작하는 현지 시각(종가 확정 시각. 미국은 17:30 — IM-71, 2026-12-30까지 16:15), L 현지 시각(M 추정)
DAILY = [
    ("MAC-032", "^KS11", "Asia/Seoul", "15:30", "15:30"),          # 월말 기록 → 일별 기록으로 확대(같은 시리즈·같은 L 규칙)
    ("MAC-080", "^GSPC", "America/New_York", "17:30", "17:30"),    # S&P 500 가격지수 — MAC-017(TR)과 같은 L 규칙(17:30 ET 추정)
    ("MAC-108", "^KQ11", "Asia/Seoul", "15:30", "15:30"),          # 코스닥 — MAC-032와 같은 L 규칙(IM-65, 사용자 지시 2026-12-23 21:22)
    ("MAC-109", "^IXIC", "America/New_York", "17:30", "17:30"),    # 나스닥 종합 가격지수 — MAC-080과 같은 L 규칙(IM-65)
]
DAILY_IDS = {x[0] for x in DAILY}
# IM-66(2026-12-24 사용자 승인): Yahoo가 종가를 비운 날만 공식 소스로 보완. 지표ID → (FRED 시리즈, 추정 게시 시각 — 다음 영업일 시카고).
# 09:36은 SP500 Updated 1회 관측(NASDAQCOM은 전날 22:39)이라 늦은 쪽으로 잡은 값. 코스피·코스닥은 '모니터 관세청 수집'이 금융위 API(DS-M37)로 보완.
FRED_FILL = {"MAC-080": ("SP500", "09:36"), "MAC-109": ("NASDAQCOM", "09:36")}


def fred_index_fill(aid: str, days: list, end: dt.date, res: Result) -> set:
    """Yahoo가 비운 날(days)의 종가를 FRED에서 받아 행을 낸다. 채운 날짜를 돌려준다. FRED에도 없으면 다음 실행이 다시 본다."""
    sid, hhmm = FRED_FILL[aid]
    try:
        obs, upd = S.fred_csv(sid, min(days), end), S.fred_updated(sid)
    except S.SourceError as e:
        res.warnings.append(f"{aid} {sid}: FRED 보완 실패 — {e}")
        return set()
    last, filled = (obs[-1][0] if obs else None), set()
    for d, v in obs:
        if d not in days:
            continue
        L, M = fred_daily_L(d, hhmm, S.parse_fred_updated(upd) if (upd and d == last) else None, None, False)
        res.rows.append(Row("일간", aid, f"{d}", "시장가격", "확정", f"{float(v):.2f}", "", "pt", L, M, "DS-M01",
                            f"https://fred.stlouisfed.org/series/{sid}",
                            f"FRED {sid} — Yahoo 종가 null 보완(IM-66). L = 다음 영업일 {hhmm} CT 추정" + (f", FRED Updated {upd}" if d == last and upd else "")))
        filled.add(d)
    return filled


def yahoo_daily(start: dt.date, end: dt.date, res: Result) -> None:
    """MAC-032 코스피·MAC-080 S&P 500·MAC-108 코스닥·MAC-109 나스닥 종합 가격지수 거래일 종가. 현지 마감 전의 당일 값(장중·잠정)은 내지 않는다."""
    import json
    from zoneinfo import ZoneInfo
    p1 = int(dt.datetime.combine(start, dt.time()).timestamp()) - 86400 * 3
    p2 = int(dt.datetime.combine(end, dt.time()).timestamp()) + 86400 * 2
    for aid, sym, tzname, close, ltime in DAILY:
        tz = ZoneInfo(tzname)
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym.replace('^', '%5E')}"
               f"?period1={p1}&period2={p2}&interval=1d")
        try:
            d = json.loads(S.get(url))["chart"]["result"][0]
            ts, cl = d["timestamp"], d["indicators"]["quote"][0]["close"]
        except (S.SourceError, KeyError, IndexError, TypeError, ValueError) as e:
            res.errors.append(f"{aid} {sym}: {e}")
            continue
        now_local = dt.datetime.now(tz)
        seen, empty = set(), set()
        for t, c in zip(ts, cl):
            day = dt.datetime.fromtimestamp(t, tz).date()
            if c is None:
                if start <= day <= end and day < now_local.date():
                    empty.add(day)
                continue
            if day < start or day > end or day in seen:
                continue
            if day > now_local.date() or (day == now_local.date() and now_local.strftime("%H:%M") < close):
                continue  # 장중·마감 전 잠정치
            seen.add(day)
            res.rows.append(Row("일간", aid, f"{day}", "시장가격", "확정", f"{c:.2f}", "", "pt",
                                local_to_kst(day, ltime, tz), "추정", "DS-M20",
                                f"https://finance.yahoo.com/quote/{sym.replace('^', '%5E')}/history/",
                                f"Yahoo chart API {sym} 거래일 종가(스크립트, IM-62). L = {tzname} {ltime} 추정"))
        # IM-64: 빠진 날을 조용히 넘기지 않는다(값은 만들지 않고 warnings에만 남김)
        gaps = sorted(empty - seen)
        filled = fred_index_fill(aid, gaps, end, res) if gaps and aid in FRED_FILL else set()
        for day in gaps:
            if day in filled:
                continue
            res.warnings.append(f"{aid} {sym}: {day} 종가가 비어 있음(Yahoo 응답 null) — 건너뜀")
        prev = min(end, now_local.date() - dt.timedelta(days=1))
        while prev.weekday() >= 5:
            prev -= dt.timedelta(days=1)
        if prev >= start and prev not in seen and prev not in empty:
            res.warnings.append(f"{aid} {sym}: 직전 평일 {prev} 행이 응답에 없음(휴장일일 수 있음)")


PPI = [("PCU335311335311", "GRID-001"),    # 변압기
       ("PCU335313335313", "GRID-014")]    # 배전반·개폐기(2026-12-25, IM-68)


def fred_ppi(start: dt.date, end: dt.date, res: Result) -> None:
    """미국 PPI(GRID-001 변압기·GRID-014 배전반). 최신 달만, L = FRED Updated 날짜(BLS 발표일) 08:30 ET."""
    for sid, aid in PPI:
        try:
            obs, upd = S.fred_csv(sid, start - dt.timedelta(days=120), end), S.fred_updated(sid)
        except S.SourceError as e:
            res.errors.append(f"{aid}: {e}")
            continue
        if not obs or not upd:
            res.warnings.append(f"{aid}: 관측 또는 Updated 표기 없음 — 이번 실행 건너뜀")
            continue
        d, v = obs[-1]
        ud = S.parse_fred_updated(upd).date()
        if ud <= d:
            res.warnings.append(f"{aid}: Updated {upd}가 관측월 {d:%Y-%m}보다 이르다 — 건너뜀")
            continue
        res.rows.append(Row("주기_GRID", aid, f"{d:%Y-%m}", "통계", "확정", _num(v), "", "지수",
                            local_to_kst(ud, "08:30", ET), "시각", "DS-M01",
                            f"https://fred.stlouisfed.org/series/{sid}",
                            f"FRED Updated {upd}. L = BLS PPI 발표일 08:30 ET(Updated 날짜). 값은 그 시점 게시값"))


def ppi_hist(start: dt.date, end: dt.date, res: Result) -> None:
    """GRID-014 과거 값(세션 백필용, --start/--end). 지금 게시된 값이라 E 개정·L 수집 시각·M 수집기준(IM-65 백필과 같은 방식)."""
    from .timeutil import now_kst
    sid, aid = PPI[1]
    try:
        obs = S.fred_csv(sid, start, end)
    except S.SourceError as e:
        res.errors.append(f"{aid}: {e}")
        return
    for d, v in obs:
        res.rows.append(Row("주기_GRID", aid, f"{d:%Y-%m}", "통계", "개정", _num(v), "", "지수", now_kst(), "수집기준", "DS-M01",
                            f"https://fred.stlouisfed.org/series/{sid}", f"FRED {sid}. 백필 — 현재 게시값(빈티지 아님) (IM-68)"))


# ---------- 미국 배터리 저장 설비(EIA-860M, IM-68) ----------

EIA_URLS = ("https://www.eia.gov/electricity/data/eia860m/xls/{m}_generator{y}.xlsx",
            "https://www.eia.gov/electricity/data/eia860m/archive/xls/{m}_generator{y}.xlsx")


def eia_battery_totals(blob: bytes, ref_ym: tuple | None = None) -> dict:
    """860M 엑셀의 Operating·Planned 시트에서 Technology = Batteries인 발전기의 (개수, 명판용량 합 MW).

    ref_ym(기준 연, 월)을 주면 계획 시트를 가동 예정 연·월로 나눠 'Next12'(기준월 다음 달부터 12개월 안)와
    'Overdue'(예정 월이 기준월이거나 그 전인데 아직 계획 시트에 남은 것)를 더한다(BAT-016, IM-70).
    """
    import html
    import io
    import re
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(blob))
    sst = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S):
            sst.append(html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S))))
    rels = dict(re.findall(r'<Relationship [^>]*?Id="([^"]+)"[^>]*?Target="([^"]+)"', z.read("xl/_rels/workbook.xml.rels").decode()))
    if not rels:
        rels = {b: a for a, b in re.findall(r'Target="([^"]+)"[^>]*?Id="([^"]+)"', z.read("xl/_rels/workbook.xml.rels").decode())}
    out = {}
    for tag in re.findall(r"<sheet [^>]+>", z.read("xl/workbook.xml").decode("utf-8")):
        name = re.search(r'name="([^"]+)"', tag)[1]
        if name not in ("Operating", "Planned"):
            continue
        path = rels[re.search(r'r:id="([^"]+)"', tag)[1]].lstrip("/")
        xml = z.read(path if path.startswith("xl/") else "xl/" + path).decode("utf-8")
        head, n, mw = None, 0, 0.0
        when, split = None, {"Next12": [0, 0.0], "Overdue": [0, 0.0]}
        for row in re.findall(r"<row [^>]*>(.*?)</row>", xml, re.S):
            cells = {}
            for attrs, body in re.findall(r"<c ([^>]*?)(?:/>|>(.*?)</c>)", row, re.S):
                ref = re.search(r'r="([A-Z]+)\d+"', attrs)
                v = re.search(r"<v>(.*?)</v>", body or "", re.S)
                if not ref:
                    continue
                if v:
                    cells[ref[1]] = sst[int(v[1])] if 't="s"' in attrs else html.unescape(v[1])
                elif "<t" in (body or ""):
                    cells[ref[1]] = html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", body, re.S)))
            if head is None:
                inv = {re.sub(r"\s+", " ", str(v)).strip(): k for k, v in cells.items()}
                if "Technology" in inv and "Nameplate Capacity (MW)" in inv:
                    head = (inv["Technology"], inv["Nameplate Capacity (MW)"])
                    when = (inv.get("Planned Operation Year"), inv.get("Planned Operation Month"))
                continue
            if cells.get(head[0], "").strip() == "Batteries":
                n, mw = n + 1, mw + float(cells[head[1]])
                if name == "Planned" and ref_ym:
                    if not all(when):
                        raise ValueError("Planned 시트에 Planned Operation Year·Month 열이 없음")
                    gap = (int(float(cells[when[0]])) - ref_ym[0]) * 12 + int(float(cells[when[1]])) - ref_ym[1]
                    k = "Overdue" if gap <= 0 else "Next12" if gap <= 12 else None
                    if k:
                        split[k][0] += 1
                        split[k][1] += float(cells[head[1]])
        if head is None or not n:
            raise ValueError(f"{name} 시트에서 열 제목 또는 Batteries 행을 못 찾음")
        out[name] = (n, mw)
        if name == "Planned" and ref_ym:
            out.update({k: tuple(v) for k, v in split.items()})
    if not {"Operating", "Planned"} <= set(out):
        raise ValueError(f"시트 구성이 다름: {sorted(out)}")
    return out


def eia860m(start: dt.date, end: dt.date, res: Result) -> None:
    """BAT-013 가동·BAT-014 계획·BAT-016 12개월 안 가동 예정 배터리 명판용량(GW = 파일의 MW 합 ÷ 1,000). start~end 사이 기준월을 각각 받는다(정기 = 직전 달 하나)."""
    import urllib.request
    from .timeutil import now_kst
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        mon = dt.date(y, m, 1).strftime("%B").lower()
        blob = url = None
        for tpl in EIA_URLS:
            url = tpl.format(m=mon, y=y)
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": S.UA}), timeout=120) as r:
                    b = r.read()
                if b[:2] == b"PK":
                    blob = b
                    break
            except OSError:
                continue
        if blob is None:
            res.warnings.append(f"BAT-013·014·016 {y}-{m:02d}: EIA-860M 파일 없음(미게시일 수 있음)")
        else:
            try:
                tot = eia_battery_totals(blob, (y, m))
                for aid, sh, ko in (("BAT-013", "Operating", "가동"), ("BAT-014", "Planned", "계획")):
                    n, mw = tot[sh]
                    res.rows.append(Row("주기_BAT", aid, f"{y}-{m:02d}", "통계", "잠정", f"{mw / 1000:.4f}", "", "GW", now_kst(), "수집기준",
                                        "DS-M38", url, f"EIA-860M {sh} 시트 Technology=Batteries {n}기 명판용량 합({ko}) {mw:,.1f}MW ÷ 1,000. L = 첫 확인 조회 시각 (IM-68)"))
                (n, mw), (on, omw) = tot["Next12"], tot["Overdue"]
                res.rows.append(Row("주기_BAT", "BAT-016", f"{y}-{m:02d}", "통계", "잠정", f"{mw / 1000:.4f}", "", "GW", now_kst(), "수집기준",
                                    "DS-M38", url, f"EIA-860M Planned 시트 Batteries 중 가동 예정 월이 기준월 뒤 1~12개월인 {n}기 명판용량 합 {mw:,.1f}MW ÷ 1,000. "
                                    f"예정 월이 기준월 이전인 {on}기 {omw:,.1f}MW는 제외. L = 첫 확인 조회 시각 (IM-70)"))
            except (ValueError, KeyError) as e:
                res.errors.append(f"BAT-013·014·016 {y}-{m:02d}: {e}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def ecos_cd_month(start: dt.date, end: dt.date, res: Result) -> None:
    """MAC-019 CD(91일) 월평균. 최신 달만, L = 스크립트 조회 시각(공개 시점 상한, M 수집기준 — 기존 2026-11 행과 같은 기준)."""
    import json
    from .timeutil import now_kst
    s = dt.date(end.year - (end.month <= 6), (end.month - 7) % 12 + 1, 1)
    url = (f"https://ecos.bok.or.kr/api/StatisticSearch/sample/json/kr/1/10/721Y001/M/"
           f"{s:%Y%m}/{end:%Y%m}/2010000")
    try:
        rows = json.loads(S.get(url))["StatisticSearch"]["row"]
    except (S.SourceError, KeyError, ValueError) as e:
        res.errors.append(f"MAC-019: {e}")
        return
    r = rows[-1]
    t = r["TIME"]
    res.rows.append(Row("주기_MAC", "MAC-019", f"{t[:4]}-{t[4:]}", "시장가격", "확정", _num(r["DATA_VALUE"]), "", "%",
                        now_kst(), "수집기준", "DS-22", "ECOS 721Y001",
                        "ECOS 721Y001/M/2010000 CD(91일) 월평균(스크립트). L = 조회 시각(공개 시점 상한)"))


# ---------- 3차(2026-12-09 사용자 승인, IM-50): DRAMeXchange 현물(TrendForce) ----------

TF_URL = "https://www.trendforce.com/price/dram/dram_spot"
TF_ROWS = (("SEMI-001", "DDR4 8Gb (1Gx8) 3200", ""), ("SEMI-002", "DDR5 16Gb (2Gx8) 4800/5600", ". 4800/5600 행"))


def trendforce_spot(start: dt.date, end: dt.date, res: Result) -> None:
    """SEMI-001·002 Session Average. 마감 값만: Last Update가 18:00(GMT+8) 이후이거나, 대만 날짜로 오늘보다
    이전 날짜 표기(그날의 마지막 갱신)일 때. C = Last Update 날짜, L = 그 날짜 19:10 KST(M2 1(a)와 같음)."""
    import html as _h
    import re
    from zoneinfo import ZoneInfo
    try:
        page = S.get(TF_URL)
    except S.SourceError as e:
        res.errors.append(f"SEMI-001·002 TrendForce: {e}")
        return
    t = re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", page)))
    m = re.search(r"Last Update (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) \(GMT\+8\)", t)
    if not m:
        res.errors.append("SEMI-001·002: Last Update 표기를 못 찾음(형식 변경 가능)")
        return
    day, hhmm = dt.date.fromisoformat(m.group(1)), m.group(2)
    today_tw = dt.datetime.now(ZoneInfo("Asia/Taipei")).date()
    if not (hhmm >= "18:00" or day < today_tw):
        res.warnings.append(f"SEMI-001·002: Last Update {day} {hhmm}(GMT+8) 장중 값 — 건너뜀")
        return
    for aid, label, extra in TF_ROWS:
        i = t.find(label + " ")
        nums = re.findall(r"-?\d+(?:\.\d+)?", t[i + len(label): i + len(label) + 120]) if i >= 0 else []
        # 열 순서: Daily High, Daily Low, Session High, Session Low, Session Average, Session Change(%)
        if len(nums) < 6:
            res.errors.append(f"{aid}: '{label}' 행 숫자를 못 읽음(표 형식 변경 가능)")
            continue
        avg, chg = nums[4], nums[5]
        res.rows.append(Row("일간", aid, f"{day}", "시장가격", "확정", _num(avg), "USD", "/개",
                            f"{day} 19:10", "시각", "DS-13", TF_URL,
                            f"TrendForce Last Update {day} {hhmm} (GMT+8). Session Change {chg}%{extra}. 스크립트"))


# ---------- GPU 임대료 주간(2026-12-25, IM-70): GetDeploying 자료 파일(CC BY 4.0) ----------

GD_URL = "https://getdeploying.com/dataset/gpu-prices/{g}.csv"
GD_GPUS = (("SEMI-049", "nvidia-h100"), ("SEMI-050", "nvidia-b200"))
GD_COLS = (("전체", "median_price"), ("업체", "provider_median_price"))


def getdeploying(start: dt.date, end: dt.date, res: Result) -> None:
    """ON_DEMAND 주간 중앙값. 파일의 date는 그 주 월요일이고 진행 중인 주는 값이 바뀌므로, 일요일까지 끝난 주만 낸다.
    C = ISO 주차(YYYY-Www), L = 조회 시각(게시 시각 표기 없음). 값은 저장소에 올리지 않는다(run.PRIVATE_IDS)."""
    import csv
    import io
    from .timeutil import now_kst
    for aid, g in GD_GPUS:
        url = GD_URL.format(g=g)
        try:
            rows = list(csv.DictReader(io.StringIO(S.get(url))))
        except S.SourceError as e:
            res.errors.append(f"{aid} GetDeploying: {e}")
            continue
        if not rows or not {"date", "billing_type", *(c for _, c in GD_COLS)} <= set(rows[0]):
            res.errors.append(f"{aid} GetDeploying: 열 이름이 바뀜(형식 변경 가능)")
            continue
        for r in rows:
            if r["billing_type"] != "ON_DEMAND":
                continue
            mon = dt.date.fromisoformat(r["date"])
            sun = mon + dt.timedelta(days=6)
            if not (start <= sun < end):
                continue
            y, w, _ = mon.isocalendar()
            for who, col in GD_COLS:
                if not r[col]:
                    res.warnings.append(f"{aid} {who} {mon}: 값 없음")
                    continue
                res.rows.append(Row("주기_SEMI", aid, f"{y}-W{w:02d}", "시장가격", "확정", _num(r[col]), "USD", "/시간",
                                    now_kst(), "수집기준", "DS-M42", url,
                                    f"GetDeploying ON_DEMAND {col}, {mon} 시작 주, 업체 {r.get('provider_count', '')}곳. CC BY 4.0", B=who))


# ---------- 3차(2026-12-09 15:24 사용자 승인, IM-50): MAC-017 주 소스 ycharts → Yahoo ^SP500TR ----------

US_FINAL = "17:30"  # 미국 지수 종가 확정 시각(ET, L 규칙과 같음). 2026-12-30 IM-71: 16:15 → 17:30


def yahoo_sp500tr(start: dt.date, end: dt.date, res: Result) -> None:
    """MAC-017 S&P 500 TR 정규장 종가. 당일 값은 확정 시각(17:30 ET) 뒤에만 낸다(IM-71) — 못 내면 다음 실행이 채운다. L = 거래일 17:30 ET(KST 다음 날 07:30, 서머타임 06:30 — M1 1(g))."""
    import json
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%5ESP500TR?range=1mo&interval=1d"
    try:
        d = json.loads(S.get(url))["chart"]["result"][0]
        ts, cl = d["timestamp"], d["indicators"]["quote"][0]["close"]
    except (S.SourceError, KeyError, IndexError, TypeError, ValueError) as e:
        res.errors.append(f"MAC-017 Yahoo ^SP500TR: {e}")
        return
    now_ny = dt.datetime.now(ny)
    for t, c in zip(ts, cl):
        if c is None:
            continue
        day = dt.datetime.fromtimestamp(t, ny).date()
        if day < start or day > now_ny.date():
            continue
        if day == now_ny.date() and now_ny.strftime("%H:%M") < US_FINAL:
            continue  # 장중·마감 직후 잠정치(한 번 적은 날짜는 고치지 않으므로 확정 전 값을 내지 않는다)
        res.rows.append(Row("일간", "MAC-017", f"{day}", "시장가격", "확정", f"{c:.2f}", "", "pt",
                            local_to_kst(day, "17:30", ET), "추정", "DS-M20",
                            "https://finance.yahoo.com/quote/%5ESP500TR/history/",
                            "Yahoo chart API ^SP500TR 정규장 종가(스크립트, 주 소스 2026-12-09 ycharts에서 교체 IM-50). "
                            "L = 종가 확정 약 17:30 ET 추정"))


# ---------- 2026-12-23 IM-65(Stock Trading Plan 요청, 사용자 승인 20:55): 주간 보고 '시장 위험' 칸 입력 ----------
# FRED ID, 지표ID, 주기(M·Q·W), D 자료유형, J, K. 값은 FRED 원값 그대로 — 증감률·평균·판정은 사용처(STP)가 계산한다.
FRED_MONTH = [
    ("UEMPMEAN", "MAC-081", "M", "통계", "", "주"), ("UNRATE", "MAC-082", "M", "통계", "", "%"),
    ("PAYEMS", "MAC-083", "M", "통계", "", "천 명"), ("ICSA", "MAC-084", "W", "통계", "", "1"),
    ("AHETPI", "MAC-085", "M", "통계", "USD", "/시간"), ("ULCNFB", "MAC-086", "Q", "통계", "", "지수"),
    ("CPIAUCSL", "MAC-087", "M", "통계", "", "지수"), ("CPILFESL", "MAC-088", "M", "통계", "", "지수"),
    ("CUSR0000SAS", "MAC-089", "M", "통계", "", "지수"), ("INDPRO", "MAC-090", "M", "통계", "", "지수"),
    ("TCU", "MAC-091", "M", "통계", "", "%"), ("CMRMTSPL", "MAC-092", "M", "통계", "USD", "백만"),
    ("W875RX1", "MAC-093", "M", "통계", "USD", "십억"), ("PERMIT", "MAC-094", "M", "통계", "", "천"),
    ("BSCICP02USM460S", "MAC-095", "M", "통계", "", "지수"), ("CP", "MAC-096", "Q", "통계", "USD", "십억"),
    ("BUSLOANS", "MAC-097", "M", "통계", "USD", "십억"), ("TOTALSL", "MAC-098", "M", "통계", "USD", "백만"),
    ("PI", "MAC-099", "M", "통계", "USD", "십억"), ("M2SL", "MAC-100", "M", "통계", "USD", "십억"),
    ("BOGZ1FL663067003Q", "MAC-101", "Q", "통계", "USD", "백만"), ("GS10", "MAC-102", "M", "시장가격", "", "%"),
    ("TB3MS", "MAC-103", "M", "시장가격", "", "%"), ("BAA", "MAC-104", "M", "시장가격", "", "%"),
    ("MPRIME", "MAC-105", "M", "시장가격", "", "%"), ("WTISPLC", "MAC-106", "M", "시장가격", "USD", "1"),
    # 2026-12-24 IM-67(Stock Trading Plan 아침 알림의 상황 설명용, 사용자 승인 15:56)
    ("XTEXVA01KRM667N", "MAC-110", "M", "통계", "USD", "1"), ("KORPRINTO01GYSAM", "MAC-111", "M", "통계", "", "%"),
    ("UMCSENT", "MAC-112", "M", "통계", "", "지수"),
]
MONTH_STATE = "out/morning/fred_month_state.csv"   # 이미 본 값(지표ID·기준기간·값·상태·L·M·R). 아침 작업이 out/morning을 함께 커밋한다
MONTH_WINDOW = 30                                  # 개정을 살피는 관측 창(달)


def period_of(d: dt.date, freq: str) -> str:
    return f"{d}" if freq == "W" else f"{d.year}Q{(d.month + 2) // 3}" if freq == "Q" else f"{d:%Y-%m}"


def read_month_state(path: str) -> dict:
    import csv
    import os
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {(r["A"], r["C"]): r for r in csv.DictReader(f)}


def fred_month(start: dt.date, end: dt.date, res: Result) -> None:
    """직전 실행까지 본 값(state)과 비교해 새 기간은 E 확정, 값이 바뀐 지난 기간은 E 개정 행으로 낸다(C0 2절 원칙 5).
    L = 새 값이 처음 보인 실행의 FRED Updated 시각(못 읽으면 조회 시각, M 수집기준). 같은 값은 state의 L을 유지하고,
    처음 본 날(S)부터 10일 동안만 후보로 다시 나간다(run.recent_only) — 오래 멈췄다 돌아도 새로 본 행은 빠지지 않는다. 백필 행은 제외. state가 비어 있으면 오류(백필 없이 과거를 새 값으로 내지 않음)."""
    import csv
    from .timeutil import now_kst
    st = read_month_state(MONTH_STATE)
    if not st:
        res.errors.append(f"MAC-081~106·110~112: {MONTH_STATE} 없음 — 세션이 백필 상태 파일을 다시 만들어야 함")
        return
    since = dt.date(end.year, end.month, 1)
    for _ in range(MONTH_WINDOW):
        since = (since - dt.timedelta(days=1)).replace(day=1)
    for sid, aid, freq, D, J, K in FRED_MONTH:
        try:
            obs = S.fred_csv(sid, since, end)
        except (S.SourceError, ValueError, IndexError) as e:   # 응답 형식이 깨져도 다른 지표는 계속(IM-65)
            res.errors.append(f"{aid} {sid}: {e}")
            continue
        if not obs:
            res.errors.append(f"{aid} {sid}: 관측값 없음")
            continue
        diff = [(period_of(d, freq), v) for d, v in obs
                if (aid, period_of(d, freq)) not in st or abs(float(st[(aid, period_of(d, freq))]["F"]) - float(v)) > 1e-9 * max(1, abs(float(v)))]
        if diff:
            try:
                upd = S.fred_updated(sid)
                if upd:
                    S.parse_fred_updated(upd)
            except (S.SourceError, ValueError):
                upd = None
            L = S.parse_fred_updated(upd).astimezone(KST).strftime("%Y-%m-%d %H:%M") if upd else now_kst()
            for c, v in diff:
                old = st.get((aid, c))
                st[(aid, c)] = dict(A=aid, C=c, F=_num(v), E="개정" if old else "확정", L=L, M="시각" if upd else "수집기준", S=now_kst()[:10],
                                    R=(f"FRED {sid}. Updated {upd}" if upd else f"FRED {sid}. Updated 못 읽음 — L = 조회 시각")
                                      + (f". 이전 값 {old['F']}" if old else "") + " (IM-65)")
        for (a, c), r in st.items():
            if a == aid and "백필" not in r["R"]:   # 세션이 이미 적재한 과거 값은 후보로 다시 내지 않는다(중복 방지)
                res.rows.append(Row("주기_MAC", aid, c, D, r["E"], r["F"], J, K, r["L"], r["M"], "DS-M01",
                                    f"https://fred.stlouisfed.org/series/{sid}", r["R"], seen=r.get("S") or ""))
    with open(MONTH_STATE, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["A", "C", "F", "E", "L", "M", "R", "S"])
        w.writeheader()
        w.writerows(st[k] for k in sorted(st))

