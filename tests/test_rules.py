"""발표일시(L) 규칙이 지표 DB 기존 행과 같은지 — 네트워크 없이 확인."""
import datetime as dt

from monitor.timeutil import CT, ET, local_to_kst, next_us_business_day, nfci_release_date, us_federal_holidays

D = dt.date


def test_holidays_2026():
    h = us_federal_holidays(2026)
    assert D(2026, 11, 26) in h  # Thanksgiving
    assert D(2026, 7, 3) in h    # 7-4 토요일 → 금요일 관측
    assert D(2026, 12, 25) in h


def test_dgs10_estimate():
    # 지표 DB 일간: MAC-002 2026-12-04 → L 2026-12-08 06:16 (Updated Dec 7 3:16 PM CST)
    assert local_to_kst(next_us_business_day(D(2026, 12, 4)), "15:16", CT) == "2026-12-08 06:16"


def test_hy_oas_estimate():
    # MAC-031 2026-12-01 → L 2026-12-03 00:30
    assert local_to_kst(next_us_business_day(D(2026, 12, 1)), "09:30", CT) == "2026-12-03 00:30"


def test_sofr():
    # MAC-051 2026-12-04 → L 2026-12-07 22:00
    assert local_to_kst(next_us_business_day(D(2026, 12, 4)), "08:00", ET) == "2026-12-07 22:00"


def test_nfci_release():
    # 주기_MAC MAC-059 2026-11-27 → L 2026-12-02 22:30, 2026-11-20 → 2026-11-25 22:30
    assert local_to_kst(nfci_release_date(D(2026, 11, 27)), "08:30", ET) == "2026-12-02 22:30"
    assert local_to_kst(nfci_release_date(D(2026, 11, 20)), "08:30", ET) == "2026-11-25 22:30"
    # 서머타임: 2025-10-24 관측 ② 행의 빈티지 L 2026-10-28 21:30
    assert local_to_kst(D(2026, 10, 28), "08:30", ET) == "2026-10-28 21:30"


def test_sp500tr_l():
    # 지표 DB 일간 MAC-017 2026-12-04 → L 2026-12-05 07:30
    assert local_to_kst(D(2026, 12, 4), "17:30", ET) == "2026-12-05 07:30"
