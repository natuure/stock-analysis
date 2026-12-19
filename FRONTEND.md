# 프론트엔드 — 화면 구성·컴포넌트·스타일

## 화면 구성 (현재, 위에서 아래 순서)

### 상단 탭 (App.jsx의 `topTab` 상태, TopTabs.jsx)
- `app-top`(Header+TopTabs를 함께 감싸는 sticky 영역) 안에 5개 탭
  1. **주식 거래대금·등락률 분석** — 기존 화면 전체(Calendar~Tables)
  2. **종목 분석** — `StockAnalysis.jsx`, 아래 절 참고
  3. **RS랭킹**(`key: 'rsRanking'`, 2026-07-11 "차트분석"에서 이름 변경) — `RsRankingView.jsx`,
     아래 절 참고
  4. **종목스크리닝**(`key: 'screener'`, 2026-10-31 "조건 검색"에서 이름 변경) — `ScreeningView.jsx`,
     아래 절 참고
  5. **실적 스크리닝**(`key: 'earnings'`, 2026-11-21 도입) — `EarningsScreeningView.jsx`, 아래 절 참고
  6. **PER,PBR**(`key: 'valuation'`, 2026-12-19 도입) — `ValuationView.jsx`, 아래 절 참고
- 탭 전환은 클라이언트 상태로만 처리 (URL 라우팅 없음, react-router 미사용)

### ScreeningView.jsx (2026-10-31 도입)
- "종목스크리닝" 탭의 내용. `RsRankingView.jsx`처럼 App.jsx 상태 없이 자체적으로 `/api/getScreening`을
  fetch(`stock_screening` 컬렉션의 주차별 문서 전체, 데이터 원천은 `종목스크리닝.py` —
  [DATA_PIPELINE.md](DATA_PIPELINE.md) 참고). 데이터가 없으면 "/종목스크리닝 을 먼저 실행해 주세요" placeholder.
- 제목 아래·주차 선택 위에 스크리닝 조건 요약을 작은 글씨(`.scr-conditions`, `CONDITION_TEXT` 상수 — 종목서칭 조건을 바꾸면 같이 수정)로 표시.
- 위에서 아래: ① 주차 선택 버튼(`.scr-week-btn`, 기본 최신 주차) ② 요약 카드 3개(통과 종목 수+전주
  대비 증감 / 최다 업종(`기타` 제외) / 기준일+주 범위, `.scr-stat`) ③ 업종별 분포 가로 막대(개수·비중, `기타`는 맨 아래) — 바로 아래에 "시가총액 분포" 가로 막대(`MarcapBars`, 구간은 `MARCAP_BUCKETS` 상수: 초대형 10조↑ / 대형 3~10조 / 중형 1~3조 / 소형 3천억~1조 / 초소형 3천억 미만, 행에 마우스를 올리면 종목명 `title`, 막대 위에 전체 종목 시총의 평균·중위값 — 억원을 "1조 8,678억" 형식으로 표기, 중위값은 짝수 개면 가운데 두 값의 평균) — ③·④는 위에서 5개 업종 높이(+다음 항목 14px 살짝)만 보이고 나머지는 세로 스크롤(`useVisibleRows`가 렌더 후 5번째 항목 위치를 실측해 `maxHeight` 지정) ④ 전체 종목(`기타`는 맨 아래, 시가총액 분포와 전체 종목 사이에 "실적 분포"·"실적 비교표" 섹션 — 아래 `EarningsScatter`·`EarningsTable` 참고)
  (업종별로 묶은 이름 칩, 칩에 마우스를 올리면 코드·시장·종가·시총 `title`) ⑤ "주차별 추이" —
  통과 종목 수 꺾은선, 선택 주차 기준 상위 5개 업종 꺾은선(둘 다 `TrendChart.jsx` 재사용), 업종×주차
  종목 수 표(거래대금 카테고리 TOP5 순위표의 `cat-trend-*` 클래스 재사용: 전주보다 증가 빨강·감소
  파랑·신규 등장 초록 배경). 추이는 최근 10주만(`TREND_WEEKS`), 선택 주차를 바꿔도 추이 구간은 고정.
- 새 CSS는 `styles.css` 맨 끝 `.scr-*` 블록(767px 이하에서 카드·막대 폭 축소).

### EarningsScatter.jsx (2026-10-31 도입 — 종목스크리닝 탭 "실적 분포")
- `stock_screening.stocks[i].fin`(종목스크리닝.py가 DART로 수집·계산, [DATA_PIPELINE.md](DATA_PIPELINE.md) "종목스크리닝.py" 절)을
  표시만 한다. **연간/분기 탭**(`.scr-week-btn` 재사용): 연간 = 가장 최근 사업보고서 당기 vs 전기, 분기 = 종목별 최신 분기 vs 전년
  동기. 분기 탭에서 분기가 둘 이상이면 분기 칩(`2026 3Q (1) · 2026 2Q (68)`)으로 필터(기본 전체).
- 순수 SVG 산점도: **x = 영업이익 성장률(−100%~+300% 고정, 범위 밖은 가장자리 삼각형), y = 영업이익률(데이터 범위+여백), 색 = ROE
  구간 5단계**(연간 <5/5~10/10~15/15~20/≥20, 분기 <2/4/6/10 — 분기 ROE는 연환산 안 함). 점에 마우스를 올리거나 누르면 차트 아래
  상세 줄에 이름·업종·기간·성장률(영업이익 전년→당기)·영업이익률·ROE 표시(모바일은 탭). 탭·필터 변경 시 선택 상태 초기화(`key`).
- 차트 아래에 **제외 종목을 사유별로 나열**: 성장률 계산 불가(전년 영업이익 ≤ 0 — 흑자전환/적자지속 표기), ROE 음수, 산출 불가
  (금융업 등). `fin`이 하나도 없는 주차는 "종목별 실적 데이터가 없습니다".
- CSS는 `styles.css`의 `.scr-earn-*`/`.scr-chip-btn` 블록.

### EarningsTable.jsx (2026-11-05 도입 — 종목스크리닝 탭 "실적 비교표", 실적 분포 바로 아래)
- `stocks[i].fin.hist`([DATA_PIPELINE.md](DATA_PIPELINE.md) "종목스크리닝.py" 절)를 **행 = 종목, 열 = 기간(오래된 → 최근) 히트맵 표**로
  표시만 한다. 연간(최근 3개년)/분기(최근 8개 분기) 탭(`.scr-week-btn`), 지표 칩 매출액·영업이익·순이익·ROE(한 번에 하나 — 4지표×8기간을
  다 펼치면 32열이라 안 읽힘, 기본 영업이익), 업종 select 필터. 열은 종목들 기간의 합집합이라 보고서 없는 칸(상장 전·미제출)은 빗금.
- **금액 지표 칸** = 값(억원, 1조 이상은 "1.2조") + 아래 작은 글씨 전년(동기) 대비 증감률, **배경 = 증감률**(빨강 증가/파랑 감소, ±5% 미만
  무색, 5~20/20~50/50%↑ 3단계, 흑전 진한 빨강·적전 진한 파랑·적지 회색). **ROE 칸** = 값, 배경 = 수준(EarningsScatter의 `ROE_COLORS`/
  `ROE_BANDS`를 export해서 재사용, 분기는 연환산 안 함, 음수는 파란 글자). 맨 오른쪽 "추세" 열은 그 지표의 기간별 스파크라인.
- 기간 헤더 클릭: 그 기간 값 순 → 증감률 순(ROE는 건너뜀) → 기본(시총순). 종목 헤더 클릭은 기본 순. 칸에 마우스를 올리면 금액·전년 값 `title`.
- 표는 세로 560px + 가로 스크롤, 헤더 행·종목 열 sticky. 앱 공통 거래대금 표의 전역 `thead th`/`tbody td:nth-child(2)` 규칙(2번째 열 왼쪽
  정렬·굵게, 행 hover)이 그대로 먹어서 첫 기간 열만 왼쪽 정렬되던 걸 직접 확인 — `.scr-et-table` 아래에서 되돌린다. CSS는 `styles.css`의 `.scr-et-*`.

