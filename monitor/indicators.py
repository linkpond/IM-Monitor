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

    def as_list(self) -> list[str]:
        return [self.sheet, self.A, "—", self.C, self.D, self.E, self.F, "", "단일", "", self.J, self.K,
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
    # id, 지표ID, J, K, 추정 게시 시각(시카고)
    ("DGS10", "MAC-002", "", "%", "15:16"),
    ("DCOILWTICO", "MAC-020", "USD", "1", "15:16"),
    ("BAMLH0A0HYM2", "MAC-031", "", "%", "09:30"),
]


def fred_daily(start: dt.date, end: dt.date, res: Result) -> None:
    for sid, aid, J, K, hhmm in FRED_DAILY:
        try:
            obs = S.fred_csv(sid, start, end)
            upd = S.fred_updated(sid)
        except S.SourceError as e:
            res.errors.append(f"{aid} {sid}: {e}")
            continue
        if not upd:
            res.warnings.append(f"{aid} {sid}: 시리즈 페이지 Updated 표기를 못 찾음 — 모든 행 추정 시각. 주변: {S.last_updated_snippet.get(sid, '')}")
        upd_ct = S.parse_fred_updated(upd) if upd else None
        last = obs[-1][0] if obs else None
        for d, v in obs:
            pub = next_us_business_day(d)
            if d == last and upd_ct and upd_ct.date() == pub:
                L = upd_ct.astimezone(KST).strftime("%Y-%m-%d %H:%M")
                M, R = "시각", f"FRED Updated {upd}"
            else:
                L, M = local_to_kst(pub, hhmm, CT), "추정"
                R = (f"FRED Updated {upd}. " if upd else "") + \
                    f"게시 시각 추정(IM-15): 다음 영업일 {hhmm} {tz_abbr(pub, CT)}"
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
        if v <= today_et:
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
