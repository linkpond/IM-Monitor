"""IM-59 지표 DB 사본 내보내기 — 표준 라이브러리로 만든 작은 xlsx로 시험."""
import csv
import os
import tempfile
import zipfile

from monitor import export_stp as E

HDR = ["지표ID", "주체", "기준기간", "자료유형", "상태", "값1", "값2", "값형태", "원문", "통화", "단위",
       "발표일시", "발표 정밀도", "수집일시", "소스ID", "출처 URL", "수집 작업", "비고"]


def _cell(ref, v):
    if isinstance(v, (int, float)):
        return f'<c r="{ref}"><v>{v}</v></c>'
    return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'


def _sheet(rows):
    out = []
    for i, r in enumerate(rows, 1):
        cells = "".join(_cell(f"{chr(65 + j)}{i}", v) for j, v in enumerate(r) if v != "")
        out.append(f'<row r="{i}">{cells}</row>')
    return ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            + "".join(out) + "</sheetData></worksheet>")


def _xlsx(path, sheets):
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ' \
         'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    wb = "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1))
    rels = "".join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml" '
                   f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
                   for i in range(1, len(sheets) + 1))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f"<workbook {ns}><sheets>{wb}</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>')
        for i, rows in enumerate(sheets.values(), 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet(rows))


def _row(i, c, v, L):
    r = [""] * 18
    r[0], r[1], r[2], r[3], r[4], r[5], r[11] = i, "—", c, "시장가격", "확정", v, L
    return r


def test_fmt_number():
    assert E.fmt_number("1327.7") == "1327.7"
    assert E.fmt_number("9926859.0") == "9926859"
    assert float(E.fmt_number("4.9300000000000006")) == 4.9300000000000006   # 값 불변(표기만 최단)


def test_extract_filters_ids_since_and_keeps_rows_as_is():
    d = tempfile.mkdtemp()
    x = os.path.join(d, "db.xlsx")
    _xlsx(x, {
        "일간": [HDR,
                 _row("MAC-002", "2018-12-31", 2.69, "2019-01-02 06:16"),   # 2019-01 전 → 제외
                 _row("MAC-002", "2019-01-02", 2.66, "2019-01-03 06:16"),
                 _row("MAC-001", "2026-12-11", 1327.7, "2026-12-11 15:30"),  # 대상 밖
                 _row("MAC-002", "2019-01-02", 2.67, "2019-02-01 06:16")],   # 개정 행도 그대로
        "주기_MAC": [HDR, _row("MAC-019", "2019-01", 1.87, "2019-02-01")],
        "주기_SEMI": [HDR, _row("MAC-002", "2020-01-02", 1.0, "x")],          # 시트 대상 밖
    })
    rows = E.extract(x)
    assert [r[0] for r in rows] == ["일간", "일간", "주기_MAC"]
    assert [(r[1], r[3], r[6], r[12]) for r in rows] == [
        ("MAC-002", "2019-01-02", "2.66", "2019-01-03 06:16"),
        ("MAC-002", "2019-01-02", "2.67", "2019-02-01 06:16"),
        ("MAC-019", "2019-01", "1.87", "2019-02-01")]
    s = E.write(rows, os.path.join(d, "out"))
    got = list(csv.reader(open(os.path.join(d, "out", "latest.csv"), encoding="utf-8")))
    assert got[0] == ["시트"] + [chr(65 + i) for i in range(18)]
    assert len(got) == 4 and all(len(r) == 19 for r in got)
    assert "MAC-026" in s["missing_ids"]