### EarningsScreeningView.jsx (2026-11-21 도입 — "실적 스크리닝" 탭)
- 자체적으로 `/api/getEarningsScreening` fetch(`stock_fin_summary/latest`, [DATA_PIPELINE.md](DATA_PIPELINE.md) "전종목실적.py" 절).
  종목별 `q`/`a` 배열을 `histCols`로 객체화해 `{code, name, market, marcap, 카테고리, fin: {hist: {quarter, annual}}}` 모양으로
  만든다 — EarningsTable이 받는 모양과 같아 그대로 넘길 수 있다. 지표·합계는 전부 여기서 계산(필터와 같이 바뀌어야 해서).
- **기준 기간**(기본 최근 분기, 사용자 지정): 최근 분기 = 종목별 최신 분기 / 최근 4분기 합 = 연속된 최근 4개 분기 합(전년 값도
  4개 분기 전년 동기 합, 연속이 아니면 그 종목은 "보고서 없음") / 최근 연간 = 최신 사업보고서. ROE = 순이익 ÷ 기말 자본(연환산 없음).
  최신 분기가 대다수(예: 2026 3Q)와 다른 종목은 종목명 아래에 그 분기를 표시.
- 필터: 시장(전체/코스피/코스닥), "매출 100억 이상만"(선택 기준 기간 매출), 테마 칩(32개 카테고리, 종목 수 표시 — 모바일은 가로 스크롤).
  시장·매출 필터는 요약표와 순위표 모두에, 테마·검색은 순위표에만 적용.
- ① 테마별 요약표: 전체 행 + 테마 행(`기타`는 맨 아래), 열 클릭 정렬(기본 영업이익 합). 합계는 값 있는 종목만, YoY·영업이익률은
  당기·전년(매출·영업이익)이 둘 다 있는 종목만 합산. 행 클릭 = 테마 선택/해제.
- ② 종목 순위표: 열 클릭 = 큰 순 → 작은 순 토글(기본 영업이익 큰 순), 값 없는 종목은 방향과 무관하게 맨 아래, YoY는 EarningsTable과
  같은 정렬 키(흑전 > 증가율 > 적전 > 적지). 50행씩 "더 보기". **종목 행을 누르면 그 아래에 최근 8개 분기 표가 펼쳐짐**(사용자 지정 —
  종목 분석 탭으로 이동하지 않음, 행 = 매출·영업이익·영업이익률·순이익·ROE, 색은 EarningsTable의 `cellStyle` 재사용).
  **영업이익률이 100%를 넘는 종목은 "100%↑"로 표시하고 이익률 정렬에서 맨 아래로**(`MARGIN_CAP`) — SK스퀘어처럼 지분법이익이
  영업이익에 잡히는 지주형 회사가 2,605%로 1위를 차지하던 걸 로컬 미리보기에서 확인하고 추가.
- ③ 테마를 고르면 그 테마 종목으로 `EarningsTable`(분기 탭 기본 — `defaultKind` prop 추가) 히트맵.
- EarningsTable에서 `fmtAmt`/`yoyOf`/`cellStyle`/`UP_BG`/`DOWN_BG`/`stepOf`를 export해 같은 색·표기를 쓴다. 표는 `.scr-et-table`
  (전역 표 규칙 되돌림, sticky 헤더·종목 열) 위에 `.es-*` 차이만 얹음(`styles.css` 맨 끝 "실적 스크리닝 탭" 블록).

### ValuationView.jsx (2026-12-19 도입 — "PER,PBR" 탭)
- 자체적으로 `/api/getEarningsScreening?view=valuation` fetch(`stock_valuation_summary/latest`, [DATA_PIPELINE.md](DATA_PIPELINE.md)
  "PER밴드.py" 절). 위치·4년 범위는 Python이 계산해 두고 화면은 필터·정렬·중앙값만 계산한다.
- 구성(실적 스크리닝과 같은 틀): 통계 카드 3개(수집 종목·비교 기간·시가총액 기준일) → 시장·"최근 4분기 흑자만"·32개 테마 칩 →
  ① 테마별 위치(종목수, PER·PBR 위치 중앙값, PER·PBR 중앙값, PER 4년 최저 아래 종목 수 — 행 클릭 시 아래 표가 그 테마로)
  ② 종목 표(시총·현재 PER·PER 4년 범위 막대·PER 위치·현재 PBR·PBR 막대·PBR 위치, 종목 클릭 시 연도별 순이익·PER·PBR 저점/고점 +
  현재 행 펼침). 기본 정렬 = PER 위치 낮은 순, 위치·PER·PBR 열은 첫 클릭이 낮은 순(시총은 큰 순).
- 범위 막대(`BandBar`): 회색 띠 = 4년 최저~최고, 점 = 현재. 현재가 범위 밖이면 축을 넓혀 띠 바깥에 점. 위치 색: 0% 미만 진한 파랑 배경,
  ≤25% 연한 파랑, ≥75% 연한 빨강, 100% 초과 진한 빨강(싸면 파랑·비싸면 빨강). 적자면 PER 칸에 "적자".
- CSS는 `.es-*` 위에 `.vb-*`만 얹음(`styles.css` 맨 끝 "PER,PBR 탭" 블록).

### StockAnalysis.jsx (2026-06-24 도입, 2026-06-25 종목 검색 + 손익계산서·재무상태표 연동 추가)
- "종목 분석" 탭의 내용. 맨 위에 종목명 검색창(`.stock-search`, `<input list=>` + `<datalist>`로
  자동완성)이 있고, 그 아래 기업개요·시장관심도·재무상태표·손익계산서 4개 버튼을 그리드로 표시
  (`.stock-analysis-tabs`, 데스크톱 4열 → 767px 이하 2열 `.stock-analysis-btn` 폰트/패딩도 같이
  축소 — 안 줄이면 2열 폭에서 "기업개요" 같은 4글자 라벨도 줄바꿈되어 깨짐, 직접 확인함).
  클릭하면 `active` 상태만 토글되고(파란 테두리+파란 글자) 해당 버튼의 뷰가 표시됨. 기존
  4번째 탭(현금흐름표)이 시장관심도로 교체됐고(`key: 'interest'`, 2026-07-11), 이후 기업개요
  바로 다음(2번째)로 순서 이동(2026-07-11). 기업개요는 아래 별도 절 참고, 시장관심도는
  "MarketInterestView" 절 참고.
- **시장관심도(`MarketInterestView`, 2026-07-11 도입)**: `active === 'interest'`가 되면
  `companyData`(이미 검색된 종목)의 `stock_code`/`name`으로 `/api/getStockMarketInterest`를
  **탭을 처음 열 때만** 지연 fetch(`interestData` state가 비어있을 때만 요청 — 다른 탭
  갔다 와도 같은 종목이면 재조회 안 함, 검색어를 바꿔 새로 검색하면 `runSearch()`가
  `interestData`를 `null`로 초기화해 다시 fetch되게 함). 세 구획으로 표시:
  1. **RS Score 최근 10주 추이** — "핫한 테마"/"카테고리 TOP5 추이"에 쓰던 `.cat-trend-wrap`/
     `.cat-trend-table`(가로 스크롤 + 왼쪽 라벨 열 고정) 패턴을 그대로 재사용해 새 CSS 없이
     구현 — 헤더 행은 주차별 기준일(`asOfDate`, `MM/DD`), 본문 행은 RS Score 값 1줄. 그 주
     계산 대상에서 빠졌던 주(신규상장 등)는 `-`로 표시.
  2. **최근 15거래일 등락률 상위 50 등장** — `.fin-card`/`.fin-row`(기업개요·재무제표
     탭과 같은 카드형 라벨-값 패턴)로 등장 횟수를, 그 아래 `.fin-dates`(신설, 작은 글씨
     회색)로 등장 날짜 목록을 쉼표로 나열.
  3. **카테고리 + 카테고리 TOP5 등장** — 같은 `.fin-card` 안에 이 종목의 현재 카테고리
     (`api/getStockMarketInterest.js`가 `ai_analysis` 1순위·`rs_category_cache` 2순위로
     찾은 값, 못 찾으면 "미분류")와, 그 카테고리가 최근 15거래일 등락률 TOP5 카테고리에
     든 횟수·날짜를 표시.
