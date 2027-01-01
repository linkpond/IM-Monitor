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


def test_im51_fred_daily_L():
    # IM-51: L = max(추정, 처음 보인 실행의 FRED Updated)
    from monitor.indicators import fred_daily_L
    T = lambda *a: dt.datetime(*a, tzinfo=CT)
    # 평소: Updated(12-07 15:16 CST)가 추정과 같음 → 시각
    assert fred_daily_L(D(2026, 12, 4), "15:16", T(2026, 12, 7, 15, 16), None, True) == ("2026-12-08 06:16", "시각")
    # 일주일치 일괄 게시: 12-02 값이 12-09 15:16 CST Updated에 처음 보임 → 추정(12-04 06:16)이 아니라 12-10 06:16
    assert fred_daily_L(D(2026, 12, 2), "15:16", T(2026, 12, 9, 15, 16), None, True) == ("2026-12-10 06:16", "시각")
    # 직전 실행 기록 없음 → 상한값이라 M 추정
    assert fred_daily_L(D(2026, 12, 2), "15:16", T(2026, 12, 9, 15, 16), None, False) == ("2026-12-10 06:16", "추정")
    # 직전 실행에 이미 있던 관측값 → 그때 L·M 유지
    assert fred_daily_L(D(2026, 12, 2), "15:16", T(2026, 12, 9, 15, 16), ("2026-12-04 06:16", "시각"), True) == ("2026-12-04 06:16", "시각")
    # Updated가 추정보다 이르면(이전 관측이 최신일 때) 추정
    assert fred_daily_L(D(2026, 12, 8), "15:16", T(2026, 12, 7, 15, 16), None, True) == ("2026-12-10 06:16", "추정")


def test_srf_l():
    # MAC-072 SRF 사용액: 2026-11-30(월, EST) → L 2026-12-01 03:45, 2026-07-01(EDT) → 2026-07-02 02:45
    assert local_to_kst(D(2026, 11, 30), "13:45", ET) == "2026-12-01 03:45"
    assert local_to_kst(D(2026, 7, 1), "13:45", ET) == "2026-07-02 02:45"


def test_im55_t10yie_same_day():
    # MAC-073 T10YIE: 관측일 당일 16:02 CT. 2026-12-09(수, CST) → 2026-12-10 07:02 KST
    from monitor.indicators import fred_daily_L, fred_pub
    assert fred_pub(D(2026, 12, 9), "=16:02") == (D(2026, 12, 9), "16:02")
    assert fred_daily_L(D(2026, 12, 9), "=16:02", None, None, True) == ("2026-12-10 07:02", "추정")
    # 휴일 관측이면 다음 영업일(11-26 추수감사절 → 11-27)
    assert fred_pub(D(2026, 11, 26), "=16:02") == (D(2026, 11, 27), "16:02")
    # 게시가 하루 늦은 날(12-01 사례): 처음 보인 Updated가 늦으면 그 시각(IM-51 max)
    T = lambda *a: dt.datetime(*a, tzinfo=CT)
    assert fred_daily_L(D(2026, 12, 1), "=16:02", T(2026, 12, 2, 16, 2), None, True) == ("2026-12-03 07:02", "시각")
    # DGS10 등 기존 지표는 그대로 다음 영업일
    assert fred_pub(D(2026, 12, 4), "15:16") == (D(2026, 12, 7), "15:16")


def test_recent_only_filter():
    # 정기 실행 후보는 L이 창 시작일 뒤인 행만 — 지난달 월말 지수(L 11-30)는 12-11 실행(창 12-01~)에서 빠지고 새 발표는 남음
    from types import SimpleNamespace as NS
    from monitor.run import recent_only
    rows = [NS(A="MAC-032", L="2026-11-30 15:30"), NS(A="MAC-043", L="2026-12-01 06:15"),
            NS(A="MAC-054", L="2026-12-04 06:30"), NS(A="MAC-019", L="2026-12-11 08:00")]
    assert [r.A for r in recent_only(rows, D(2026, 12, 1))] == ["MAC-054", "MAC-019"]


def test_yahoo_split():
    # IM-57: 아침은 --skip-yahoo로 Claude 클라우드에서, Yahoo는 'yahoo' 작업으로 Actions에서
    from monitor.run import JOBS, YAHOO_FUNCS
    assert set(JOBS["yahoo"]) == YAHOO_FUNCS
    assert YAHOO_FUNCS <= set(JOBS["morning"])
    assert not (set(JOBS["evening"]) & YAHOO_FUNCS)


