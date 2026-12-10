# IM-Monitor

Industry & Macro Monitor(claude.ai 프로젝트)의 정형 소스 수집 스크립트. 장부 미결이슈 IM-50(2026-12-09 사용자 승인).

## 역할 분담
| 누가 | 무엇을 |
|---|---|
| 이 저장소(GitHub Actions) | API·CSV로 값이 나오는 지표를 받아 지표 DB 18열 형식의 **후보 행** CSV를 만들고 `out/`에 커밋. 실패하면 Issue |
| Claude 예약 작업(모니터 아침·저녁 수집) | `out/<job>/latest.csv`를 받아 지표 DB에 없는 행만 추가(C0 5절 중복 확인), 실행로그 기록, 열린 Issue 확인·수정 |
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
| MAC-001 원/달러 | ECOS 공개 sample 키 | 일간 | 그 날짜 15:30 KST |

Q(수집 작업) = `모니터 스크립트`. N(수집일시) = 스크립트 실행 시각.

## 실행
- 정기: `.github/workflows/collect.yml` — 아침 21:40 UTC(평일), 저녁 10:20 UTC(평일)
- 과거 구간 대조: `requests/reconcile.json`의 start·end를 바꿔 push → `out/reconcile/latest.csv`
- 로컬: `python -m monitor.run --job morning`(외부 사이트 접속 필요), 테스트 `python -m pytest -q`

## 지킬 것
- 시크릿·API 키를 저장소에 적지 않는다(ECOS는 공개 sample 키만 쓴다).
- 같은 사이트 요청은 1초 이상 간격, 연속 3회 오류면 그 사이트 중단(모니터 P-IM-01·02).
- 기록 형식·L 규칙·소스를 바꾸는 수정은 모니터 장부 미결이슈로 승인받는다. 주소·응답 형식 변화에 맞춘 수정은 바로 한다(IM-50).