- **`target` prop으로 외부에서 검색 트리거**(2026-06-28 추가) — 거래대금·등락률 표의 "이동"
  버튼(`Tables.jsx`)이 `App.jsx`의 `stockJumpTarget` state를 채우면 그 값이 `target`으로
  전달돼, `useEffect([target])`가 검색창에 그 종목명을 채우고 검색을 자동 실행(`active`도
  `'overview'`로 맞춤). 폼 제출로 직접 검색하는 경로와 `runSearch(name)` 함수를 공유 —
  `handleSearch`(폼 제출)는 `runSearch(query.trim())`을 부르는 얇은 래퍼.
- **검색마다 분석 종목 목록을 새로 받아옴**(2026-06-28 추가) — `runSearch(name)`이 매칭을
  판단하기 전에 `/api/getCompanyOverview`를 다시 호출해 `companyList`를 갱신한다. 마운트
  시 한 번만 받아둔 목록을 계속 쓰면, 그 이후 서버에 새로 추가된 종목(`주도주분석.py` 일괄
  실행 등)을 모른 채 이미 분석돼 있는데도 즉석분석(느린 경로)을 타 버리는 문제가 있었음
  (사용자 제보 — "주도주분석.py 미리 돌려놔도 검색이 바로 안 보임"). `api/analyzeCompany.js`
  쪽도 이미 최신이면 재분석 없이 즉시 반환하도록 같이 고쳐서(ARCHITECTURE.md 참고) 이중으로
  방지.
- **검색어 대소문자 무시**(2026-07-12): `runSearch(name)`의 `companyList` 매칭을
  `c.name.toLowerCase()`로 비교 — 정확 일치를 부분일치보다 먼저 확인하는 순서는 그대로
  유지(짧은 회사명이 우연히 부분문자열로 포함돼 잘못 매칭되는 걸 막기 위해, `종목분석.py`의
  `find_corp_code()`와 동일한 원칙, [HISTORY.md](HISTORY.md) 2026-07-12 항목 참고).
- **손익계산서·재무상태표 연동**(2026-06-25): `IncomeStatementView`/`BalanceSheetView`가
  `companyData`(검색으로 받은 종목분석.py 출력)를 `data` prop으로 받아 `annual_financials`의
  가장 최근 연도 값으로 계산함(`lastAnnual()`). 손익계산서는 매출액·영업이익·영업이익률(영업이익
  ÷매출액)·당기순이익(억원 단위, `fmtEok()`)·주당순이익(DART가 직접 보고하는 `기본주당이익_DART`
  원본 값, `fmtWon()` — 기업개요의 연환산 EPS와는 다른 값). 재무상태표는 CAPEX·재고자산·
  매출채권·현금 비중(각 항목÷자산총계, `ratioOf()`)과 부채비율(부채총계÷자본총계), 선수금·
  자본금·자본잉여금·이익잉여금(억원)을 보여줌. **"CAPEX 비중"은 실제 CAPEX(투자 현금흐름)가
  아니라 유형자산(보유 자산 스냅샷)으로 근사** — DART 본문 재무제표에 CAPEX 흐름 항목이 없어
  종목분석.py가 수집하는 항목 중 가장 가까운 유형자산으로 대신함. 종목을 검색하기 전에는
  기업개요와 마찬가지로 "종목을 검색하세요" placeholder가 보임(이전에는 항상 `-`만 표시).
- **연도별 추이 차트**(2026-06-25 추가, 사용자 요청): 손익계산서·재무상태표 둘 다 단일 최근값
  카드 아래에 23·24·25년 연간 + 올해 진행 중인 최신 분기/반기보고서까지 최대 4개 기간의 추이를
  그래프로 보여줌(`allPeriods()` — `annual_financials`의 연도들 + `quarterly_financials`
  배열의 마지막 항목 1개를 라벨 `"YYYY N분기"`로 이어붙임). **올해 분기 값은 연환산하지 않고
  보고된 실제값 그대로 사용**(사용자 요청) — 기업개요 탭 PER(선행)의 연환산 EPS와는 의도적으로
  다른 계산. 차트는 의존성 없는 순수 SVG로 직접 구현한 `TrendChart`(`type="bar"`|`"line"`,
  `CandleChart`와 같은 패턴 — `viewBox` + 좌표 변환 함수, 외부 차트 라이브러리 미사용)이며,
  손익계산서는 ① 매출액·영업이익·당기순이익 묶음 막대(억원) ② 영업이익률 막대(%, 1계열)
  ③ ROE 막대(%, 1계열) ④ 주당순이익 막대(원, 1계열) 4개, 재무상태표는 ① CAPEX·재고자산·
  매출채권·현금 비중 꺾은선(%, 4계열) ② 부채비율 꺾은선(%) ③ 자본금·자본잉여금·이익잉여금
  묶음 막대(억원, 3계열) ④ 선수금 막대(억원, 1계열) 4개를 그림. **②~④는 2026-06-27 ROE
  라인 추가 당시 영업이익률·ROE 한 차트 + 주당순이익 별도 차트였다가, 2026-06-28에
  ROE·주당순이익을 한 차트로 합치는 시도(단위가 달라 `TrendChart`에 보조 y축까지 추가)를
  거쳤으나 결국 사용자가 세 지표 모두 독립된 단일 계열 막대 차트로 되돌리는 쪽을 선택함** —
  `ROE = 당기순이익 ÷ 지배기업소유주지분`(분기는 지배기업소유주지분이 없어 자본총계로
  대체). `TrendChart`의 보조 y축(`axis:'right'`) 지원은 이 되돌림으로 더 쓰는 곳이
  없어져 같이 제거함(아래 "TrendChart.jsx" 절 참고). **재무상태표의 선수금도 같은 날
  자본금·자본잉여금·이익잉여금 묶음 막대에서 별도 차트로 분리됨** — 선수금이 회사별로
  나머지 세 계열보다 자릿수가 훨씬 작은 경우가 많아 같은 차트에 묶으면 막대가 거의 안
  보이는 문제 때문(사용자 제보). 값이 둘 이상인 계열(매출액·영업이익·당기순이익,
  CAPEX 등 비중, 자본금 등)은 캔들차트의 이동평균선 범례(`.candle-legend`)와 같은 패턴의
  `.trend-legend`로 색상-라벨을 표시. **영업이익률·ROE·주당순이익·부채비율·선수금 5개 단일
  계열 차트 + 매출액·영업이익·당기순이익 막대, 자본금·자본잉여금·이익잉여금 막대 차트는
  표식/막대마다 값을 숫자로 같이 보여줌**(`TrendChart`의 `showValues` prop — 막대는
  높이만으로는 정확한 값을 확인하기 어렵다는 사용자 피드백으로 라인 차트(2026-06-27 먼저
  추가)에 이어 막대도 지원 추가됨. 자본금·자본잉여금·이익잉여금·선수금 묶음은 처음엔
  손익계산서 막대 차트 요청 범위 밖이라 `showValues`를 안 켰었는데, 선수금을 분리하면서
  사용자가 둘 다 켜달라고 요청해 2026-06-28에 같이 켬, 아래 "TrendChart.jsx" 절 참고). **분기
  EPS를 보여주려고 종목분석.py의 `fetch_quarters()`에
  `기본주당이익_DART` 추출을 새로 추가**했음 — 이 필드 추가 전에 분석해둔 종목은 4번째(올해
  분기) 포인트의 EPS만 비어 보이므로 `python 종목분석.py 종목명`을 한 번 더 실행해야 채워짐
  ([DATA_PIPELINE.md](DATA_PIPELINE.md) 참고).