def test_im62_yahoo_daily(monkeypatch):
    # IM-62: MAC-032 코스피(15:30 KST)·MAC-080 S&P 500 가격지수(17:30 ET) 거래일 종가, 마감 전 당일 값은 내지 않음.
    # MAC-032는 월말 함수에서 빠져 같은 행이 두 번 후보로 나오지 않는다.
    import json
    from zoneinfo import ZoneInfo
    from monitor import indicators as I
    seoul, ny = ZoneInfo("Asia/Seoul"), ZoneInfo("America/New_York")

    def chart(tz, days, closes):
        ts = [int(dt.datetime.combine(d, dt.time(12), tz).timestamp()) for d in days]
        return json.dumps({"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"close": closes}]}}]}})

    def fake_get(url):
        if "KS11" in url:
            return chart(seoul, [D(2026, 12, 17), D(2026, 12, 18)], [4100.5, None])
        return chart(ny, [D(2026, 12, 17), D(2026, 12, 18)], [6800.0, 6810.25])

    monkeypatch.setattr(I.S, "get", fake_get)
    res = I.Result()
    I.yahoo_daily(D(2026, 12, 15), D(2026, 12, 21), res)
    got = {(r.A, r.C): (r.F, r.L, r.M) for r in res.rows}
    assert got[("MAC-032", "2026-12-17")] == ("4100.50", "2026-12-17 15:30", "추정")
    assert ("MAC-032", "2026-12-18") not in got          # 종가 없음(None)
    assert any("MAC-032" in w and "2026-12-18" in w for w in res.warnings)   # IM-64: 빈 종가는 warnings에 남김
    assert not any("MAC-080" in w and "비어" in w for w in res.warnings)
    assert got[("MAC-080", "2026-12-18")] == ("6810.25", "2026-12-19 07:30", "추정")
    assert "MAC-032" in I.DAILY_IDS and "MAC-032" in {x[0] for x in I.INDICES}


def test_fred_month_new_and_revised(tmp_path, monkeypatch):
    """IM-65: 새 기간은 확정, 바뀐 값은 개정, 같은 값은 L 유지."""
    import csv
    import datetime as dt
    from monitor import indicators as I, sources as S
    p = tmp_path / "s.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["A", "C", "F", "E", "L", "M", "R"]); w.writeheader()
        for c, v in (("2026-09", "4.1"), ("2026-10", "4.2")):
            w.writerow(dict(A="MAC-082", C=c, F=v, E="개정", L="2026-12-23", M="수집기준", R="백필" if c == "2026-09" else ""))
    monkeypatch.setattr(I, "MONTH_STATE", str(p))
    monkeypatch.setattr(I, "FRED_MONTH", [x for x in I.FRED_MONTH if x[0] == "UNRATE"])
    monkeypatch.setattr(S, "fred_csv", lambda *a: [(dt.date(2026, 9, 1), "4.10"), (dt.date(2026, 10, 1), "4.3"), (dt.date(2026, 11, 1), "4.0")])
    monkeypatch.setattr(S, "fred_updated", lambda s: "Jan 8, 2027 7:44 AM CST")
    res = I.Result(); I.fred_month(dt.date(2027, 1, 1), dt.date(2027, 1, 9), res)
    assert not res.errors
    got = {r.C: (r.E, r.F, r.L) for r in res.rows}
    assert got == {"2026-10": ("개정", "4.3", "2027-01-08 22:44"), "2026-11": ("확정", "4.0", "2027-01-08 22:44")}
    res2 = I.Result(); I.fred_month(dt.date(2027, 1, 2), dt.date(2027, 1, 10), res2)
    assert {r.C: r.L for r in res2.rows} == {c: v[2] for c, v in got.items()}



def test_fred_month_long_gap_and_bad_response(tmp_path, monkeypatch):
    """IM-65: 오래 멈춘 뒤 처음 본 값도 후보로 나오고, 한 지표의 깨진 응답이 다른 지표를 막지 않는다."""
    import csv
    import datetime as dt
    from monitor import indicators as I, run, sources as S
    p = tmp_path / "s.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["A", "C", "F", "E", "L", "M", "R"]); w.writeheader()
        w.writerow(dict(A="MAC-082", C="2026-10", F="4.2", E="개정", L="2026-12-23", M="수집기준", R="백필"))
    monkeypatch.setattr(I, "MONTH_STATE", str(p))
    monkeypatch.setattr(I, "FRED_MONTH", [x for x in I.FRED_MONTH if x[0] in ("UEMPMEAN", "UNRATE")])

    def csv_(sid, *a):
        if sid == "UEMPMEAN":
            raise ValueError("날짜 형식 아님")
        return [(dt.date(2026, 10, 1), "4.2"), (dt.date(2026, 11, 1), "4.0")]
    monkeypatch.setattr(S, "fred_csv", csv_)
    monkeypatch.setattr(S, "fred_updated", lambda s: "Dec 4, 2026 7:44 AM CST")
    end = dt.date.today() + dt.timedelta(days=1); start = end - dt.timedelta(days=10)
    res = I.Result(); I.fred_month(start, end, res)
    assert len(res.errors) == 1 and "MAC-081" in res.errors[0]
    out = run.recent_only(res.rows, start)
    assert [(r.C, r.L) for r in out] == [("2026-11", "2026-12-04 22:44")] and len(out[0].as_list()) == 19


def test_fred_csv_rejects_non_number(monkeypatch):
    import datetime as dt
    import pytest
    from monitor import sources as S
    monkeypatch.setattr(S, "get", lambda u: "observation_date,X\n2026-11-01,#N/A\n")
    with pytest.raises(S.SourceError):
        S.fred_csv("X", dt.date(2026, 1, 1), dt.date(2026, 12, 1))


def test_im66_fred_fills_only_yahoo_gaps(monkeypatch):
    # IM-66: Yahoo가 비운 날만 FRED로 보완하고, 비지 않은 날·코스피는 FRED를 쓰지 않는다.
    import json
    from zoneinfo import ZoneInfo
    from monitor import indicators as I
    days = [D(2026, 12, 21), D(2026, 12, 22), D(2026, 12, 23)]

    def fake_get(url):
        tz = ZoneInfo("Asia/Seoul" if ("KS11" in url or "KQ11" in url) else "America/New_York")
        ts = [int(dt.datetime.combine(d, dt.time(12), tz).timestamp()) for d in days]
        return json.dumps({"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"close": [100.0, None, 102.0]}]}}]}})

    asked = []

    def fake_csv(sid, start, end):
        asked.append(sid)
        return [(D(2026, 12, 22), "101.5")] if sid == "NASDAQCOM" else []

    monkeypatch.setattr(I.S, "get", fake_get)
    monkeypatch.setattr(I.S, "fred_csv", fake_csv)
    monkeypatch.setattr(I.S, "fred_updated", lambda sid: None)
    res = I.Result()
    I.yahoo_daily(D(2026, 12, 20), D(2026, 12, 23), res)
    ixic = {r.C: (r.F, r.L, r.O) for r in res.rows if r.A == "MAC-109"}
    assert ixic["2026-12-22"] == ("101.50", "2026-12-24 00:36", "DS-M01")
    assert ixic["2026-12-21"][2] == "DS-M20" and len(ixic) == 3
    assert sorted(asked) == ["NASDAQCOM", "SP500"]
    assert not any("MAC-109" in w and "2026-12-22" in w for w in res.warnings)
    assert any("MAC-080" in w and "2026-12-22" in w for w in res.warnings)   # FRED에도 없으면 경고 유지
    assert any("MAC-032" in w and "2026-12-22" in w for w in res.warnings)


def test_im68_eia_battery():
    import io
    import zipfile
    from monitor import indicators as I
    def sheet(rows):
        cols = "ABC"
        return "<worksheet><sheetData>" + "".join(f'<row r="{i}">' + "".join(
            f'<c r="{cols[j]}{i}" t="inlineStr"><is><t>{v}</t></is></c>' if isinstance(v, str) else f'<c r="{cols[j]}{i}"><v>{v}</v></c>'
            for j, v in enumerate(r)) + "</row>" for i, r in enumerate(rows, 1)) + "</sheetData></worksheet>"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", '<sheets><sheet name="Operating" sheetId="1" r:id="rId1"/><sheet name="Planned" sheetId="2" r:id="rId2"/></sheets>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="worksheets/sheet2.xml"/>')
        h = ["Plant Name", "Nameplate Capacity (MW)", "Technology"]
        z.writestr("xl/worksheets/sheet1.xml", sheet([["title"], h, ["a", 100.5, "Batteries"], ["b", 50, "Solar Photovoltaic"], ["c", 20, "Batteries"]]))
        z.writestr("xl/worksheets/sheet2.xml", sheet([h, ["d", 300, "Batteries"]]))
    b2 = io.BytesIO()
    with zipfile.ZipFile(b) as z, zipfile.ZipFile(b2, "w") as w:
        for nm in z.namelist():
            w.writestr(nm, z.read(nm))
        h2 = ["Technology", "Nameplate Capacity (MW)", "Planned Operation Month", "Planned Operation Year"]
    cols4 = lambda rows: "<worksheet><sheetData>" + "".join(f'<row r="{i}">' + "".join(
        f'<c r="{"ABCD"[j]}{i}" t="inlineStr"><is><t>{v}</t></is></c>' for j, v in enumerate(r)) + "</row>" for i, r in enumerate(rows, 1)) + "</sheetData></worksheet>"
    b3 = io.BytesIO()
    with zipfile.ZipFile(b2) as z, zipfile.ZipFile(b3, "w") as w:
        for nm in z.namelist():
            w.writestr(nm, z.read(nm) if "sheet2" not in nm else cols4([h2, ["Batteries", 1, 11, 2026], ["Batteries", 10, 12, 2026],
                                                                        ["Batteries", 100, 11, 2027], ["Batteries", 1000, 12, 2027], ["Wind", 5, 1, 2027]]))
    got = I.eia_battery_totals(b3.getvalue(), (2026, 11))
    assert (got["Planned"], got["Next12"], got["Overdue"]) == ((4, 1111.0), (2, 110.0), (1, 1.0))
    assert I.eia_battery_totals(b.getvalue()) == {"Operating": (2, 120.5), "Planned": (1, 300.0)}


def test_im69_private_rows_not_in_public_out(monkeypatch, tmp_path):
    from monitor import indicators as I, run
    def fake(start, end, res):
        for aid in ("MAC-001", "SEMI-001"):
            res.rows.append(I.Row("일간", aid, f"{end}", "시장가격", "확정", "1", "", "1", f"{end} 15:30", "추정", "DS-X", "u", "r"))
    monkeypatch.setattr(I, "ecos_usdkrw", fake)
    monkeypatch.setattr(I, "trendforce_spot", lambda s, e, r: None)
    monkeypatch.setattr(I, "getdeploying", lambda s, e, r: None)
    out = tmp_path / "out"
    assert run.main(["--job", "evening", "--out", str(out)]) == 0
    pub, prv = (out / "evening/latest.csv").read_text(), (tmp_path / "out_local/evening/latest.csv").read_text()
    assert "MAC-001" in pub and "SEMI-001" not in pub
    assert "SEMI-001" in prv and "MAC-001" not in prv


def test_im70_getdeploying_finished_weeks_only(monkeypatch):
    from monitor import indicators as I
    head = "gpu_slug,date,billing_type,reservation_months,min_price,max_price,median_price,provider_median_price,provider_count,offering_count\n"
    body = "g,2026-12-14,ON_DEMAND,,1,9,1.5,1.25,10,20\ng,2026-12-14,RESERVED,12,1,9,2,2,5,9\ng,2026-12-21,ON_DEMAND,,1,9,1.7,1.35,10,20\n"
    monkeypatch.setattr(I.S, "get", lambda url: head + body)
    res = I.Result()
    I.getdeploying(dt.date(2026, 12, 15), dt.date(2026, 12, 25), res)
    assert [(r.A, r.B, r.C, r.F) for r in res.rows if r.A == "SEMI-049"] == [("SEMI-049", "전체", "2026-W51", "1.5"), ("SEMI-049", "업체", "2026-W51", "1.25")]
    assert len(res.rows) == 4 and not res.errors


def test_im71_us_close_only_after_1730_et(monkeypatch):
    """미국 지수 3종의 당일 값은 17:30 ET 뒤에만, 전날 값은 언제나 낸다(겨울 07:35 KST = 17:35 ET)."""
    import json
    from zoneinfo import ZoneInfo
    from monitor import indicators as I
    ny = ZoneInfo("America/New_York")
    days = [D(2026, 12, 29), D(2026, 12, 30)]
    ts = [int(dt.datetime.combine(d, dt.time(9, 30), ny).timestamp()) for d in days]
    body = json.dumps({"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"close": [100.0, 101.0]}]}}]}})
    monkeypatch.setattr(I.S, "get", lambda url: body)

    def run(now_utc):
        class Fake(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return now_utc.astimezone(tz)
        monkeypatch.setattr(I.dt, "datetime", Fake)
        res = I.Result()
        I.yahoo_sp500tr(D(2026, 12, 21), D(2026, 12, 31), res)
        I.yahoo_daily(D(2026, 12, 21), D(2026, 12, 31), res)
        monkeypatch.undo(); monkeypatch.setattr(I.S, "get", lambda url: body)
        return {(r.A, r.C) for r in res.rows}

    U = dt.timezone.utc
    before, after = run(dt.datetime(2026, 12, 30, 22, 29, tzinfo=U)), run(dt.datetime(2026, 12, 30, 22, 35, tzinfo=U))
    for aid in ("MAC-017", "MAC-080", "MAC-109"):
        assert (aid, "2026-12-29") in before and (aid, "2026-12-30") not in before
        assert (aid, "2026-12-30") in after


def test_im73_month_end_waits_for_last_weekday(monkeypatch):
    # 2026-12: 마지막 평일 12-31이 비면 12-30을 월말로 내지 않는다
    import json
    from zoneinfo import ZoneInfo
    import monitor.indicators as I
    monkeypatch.setattr(I, "INDICES", [("MAC-034", "^TWII", "Asia/Taipei", "13:30")])
    tz = ZoneInfo("Asia/Taipei")

    def run(now, days, closes, start=None):
        class FakeDT(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return dt.datetime(*now, tzinfo=tz)
        ts = [int(dt.datetime(d.year, d.month, d.day, 9, tzinfo=tz).timestamp()) for d in days]
        body = json.dumps({"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"close": closes}]}}]}})
        monkeypatch.setattr(I.S, "get", lambda url, *a, **k: body)
        monkeypatch.setattr(I.dt, "datetime", FakeDT)
        res, end = I.Result(), D(*now[:3])
        I.yahoo_month_end(start or end - dt.timedelta(days=10), end, res)
        monkeypatch.undo()
        monkeypatch.setattr(I, "INDICES", [("MAC-034", "^TWII", "Asia/Taipei", "13:30")])
        return [(r.C, r.F) for r in res.rows], res.warnings

    d30, d31 = D(2026, 12, 30), D(2026, 12, 31)
    assert run((2027, 1, 1, 6, 36), [d30, d31], [100.0, 101.0]) == ([("2026-12-31", "101.00")], [])
    rows, warn = run((2027, 1, 1, 6, 36), [d30, d31], [100.0, None])       # null → 보류
    assert rows == [] and len(warn) == 1 and "IM-73" in warn[0]
    rows, warn = run((2027, 1, 5, 6, 36), [d30, d31], [100.0, None])       # null은 4일 뒤에도 보류
    assert rows == [] and len(warn) == 1
    rows, warn = run((2027, 1, 3, 6, 36), [d30], [100.0])                  # 행 없음 → 3일까지 보류
    assert rows == [] and len(warn) == 1
    rows, warn = run((2027, 1, 4, 6, 36), [d30], [100.0])                  # 4일부터 휴장으로 보고 냄
    assert rows == [("2026-12-30", "100.00")] and warn == []
    # 긴 연휴(설): 마지막 거래일이 10일 창보다 앞이어도 새 달 10일까지는 낸다
    assert run((2027, 1, 6, 6, 36), [D(2026, 12, 22)], [90.0])[0] == [("2026-12-22", "90.00")]
    assert run((2027, 1, 12, 6, 36), [D(2026, 12, 22)], [90.0]) == ([], [])
    # 과거 백필: 오래전 달의 마지막 평일이 휴장이면 그대로 낸다
    assert run((2027, 3, 15, 6, 36), [d30], [100.0], start=D(2026, 12, 1))[0] == [("2026-12-30", "100.00")]
    # 마지막 날이 주말인 달: 2026-10-30(금)이 마지막 평일
    assert run((2026, 11, 2, 6, 36), [D(2026, 10, 30)], [95.0]) == ([("2026-10-30", "95.00")], [])
