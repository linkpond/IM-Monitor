"""지표 DB 행 사본 내보내기 — Stock Trading Plan CB-1 실제 기록용(장부 IM-59, STP TP-I-144).

저녁 수집(M2) 마지막 단계에서 예약 작업이 지표 DB를 xlsx로 받아(Drive 커넥터, 결과는 파일로만 — 대화로 읽지 않음)
이 스크립트에 넘긴다. 정해진 지표의 기준기간 2019-01 이후 행을 가공 없이 18열 그대로 out/stp_cb1/latest.csv에 쓴다.

    python -m monitor.export_stp --xlsx <지표 DB xlsx 경로>

- 형식: 첫 열 '시트' + A~R(out/ 다른 결과 파일과 같은 머리글). 행 순서 = 시트 순서·시트 안 행 순서 그대로.
- 값·발표일시(L)를 바꾸지 않고 파생값을 두지 않는다(C0 2절 원칙 6). 개정 행도 그대로 포함한다.
  숫자 칸은 xlsx에 저장된 값을 최단 표기로 적는다(정수면 소수점 없이) — 표기만 맞추고 값은 같다.
- 이 파일은 지표 DB의 사본이다. 원본은 지표 DB.
- 표준 라이브러리만 쓴다(zipfile + xml). 외부 패키지 설치 없이 클라우드 환경에서 돈다.
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

IDS = ("MAC-002", "MAC-017", "MAC-019", "MAC-020", "MAC-026",
       "MAC-027", "MAC-028", "MAC-029", "MAC-032")
SHEETS = ("일간", "주기_MAC")
SINCE = "2019-01"
COLS = [chr(ord("A") + i) for i in range(18)]  # A~R
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "out", "stp_cb1")

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _col_index(ref):
    m = re.match(r"([A-Z]+)", ref)
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def fmt_number(text):
    """xlsx 숫자 저장값 → 최단 표기(값 불변)."""
    try:
        f = float(text)
    except ValueError:
        return text
    if f.is_integer() and abs(f) < 1e15:
        return str(int(f))
    return repr(f)


def _shared_strings(z):
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    out = []
    for _, el in ET.iterparse(z.open("xl/sharedStrings.xml")):
        if el.tag == _NS + "si":
            out.append("".join(t.text or "" for t in el.iter(_NS + "t")))
            el.clear()
    return out


def _sheet_paths(z):
    wb = ET.parse(z.open("xl/workbook.xml")).getroot()
    rels = ET.parse(z.open("xl/_rels/workbook.xml.rels")).getroot()
    target = {r.get("Id"): r.get("Target") for r in rels.iter(_PKG + "Relationship")}
    out = {}
    for s in wb.iter(_NS + "sheet"):
        t = target[s.get(_RNS + "id")].lstrip("/")
        out[s.get("name")] = t if t.startswith("xl/") else "xl/" + t
    return out


def iter_rows(z, path, sst, ncols=18):
    """시트의 행을 문자열 목록(길이 ncols)으로 돌려준다."""
    for _, el in ET.iterparse(z.open(path)):
        if el.tag != _NS + "row":
            continue
        vals = [""] * ncols
        for c in el.iter(_NS + "c"):
            i = _col_index(c.get("r"))
            if i >= ncols:
                continue
            t = c.get("t")
            if t == "inlineStr":
                vals[i] = "".join(x.text or "" for x in c.iter(_NS + "t"))
                continue
            v = c.find(_NS + "v")
            if v is None or v.text is None:
                continue
            if t == "s":
                vals[i] = sst[int(v.text)]
            elif t in ("str", "e"):
                vals[i] = v.text
            elif t == "b":
                vals[i] = "TRUE" if v.text == "1" else "FALSE"
            else:
                vals[i] = fmt_number(v.text)
        el.clear()
        yield vals


def extract(xlsx, ids=IDS, sheets=SHEETS, since=SINCE):
    rows = []
    with zipfile.ZipFile(xlsx) as z:
        sst = _shared_strings(z)
        paths = _sheet_paths(z)
        for name in sheets:
            if name not in paths:
                raise SystemExit(f"시트 없음: {name}")
            first = True
            for vals in iter_rows(z, paths[name], sst):
                if first:
                    first = False
                    if vals[0] != "지표ID" or vals[11] != "발표일시":
                        raise SystemExit(f"{name} 머리글이 18열 형식과 다름: {vals[:3]} … {vals[11]}")
                    continue
                if vals[0] in ids and vals[2] >= since:
                    rows.append([name] + vals)
    return rows


def write(rows, out_dir=OUT_DIR, source=""):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "latest.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["시트"] + COLS)
        w.writerows(rows)
    by_id = {}
    for r in rows:
        by_id[r[1]] = by_id.get(r[1], 0) + 1
    kst = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)
    summary = {"job": "stp_cb1", "run_kst": kst.strftime("%Y-%m-%d %H:%M"), "rows": len(rows),
               "since": SINCE, "sheets": list(SHEETS), "by_id": dict(sorted(by_id.items())),
               "missing_ids": [i for i in IDS if i not in by_id], "source": source,
               "note": "지표 DB 행 사본(가공 없음) — 원본은 지표 DB. 장부 IM-59 / STP TP-I-144"}
    with open(os.path.join(out_dir, "latest.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True, help="지표 DB xlsx 내보내기 파일")
    ap.add_argument("--out", default=OUT_DIR)
    a = ap.parse_args(argv)
    rows = extract(a.xlsx)
    s = write(rows, a.out, source="지표 DB xlsx 내보내기(Drive 커넥터)")
    print(json.dumps({k: s[k] for k in ("run_kst", "rows", "by_id", "missing_ids")}, ensure_ascii=False))
    return 1 if s["missing_ids"] or not rows else 0


if __name__ == "__main__":
    sys.exit(main())