- **종목 검색 흐름**(2026-06-25): 마운트 시 `/api/getCompanyOverview`(code 없이)로 분석된
  전체 종목 목록(`{name, stock_code}[]`)을 받아 `<datalist>`에 채워 자동완성을 지원함. 검색창에
  종목명을 입력 후 엔터/조회 버튼을 누르면 그 목록에서 이름이 정확히 일치(없으면 부분일치)하는
  종목을 찾아 `stock_code`로 `/api/getCompanyOverview?code=`를 다시 호출, 받은 문서를
  `companyData` state에 저장해 `CompanyOverviewView`에 `data` prop으로 넘김. 목록에 없으면
  "분석된 종목이 아닙니다. 먼저 `python 종목분석.py 종목명`을 실행하세요" 안내(`.stock-search-msg`)를
  보여줌 — 종목 검색 자체가 KRX 전종목을 대상으로 하는 게 아니라 **이미 종목분석.py로 분석해
  MongoDB `company_analysis`에 저장된 종목만** 대상이라는 점에 주의.

### CompanyOverviewView.jsx (2026-06-25 도입, "기업개요" 버튼)
- 시가총액(`price × sharesOutstanding`, **PER(후행) 바로 위에 2026-06-27 추가**, 사용자
  요청 — `fmtEok()`로 억원 단위 표시)·PER(후행/선행)·PBR·ROE·EV/EBITDA 6개 지표를
  `.fin-card`로 표시 후, "적정주가" 섹션에 PER법·
  PBR법·EV/EBITDA법·DCF법 4개 카드(`.val-grid`, 데스크톱 2열 → 767px 이하 1열)를 보여줌. 각
  카드는 가로 슬라이더(`<input type=range>`, `.val-slider-input`)로 목표 PER/PBR/EV·EBITDA
  배수 또는 WACC 할인율을 조절하면 적정주가가 실시간 재계산됨(React state, 헤드리스 브라우저로
  슬라이더 드래그 시 값이 실제로 바뀌는 것까지 확인함). **각 카드 맨 아래엔 `PriceRow`가
  현재가(왼쪽, `.val-current-price`, 회색)와 적정주가(오른쪽, `.val-fair-price`, 진한 글자)를
  같은 글자 크기(22px)로 나란히 보여줌**(`.val-price-row`, `justify-content: space-between`,
  2026-06-25 추가, 사용자 요청) — 적정주가만 있던 이전 `FairPrice`를 두 값을 같이 받는
  `PriceRow`로 교체. 현재가는 `CompanyOverviewView`가 `fin.price`(= `api/getCompanyOverview.js`가
  검색 시점에 KIS로 받아온 실시간 현재가)를 4개 카드 모두에 `currentPrice` prop으로 내려줌.
- **데이터는 `StockAnalysis.jsx`가 검색 결과로 받은 `data` prop**(종목분석.py 출력과 동일한
  구조: `quote`+`annual_financials`+`quarterly_financials`+`latest_report`) — 자체적으로
  fetch하거나 import하지 않는 순수 표시 컴포넌트. 이전에는 고정 샘플 1건(`src/data/
  companyOverviewSample.json`, 종목분석.py로 삼성전자를 실제로 돌려 받은 실데이터)을 직접
  import해 썼지만, 종목 검색이 연동되면서 그 파일은 삭제하고 props 기반으로 전환함(2026-06-25).
  `pickFinancials()`가 이 prop에서 계산에 필요한 값만 뽑아냄 — 계산 로직 자체는 변경 없음.
- **PER(선행) 연환산 규칙**(`annualizeNetIncome()`): 최신 보고서가 1분기보고서면 당기순이익
  ×4, 반기보고서면 ×2, 3분기보고서면 ×4/3, 사업보고서(연간 확정)면 그대로 — 사용자가 명시한
  단순 연환산 방식(작년 동기 대비 롤포워드가 아님, 종목분석.py에서 제거됐던 TTM 계산과는
  다른 더 단순한 방식으로 의도적으로 채택, 2026-06-25).
- **DCF법은 "간단한 고정 전제"로 단순화**(사용자 요청, 2026-06-25): 연환산 당기순이익을 FCF
  대용으로 써서 고정 성장률 3%·5년 투자기간·영구성장률 2%로 터미널 밸류를 구하고, WACC만
  슬라이더로 조절(`DCF_GROWTH_RATE`/`DCF_TERMINAL_GROWTH`/`DCF_YEARS` 상수). 실제 CAPEX·
  순운전자본 변동은 반영하지 않은 근사치 — WACC 슬라이더 최솟값(4%)은 영구성장률(2%)보다
  항상 높게 둬서 0으로 나누는 걸 방지.

### Header.jsx
- 제목 + 현재 보고 있는 날짜 표시 (이제 `.app-top` 안에서 TopTabs와 함께 sticky)
- 제목 텍스트는 "GM Investment"(2026-06-23, `header-title`만 변경) — 부제 줄(`header-sub`,
  날짜/업로드 안내)은 그대로 유지. **TopTabs의 첫 번째 탭 이름("주식 거래대금·등락률 분석")과
  브라우저 탭 타이틀(`index.html`)은 별개 요소라 안 바뀌었음** — 의도된 동작, 둘을 같은 텍스트로
  맞추려는 작업이 아니라 헤더 브랜딩만 바꾸는 요청이었음

### Calendar.jsx
- localStorage `analysis_dates` + MongoDB `serverDates` 합쳐서 초록 점 표시
- 날짜 클릭 → localStorage 우선(단, `_v === CACHE_VERSION`일 때만, [DATA_PIPELINE.md](DATA_PIPELINE.md) 참고),
  없으면 MongoDB에서 로드 후 localStorage 캐시
