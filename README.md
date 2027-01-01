# IM-Monitor

Industry & Macro Monitor(claude.ai 프로젝트)의 정형 소스 수집 스크립트. 장부 미결이슈 IM-50(2026-12-09 사용자 승인).

## 역할 분담
| 누가 | 무엇을 |
|---|---|
| 이 저장소(스크립트) | API·CSV로 값이 나오는 지표를 받아 지표 DB 18열 형식의 **후보 행** CSV를 만들고 `out/`에 커밋 |
| Claude Code 예약 작업(모니터 아침·저녁 수집, 2026-12-11 IM-57) | 스크립트를 직접 실행해 `out/<job>/`를 커밋하고, 지표 DB에 없는 행만 추가(C0 5절 중복 확인), 실행로그 기록, 열린 Issue 확인·수정 |
| GitHub Actions | Yahoo(MAC-017·032~044)만 — 예약 작업이 `workflow_dispatch job=yahoo`로 요청(정기 실행 없음). 실패하면 Issue |
| Claude에 남는 수집 | 화면을 읽거나 문구를 해석하는 지표(DRAMeXchange, 실적 가이던스, ycharts, 관세청 등) |

Google 자격 증명은 이 저장소에 두지 않는다. 지표 DB 쓰기는 Claude만 한다.

## 대상(1차)
| 지표 | 소스 | 시트 | L(발표일시) 규칙 — 모니터 M1과 같음 |
|---|---|---|---|
| MAC-002 DGS10 · MAC-020 DCOILWTICO | FRED | 일간 | max(다음 미국 영업일 15:16 CT, 처음 보인 아침 실행의 FRED Updated)(IM-51) |
| MAC-031 BAMLH0A0HYM2 | FRED | 일간 | max(다음 미국 영업일 09:30 CT, 처음 보인 Updated)(IM-51) |
| MAC-073 T10YIE(10년 기대 인플레이션) | FRED | 일간 | max(관측일 당일 16:02 CT(휴일이면 다음 영업일), 처음 보인 Updated)(IM-51·IM-55 2026-12-10), 2003-01-02~ — 2026-12-10까지 적재한 행은 이전 추정(다음 영업일 15:16) |
| MAC-074 DFII10(10년 실질금리) | FRED | 일간 | max(다음 미국 영업일 15:16 CT, 처음 보인 Updated)(IM-51) — DGS10과 같음, 2003-01-02~ |
| MAC-051 SOFR | FRED | 일간 | 다음 미국 영업일 08:00 ET |
| MAC-050 IORB | FRED | 일간 | 값이 바뀐 적용일만, L = 적용일 |
| MAC-052 역레포 | FRED | 일간 | 수요일 값만, 당일 13:15 ET |
| MAC-072 상설 레포(SRF) 사용액 RPONTTLD | FRED | 일간 | 영업일 전부(0 포함, 2021-07-29~), 당일 13:45 ET(오후 운영 마감) |
| MAC-054 TGA · MAC-055 지준 | FRED | 주기_MAC | 다음 날(목) 16:30 ET(H.4.1), 공휴일이면 다음 영업일 |
| MAC-059 NFCI · MAC-060 ANFCI | ALFRED | 주기_MAC | ① 관측 금요일 다음 게시일(수, 공휴일 주 목) 빈티지 값 · ② 매월 마지막 빈티지의 52주 전 값(E 개정) — L = 빈티지 08:30 ET |
| MAC-081~106 월·분기·주 거시지표 26개(FRED, 2026-12-23 IM-65), MAC-110~112 한국 수출·한국 산업생산·미국 소비자심리(FRED, 2026-12-24 IM-67) | FRED | 주기_MAC | 새 기간 = 확정, 값이 바뀐 지난 기간(최근 30개월) = 개정 새 행. L = 새 값이 처음 보인 실행의 FRED Updated. 이미 본 값은 `out/morning/fred_month_state.csv`(아침 작업이 함께 커밋) |
| MAC-001 원/달러 | ECOS 공개 sample 키 | 일간 | 그 날짜 15:30 KST |

Q(수집 작업) = `모니터 스크립트`. N(수집일시) = 스크립트 실행 시각.

## 실행
- 정기: Claude Code 프로젝트 'Industry & Macro Monitor (Code)'의 예약 작업 — 아침 07:35 KST(화~토 — IM-71, 2026-12-30 변경, 이전 18:10 ET), 저녁 19:40 KST(평일). GitHub 정기 실행은 2026-12-11 폐지(IM-57)
- Yahoo: `.github/workflows/collect.yml` workflow_dispatch(job=yahoo) — MAC-017·MAC-032~044 월말·MAC-032·MAC-080 일별(2026-12-21 IM-62)·MAC-108 코스닥·MAC-109 나스닥 종합 일별(2026-12-23 IM-65). 일별 백필은 job=yahoo_daily + start/end. Yahoo가 종가를 비운 날만 MAC-080·109는 FRED(SP500·NASDAQCOM)로 보완(IM-66, 코스피·코스닥은 '모니터 관세청 수집'이 금융위 API로). 월말 지수는 그달 마지막 평일 종가가 있을 때만 낸다 — 종가가 비었으면 warnings만, 행이 없으면 새 달 3일까지 보류하고 4일부터 직전 거래일로 냄(IM-73)
- 미국 지수(MAC-017·080·109)의 당일 값은 17:30 ET가 지난 실행에서만 낸다(IM-71). 그 전에 돌면 그 날짜를 건너뛰고 다음 실행이 10일 창으로 채운다
- 과거 구간 대조: `requests/reconcile.json`의 start·end를 바꿔 push → `out/reconcile/latest.csv`
- 로컬: `python -m monitor.run --job morning`(외부 사이트 접속 필요), 테스트 `python -m pytest -q`

## 지표 DB 사본 내보내기(IM-59, 2026-12-14)
- **2026-12-30부터 멈춤**(IM-59, 사용자 승인 10:06 — 읽던 STP의 PC 작업 cb1_forward_record가 꺼짐). 저녁 수집은 이 단계를 하지 않는다. `out/stp_cb1/`은 2026-12-29 19:42 사본에서 멈춘 파일이므로 최신 값으로 쓰지 않는다. 코드와 테스트는 다시 쓸 때를 위해 남긴다
- `out/stp_cb1/latest.csv` — Stock Trading Plan CB-1 실제 기록용(STP TP-I-144). 저녁 수집 마지막 단계에서 지표 DB를 xlsx로 받아 `python -m monitor.export_stp --xlsx <파일>`로 만든다.
- 대상: 시트 '일간'·'주기_MAC'의 MAC-002·017·019·020·026·027·028·029·032, 기준기간 2019-01 이후, 개정 행 포함 — 18열 그대로(첫 열 '시트'), 가공·파생값 없음.
- 지표 DB의 **사본**이다. 원본은 지표 DB. 연구 기록용이며 판정·보고서 입력이 아니다(STP 쪽 D-09).

## 지킬 것
- 시크릿·API 키를 저장소에 적지 않는다(ECOS는 공개 sample 키만 쓴다).
- 같은 사이트 요청은 1초 이상 간격, 연속 3회 오류면 그 사이트 중단(모니터 P-IM-01·02).
- 기록 형식·L 규칙·소스를 바꾸는 수정은 모니터 장부 미결이슈로 승인받는다. 주소·응답 형식 변화에 맞춘 수정은 바로 한다(IM-50).
