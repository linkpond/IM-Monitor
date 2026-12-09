"""시각·영업일 도우미.

- 미국 영업일 = 주말과 연방 공휴일(연준 휴일)을 뺀 날. M1 1(b)·1(h)의 '다음 미국 영업일'이 이것이다.
- 모든 L(발표일시)은 KST 'YYYY-MM-DD HH:MM'으로 낸다(C0 4절).
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
ET = ZoneInfo("America/New_York")
CT = ZoneInfo("America/Chicago")


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    d = dt.date(year, month, 1)
    shift = (weekday - d.weekday()) % 7
    return d + dt.timedelta(days=shift + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: dt.date) -> dt.date:
    if d.weekday() == 5:
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:
        return d + dt.timedelta(days=1)
    return d


def us_federal_holidays(year: int) -> set[dt.date]:
    """연방 공휴일(관측일). 연준·FRED 게시가 쉬는 날."""
    h = {
        _observed(dt.date(year, 1, 1)),
        _nth_weekday(year, 1, 0, 3),   # MLK
        _nth_weekday(year, 2, 0, 3),   # Presidents
        _last_weekday(year, 5, 0),     # Memorial
        _observed(dt.date(year, 6, 19)),
        _observed(dt.date(year, 7, 4)),
        _nth_weekday(year, 9, 0, 1),   # Labor
        _nth_weekday(year, 10, 0, 2),  # Columbus
        _observed(dt.date(year, 11, 11)),
        _nth_weekday(year, 11, 3, 4),  # Thanksgiving
        _observed(dt.date(year, 12, 25)),
    }
    # 다음 해 1월 1일이 토요일이면 관측일이 올해 12-31
    h.add(_observed(dt.date(year + 1, 1, 1)))
    return {d for d in h if d.year == year}


def is_us_business_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in us_federal_holidays(d.year)


def next_us_business_day(d: dt.date) -> dt.date:
    n = d + dt.timedelta(days=1)
    while not is_us_business_day(n):
        n += dt.timedelta(days=1)
    return n


def local_to_kst(d: dt.date, hhmm: str, tz: ZoneInfo) -> str:
    h, m = map(int, hhmm.split(":"))
    t = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=tz)
    return t.astimezone(KST).strftime("%Y-%m-%d %H:%M")


def tz_abbr(d: dt.date, tz: ZoneInfo) -> str:
    return dt.datetime(d.year, d.month, d.day, 12, tzinfo=tz).tzname() or ""


def now_kst() -> str:
    return dt.datetime.now(tz=KST).strftime("%Y-%m-%d %H:%M")


def nfci_release_date(friday: dt.date) -> dt.date:
    """시카고 연준 NFCI 게시일: 관측 주 금요일 다음 수요일, 그 주(월~수)에 연방 공휴일이 있으면 목요일."""
    wed = friday + dt.timedelta(days=5)
    mon = wed - dt.timedelta(days=2)
    hol = us_federal_holidays(wed.year) | us_federal_holidays(mon.year)
    if any(mon + dt.timedelta(days=i) in hol for i in range(3)):
        return wed + dt.timedelta(days=1)
    return wed