- 주간(W##) 클릭 → 주간 요약 표시(코스피/코스닥) + **주간 거래대금/등락률 상위 50 표**
  (2026-06-27 추가) — `App.jsx`의 `onWeekClick`이 `weeklyIdx`(마운트 시 1회 받은 가벼운
  요약, kospi/kosdaq/lastTradingDate만)로 카드부터 즉시 띄우고, `/api/getData?week=`을
  새로 호출(지연 조회)해 그 주차에 `vol`/`rate`가 있으면 "주간 종목 데이터" 표를 추가로
  띄움. `Tables.jsx`를 그대로 재사용하되 `showHigh60Rate={false}`를 넘겨 "60일
  신고가대비" 열 자체를 표에서 뺌(2026-06-27 변경 — `주간분석.py`가 이 필드를 계산하지
  않아 전부 `-`로만 채워지던 빈 열이라 숨김으로 정리, 그 전에는 `high60Rate`만 비운 채
  `-`로 표시했었음). 반대로 `showCategory`는 켜서(2026-06-28 추가, 사용자 요청) "카테고리"
  열을 보여줌 — 일간 `vol`/`rate`에는 `카테고리` 필드가 전혀 없지만(일간은 카테고리를
  `ai_analysis` 쪽에서만 들고 프론트에서 종목명으로 매칭, 위 "거래대금·등락률 카테고리
  비중" 절 참고) 주간 `vol`/`rate`는 `주간분석.py`가 매칭한 `카테고리`를 항목에 직접
  박아두므로([DATA_PIPELINE.md](DATA_PIPELINE.md)의 "주간분석.py" 절 8번 참고) 곧바로
  표에 꽂아 보여줄 수 있음(`showHigh60Rate`와 정반대로, 일간은 기본 꺼짐·주간만 켬).
  일간 표(`showMain`)와는 형제 블록으로
  서로 배타적으로만 보임. `vol`/`rate`가 없는 과거 주차(2026-06-27 이전)는 표 없이 지수
  카드만 보임 — 의도된 동작, 백필 안 함.

### IndexSummary.jsx
- 달력 바로 아래, "오늘의 코스피/코스닥" 제목 + 2칸 그리드
- 각 칸: 라벨 → 큰 종가 → 변동 줄(`+199.60 (2.25%)` 형식, 상승 빨강/하락 파랑)
- `indices`가 없는 날짜(옛 데이터)는 아무것도 렌더링 안 함
- 각 칸의 변동 줄 아래에 추세 3조건 체크리스트(`50일선 위`/`50일선 상승`/`200일선 상승`,
  충족 ✓ 빨강 마크·진한 글씨 / 미충족 ✗ 회색, 2026-09-30 추가) — `indices.kospi|kosdaq.trend`가
  있을 때만 표시. 주간·월간 카드와 `trend`가 없는 과거 날짜는 체크리스트 없이 기존 모습 그대로.
  계산 로직은 [DATA_PIPELINE.md](DATA_PIPELINE.md) `fetch_index_trend` 참고
- 그 아래(구분선 후)에 시장 바닥 신호 2줄(2026-09-30 추가): `셀링 클라이맥스` — 오늘 해당(빨강)/미해당,
  `FTD` — 오늘 발생(빨강)/`반등 N일차`(빨강)/미해당, 각각 `· 최근 M/D`(마지막 발생일, 없으면 생략).
  `indices.kospi|kosdaq.signals`가 있을 때만 표시. 판정 기준은 DATA_PIPELINE.md 참고

### Analysis.jsx — 5개 섹션
1. **핫한 테마** (ThemeTable)
   - 표 컬럼 순서: 테마 태그 | 핵심 재료 | 주요 종목 (전체 가운데 정렬)
   - `aiAnalysis.테마` 배열에서 렌더링
2. **거래대금 카테고리 TOP5 추이**(`CategoryRankTrend`, 2026-06-25 도입, 2026-06-28
   꺾은선 그래프→표로 전면 교체) — "시장이 지금 어떤 섹터에 주목하는지, 날마다 어떻게
   바뀌는지 한눈에" 보고 싶다는 사용자 요청. **처음엔 `테마` 배열(하루 최대 6개 요약 태그)의
   `카테고리` 등장 빈도를 14일치 꺾은선 그래프로 보여줬는데, 사용자가 "그날 거래대금 상위
   50 종목의 카테고리별 종목 수 TOP5를 날짜별 표로" 보여달라고 요청해 집계 기준과 표시
   방식 둘 다 바꿈**. `App.jsx`가 마운트 시 1회 `/api/getThemeTrend?days=30`(`테마`가 아니라
   `analysis.거래대금`/`analysis.등락률` 배열, 종목명+카테고리)을 받아 `themeTrend` prop으로
   내려주고(날짜 캘린더 선택과 무관 — "현재 펄스"). `Analysis.jsx`의 `rankCategoriesByDay()`가
   그날 거래대금 50종목의 카테고리별 종목 수를 세어(기타 제외 — `CategoryPieCarousel`과
   동일하게 진짜 섹터만 순위 경쟁) 상위 5개를 순위대로 뽑고, `buildCategoryRankTrend(days,
   field)`가 카테고리 데이터가 있는 날짜만 남겨(과거 미백필 날짜는 통째로 제외, 6/15~6/24
   8일치가 여기 해당 — 백필 안 하기로 확정) 표시할 날짜 수(15)보다 하루 더 가져와 **맨
   왼쪽(가장 오래된) 보이는 칸도 전날과 정확히 비교**할 수 있게 한다(그 1일치는 비교 전용
   baseline으로만 쓰고 화면엔 안 그림 — 보이는 유효 날짜가 15일이 안 되면 baseline 없이
   있는 만큼만 표시, 그래서 2026-06-28 현재는 실제로 2~3칸만 보이다가 날이 지날수록
   자연히 15칸까지 늘어남). **표 형태**(`CategoryRankTrendTable` 컴포넌트): 행=순위
   1~5위(맨 왼쪽 고정 열, `.cat-trend-rank-col`, `position: sticky`), 열=날짜(가로
   스크롤 — 캐러셀처럼 페이지 단위로 스냅하는 게 아니라 그냥 옆으로 길게 스크롤하는 일반
   표). 각 칸은 "카테고리명(종목 수)"를 보여주고, **전날 대비 순위가 오르면 빨간 글씨
   (`.cat-trend-up`, `var(--c-up)`), 내리면 파란 글씨(`.cat-trend-down`,
   `var(--c-down)`)** — 국내 증시 관행대로 오르면 빨강·내리면 파랑(주가 등락 색과 동일
   토큰 재사용). **CSS 명시도 버그로 이 색이 안 보이던 적이 있었음**(2026-06-29 발견·수정
   — 직접 확인): `.cat-trend-table td { color: var(--c-heading); ... }`가 `.cat-trend-up`/
   `.cat-trend-down`보다 셀렉터 명시도가 더 높아(`td` 엘리먼트가 더 붙음) 소스 순서와
   무관하게 항상 그 `color`를 덮어썼음 — 그 규칙엔 `font-weight`가 없어서 굵게는 정상
   보이는데 색만 항상 기본값(`--c-heading`)으로 남아 사용자가 "굵은 글씨만 보이고 색은
   안 바뀐다"고 제보해 발견함. **수정**: `.cat-trend-up`/`.cat-trend-down`/`.cat-trend-new`
   셀렉터에 `td`를 같이 넣어(`.cat-trend-table td.cat-trend-up` 등) 명시도를 그 규칙과
   같거나 높게 맞춤. **전날 TOP5에 없다가 새로 진입하면 초록 배경**(`.cat-trend-new`, 기존
   `--c-success` 톤을 옅게 재사용). `ThemeTable` 바로 아래, "주요 뉴스" 위에 위치.
   카테고리 데이터가 전혀 없으면 섹션 자체를 조용히 숨김 — `null`을 임의로 "기타"로
   채우지 않음. **같은 표를 등락률 기준으로도 바로 아래에 하나 더 보여줌**(2026-06-28
   추가, 사용자 요청 — "거래대금 추이 아래에 등락률 카테고리 TOP5 추이도") —
   `buildCategoryRankTrend(days, '거래대금')`/`buildCategoryRankTrend(days, '등락률')`를
   각각 호출해 `<CategoryRankTrendTable>`을 두 번 렌더링하는 구조로 바꿈(이전엔 `field`
   인자 없이 `거래대금`만 하드코딩). 이를 위해 `/api/getThemeTrend.js`도 projection에
   `analysis.등락률`을 추가하고 응답의 `days[].등락률`로 같이 내려줌. 두 표는 서로
   독립적으로 데이터 유무를 판단해 숨김 — 한쪽만 그 날짜에 카테고리가 없어도 다른 쪽은
   정상 표시될 수 있음.
3. **거래대금·등락률 카테고리 비중**(`CategoryPieCarousel`, 2026-06-26 도입) — 선택한 날짜의
   거래대금/등락률 상위 50이 어떤 섹터에 쏠렸는지 도넛 차트 2장으로 보여줌(어느 섹터에
   수급이 쏠렸는지 한눈에 보고 싶다는 사용자 요청). 위의 거래대금 카테고리 TOP5 추이(여러
   날짜를 한 표로 비교)와 달리 현재 선택된 날짜 하나만의 스냅샷이라 별도 API 호출 없이
   이미 로드된 `vol`/`rate`(숫자,
   `App.jsx`가 보유, 새로 `Analysis`에 prop으로 전달)와 `aiAnalysis.거래대금`/`등락률`(종목명+
   카테고리)을 종목명으로 매칭해 집계. **카테고리별 결과는 금액/등락률 합산 비중(%)이 아니라
   "50개 중 몇 종목"인지 단순 종목 수**(2026-06-26 추가 변경 — 처음엔 거래대금=금액 합산,
   등락률=등락률(%) 합산으로 서로 다른 가중치를 썼으나, 사용자가 직관적인 종목 수 표시를
   요청해 두 차트 모두 동일하게 "카테고리별 종목 개수"로 통일함). 공유 순수 함수
   `aggregateByCategory(items, aiItems)`가 양쪽 다 처리(이제 가중치 차이가 없어 `valueKey`
   인자도 제거됨). 카테고리별 종목 수를 내림차순 정렬해 상위 5개 카테고리만 색을 칠하고
   나머지(소수 카테고리 + 카테고리 없는/매칭 안 된 종목)는 모두 "기타" 한 슬라이스로 합쳐
   도넛 차트(`PieChart.jsx`, TrendChart처럼 의존성 없는 순수 SVG)로 보여줌. 도넛 슬라이스
   크기·범례 모두 이 종목 수 기준(원래 % 표시이던 자리에 `{count}개` 표시). **범례의 카테고리
   이름을 클릭하면 그 카테고리에 속한 종목명 목록이 바로 아래에 펼쳐짐**(2026-06-26 추가 —
   `Tables.jsx`에서 종목 행 클릭 시 차트가 인라인으로 펼쳐지는 것과 같은 아코디언 패턴,
   다시 클릭하면 접힘). 카테고리당 펼침 상태는 `PieChart` 컴포넌트(도넛 하나당 하나) 내부에서
   독립적으로 관리. **펼쳐진 종목명 중 `신규카테고리후보`가 있는 종목은 빨간색(`var(--c-up)`)
   으로 표시**(2026-06-27 추가, `.pie-candidate`) — 기존 21개 카테고리 어디에도 잘 안 맞아
   "기타"로 분류했지만 새 카테고리가 필요해 보이는 종목을 시각적으로 표시해두는 용도
   ([DATA_PIPELINE.md](DATA_PIPELINE.md)의 "새 카테고리가 필요해 보이면..." 절 참고), 호버 시
   제안하는 카테고리 이름이 네이티브 툴팁(`title`)으로 보임. **두 차트는 `.pie-carousel`
   (CSS `scroll-snap`)로 한 화면에 하나씩 배치돼
   가로로 스와이프하며 전환**(거래대금 ↔ 등락률), 아래 점 2개로 현재 페이지 표시. **점은
   클릭/탭으로도 페이지 이동 가능**(`scrollTo({ behavior: 'smooth' })`, 2026-06-26 추가 —
   스크롤바를 숨겨놔서 터치 스와이프가 없는 데스크톱 마우스 환경에서는 스와이프 말고 페이지를
   옮길 방법이 전혀 없었던 문제를 보완). `vol`/`rate`가 아직 없거나(날짜 미선택) 그날
   카테고리가 둘 다 하나도 없으면 섹션 자체를 조용히 숨김 — 한쪽만 데이터가 없으면 그
   페이지만 빈 채로 캐러셀은 정상 동작.
   - **주차(W##) 클릭 시 "주간 거래대금·등락률 카테고리 비중"도 이 컴포넌트를 그대로
     재사용**(2026-06-27 추가, 사용자 요청) — `Analysis.jsx`가 `CategoryPieCarousel`을
     named export로 추가하고 `App.jsx`가 `Tables.jsx`처럼 직접 import해서 씀(별도
     주간용 차트 컴포넌트를 새로 만들지 않음). 일간은 따로 존재하는 `aiAnalysis.거래대금`/
     `등락률`(Claude/Codex가 생성)을 매칭용 카테고리 소스로 쓰지만, 주간분석.py는
     Claude/Codex를 호출하지 않아 그런 문서가 없다 — 대신 `App.jsx`의
     `toWeeklyAiItems()`가 `weekVolRate.vol`/`.rate` 자신(주간분석.py가 그 주 일간
     `ai_analysis`에서 이미 찾아 `카테고리`/`신규카테고리후보`를 채워둠,
     [DATA_PIPELINE.md](DATA_PIPELINE.md)의 "주간분석.py" 절 8번 참고)을
     `{종목명, 카테고리, 신규카테고리후보}` 모양으로 변환해 `aiAnalysis` prop 자리에
     대신 넣어준다(카테고리 없는 항목은 걸러내 `aggregateByCategory`가 일간과 동일하게
     "기타" 폴백·"데이터 전혀 없으면 섹션 숨김"을 그대로 적용하게 함). `CategoryRankTrend`
     (거래대금 카테고리 TOP5 추이)는 주간에는 추가하지 않음 — 일간 날짜별 추이 전용이라
     주간 스냅샷 하나에는 의미가 없음.
4. **주요 뉴스** (AiPanels)
   - 좌측 패널: 거래대금 상위 / 우측 패널: 등락률 상위
   - 모바일: 거래대금/등락률 탭 전환
   - 각 종목 카드: 종목명 + 테마 태그, 그 아래 `상승원인` 내용만 표시(2026-06-22부터 — `한줄요약`/
     `트리거` 필드와 "원인" 라벨 자체를 제거하고 원인 텍스트만 보여줌, [DATA_PIPELINE.md](DATA_PIPELINE.md) 참고)
5. **분석 결과** (N파일 업로드 시, 현재 미사용)

### TrendChart.jsx (2026-06-25, StockAnalysis.jsx에서 추출)
의존성 없는 순수 SVG 추이 차트(`{periods, metrics, type:'bar'|'line', title, showValues,
valueFormatter}`) — 원래 종목 분석 탭의 재무 추이(연도별 매출액·영업이익 등) 전용으로
`StockAnalysis.jsx` 안에 있었는데, 당시 "테마 카테고리 추이"에도 같은 모양(기간×지표)이
필요해져서 별도 파일로 분리하고 두 곳에서 import했음(**2026-06-28부터는 그 기능이 표 기반
`CategoryRankTrend`로 교체돼 `Analysis.jsx`에서는 더 이상 `TrendChart`를 안 씀** — 지금은
`StockAnalysis.jsx`의 재무 추이 차트만 사용, 파일을 다시 합치진 않음). 종목/날짜 등 특정
도메인 로직이 전혀 없는 범용 컴포넌트라 추출에 따른 동작 변화 없음. 팔레트 `TREND_PALETTE`
도 같이 옮기며 4색 → 6색으로 확장(`MAX_THEMES=6`과 정합) — 기존 재무 추이 차트는 여전히
4계열까지만 쓰므로 영향 없음. **`showValues`(불 옵션, 2026-06-27 `type="line"`용으로 먼저
추가)**를 켜면 라인 차트는 각 표식(circle) 바로 위에, 막대 차트(`type="bar"`, 같은 날
추가)는 각 막대 바로 위에 `valueFormatter(value)`(기본값 `v => v.toFixed(1)`, 호출 쪽이
`fmtN`/`fmtPct`/`fmtWon` 등으로 보통 오버라이드)로 포맷한 값을 작은 텍스트
(`.trend-point-label`, 9유닛, 막대는 `m.color`로 칠해 어느 계열 값인지 라인 차트와
동일하게 색으로 구분)로 같이 그림. **`showValues`일 때 내부 좌표계 높이(`H`)도 130→240, 위쪽 여백(`PAD_T`)도
10→24로 늘림**(2026-06-27 — 처음엔 `PAD_T`만 늘렸는데, 두 계열의 값이 서로 가까우면(예:
ROE·영업이익률 차이가 2%p 정도) 라벨끼리 겹치는 문제가 있었음. `viewBox`는 그대로 두고 CSS
렌더 높이만 키우는 방식은 효과가 없다 — `preserveAspectRatio="none"`이라 글꼴(9유닛)과
점 사이 간격이 같은 비율로 같이 늘어나서 상대적 겹침 정도가 똑같이 유지됨. 그래서 내부
좌표계(`H`)를 실제로 키워 플롯 영역을 넓히고, `<svg>`의 렌더 높이도 `style={{height:H}}`로
`H`와 항상 1:1 맞춰서(글꼴·점 크기는 화면에서 그대로, 점 사이 간격만 넓어짐) 라벨 겹침을
줄임). 기본값은 꺼짐이라 기존 차트(자산 구성비 추이 등)는 영향 없고,
`IncomeStatementView`의 영업이익률·ROE·주당순이익·부채비율 4개 단일 계열 차트만
명시적으로 켬. (2026-06-28 한때 ROE·주당순이익을 한 차트로 합치면서 `metrics[i].axis:
'right'` 보조 y축을 추가했었으나, 결국 세 지표를 다시 독립된 차트로 되돌리며 쓰는 곳이
없어져 같이 제거함 — 다시 필요해지면 이 시점의 git 히스토리 참고.)

### PieChart.jsx (2026-06-26 신규)
의존성 없는 순수 SVG **도넛** 차트(`{slices:[{label,members,count,pct,color}], title}`,
`members:[{name,candidate}]`) —
"거래대금·등락률 카테고리 비중"(`CategoryPieCarousel`) 전용. `TrendChart`와 가장 큰 차이는
**원이 일그러지지 않게 정사각형 viewBox를 쓰고 `preserveAspectRatio`를 기본값(`xMidYMid
meet`)으로 둔다는 점**(`TrendChart`는 막대/꺾은선이라 `none`으로 비균일하게 늘려도 무방했지만,
원은 그러면 타원이 됨). 중앙에 구멍을 둔 도넛 형태(파이 아님, `innerR = outerR * 0.6`)이고,
슬라이스가 1개인 경우 SVG arc로 360도를 한 번에 못 그리는 한계를 피하려고 `<circle>`
두 개(채우기+구멍)로 대신 그림. 색상은 호출 쪽이 슬라이스마다 미리 정해서 넘기고(`TrendChart`
처럼 자체적으로 팔레트를 고르지 않음), "기타" 슬라이스는 `TREND_PALETTE[5]`가 아니라
`var(--c-muted)` 회색을 써서 진짜 상위 5개 섹터와 동급으로 안 보이게 시각적으로 구분.
슬라이스 크기(`pct`, 내부 arc 각도 계산용)는 여전히 비율이지만 화면에 보여주는 숫자는
`count`(종목 수)이며, `%` 표시는 더 이상 쓰지 않는다(처음엔 % 표시였으나 사용자가 종목
개수 표시로 변경 요청). `members`(그 카테고리에 속한 종목 배열, 각 `{name, candidate}`)도
슬라이스마다 갖고 있어, 범례의 카테고리 이름을 클릭하면 `PieChart` 내부 `expanded` state로
그 슬라이스의 `members`를 펼쳐서 보여줌(`Tables.jsx`의 행 클릭 → 인라인 차트 펼침과 같은
아코디언 패턴, 도넛마다 독립적인 펼침 상태). `candidate`(`신규카테고리후보` 값)가 있는
종목은 펼친 목록에서 빨간색(`.pie-candidate`, `var(--c-up)`)으로 표시하고 호버 시 제안
카테고리 이름을 `title` 툴팁으로 보여줌(2026-06-27 추가).

### RsRankingView.jsx + RsRankTable.jsx (2026-07-11 도입, 같은 날 주간뷰 → 독립 탭으로 이동)
- **"RS랭킹" 탭의 내용.** `RsRankingView.jsx`가 이 탭의 소유 컴포넌트(`StockAnalysis.jsx`와
  같은 패턴 — App.jsx의 상태 관리 없이 컴포넌트 자체가 마운트 시 `/api/getRsRanking`을
  fetch)이고, `RsRankTable.jsx`는 그 결과를 받아 표로만 그리는 순수 표시 컴포넌트로 분리돼
  있다. 원래(2026-07-11 도입 당일) `RsRankTable`은 주간뷰(카테고리 비중 도넛 ~ 주간 종목
  데이터 표 사이, `EtfRankTable` 다음)에 있었으나, RS Score 계산이 `주간분석.py`에서
  `rs랭킹.py`로 분리되며 표시 위치도 같은 날 독립 탭으로 옮겨졌다(주간 종목 데이터 페이지
  에는 더 이상 표시 안 함, [HISTORY.md](HISTORY.md) 참고).
- `RsRankTable`은 `EtfRankTable.jsx`와 같은 `.tbl-card`/`.tbl-wrap` 패턴을 재사용한 카드형
  표 — `rs_ranking` 컬렉션의 `rsRank` 배열(`rs랭킹.py`의 `rs_ranking()`이 산출 — RS Score
  백분위 90 이상만 이미 필터링·정렬돼 내려옴, 도입 당일 80으로 시작했다가 카테고리
  미분류 종목이 364개로 너무 많이 나와 90으로 상향, [DATA_PIPELINE.md](DATA_PIPELINE.md)
  "rs랭킹.py" 절 참고)를 그대로 받아 순위·종목명·RS Score·카테고리 4열로 표시.
  **"100점부터 90점까지 위아래로 스크롤"** 요구사항은 별도 CSS 없이 `.tbl-wrap`의 기존
  `overflow-y: auto; max-height: 790px`와 `thead th`의 기존 `position: sticky` 스타일
  (둘 다 `styles.css`에 이미 있던 범용 규칙)만으로 충족됨 — 헤더가 스크롤 중에도 고정되어
  보임. 컬럼 클릭 정렬은 `EtfRankTable`과 동일한 패턴(기본 정렬은 `rank` 오름차순).
  `카테고리`가 없는 종목(과거 `ai_analysis`/`rs_category_cache` 모두에서 못 찾은 경우)은
  `-`로 표시 — `Tables.jsx`의 `showCategory` 열과 동일한 처리.
- **날짜/주차 선택 없이 항상 "지금 기준" 최신 결과만 보여줌**(달력과 무관) — `rsRank`가
  비어있으면(`rs랭킹.py`를 아직 한 번도 실행 안 한 경우) "RS Score 랭킹 데이터가 아직
  없습니다. rs랭킹.py를 먼저 실행해 주세요" placeholder를 표시. `RsRankingView`는 이
  fetch가 끝나기 전까지 "불러오는 중..." placeholder를, 실패 시 "조회 중 오류가
  발생했습니다" placeholder를 별도로 보여준다.

### Tables.jsx
- **주차(W##) 클릭 시 "주간 종목 데이터"도 이 컴포넌트를 그대로 재사용**(2026-06-27 추가,
  `App.jsx` 참고) — 별도 주간용 표 컴포넌트를 새로 만들지 않고, `주간분석.py`가 만드는
  주간 `vol`/`rate` 항목의 필드 모양을 일간(`stock_data`)과 동일하게 맞춰서
  `<Tables vol={weekVolRate.vol} rate={weekVolRate.rate} .../>`로 그대로 넘김. 일간
  표와 정렬(`sortV`/`sortR`)·탭(`tab`) 상태도 공유(두 표는 항상 배타적으로만 보이므로
  안전). **`showHigh60Rate` prop**(기본값 `true`, `VolTable`/`RateTable`에 그대로
  전달)으로 "60일 신고가대비" 열 자체를 표에서 뺄 수 있음 — 주간 호출만
  `showHigh60Rate={false}`를 넘김(2026-06-27 변경, 사용자 요청). `주간분석.py`가 이
  필드를 계산하지 않아 전부 `-`로만 채워지는 빈 열이었는데, 처음엔(`high60Rate`만
  비워서) `-`로 표시했다가 이번에 열 자체를 숨기는 쪽으로 바꿈 — `th`/`td` 모두
  조건부 렌더링하고, 펼친 차트 행의 `colSpan`도 열이 빠진 만큼 1씩 줄임. **`showCategory`
  prop**(기본값 `false`, 2026-06-28 추가)은 정반대로 주간 호출만 켜서(`showCategory`로
  단축 전달, JSX에서 `showCategory={true}`와 동일) "카테고리" 열을 추가함 — 일간
  `vol`/`rate`에는 이 필드가 없어 기본 꺼짐. 거래대금 표는 등락률 열과 거래대금/시가총액
  열 사이, 등락률 표는 등락률 열과 종목분석 열 사이에 들어가며, 값이 없으면(그 종목이
  카테고리 매칭에 실패한 경우) `-`로 표시. `colSpan`은 `showHigh60Rate`·`showCategory`
  둘 다 독립적으로 1씩 더해 계산(`7 + (showHigh60Rate?1:0) + (showCategory?1:0)` 형태 —
  거래대금 표 기본 7, 등락률 표 기본 5에서 시작).
- 거래대금/시가총액 카드(구 Cards.jsx) 제거됨(2026-06-22) — 그 핵심 지표(`tradingVolume/marketCap`
  비율)는 거래대금 표의 한 열로 옮김. WICS 업종 분포 카드도 그 전에 이미 제거됨
  ([HISTORY.md](HISTORY.md) 참고)
- 거래대금·등락률 탭 전환 (모바일)
- 컬럼 클릭 정렬 (asc/desc)
- **거래대금 컬럼**: 순위 | 종목명 | 현재가 | 등락률 | 60일 신고가대비 | 거래대금/시가총액 | 거래대금
  | 종목분석(2026-06-28 추가)
  (거래대금/시가총액 열은 처음엔 맨 앞이었다가 2026-06-22에 60일 신고가대비와 거래대금 사이로
  옮김 — 순위·종목명이 다시 표준 위치라 별도 CSS 재매핑 불필요해짐)
- **등락률 컬럼**: 순위 | 종목명 | 현재가 | 등락률 | 60일 신고가대비 | 종목분석(2026-06-28 추가)
  (위 두 컬럼 목록은 일간 표 기준 — 주간 표는 `showHigh60Rate={false}`라 60일 신고가대비
  열이 통째로 빠지고, 대신 `showCategory`로 "카테고리" 열이 추가돼 거래대금 표는 등락률·
  거래대금/시가총액 사이, 등락률 표는 등락률·종목분석 사이에 들어감, 2026-06-28 추가)
- **"종목분석" 열 — "이동" 버튼**(2026-06-28, 사용자 요청): 누르면 "종목 분석" 탭으로
  전환되고 그 종목명으로 자동 검색돼 기업개요가 바로 보임. `App.jsx`가
  `stockJumpTarget`({name, ts} — ts는 같은 종목을 연달아 눌러도 항상 새 객체가 되게 하는
  용도) state를 갖고 `<Tables onJumpToStock={...}>`(버튼 클릭 시 이 state를 채우고
  `topTab`을 `'stock'`으로 전환)와 `<StockAnalysis target={stockJumpTarget}>`에 모두
  내려준다. `StockAnalysis.jsx`는 `target`이 바뀔 때마다 `useEffect`로 검색창에 그 이름을
  채우고 기존 검색 로직(`runSearch`, 폼 제출 핸들러와 공유)을 그대로 실행 — 이미 분석된
  종목이면 즉시 표시, 아니면 `api/analyzeCompany`로 즉석분석(2026-06-27 도입) 후 표시.
  버튼 클릭이 행의 차트 펼침 토글을 같이 발동시키지 않도록 `onClick`에서
  `e.stopPropagation()` 호출.
- 등락률 표 제목 옆에 "(거래대금 300억 이상)" 보조 설명 표시(2026-06-22, `.tbl-head-note`) —
  후보 종목 필터 기준(`RATE_MIN_AMOUNT`)을 화면에도 명시 ([DATA_PIPELINE.md](DATA_PIPELINE.md) 참고)
- 60일 신고가대비(`high60Rate`): 항상 0% 이하(0 = 60일 신고가), 데이터 없으면 '-'
  ([DATA_PIPELINE.md](DATA_PIPELINE.md) 참고)
- 상한가 행: `limit-up` 클래스 (연한 빨강 배경)
- 행 클릭 → 그 표 내부의 `expandedCode` state 토글 → 클릭한 행 바로 아래에 인라인 아코디언
  행(`<tr class="chart-row">`, colSpan으로 표 전체 폭)으로 차트 패널 표시. 같은 행 재클릭 시
  접힘. 거래대금·등락률 표는 각각 독립된 펼침 상태를 가짐(전역 공유 아님 — 2026-06-22 모달에서
  전환)
- **모바일 차트 잘림 버그 수정** (2026-06-23): 좁은 화면에서는 `tbody td`가 `white-space: nowrap`
  이라 표 자체가 카드 폭보다 넓어져 `.tbl-wrap`이 가로 스크롤된다. 펼쳐진 차트 행도 같은
  `<td colSpan>` 안에 있어서 표가 넓어진 만큼 같이 넓어져 카드 밖으로 잘려 보이는 문제가 있었음
  (표 셀의 `width`는 CSS만으로 줄일 수 없음 — 헤드리스 브라우저로 직접 재현·검증함). `Tables.jsx`의
  `useCardWidth` 훅이 `ResizeObserver`로 `.tbl-card`의 실제 폭(표 오버플로 영향 없음)을 측정해
  `StockChartPanel`에 `maxWidth`로 내려주고, `.chart-panel-body`에 `position: sticky; left: 0`을
  줘서 표를 가로로 스크롤해도 차트는 항상 카드 폭에 맞춰 고정 표시됨

### StockChartPanel.jsx
- 거래대금·등락률 표의 종목 행 클릭 시 그 행 바로 아래에 인라인으로 펼쳐짐(모달 아님).
  날짜/주간이 바뀌면(`vol`/`rate` 데이터 변경) 펼쳐진 행은 자동으로 접힘(VolTable/RateTable
  내부 `useEffect`)
- `/api/candles?symbol=&date=&period=`로 일봉/주봉 조회 (KIS Open API 실시간, 실패 시 토스 캐시 폴백
  — [DATA_PIPELINE.md](DATA_PIPELINE.md) 참고) → SVG **OHLC 바차트**로 직접 렌더링 (차트 라이브러리 미사용)
  - 양봉(상승) 검정 `#000000`, 음봉(하락) 빨강 `#f04452` — 이 차트 전용 색상, 전역 `--c-up`/`--c-down`과는 무관
- **일봉/주봉 탭** (`PERIOD_TABS`): 일봉은 5일선·20일선, 주봉은 5주선·10주선 이동평균선 표시
  (5일선·5주선 파란 `#3182f6`, 20일선·10주선 보라 `#9b59b6`)
  - 표시 구간(60개) 양 끝까지 끊김 없이 그려지도록, 캐싱된 캔들 중 앞부분은 MA 계산에만 쓰고 차트엔 안 그림
- 가격축은 로그 스케일(2026-06-22) — OHLC 바·이동평균선 공통으로 `y()`가 로그 보간을 씀.
  거래량 막대는 선형 유지
- 차트 아래 시가·고가·저가·거래량 텍스트 요약은 제거됨 — 대신 캔들 바로 아래에 일별 거래량
  막대를 같은 x축으로 정렬해 표시(양봉 검정/음봉 빨강, 캔들과 동일 기준)

---

## Toss 디자인 토큰

```css
--c-primary:   #3182f6;
--c-up:        #f04452;
--c-down:      #3182f6;
--c-success:   #03b26c;
--c-limit-bg:  #fff0f1;
```

---

## 반응형

- 767px 이하: 거래대금·등락률 표 1열 + `seg-tabs`로 탭 전환
- 768px 이상: 거래대금·등락률 표 2열(`tables-grid`)
- 인라인 차트(`StockChartPanel`)는 폭이 표가 아니라 `.tbl-card` 측정값을 따르므로 767px 이하에서
  표가 가로 스크롤돼도 잘리지 않음(위 Tables.jsx "모바일 차트 잘림 버그 수정" 참고)
