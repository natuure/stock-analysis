# 데이터 파이프라인 — Python 스크립트·수집 로직·데이터 구조

## 전체 데이터 흐름 (요약)

```
python 뉴스분석.py  ← 장마감 후 실행
    ├── FinanceDataReader로 전종목 + 코스피/코스닥 지수 수집
    ├── MongoDB stock_data 컬렉션 저장
    ├── 토스증권 캔들 미리 조회 → MongoDB candles 컬렉션 캐싱 (KIS 장애 시 폴백용)
    ├── Naver 뉴스 API 검색
    └── 분석결과/뉴스데이터_YYYYMMDD.json 저장
         ↓
Claude Code "분석해줘" 요청 → 분석결과/분석결과_YYYY-MM-DD.json 생성
         ↓
python 저장분석.py → MongoDB ai_analysis 컬렉션 저장
    └── 저장 성공 직후 유튜브카드.generate_cards() 자동 호출
          → Youtube/{date}/ 폴더에 16:9 카드(.html+.png) 생성(try/except라 실패해도 저장
            자체는 안 막힘). 일간 쇼츠(9:16)는 2026-10-03부터 자동 생성 안 함(수동 --shorts만)
    └── 이어서 인스타그램망각.run(date) 자동 호출
          → 인스타그램(망각)/output/{date}/ 폴더에 today·m3·m6 캐러셀 생성(실패해도 저장은 안 막힘)

python 주간분석.py  ← 아무 때나 실행 가능 (별도 흐름, 위 일간 분석과 무관)
    ├── FDR로 코스피/코스닥 주간(월~금) 변동률 계산
    ├── 뉴스분석.py를 import해 KIS 통합(KRX+NXT) 보강 재사용 → 주간 거래대금·등락률
    │     상위 50도 같이 계산(2026-06-27 추가) → MongoDB weekly_indices 컬렉션 저장
    ├── 저장 성공 직후 유튜브카드.generate_weekly_shorts_cards(week, entry) 자동 호출
    │     → Youtube/{week}/shorts/ 폴더에 9:16 쇼츠 카드 생성(뉴스 분석이 없어 일간과 다른
    │     카드 구성 — "유튜브카드.py — 주간 쇼츠(9:16) 카드" 절 참고, 2026-08-02 도입)
    └── FDR로 ETF 유니버스(fdr.StockListing('ETF/KR')) + 종목별 주간 등락률 계산
          → 최소 AUM(100억) 필터 후 상위 15 → MongoDB weekly_indices.etfRank로 $set
          (2026-07-04 도입, 원래 별도 ETF분석.py였던 것을 2026-07-06부터 여기로 흡수)
         ↓
Claude Code가 분석결과/주간분석결과_YYYY-W##.json 작성(주간 테마 6개 + 등락률 상위 20 상승원인, 2026-11-16 도입)
         ↓
python 주간분석.py --save YYYY-W## → weekly_indices.analysis 저장(웹앱 주간뷰 "핫한 테마" 표)
    └── 이어서 인스타그램망각.run_weekly(<그 주 토요일>) → 주식블로그/망각/<토요일>/weekly/ 6장
    (일간의 "분석결과 작성 → 저장분석.py가 저장 + today 카드 생성"과 같은 순서. 아래 "망각 weekly 카드" 절)

python 월간분석.py  ← 아무 때나 실행 가능 (별도 흐름, 위 일간·주간 분석과 무관, 2026-07-26 도입)
    ├── FDR로 코스피/코스닥 월간(월초~월말, 진행 중이면 그날까지) 변동률 계산
    ├── 뉴스분석.py를 import해 KIS 통합(KRX+NXT) 보강 재사용, 주간분석.py를 import해
    │     카테고리 매칭(fetch_weekly_category_map/attach_categories)·ETF 유니버스
    │     (fetch_etf_universe/ETF_MIN_MARKET_CAP)를 그대로 재사용 → 월간 거래대금·등락률
    │     상위 50 + 월간 ETF 등락률 상위 15 계산 → MongoDB monthly_indices 컬렉션 저장

python rs랭킹.py  ← 아무 때나 실행 가능 (별도 흐름, 위 세 흐름과 무관, 2026-07-11 도입)
    ├── 뉴스분석.py를 import해 전종목 유니버스 재사용 → 종목별 12개월치 종가 이력으로
    │     RS Score(3/6/9/12개월 수익률 가중합) 계산, 백분위 90 이상만 추림
    ├── 카테고리는 ai_analysis(1순위) + rs_category_cache(2순위, 영속 캐시) 병합
    └── MongoDB rs_ranking 컬렉션의 단일 문서(_id='latest')에 $set
python 종목스크리닝.py  ← /종목스크리닝 스킬의 2단계, 주 1회 (별도 흐름, 위 흐름과 무관, 2026-10-31 도입)
    ├── /종목서칭(주식자동매매 프로젝트)이 만든 종목서칭_{기준일}.csv 중 최신 파일을 읽음
    ├── 카테고리는 ai_analysis(1순위) + rs_category_cache(2순위) 병합, 못 찾은 종목은 저장 안 하고
    │     목록만 출력(종료 코드 2) → Claude Code가 분류해 rs_category_cache에 upsert 후 재실행
    └── MongoDB stock_screening 컬렉션에 주차별 문서(_id='YYYY-W##') insert(이미 있으면 알림만)
         ↓
웹앱: /api/getData, /api/getAnalysis, /api/getRsRanking, /api/getScreening 은 MongoDB만 읽어서 화면 표시
     (달력 주차(W##) 칸의 주간 변동률은 /api/getData가 weekly_indices를 같이 읽어 내려주고,
     그 주차를 클릭하면 /api/getData?week=로 그 주의 거래대금·등락률 상위 50 + ETF 등락률
     상위 15(etfRank)도 함께 지연 조회함 — 카테고리 비중 도넛과 주간 종목 데이터 표 사이에 표시.
     달력 제목("YYYY년 M월")도 그 달에 monthly_indices 데이터가 있으면 동일한 방식으로
     클릭 가능해지고, /api/getData?month=로 지연 조회함(2026-07-26 도입, 주차 칸과 완전히
     같은 UI 패턴 — Calendar.jsx 참고)
     "RS랭킹" 탭은 달력과 무관하게 /api/getRsRanking으로 rs_ranking의 최신 문서만 받아 표시)
     /api/candles 는 KIS Open API를 직접 호출(실시간) → 실패 시에만 candles 캐시(토스) 폴백

python 종목분석.py 종목명  ← 단일 종목 재무제표·현재가 수집, 수동 실행
    ├── DART Open API로 최근 3~4개년 사업보고서 + 올해 진행 분기/반기보고서 수집
    ├── KIS Open API(UN, KRX+NXT 통합)로 현재가·시가총액·발행주식수 수집
    ├── 종목분석결과/{종목명}_{YYYYMMDD}.json 저장
    ├── MongoDB company_analysis 컬렉션 저장(_id=종목코드, upsert) → 웹앱 "종목 분석" 탭에서
    │     종목명 검색(자동완성)하면 /api/getCompanyOverview가 바로 조회해 표시 (2026-06-25)
    └── Claude Code가 이 JSON + dart-mcp/웹 검색으로 서술형 리포트(.docx) 작성 (수동, /종목분석
          스킬 참고, 웹앱 표시와는 별개의 산출물)

python 주도주분석.py [YYYY-MM-DD]  ← 뉴스분석.py 다음에 실행(수동, Claude 미사용), 날짜
생략 시 오늘
    ├── MongoDB stock_data의 그날 vol+rate(거래대금·등락률 상위 50, 최대 100개 중복 제거)를
    │     읽어 종목분석.py의 analyze_one()을 일괄 호출(2026-06-27)
    └── 종목별 company_analysis에 저장된 latest_report가 DART 실제 최신 보고서와 같으면
          스킵(이미 최신), 다르면(새 분기/반기/사업보고서 발생) 그 종목만 재분석
```

> ⚠️ **토스증권 API는 IP 허용 목록 기반**이라 Vercel 서버리스 함수(유동 IP)에서 직접 호출하면
> 막힌다. 반면 **KIS(한국투자증권) Open API는 IP 제한이 없음을 확인**(2026-06-20)했고, 캔들 조회는
> `api/candles.js`가 KIS를 직접 호출한다. 토스 호출은 고정 IP인 로컬 `뉴스분석.py`에서만 계속하며,
> 그 결과는 KIS 호출이 실패했을 때만 쓰이는 폴백 캐시다.

## Python 스크립트

### 뉴스분석.py
```bash
python 뉴스분석.py   # 장마감 후 실행. 오늘 날짜 기준 KRX 전종목 자동 수집
python 뉴스분석.py 261001   # 자정을 넘겨 실행해 "오늘"이 하루 밀린 경우 마감일을 인자로(YYMMDD·YYYYMMDD·YYYY-MM-DD)
```
- **날짜 인자(2026-10-02 도입)**: `resolve_run_date()`가 처리. 전종목 시세(FDR)·지수(Naver)는 항상 "최신
  스냅샷"이라 과거 날짜를 정확히 수집할 수 없으므로, 인자 날짜가 지수의 최신 거래일(Naver 일봉 API 기준)과
  다르면 **오류로 중단**한다(다른 날짜의 데이터가 조용히 잘못된 날짜로 저장되는 사고 방지). 장이 열려
  최신 거래일이 바뀐 뒤에는 이 방법으로 놓친 날짜를 못 채운다. 추세·신호 계산은 `attach_index_analysis(
  indices, date)`로 분리돼 `date` 기준으로 히스토리를 자르므로 재구성 스크립트에서도 재사용 가능.
- **놓친 거래일 재구성(2026-10-02, 10/1을 놓친 사례)**: 위 방법이 막힌 뒤엔 1회성 스크립트로 복원했다 —
  유니버스는 현재 `StockListing`(1회), 그날 종가·거래량은 종목별 `fdr.DataReader(code, ...)`(Naver 기반,
  GitHub 캐시 무관, **순차 조회로 약 200초 — 스레드 병렬은 오히려 멈추므로 쓰지 말 것**), 거래대금 후보(근사
  종가×거래량 ≥ 30억)를 `enrich_with_kis(df, 날짜)`로 KIS 통합값 보강 → `build_vol_rate_from_enriched` →
  지수는 `fetch_index_history(end=날짜)` + `attach_index_analysis` → 토스 캔들 → 저장 → 뉴스 수집.
  저장 문서에 `reconstructed: true`를 남기며(`backfilled`와 별개 — 실데이터로 취급), 그날 신규상장 종목은
  전일 기준이 없어 등락률 0.0%로 잡힌다(덕산넵코어스·브릴스 사례). 이후 날짜가 이미 저장돼 있으면 그
  날짜들의 `vol[].prevRank`(전일 순위)가 어긋나므로 복원 직후 다음 날 문서의 `prevRank`를 복원한 날짜
  순위로 다시 계산해 `$set`해야 한다(10/2 문서에 34건 수정).
- FinanceDataReader(`fdr.StockListing('KRX')`)로 전종목 시세 1회 호출 (KONEX 제외)
- 거래대금 상위 50 / 등락률 상위 50(거래대금 300억↑ 대상) 산출 — **KIS 통합(KRX+NXT)
  데이터로 보강** (2026-06-21 도입, 아래 "KIS 통합 거래대금·등락률 보강" 참고)
- 코스피·코스닥 지수 종가/등락률도 같이 수집 (`fetch_indices()`, `fdr.DataReader('KS11'|'KQ11')`)
- **지수 추세 3조건(2026-09-30 도입)**: `fetch_index_trend(ticker, date)`가 지수 종가 260거래일
  (`fetch_index_history(days=260)`)로 ① 종가 > MA50(`above50`) ② MA50 기울기 상승(`slope50Up`)
  ③ MA200 기울기 상승(`slope200Up`)을 계산해 `indices.kospi.trend`/`indices.kosdaq.trend`
  (`{above50, slope50Up, slope200Up, ma50, ma200}`)로 저장. **"기울기 상승" = 오늘 MA >
  5거래일 전 MA**(`TREND_SLOPE_LAG=5`, 사용자 지정). 히스토리가 205개 미만이거나 예외가 나면
  `trend`만 빠지고 나머지 흐름은 계속(화면에선 체크리스트 미표시). `fetch_index_history()`는
  `days>60`이면 Naver API를 `page=1..N`(pageSize 60 고정, 최대 5페이지=300거래일 확인)로
  페이징해 합침 — `days<=60`이면 기존과 동일하게 1페이지. FDR 폴백은 `days`가 달력일이라
  200거래일이 안 나오므로 이 경우 trend는 생략됨. 과거 날짜 문서엔 `trend`가 없음(백필 안 함).
  `CACHE_VERSION` 10→11. 화면 표시는 [FRONTEND.md](FRONTEND.md) `IndexSummary.jsx` 참고.
- **시장 바닥 신호 Stage 1 셀링 클라이맥스 / Stage 2 FTD (2026-09-30 도입)**:
  `fetch_index_ohlcv(name, date)` → `compute_index_signals(df)`(순수 함수)가 `indices.kospi|kosdaq.signals`
  `{climax:{today,lastDate,volRatio,changeRate}, ftd:{today,lastDate,day,lowDate,attempt:{day,lowDate}|null}}`
  로 저장. `lastDate`/`day`/`lowDate`는 조회한 ~400일 안에서 가장 최근 발생 건(없으면 null),
  `attempt`는 최근 7거래일 안에 유효한 저점이 있을 때의 "반등 N일차".
  - 거래량 소스: `api.stock.naver.com/chart/domestic/index/{KOSPI|KOSDAQ}/day?startDateTime=&endDateTime=`
    (OHLC + `accumulatedTradingVolume`, 천주, 인증 불필요). `fetch_index_history()`가 쓰는
    `m.stock.naver.com/.../price` API엔 거래량이 없고 FDR은 지수 캐시가 2주 넘게 지연될 수 있어
    폴백 없이 실패 시 `signals`만 생략(나머지 흐름 계속). 거래량은 주식 수 기준(거래대금 아님).
  - **Stage 1**: 60일 종가 고점 대비 ≤ -10% **AND** (종가 등락률 ≤ -2% **OR** 장중 저가가 전일 종가 대비
    ≤ -3%) **AND** 거래량 ≥ 직전 50거래일 평균의 **1.2배**
    (처음엔 1.5배였으나 2024-08-05 급락처럼 거래량 1.3~1.4배였던 대표적 바닥 사례를 놓쳐 같은 날 1.2배로
    완화 — 사용자 결정. 1.2배 실측: 2024-01 이후 코스피 10회·코스닥 3회, 1.5배는 코스피 3회·코스닥 0회).
  - **FTD**: 저점일(60일 종가 최저 + 그 시점 60일 고점 대비 ≤ -10%) 다음날을 1일차로 세어 4~7일차에
    종가 +1.7% 이상 + 전일 대비 거래량 증가, 그 사이 종가가 저점을 하회하면 무효. (저점 시점의 -10%
    배경 조건은 사용자 지정이 아니라 Stage 1과 통일하려고 추가한 가정 — 상수 `SIGNAL_DD_MIN`)
  - 임계값은 `뉴스분석.py` 상수(`CLIMAX_*`, `FTD_*`, `SIGNAL_*`), 6자리 반올림으로 경계값 부동소수점
    오차 방지. 최근(2026-07~09) 급락일은 거래량 비율이 0.6~0.9라
    1.2배로 낮춰도 미해당 — 정상 동작. 과거 날짜 문서엔 `signals` 없음(백필 안 함).
    `CACHE_VERSION` 11→12.
- MongoDB `stock_data` 컬렉션에 저장 (웹앱 달력 초록 점 자동 표시)
- 거래대금+등락률 종목(최대 100개)의 토스증권 일봉 캔들 85개를 미리 조회해 MongoDB `candles`에 캐싱
  (토스 API는 IP 허용 목록 기반이라 고정 IP인 로컬에서만 호출, Vercel은 직접 호출하지 않음.
  2026-06-20부터는 `api/candles.js`가 KIS를 우선 호출하므로, 이 캐싱은 KIS 장애 시에만 쓰이는
  폴백 데이터가 됨 — 자세한 내용은 아래 "KIS 일별 캔들 조회(api/candles.js)" 참고)
- `분석결과/뉴스데이터_YYYYMMDD.json` 생성
- Naver 뉴스 쿼리: `{name} 특징주`, `{name} 급등 이유`, `{name} 상승 배경` 등 8개
- 날짜 기준 검색: 파일날짜 ~ 오늘 (3일 이상 지난 경우 파일날짜+3일로 제한)
- 당일 기사 우선 정렬

> ⚠️ **네이버 오픈API가 2026-08-27 NAVER API HUB로 통합되며 엔드포인트·인증 헤더가
> 바뀜** — 기존 `https://openapi.naver.com/v1/search/news.json` +
> `X-Naver-Client-Id`/`X-Naver-Client-Secret` 헤더 조합은 HUB에서 새로 발급한 키에는
> 통하지 않고 401(`NID AUTH Result Invalid`)만 반환한다(사용자가 HUB 콘솔에서 새
> `NAVER_CLIENT_ID`/`NAVER_CLIENT_SECRET`을 발급받아 `.env.local`에 반영했는데도 계속
> 401이 나서 발견 — 키 값 자체는 문제 없었고 호출 방식이 구버전이었던 것). 새 엔드포인트는
> `https://naverapihub.apigw.ntruss.com/search/v1/news`, 헤더는
> `X-NCP-APIGW-API-KEY-ID`/`X-NCP-APIGW-API-KEY`(값은 기존과 동일하게 `.env.local`의
> `NAVER_CLIENT_ID`/`NAVER_CLIENT_SECRET`을 그대로 씀)로 바꿔야 인증된다 — 응답 JSON
> 구조(`items`/`title`/`description`/`pubDate`)는 동일. `뉴스분석._call_naver()`와
> `백필_뉴스분석.py`의 `guarded_call_naver()` 둘 다 이 방식으로 수정함(2026-08-27).
> `api/analyzeStocks.js`(문서상 미사용 코드)도 2026-11-29에 같은 HUB 엔드포인트·헤더로 바꿈 —
> 이제 이 프로젝트에 옛 `openapi.naver.com` 호출은 남아 있지 않다.

> ⚠️ **장 마감 직후가 아니라 그날 이른 시각(FDR/KIS 당일 데이터가 아직 갱신되기 전)에
> 실행하면, 조용히 전날 데이터를 그날 것으로 잘못 저장하는 사고가 날 수 있다**
> (2026-07-11 실제 발견 — 07-10 실행분의 `stock_data.indices`가 07-09와 완전히 동일한
> 값으로 저장돼 있었음). 원인: `enrich_with_kis()`가 KIS에 그날 날짜(`date_str`)로
> 조회했을 때 아직 그날 봉이 안 잡혀 있으면(`today['stck_bsop_date'] != today_str`)
> 예외를 던지고, 각 종목의 except 분기가 `fetch_market_data()`가 이미 들고 있던
> **FDR 스냅샷 값으로 폴백**하는데, 이 스냅샷 자체가 아직 전날 값에 머물러 있으면
> (FDR `StockListing('KRX')`가 그날 것으로 안 바뀐 상태) 조용히 전날 가격·등락률이
> 그대로 오늘자로 저장된다 — 에러 없이 통과되므로 겉보기엔 정상 실행처럼 보인다.
> 발견 즉시 검증하려면 저장된 `stock_data`의 `indices.kospi.close`를 전날 문서와
> 비교(같으면 사고), 또는 상위 1~2종목 가격을 KIS로 직접 재조회해 대조하면 된다.
> 이미 잘못 저장된 날짜를 바로잡는 백필은, 그날이 이미 지나 FDR/KIS 데이터가
> 확정된 뒤(익일 이후) `주간분석.py`의 `fetch_weekly_market_data()`와 같은 방식
> (전종목 `fdr.DataReader(code, 시작일, 대상일)` 개별 호출로 그날 종가·거래량 근사 →
> KIS UN으로 최종 보강)을 그 하루치에 적용하는 1회성 스크립트로 처리(기존 "과거 날짜
> 백필" 원칙과 동일, 스크립트는 실행 후 보관하지 않음).

> ⚠️ **위와 증상은 같지만 원인이 다른 사고가 2026-09에 또 있었다 — FDR GitHub 캐시
> 저장소(`fdr_krx_data_cache`) 안에서 종목 스냅샷용 배치와 지수용 배치가 서로 완전히
> 분리돼 있어, 종목 쪽(`data/listing/krx`)은 매일 정상 커밋되는데 지수 쪽(`data/index`)
> 배치만 따로 죽어 며칠~열흘 넘게 자동 커밋이 없는 경우가 있다**(GitHub 커밋 API
> `?path=data/index`로 확인 가능, 2026-09-17 03:22 UTC 커밋을 마지막으로 열흘 이상
> 정지된 사례 실제 확인). 이 경우 위 07-11 사고와 달리 "이른 시각 실행" 때문이 아니라
> **장 마감 후 정상적으로 실행해도** `fetch_indices()`의 `fdr.DataReader('KS11'/'KQ11')`가
> 계속 그 정지 시점 이전 종가를 "최신"으로 돌려줘, `stock_data.indices`가 전날(또는
> 그보다 더 전)과 완전히 동일한 값으로 조용히 저장된다(2026-09-18, 09-21 두 건 실제
> 발생 — 사용자가 "코스피 값이 전날이랑 똑같다"고 지적해 발견, 뉴스 기사 수치와 대조해
> MongoDB를 직접 수정함). KIS 쪽에도 지수 전용 히스토리 endpoint(`inquire-daily-
> indexchartprice`, tr_id `FHPUP02120000`)가 있어 대체를 시도했으나 이쪽은 그때 FDR보다도
> 더 뒤처져 있어(09-15까지만) 못 씀. **2026-09-27, `fetch_indices()`를 Naver 모바일 지수
> API(`https://m.stock.naver.com/api/index/{KOSPI|KOSDAQ}/price`)를 1순위로 쓰도록
> 수정**(인증 불필요, 위 GitHub 캐시와 완전히 무관한 별도 실시간 소스라 이 지연에 영향을
> 안 받음 — 뉴스 기사 수치와 대조해 정확도 확인함) — FDR은 Naver 호출이 실패할 때만
> 폴백으로 남겨둠. **2026-09-27, `주간분석.py`의 `weekly_change()`/`resolve_target_week()`도
> 같은 방식으로 수정** — `fdr.DataReader(ticker, ...)`를 직접 부르는 대신 `뉴스분석.
> fetch_index_history(ticker, days=...)`(신규 함수, Naver 우선·FDR 폴백, `fetch_indices()`와
> 같은 Naver 모바일 지수 API를 최근 N일 히스토리 형태로 반환)를 호출하도록 바꿈 — 두
> 스크립트가 같은 Naver 소스를 공유해 로직 중복 없음.

> ⚠️ **바로 위 2026-09-27 수정에 이중 부호반전 버그가 있었다 — 2026-09-28에 코스피가
> 실제로는 -2.70% 하락(6,889.74, -191.18)했는데 `stock_data.indices.kospi`에는 +2.85%로
> 정반대 부호로 저장됨**(코스닥은 그날 상승(+0.25%)이라 우연히 정상으로 보여 발견이
> 늦어짐 — 사용자가 Toss 화면 캡처와 비교해 지적해서 발견). 원인: Naver 모바일 지수 API의
> `compareToPreviousClosePrice` 필드가 하락일 땐 이미 부호를 포함한 문자열
> (`"-191.18"`)을 반환하는데, `from_naver()`가 이 값을 그대로 신뢰하지 않고
> `compareToPreviousPrice.name == 'FALLING'`이면 `change = -change`로 한 번 더 부호를
> 뒤집어 이중 반전이 됐다(상승일엔 원래 필드가 양수라 반전 로직이 안 걸려 우연히 맞았음).
> `fetch_indices()`의 `from_naver()`에서 이 수동 부호반전 3줄을 제거하고 API가 이미 준
> 부호를 그대로 쓰도록 수정(2026-09-28) — `fetch_index_history()`는 종가만 쓰고 change를
> 계산하지 않아 이 버그의 영향을 받지 않았음. 이미 잘못 저장된 2026-09-28
> `stock_data.indices.kospi`는 스크립트로 직접 재계산해 수정함(change/changeRate만 `$set`,
> close는 원래도 맞았으므로 그대로 둠).

> ⚠️ **토스 API의 "고정 IP" 가정이 항상 유지되지는 않는다** — 로컬 실행 환경의
> 공인 IP가 바뀌거나 토스 개발자 콘솔의 허용목록이 갱신되지 않으면 토큰 발급이
> `403 access_denied("IP address not allowed")`로 실패한다(2026-07-11 확인). 이때
> `cache_candles()`가 토큰 발급 단계에서 조용히 리턴해버려 **에러 로그 한 줄 외엔
> 아무 것도 안 남고, `high60Rate`가 전종목 `null`로 남는다**(화면엔 "-"로 표시,
> [FRONTEND.md](FRONTEND.md) Tables.jsx 참고) — 이 IP 허용목록은 사용자가 토스
> 개발자 콘솔에서 직접 관리하며 Claude Code가 대신 갱신할 수 없다. 토스가 막혀도
> **KIS는 IP 제한이 없으므로**, 이미 저장된 `vol`/`rate`의 `price`(KIS UN 종가) 기준으로
> 종목별 `_fetch_kis_daily(token, code, 'UN', 날짜, lookback_days=90)`로 최근 60거래일
> 종가를 받아 `max(close)` 대비 `min(0, (price-high60)/high60*100)`를 계산하면 토스 없이도
> `high60Rate`를 채울 수 있다(2026-07-11, 07-10 백필 때 이 방법으로 81종목 전부 복구).

### 저장분석.py
```bash
python 저장분석.py                              # 분석결과/ 최신 분석결과_*.json 자동 탐색
python 저장분석.py "분석결과/분석결과_2026-06-17.json"  # 파일 직접 지정
```
- Claude Code가 생성한 분석 JSON을 MongoDB `ai_analysis`에 저장
- **MongoDB 저장 성공 직후 `digests/digest_YYYY-MM-DD.json`도 같이 생성**(2026-07-20 추가,
  사용자 요청 — 별도 프로젝트 `주식/Youtube/돈의노래/scripts/market_digest.py`가 하던 일을
  이 프로젝트 안에도 포팅). `analysis.테마`를 그대로 `themes`로, `분석결과/뉴스데이터_
  YYYYMMDD.json`의 `vol`(거래대금 top50)의 `changeRate` 평균·상승 비율로 `avg_change_rate`/
  `up_ratio`를 계산해(뉴스데이터 파일이 없으면 `None`/`정보없음`) 임계값(`MOOD_STRONG=2.0`,
  `MOOD_MILD=0.5`)으로 `mood`(급등/상승/혼조/하락/급락)를 분류하고, `analysis.거래대금`/
  `등락률` 각각 상위 6개(중복 종목명 제거)에 뉴스데이터의 `changeRate`를 매칭해 `top_movers`로
  담는다 — `market_digest.py`와 완전히 동일한 로직·출력 형식(원본은 이 프로젝트의 산출물을
  읽어 자기 폴더에 저장하는 별도 스크립트였고, 이번 추가로 이 프로젝트 자체에서도 같은
  digest를 바로 만듦, 두 스크립트는 독립적으로 유지·중복 실행 가능).
- **`ai_analysis` 저장 성공 + `save_digest()` 호출 다음으로 `유튜브카드.generate_cards(date,
  analysis, indices=indices)`를 자동 호출**(2026-07-29 도입, 사용자 요청 — "매일 유튜브
  콘텐츠용 16:9 카드 이미지를 자동 생성"). `try/except Exception`으로 감싸 카드 생성이
  실패해도(Playwright/Chromium 문제 등) `ai_analysis` 저장과 digest 생성은 이미 끝난
  뒤이므로 영향 없이 경고만 출력하고 넘어감. `indices`는 `client.close()` 전에 같은
  MongoDB 커넥션으로 `stock_data/_id=date`에서 미리 조회해 넘겨줌(카테고리·테마·상승원인은
  `analysis` 인자에 이미 있지만 코스피/코스닥 지수는 `뉴스데이터_*.json`에 없고
  `stock_data` 컬렉션이 원본이기 때문 — 2026-10-02 분석결과부터는 `분석결과_*.json` 최상위
  `indices`에도 같은 값을 복사해 둔다, 아래 "AI 분석 JSON 형식" 참고). **트리거 시점이 `뉴스분석.py`
  직후가 아니라 `저장분석.py` 직후인 이유**: 카테고리·테마·상승원인은 전부 Claude Code가
  "분석해줘" 요청을 받아 만드는 AI 산출물이라 `뉴스분석.py`가 끝나는 시점엔 아직 존재하지
  않음 — 웹앱이 실제로 보여주는 것과 동일한 데이터로 카드를 만들려면 그 데이터가 확정되는
  이 시점(=`ai_analysis` 저장 시점)이어야 함(사용자에게 직접 확인 후 결정, `뉴스분석.py`
  자체는 이 기능을 위해 전혀 수정하지 않음).
- **일간 쇼츠 자동 호출은 2026-10-03 제거**: 2026-07-31~10-02엔 바로 다음 줄에서
  `유튜브카드.generate_shorts_cards()`도 자동 호출했으나, 사용자 요청("쇼츠이미지 말고 기존에
  생성하던 이미지 다시 생성해줘, 앞으로")으로 `저장분석.py`에서 해당 호출을 삭제했다.
  `generate_shorts_cards()` 함수와 `python 유튜브카드.py [date] --shorts` 수동 경로는 그대로
  남아 있다. 주간 쇼츠(`주간분석.py`)는 이 변경과 무관하게 계속 자동 생성.
- **유튜브 카드 다음으로 `인스타그램망각.run(date)`를 자동 호출**(2026-11-10 도입, 사용자 요청).
  today·m3·m6 캐러셀과 캡션, `validation.json`, `feed_preview.png`를 `instagram_manggak.json`의
  `output_dir`/`{date}/`에 만든다(dry-run, 업로드 안 함). today 카드가 `분석결과_{date}.json`의
  상승원인·테마를 쓰므로 `뉴스분석.py` 끝이 아니라 이 시점에서 실행한다(사용자 확인 후 결정).
  `run()`이 비거래일·지수 미확정 시 던지는 `SystemExit`까지 잡아 경고만 출력한다. 같은 날짜로
  `저장분석.py`를 다시 돌리면 카드를 덮어쓰되 `published` 상태인 편은 건너뛴다.

### 유튜브카드.py (2026-07-29 도입)
```bash
python 유튜브카드.py             # 분석결과/ 최신 분석결과_*.json 자동 탐색
python 유튜브카드.py 2026-07-29  # 날짜 직접 지정(분석결과_2026-07-29.json)
```
- `저장분석.py`가 `ai_analysis` 저장 직후 자동 호출하지만, 특정 날짜 카드만 다시 만들고
  싶을 때 단독 실행도 가능(재실행해도 같은 파일명을 덮어쓸 뿐이라 안전).
- `import 저장분석`해 `find_latest()`(단독 실행 시 최신 파일 자동 탐색)와
  `build_change_rate_map()`(종목명→`changeRate` 매핑 — `analysis.거래대금`/`등락률` 항목엔
  `changeRate`가 없어서 카드에 등락률을 표시하려면 `뉴스데이터_YYYYMMDD.json`과 매칭 필요)를
  그대로 재사용(`저장분석.py`가 `market_digest.py`를 포팅하며 이미 만든 로직을 여기서
  또 만들지 않음).
- Playwright(Python)로 HTML을 렌더링해 PNG로 스크린샷(1920×1080, 16:9) — 이 저장소에
  HTML→이미지 변환 코드가 이전엔 전혀 없었던 첫 도입. Chromium 브라우저·페이지를 한 번만
  열어 카드 여러 장을 순회 렌더링(카드마다 새로 열지 않음). 색상·폰트 등은 `src/styles.css`의
  Toss 디자인 토큰을 그대로 가져오되, **폰트는 로컬(Windows) 환경에 실제 설치된 한글 폰트
  (`"Malgun Gothic"`/`"맑은 고딕"`)를 최우선 폴백으로 둠** — 원본 토큰의 `"Apple SD Gothic
  Neo"`/`"Noto Sans KR"`이 Windows 기본 Chromium엔 없어 그대로 쓰면 한글이 깨질 수 있기
  때문. 상승=빨강(`--c-up`)/하락=파랑(`--c-down`) 한국식 색 규칙은 프론트와 동일하게 유지.
- **카테고리 비중 도넛**(`aggregate_by_category`)은 `src/components/Analysis.jsx`의
  `aggregateByCategory()`와 동일한 방식(금액 가중치가 아니라 "50개 중 몇 종목"인 단순
  카운트, `기타`는 항상 회색 고정으로 맨 뒤)이지만, 프론트는 원시 vol/rate 목록을 별도
  `ai_analysis`와 이름으로 매칭해야 하는 반면 여기서는 `analysis.거래대금`/`등락률` 항목에
  이미 `카테고리`가 채워져 있어 매칭 없이 바로 집계. 도넛 SVG 자체도 `src/components/
  PieChart.jsx`의 `polarToCartesian`/`donutSlicePath`(−90도 오프셋, large-arc-flag 공식,
  단일 슬라이스일 때 원 두 개로 대체)를 Python으로 그대로 이식 — 차트 라이브러리 없이
  직접 SVG 경로를 계산하는 프론트의 무의존성 컨벤션을 그대로 따름.
- **생성 카드**(`NEWS_CHUNK=4`/`NEWS_TOP_N=10`으로 개수 조절 가능 — 처음엔 10개씩 3장 →
  2026-07-29 당일 6개씩 5장 → 2026-07-31 4개씩 8장(상위 30종목) → **2026-10-03 사용자
  요청으로 상위 10종목만(4+4+2, 3장)으로 축소**, 매번 1920×1080 안에 한 행(종목명+등락률+
  카테고리+상승원인 2줄)이 다 들어가는지가 기준):
  (1) 코스피/코스닥 지수 1장, (2) `analysis.테마`(최대 6개) 1장, (3)~(5) 등락률 상위
  10 종목의 `상승원인`을 4개씩 나눠 3장 — **총 5장, PNG만 저장**(2026-10-03 사용자 요청 —
  "지수·테마·주요뉴스 3장 이렇게 5장만 딱", 이전의 카테고리 비중 도넛 2장과 `.html` 저장은
  제거. `render_category_donut_card`/`aggregate_by_category`는 코드에 남아 있으나 16:9
  경로에선 호출 안 함. `NEWS_TOP_N`은 일간 쇼츠 수동 생성에도 적용됨). `상승원인`은 2026-10-03부터
  줄임(…) 없이 전문 표시(`-webkit-line-clamp` 제거). **날짜별 하위
  폴더**에 저장: `Youtube/{date}/01_지수.png` ~ `Youtube/{date}/05_주요뉴스_09-10.png`.
  **(1)+(2)는 원래 `01_지수테마.png` 한 장으로
  합쳐 있었으나 2026-07-31 사용자 요청("지수 따로 테마 따로")으로 `render_index_card`/
  `render_theme_card` 두 함수로 분리**하고 그만큼 파일 번호가 한 칸씩 밀림. `Youtube/`는
  `분석결과/`와 같은 생성 데이터 폴더라 `.gitignore`에 등록(커밋 대상 아님).
- **2026-07-31, 가독성 개선(사용자 요청 — "회색 글씨 안 보이고 글자 너무 작다")**:
  `--c-muted`를 `#8b95a1`→`#4e5968`로, `--c-body`를 `#6b7684`→`#333d4b`로 각각 진하게
  바꾸고, 제목·지수 숫자·범례·뉴스 카드 등 전반의 글자 크기를 20~30%씩 키움 — 이 색상
  변경은 아래 쇼츠(9:16) 카드의 `SHORTS_CSS`에도 동일하게 반영돼 있어 두 톤이 어긋나지
  않는다.
- 코스피/코스닥 지수(`indices`)는 단독 실행 시 자체 `MongoClient`로 `stock_data/_id=date`를
  조회(`fetch_indices`), `저장분석.py`가 호출할 때는 이미 열려 있던 커넥션에서 얻은 값을
  인자로 받아 재사용. `뉴스데이터_YYYYMMDD.json`이 없는 날짜(오래된 백필 등)는
  `build_change_rate_map`이 빈 매핑을 반환해 등락률 칸만 빈 채로 카드가 정상 생성됨(카드
  생성 자체는 죽지 않음).

### 유튜브카드.py — 쇼츠(9:16) 카드 (2026-07-31 도입)
```bash
python 유튜브카드.py 2026-07-31 --shorts   # 16:9 + 9:16 쇼츠 모두 생성(단독 실행 시)
```
- `generate_shorts_cards(date, analysis, indices=None, news_data=None)`가 `Youtube/{date}/
  shorts/` 폴더에 1080×1920 세로형 카드를 별도로 생성 — 16:9 카드(`generate_cards`)와
  완전히 독립된 함수·CSS(`SHORTS_CSS`)·Playwright 뷰포트(`SHORTS_WIDTH, SHORTS_HEIGHT =
  1080, 1920`)를 쓴다. 2026-07-31~10-02엔 `저장분석.py` 자동 흐름에 편입돼 있었으나
  2026-10-03 사용자 요청으로 자동 호출을 제거 — 지금은 위 `--shorts` 수동 실행으로만
  생성된다(위 "저장분석.py" 절 참고).
- **디자인**: 배경에 반투명 블러 원형 도형(`.blob-a`/`.blob-b`)을 코너에 배치하고, 지수
  카드는 코스피/코스닥 박스에 등락 색상 왼쪽 악센트 바를 넣음. 테마 카드는 `주요종목`
  문자열("종목명(+%.%)" 콤마 나열)을 `_parse_stock_chips()`로 정규식 파싱해 종목별로
  등락 색상이 다른 알약(pill) 칩으로 렌더링 — 16:9 카드는 이 필드를 그대로 텍스트로만
  표시하는 것과의 차이점.
- **카드 구성**(총 장수는 그날 `테마`·`등락률` 개수에 따라 가변): (1) `01_지수` 1장, (2)
  테마 3개씩 나눠 `02_테마_1-3`~ 형태로 2장(6개 기준), (3)~(4) 거래대금/등락률 카테고리
  도넛 각 1장(범례는 15개 안팎이 들어가도록 2열 그리드로 배치, 16:9와 달리 세로 폭이
  좁아 폰트·도넛 크기를 16:9보다 줄임), (5)~ 등락률 상위 30종목을 `SHORTS_NEWS_CHUNK=2`
  개씩 나눠 카드화(처음 1개씩→ 사용자 요청으로 2개씩으로 변경, 한 장에 종목 2개씩 원형
  순위 배지+초대형 종목명+화살표 등락률 알약+카테고리 태그+구분선+상승원인 순으로 표시).
- **지수 카드 레이아웃**: 코스피/코스닥 두 박스를 원래 `flex:1`로 늘려 썼다가 사이 간격이
  너무 벌어져 보인다는 사용자 피드백으로, 박스 높이를 콘텐츠 크기에 맞추고(`flex:1` 제거)
  간격을 40px→16px로 좁혀 테마 카드처럼 붙어 보이도록 수정(2026-07-31).
- 16:9와 마찬가지로 `저장분석.build_change_rate_map()`을 그대로 재사용해 `analysis.등락률`
  항목에 없는 `changeRate`를 `뉴스데이터_YYYYMMDD.json`에서 매칭해 채운다.

### 유튜브카드.py — 주간 쇼츠(9:16) 카드 (2026-08-02 도입)
```bash
python 주간분석.py   # 저장 직후 자동 호출 — 단독 CLI 진입점은 없음
```
- `generate_weekly_shorts_cards(week, entry)`를 `주간분석.py`의 `save_weekly_digest()` 직후
  자동 호출(try/except라 실패해도 weekly_indices 저장·digest는 이미 끝난 뒤라 영향 없음).
  `entry`는 `weekly_indices`에 저장하는 것과 같은 dict(`{kospi, kosdaq, vol, rate, ...}`)를
  그대로 받아 별도 MongoDB 재조회 없이 카드를 만든다.
- 일간 쇼츠와 달리 **16:9 카드는 만들지 않음**(쇼츠만) — `Youtube/{week}/shorts/` 폴더에
  9:16 카드만 생성(`week`는 `weekly_indices`의 `_id`와 같은 `"YYYY-W##"` 형식이라 날짜
  폴더와 겹치지 않음).
- `render_index_card_shorts`/`render_category_donut_card_shorts`(일간 쇼츠 함수)를 그대로
  재사용 — 두 함수 모두 첫 인자를 eyebrow 배지 텍스트로만 쓰고 날짜 형식을 가정하지 않아
  주차 문자열을 그대로 넣어도 된다. **테마 카드는 만들지 않음**(주간 데이터엔 Claude/Codex
  분석을 거치지 않아 테마 자체가 없음).
- **"등락률 상위 종목" 카드**(신규): 주간분석은 뉴스분석(상승원인)을 만들지 않으므로 일간
  쇼츠의 "등락률 상위 종목 뉴스" 카드(상승원인 포함, `SHORTS_NEWS_CHUNK=2`개씩)를 그대로
  못 쓴다. 대신 순위 배지·종목명·등락률 알약·카테고리 태그만 보여주는 더 가벼운 카드로
  바꾸고(`_rank_block_shorts`), 상승원인 텍스트가 빠져 세로 공간이 남는 만큼 한 페이지에
  `WEEKLY_SHORTS_RANK_CHUNK=3`개씩 담는다(일간은 2개씩, 사용자 확정) — `rate`(등락률 상위
  50) 중 상위 30종목만 사용(`WEEKLY_SHORTS_TOP_N=30` — 2026-10-03 전까진 일간과 같은
  `NEWS_TOP_N`을 재사용했으나, 일간을 10으로 줄이면서 주간은 30 유지되도록 상수 분리).
- 카테고리는 `주간분석.attach_categories()`가 이미 `vol`/`rate` 항목에 채워둔 `카테고리`
  필드를 그대로 읽는다(그 주 일간 `ai_analysis`와 매칭 안 된 종목은 필드 자체가 없어
  카테고리 태그를 생략).

### 주간분석.py (2026-06-21 도입, 2026-06-21 범위 축소, 2026-06-27 거래대금·등락률 상위 50 추가)
```bash
python 주간분석.py   # 아무 때나 실행 가능 (장마감 후가 자연스러움)
```
- `fdr.DataReader('KS11'|'KQ11')`로 최근 21일치(이번 주 + 비교 기준 지난 주 확보용 여유)만
  받아서 **가장 최근 1주(월~금)치만** 계산 — 과거 주차는 다시 계산하지 않음(이미 저장된
  과거 주는 그대로 유지됨)
- `monday_of(today)`로 이번 주 월요일을 구하고, 그 주 마지막 거래일 종가 vs 지난 주
  마지막 거래일(보통 금) 종가를 비교해 `{close, change, changeRate}` 계산. 이번 주에
  아직 거래일이 없으면(주말·휴일에 실행 등) 한 주 전으로 자동 이동
- 주차 키는 `f'{d.year}-W{iso_week}'` 형태(예: `2026-W25`) — `src/utils.js`의
  (현재는 `Calendar.jsx` 내부에 로컬로 있는) ISO 주차 계산과 동일한 규칙이어야
  웹앱이 키를 매칭할 수 있음. **숫자가 아닌 문자열이라 사전식 정렬로는 시간순이
  안 됨** (`"2026-W9"` > `"2026-W25"`)
- MongoDB `weekly_indices` 컬렉션에 해당 주차 1건만 upsert
- 웹앱 `/api/getData`가 이 컬렉션 전체를 같이 읽어 `weeklyIndices`로 내려주고,
  달력의 **주차(W##) 칸**(2026-06-22부터 — 그 전에는 토요일 칸이었음)이 그 주(월~금)의
  코스피/코스닥 변동률을 표시함(`Calendar.jsx`가 그 주 월요일 날짜로 주차를 계산해 매칭)
- 처음 도입 시점에 과거 ~76주를 1회 백필해둔 상태라 과거 달도 정상 표시됨. 더 과거
  주차가 비어있으면 `LOOKBACK_DAYS`를 늘려 그 주만 따로 1회 실행해 백필하면 됨.
- **거래대금·등락률 상위 50도 같이 산출**(2026-06-27 추가, 사용자 요청 — "뉴스분석.py가
  하루치를 하는 것처럼 일주일치도 가능한가") — `뉴스분석.py`를 `import`해 KIS 통합
  (KRX+NXT) 보강 로직(`get_kis_token`/`_fetch_kis_daily`/`fetch_market_data`/
  `RATE_PRECHECK_MIN_AMOUNT`/`RATE_MIN_AMOUNT`/`UPPER_LIMIT_RATE`)을 그대로 재사용한다
  (`주도주분석.py`가 `종목분석.py`를 임포트하는 기존 패턴과 동일, `if __name__=='__main__'`
  가드라 임포트 시 일간 `main()`은 실행 안 됨).
  1. **`resolve_target_week()`**: KOSPI 지수로 이번 주(또는 거래일 없으면 가장 최근 완결
     주)의 월요일과 **실제 거래일 목록**(공휴일 제외)을 계산 — `weekly_change()`와는 별개
     함수로 분리해 지수 계산 로직은 건드리지 않음.
  2. **`fetch_weekly_market_data(trading_dates)`**: `뉴스분석.fetch_market_data()`로
     KONEX·스팩 제외한 전종목 유니버스를 얻고, 종목별로
     `fdr.DataReader(code, 그 주 시작 10일 전, 마지막 거래일)`을 1회 호출(전체 ~2,875개
     종목 기준 약 3분, 종목당 0.058초로 직접 측정함)해 주간 거래대금 근사치를 계산한다.
     **`fdr.DataReader`의 종목별 히스토리에는 `StockListing` 스냅샷에 있는 `Amount`
     (거래대금) 필드가 없어**(직접 확인) `Volume×Close` 일별 합산으로 근사하고, 등락률
     근사치는 주 시작 전 마지막 종가 대비로 계산한다. 이 근사치는 KIS 보강 후보 풀을
     추리는 데만 쓰고 최종 순위는 KIS 통합 데이터로 매긴다.
  3. **임계값은 그 주 실제 거래일 수에 비례 스케일링**(고정값 아님) —
     `뉴스분석.RATE_PRECHECK_MIN_AMOUNT`(30억)·`뉴스분석.RATE_MIN_AMOUNT`(300억)에 그 주
     실제 거래일 수를 곱함(5거래일 주 → 150억/1500억, 휴일로 4거래일인 주 → 120억/1200억).
     선형 근사라는 한계는 있지만, 일간 임계값 자체도 경험적으로 튜닝된 값이라 가장 단순한
     모델로 채택.
  4. **`enrich_weekly_with_kis(...)`**: 후보 종목별로 `뉴스분석._fetch_kis_daily(token,
     code, 'UN', 그 주 마지막 거래일, lookback_days=15)`를 1회 호출(날짜 범위를 한 번에
     반환하는 기존 함수를 그대로 재사용 — 일간은 "오늘 1행"만 읽었지만 여기선 그 주에
     속하는 여러 행을 합산)해 거래대금·거래량 합계와 주 마지막 거래일 통합(UN) 종가를
     구하고, `뉴스분석._fetch_kis_daily(..., 'J', ...)`로 주 시작 전 마지막 거래일의 KRX
     공식 종가를 등락률 기준선으로 따로 받는다(일간과 동일한 이유 — 등락률은 항상 KRX
     공식 전일종가 기준, UN 종가 기준이 아님). 종목별 호출 실패는 그 종목만 FDR 근사치로
     폴백(명단에서 빠지지 않음), KIS를 전혀 못 쓰면(키 없음·토큰 실패) `None`을 반환해
     `main()`이 그 실행에서는 vol/rate를 저장하지 않고 건너뛰게 한다.
  5. **등락률 표의 "상한가" 표시는 "그 주에 하루라도 일간 상한가(29.5%↑)를 친 종목"으로
     재정의**(2026-06-27, 사용자 확정) — 주간 등락률 합산값 자체에는 일간의 ±30% 한도
     개념이 그대로 적용되지 않으므로, 이미 받아온 그 주 UN 일별 종가들을 연속으로 비교한
     일간 등락률(주 첫째 날만 위 4번의 J 기준선과 비교)을 계산해 그중 하루라도 29.5%
     이상이면 `isUpperLimit: true` — 추가 KIS 호출 없이 기존에 받은 데이터로 판정한다.
  6. **`get_previous_week_vol_ranks(week_key)`**: 직전 주의 거래대금 순위를 가져와
     `prevRank`를 채움(일간의 `get_previous_vol_ranks()`와 동일한 목적). `weekly_indices`
     의 `_id`는 위에서 언급한 대로 문자열 정렬이 시간순이 아니므로, 전체 문서를 가져와
     `(year, iso주차)` 튜플로 직접 비교해서 직전 주를 찾는다. 첫 실행이거나 직전 주에
     `vol`이 없으면 빈 딕셔너리 반환(일간과 동일).
  7. 결과는 `weekly_indices` 문서에 `vol`(50개)·`rate`(50개)·`lastTradingDate`(그 주
     마지막 실제 거래일, "YYYY-MM-DD") 필드로 같이 저장(`$set`이라 기존 `kospi`/`kosdaq`은
     그대로 둠). `high60Rate`(60일 신고가 대비)·토스 캔들 캐싱·네이버 뉴스 수집은 이번
     범위에서 제외 — `Tables.jsx`는 `showHigh60Rate={false}`를 받아 그 열 자체를 표에서
     숨긴다(2026-06-27, `<Tables>` prop 추가 — 처음엔 필드가 없을 때 `-`로만 표시했다가
     빈 열을 아예 숨기는 쪽으로 변경, [FRONTEND.md](FRONTEND.md) 참고).
  8. **`fetch_weekly_category_map(trading_dates)` + `attach_categories(...)`**(2026-06-27
     추가, 사용자 요청 — "주간분석에서도 카테고리 비중 도넛 차트") — 주간분석.py는
     Claude/Codex를 호출하지 않아 직접 카테고리를 매기지 못하므로, 그 주 거래일들의
     일간 `ai_analysis`(이미 분석·저장된 것)에서 종목명별 카테고리를 모아 재사용한다.
     `ai_analysis`를 `_id`(날짜 문자열) 기준으로 그 주 날짜만 조회 → `analysis.거래대금`/
     `등락률`을 날짜 오름차순으로 순회하며 `{종목명: {카테고리, 신규카테고리후보}}` 맵을
     덮어쓰기로 구성(그 주 안에서도 더 최근 날짜의 분류가 우선 — 일간의 "분석 시점 기준"
     원칙을 주 단위로 적용)한 뒤, `vol`/`rate` 각 항목에 종목명으로 매칭해 `카테고리`(+
     해당 시 `신규카테고리후보`)를 채운다. **매칭 안 되는 종목은 필드 자체를 안 붙임**
     (그 주 어느 날의 일간 상위 50에도 없었던 종목 등) — 프론트의 `aggregateByCategory()`가
     일간과 동일하게 매칭 실패를 `기타`로 폴백하고, 그 주에 `ai_analysis`가 하나도 없으면
     (카테고리 도입 전인 2026-06-25 이전 주 등) 맵이 비어 있어 차트 섹션 자체가 숨겨지는
     기존 로직을 그대로 재사용하기 위함. 같은 주의 일간 분석들이 카테고리 개편
     (2026-06-27, "카테고리 목록 15개→19개" 절 참고) 전후로 걸쳐 있으면 옛 이름·새 이름이
     한 주 차트에 섞여 보일 수 있음 — 의도된 동작(백필 안 하는 기존 원칙과 동일).
  9. **`python 주간분석.py`를 실행한 뒤 Claude Code가 매번 자동으로 카테고리 공백을
     채워주는 표준 워크플로우**(2026-06-28 추가, 사용자 확정) — 스크립트 자체는
     여전히 Claude/Codex를 호출하지 않지만(7번과 동일한 "결정적 API만" 원칙 유지),
     실행이 끝나면 Claude Code가 그 주 `weekly_indices` 문서의 `vol`/`rate`를 직접
     조회해 `카테고리` 필드가 전혀 없는 종목(그 주 어느 날의 일간 상위 50에도 없었던
     진짜 미분류 종목)만 골라 본업·최근 뉴스 기준으로 21개 카테고리 중 하나를
     판단하고(불확실하면 WebSearch로 확인), MongoDB의 해당 `weekly_indices` 문서를
     스크립트로 직접 갱신한다(이 대화에서 한 번 한 작업과 동일한 패턴 — 마이그레이션
     스크립트를 매번 새로 작성). **이미 카테고리가 있는 종목은 절대 건드리지 않는다**
     — 도넛 차트의 "기타" 슬라이스에 보이는 종목 중 상당수는 실제로 카테고리가 있고
     단지 그 주 상위 5위 안에 못 들어 표시상 "기타"로 합쳐진 것뿐이라(`기타` 슬라이스
     집계 방식은 위 "거래대금·등락률 카테고리 비중" 절 참고), `카테고리` 필드가
     비어있는지 직접 확인한 종목만 채운다. 적합한 카테고리가 없으면 일간과 동일하게
     `카테고리: '기타'` + `신규카테고리후보`로 표시(예: 식품/주류, 항공/운송,
     조명/전기전자 등 — 21개 목록에 정식 추가할지는 사용자가 결정. `식품`·`IT보안`은
     2026-06-28에 이미 이 절차로 후보가 올라왔다가 정식 추가됨, 아래 "2026-06-28,
     사용자 지시로 19개→21개 목록 개편" 절 참고).
     **이 보정은 `weekly_indices` 문서 자체에 대한 1회성 패치라 영속적이지 않음** —
     그 주에 대해 `주간분석.py`를 다시 실행하면 `vol`/`rate`를 처음부터 다시 만들고
     `attach_categories()`가 또 같은 종목을 못 찾아 카테고리를 다시 비울 수 있으므로,
     재실행 직후에도 이 보정을 다시 적용해야 함(매번 실행 후 자동으로 점검하는 게 이
     워크플로우의 핵심).
  10. **`etf_weekly_rank(db)`**(2026-07-04 도입, 2026-07-06부터 이 스크립트에 흡수 —
      원래 별도 `ETF분석.py`였음, 아래 "ETF 구성종목 검색 기능 삭제" 절 참고) —
      `fdr.StockListing('ETF/KR')`로 ETF 전체 유니버스(~1,143개)를 받는다. 이 함수의
      `MarCap` 컬럼은 **원 단위가 아니라 억원 단위**(직접 확인 — KODEX 200의 MarCap이
      273942로 나오는데 이는 27.4조원에 해당, `enrich_weekly_with_kis()`가 `marketCap`을
      억원 단위로 저장하는 기존 관례와 동일). `resolve_target_week()`를 그대로 재사용해
      그 주 월요일+실제 거래일 목록을 구하고, 종목별로 `fdr.DataReader(code, 주 시작
      10일 전, 주 마지막 거래일)`을 호출해 그 주 마지막 종가 vs 주 시작 전 마지막 종가로
      등락률을 계산한다(`fetch_weekly_market_data()`와 동일한 윈도잉). **최소 AUM
      100억원 필터**(사용자 확정, `ETF_MIN_MARKET_CAP = 100`) 적용 후 등락률 내림차순
      상위 15를 뽑아 `weekly_indices` 문서에 `etfRank` 필드로 `$set`(기존
      `kospi`/`kosdaq`/`vol`/`rate`는 건드리지 않음). `fdr.StockListing('ETF/KR')`의
      `Category` 컬럼(1~7 숫자)은 **사용하지 않음** — 직접 확인 결과 "KODEX 200"과
      "TIGER 200"이 둘 다 1, "KODEX 레버리지"는 3인데 이 숫자를 사람이 읽을 수 있는
      이름으로 바꿀 공식 매핑표를 찾지 못해, 잘못된 라벨을 보여주느니 아예 표시하지
      않는 쪽을 택함. `main()` 마지막에 `save_to_mongodb(week, entry)` 다음으로 호출되며,
      독립된 흐름이라 실패해도(거래일 없음 등) 위의 kospi/kosdaq/vol/rate 저장에는
      영향을 주지 않는다.
  11. **`build_weekly_digest`/`save_weekly_digest`**(2026-07-26 추가, 사용자 요청 —
      "주간분석.py 실행 후에도 일간처럼 digest 파일을") — `save_to_mongodb(week, entry)`
      직후 `digests/weekly_digest_YYYY-W##.json`을 같이 생성한다. 일간 digest(저장분석.py
      "저장분석.py" 절 참고)는 Claude/Codex가 만든 `analysis.테마`/`상승원인`을 그대로
      담지만, 주간분석.py는 AI를 호출하지 않아 그 데이터 자체가 없다 — 대신 `import 저장분석`
      해 `classify_mood`/`MOOD_STRONG`/`MOOD_MILD`만 재사용하고, mood/`avg_change_rate`/
      `up_ratio`는 이미 계산한 `entry['vol']`(거래대금 top50)의 `changeRate`로 구한다.
      `top_movers`는 `vol`/`rate` 각 상위 6개(중복 종목명 제거)에서 종목명·`카테고리`
      (8번 `attach_categories`가 이미 채운 값)·`changeRate`만 담는다 — **`상승원인` 필드는
      없음**(AI 텍스트 분석 자체가 없어서). `entry`에 `vol`/`rate`가 없으면(KIS 보강 실패로
      건너뛴 주) `mood`는 `'정보없음'`, `top_movers`는 빈 배열로 저장된다.
  > **RS Score 랭킹은 이 스크립트가 아니라 별도 `rs랭킹.py`가 계산한다**(2026-07-11
  > 도입 당일엔 여기(11번 항목)에서 계산해 `weekly_indices.rsRank`로 저장했으나, 같은
  > 날 결과를 보여줄 곳이 주간뷰가 아니라 독립된 "RS랭킹" 탭으로 확정되면서 분리했다 —
  > 아래 "rs랭킹.py" 절 참고, [HISTORY.md](HISTORY.md)에도 이 분리 이력 기록.

### 월간분석.py (2026-07-26 도입 — "주간분석.py가 하는 걸 월 단위로도" 사용자 요청)
```bash
python 월간분석.py   # 아무 때나 실행 가능 (장마감 후가 자연스러움, 특히 그 달의 마지막
                     # 거래일 다음날 실행하면 그 달 전체 확정치가 저장됨)
```
### 망각 weekly 카드 (2026-11-16 도입, 사용자 요청 — "주간 테마도 일간이랑 같은 방식으로")
```bash
python 주간분석.py                                # 1) 주간 데이터(weekly_indices). 끝에 다음 단계와 토요일 날짜를 출력
# 2) Claude Code가 분석결과/주간분석결과_2026-W46.json 작성
python 주간분석.py --save 2026-W46                # 3) MongoDB 저장 + 망각/2026-11-14/weekly/ 카드(저장분석.py에 해당)
python 인스타그램망각.py 2026-11-14 --weekly       #    (카드만 다시 만들 때)
```
- **웹앱 주간뷰 "핫한 테마"**(2026-11-16 사용자 요청 — "웹앱에서도 뉴스분석처럼 핫한 테마 6개"): `--save`가
  `weekly_indices/{week}.analysis = {테마, 등락률}`을 `$set`한다. 규칙 위반이 있으면 저장을 거부한다(저장분석.py처럼).
  `/api/getData?week=`는 문서 전체를 내려주므로 API 수정은 없고, `App.jsx` 주간뷰가 일간과 같은 `ThemeTable`을
  맨 위에 그린다(`analysis`가 없는 과거 주차는 표가 숨겨짐). `python 주간분석.py` 재실행은 `$set`이 kospi·kosdaq·
  vol·rate·lastTradingDate만 덮으므로 저장된 `analysis`는 남는다 — 다만 순위가 바뀌었으면 `--save`를 다시 해야 한다.
- **카드는 today와 같은 양식 6장**(표지, 핫한 테마 6칸, 등락률 1~20위 5개씩 4장). `today_slides()`를 그대로 쓰고
  `post['labels']`로 날짜·제목 문구만 바꾼다(표지 "이번 주 등락률 상위 20", 오른쪽 "11.09–11.13 주간").
  폴더는 그 주 **토요일 날짜**(사용자 확정), `validation.json`에는 `weekly` 칸만 갱신, 상태 키는 `계정|토요일|weekly`.
- **`주간분석결과_YYYY-W##.json` 작성 규칙** — 일간 `분석결과`의 `테마` 규칙(위 "`테마` 배열을 쓸 때 지킬 규칙")을
  그대로 따른다: 그 주 일간 `분석결과_*.json` 5일치 테마·상승원인과 `weekly_indices`의 `vol`/`rate`(상위 50)를 함께 읽고
  주간 기준으로 테마를 다시 묶는다(겹치면 합치기, 테마명 15자·핵심재료 50자 이내 명사형, 카드용 `피드재료` 3줄 이내).
  - `테마`는 **정확히 6개**, `주요종목`의 %는 **주간 등락률**(weekly_indices 값, 소수 첫째 자리).
  - `등락률`은 주간 등락률 상위 20 전부에 `종목명`·`상승원인`·`카테고리`. 상승원인은 카드에 그대로 들어가는 한 줄이라
    50자 안팎 명사형으로 쓰고, 수치 꼬리와 "N일 상한가"는 넣지 않는다. 주간 카드·캡션은 `isUpperLimit`(주중 상한가)을
    쓰지 않는다(2026-11-16 사용자 결정 — "주간 분석에 일간 상한가는 필요 없다". 그 판정은 전날 UN 종가 기준이라 NXT
    시간외 영향으로 진에어·한진 11/10 상한가를 놓친 것도 확인했으나, 웹앱에서도 필요 없다고 해 판정 코드는 고치지 않고
    웹앱 주간 등락률 표의 상한가 행 배경도 `Tables`의 `showUpperLimit={false}`로 숨김. 일간·월간 표는 그대로).
    일간 분석에 없는 종목(일간 거래대금 300억 미만 등)은 Naver 뉴스로 확인해서 쓴다.
  - 형식: `{"week", "period", "analysis": {"테마": [...], "등락률": [...]}}`. `--save`가 `analysis`만 MongoDB에 넣는다.
- `build_weekly()`가 검사한다: 테마 개수·글자 수·주요종목 형식, 상위 20 상승원인 누락, 지수(weekly_indices vs Naver 종가와
  직전 주 종가로 다시 계산한 등락률), 이미지 숫자 대조, 레이아웃 넘침. 하나라도 걸리면 `review_required`.
- **종목 거래대금**: 2026-11-16부터 `주간분석.py`가 `rate` 항목에도 `tradingVolume`(백만원)을 저장한다. 그 전 주는
  `vol` 매칭 → KIS UN 일별 합계(`Sources.weekly_value`) 순으로 채운다.
- 집계 범위 문구의 금액은 `300억 × 그 주 거래일 수`(주간분석의 `RATE_MIN_AMOUNT` 스케일링과 같음).

- **주간분석.py를 "주"에서 "달" 단위로 그대로 옮긴 구조** — 새 로직을 만들지 않고 가능한
  부분은 전부 `import 주간분석`으로 재사용한다: `fetch_weekly_category_map(trading_dates)`/
  `attach_categories(items, cat_map)`는 이름에 "weekly"가 붙어 있을 뿐 실제로는 `trading_dates`
  리스트만 받는 완전히 범용적인 함수라 그대로 호출하고(중복 구현 없음), ETF 랭킹도
  `fetch_etf_universe()`/`ETF_MIN_MARKET_CAP`을 그대로 재사용한다(`rs랭킹.py`가
  `import 주간분석`해 `attach_categories`/`week_key`/`monday_of`를 재사용하는 기존 패턴과
  동일). `뉴스분석.py`도 주간분석.py와 동일하게 KIS 통합(KRX+NXT) 보강 로직 재사용을 위해
  import한다.
- **`month_key(d)`**: `"YYYY-MM"` 형태(예: `"2026-07"`) — 주간분석.py의 `"YYYY-W##"`와
  달리 **숫자만 있어 사전식 정렬이 그대로 시간순과 일치**한다(주간분석.py가 겪는 "_id
  문자열 정렬이 시간순이 아니다" 함정이 애초에 없음). 다만 `get_previous_month_vol_ranks()`는
  일관성을 위해 주간분석.py와 동일하게 `(year, month)` 튜플로 명시 비교하는 방식을
  그대로 따랐다(사전식 정렬에 의존해도 결과는 같지만, 다른 스크립트와 같은 안전한 패턴을
  유지하는 쪽을 택함).
- **`resolve_target_month(lookback_days=70)`**: 이번 달(또는 아직 거래일이 없으면 가장 최근
  완결된 달)의 실제 거래일 목록을 KOSPI 지수 데이터 기준으로 계산 — `monthly_change()`와는
  별개 함수(주간분석.py의 `resolve_target_week()`/`weekly_change()` 관계와 동일한 이유로
  분리). `LOOKBACK_DAYS=70`은 이번 달(최대 31일) + 비교 기준인 지난 달 마지막 종가 확보용
  여유(공휴일 감안 약 2.3개월치) — 주간분석.py의 `LOOKBACK_DAYS=21`(3주치)을 월 단위
  스케일로 늘린 값. `calendar.monthrange()`로 그 달의 말일을 구해 슬라이싱 구간을 명시적으로
  달 경계 안으로 제한한다(주간분석.py는 `LOOKBACK_DAYS`가 애초에 다음 주로 안 넘어가서
  이 캡이 불필요했지만, 월간은 여유분이 커서 달 경계를 넘겨 계산하는 사고를 막기 위해
  `monthly_change()`/`resolve_target_month()` 둘 다에 명시적으로 캡을 둠).
- **`fetch_monthly_market_data(trading_dates)`**: `fetch_weekly_market_data()`와 완전히
  동일한 로직(전종목 `fdr.DataReader(code, 달 시작 10일 전, 달 마지막 거래일)` 1회 호출 →
  `Volume×Close` 일별 합산으로 거래대금 근사)을 윈도우만 그 달 전체로 넓혀 적용 — 종목당
  호출 시간 자체는 날짜 범위와 무관하게 거의 동일해서(직접 확인한 주간분석.py의 "종목당
  0.058초" 수치와 비슷한 수준), 전체 실행 시간도 주간분석.py와 크게 다르지 않다(둘 다
  병목은 전종목 순회 자체이지 개별 호출의 날짜 범위가 아님).
- **임계값은 주간분석.py와 동일하게 그 달 실제 거래일 수에 비례 스케일링** —
  `뉴스분석.RATE_PRECHECK_MIN_AMOUNT`(30억)·`뉴스분석.RATE_MIN_AMOUNT`(300억)에 그 달 실제
  거래일 수(보통 19~23일)를 곱함 — 5거래일 기준 150억/1500억이던 주간 임계값이 월간에서는
  20거래일 기준 600억/6000억 안팎으로 자연히 커진다.
- **`enrich_monthly_with_kis(...)`**: `enrich_weekly_with_kis()`와 동일한 구조(종목별
  `_fetch_kis_daily(token, code, 'UN', 그 달 마지막 거래일, lookback_days=KIS_LOOKBACK_DAYS)`로
  거래대금·거래량 합계 + 통합 종가, `'J'`로 등락률 기준선). **`KIS_LOOKBACK_DAYS=45`**로
  주간분석.py의 `15`보다 늘렸다 — 그 달 전체(최대 31일) + 지난 달 마지막 거래일까지
  포함해야 하므로 15일로는 부족하기 때문(직접 계산: 31일 + 여유). 상한가 판정(그 달에
  하루라도 일간 등락률 29.5% 이상을 친 날이 있는지)도 주간과 동일한 방식으로 재정의해
  그대로 적용.
- **`get_previous_month_vol_ranks(month_key_str)`**: 직전 달의 거래대금 순위를 가져와
  `prevRank`를 채움 — 주간분석.py의 `get_previous_week_vol_ranks()`와 동일한 목적·구조.
- **`etf_monthly_rank(db, top=15)`**: `주간분석.fetch_etf_universe()`/`주간분석.ETF_MIN_MARKET_CAP`
  (최소 AUM 100억원)을 그대로 재사용해 그 달 등락률 상위 15를 뽑고 `monthly_indices`
  문서에 `etfRank`로 `$set` — `etf_weekly_rank()`와 동일한 구조, 윈도우만 그 달 전체.
- **저장 위치**: MongoDB `monthly_indices` 컬렉션, `_id = "YYYY-MM"` 1건에 `{kospi, kosdaq,
  vol, rate, lastTradingDate, etfRank}`를 `$set`(upsert) — `weekly_indices`와 완전히 동일한
  문서 구조, 컬렉션만 다름.
- **웹앱 연동**: `api/getData.js`가 `?month=YYYY-MM`으로 그 달의 vol/rate/etfRank 전체를
  지연 조회하고(`?week=`와 동일한 패턴), 파라미터 없는 기본 응답에도 `monthlyIndices`
  (달별 kospi/kosdaq/lastTradingDate 요약)를 `weeklyIndices`와 나란히 내려준다. 프론트는
  달력 제목("YYYY년 M월", `Calendar.jsx`)이 그 달에 `monthlyIndices` 데이터가 있을 때만
  클릭 가능해지고 클릭하면 그 달 데이터를 지연 조회한다 — 주차(W##) 칸 클릭과 완전히
  같은 UI 패턴(`IndexSummary`/`CategoryPieCarousel`/`EtfRankTable`/`Tables`를 동일하게
  재사용, `App.jsx`의 `monthSelected`/`monthVolRate` 상태). **날짜·주차·달 선택은 서로
  배타적**이라 하나를 클릭하면 나머지 둘의 선택 상태가 함께 초기화된다(기존에 날짜↔주차
  전환 시 서로 지우던 것과 동일한 원칙을 셋으로 확장).
- **표준 워크플로우(주간분석.py의 9번 항목과 동일한 패턴)는 아직 적용하지 않음** — 카테고리
  공백을 자동으로 점검·보정하는 절차는 이 스크립트가 재사용하는 `주간분석.fetch_weekly_
  category_map()`/`attach_categories()`의 동작 방식(그 기간의 일간 `ai_analysis`에서
  못 찾은 종목은 카테고리 필드 자체를 안 붙임)까지는 동일하게 적용되지만, "실행 후 Claude
  Code가 자동으로 미분류 종목을 채워주는" 절차 자체는 아직 이 스크립트에 대해 명시적으로
  확립되지 않았다 — 필요해지면 주간분석.py의 절차를 그대로 월 단위에 적용하면 된다.

### rs랭킹.py (2026-07-11 도입, RS Score 100~80 백분위 도입 당일 90으로 상향, 같은 날
### 주간분석.py에서 분리)
```bash
python rs랭킹.py   # 아무 때나 실행 가능 (주간분석.py와 독립된 별도 흐름)
```
- `주식자동매매/차트분석/16-RS랭킹.md`에 문서화된 RS Score 공식(윌리엄 오닐/IBD 스타일
  근사식: 최근 3/6/9/12개월 수익률에 40/20/20/20% 가중치)을 그대로 포팅했다. 원 구현은
  그 프로젝트의 `backtest/relative_strength.py`에 있으나 완전히 다른 git 저장소라
  import는 못 하고 `compute_rs_scores()`/`_compute_return()`/`_price_at_or_before()`로
  이 파일에 다시 구현했다. `import 뉴스분석`(전종목 유니버스)·`import 저장분석`
  (`VALID_CATEGORIES`)·`import 주간분석`(`attach_categories()`/`week_key()`/
  `monday_of()`) 세 스크립트를 그대로 재사용 — 셋 다 `if __name__=='__main__'` 가드가
  있어 import만 해선 각 스크립트의 `main()`이 실행되지 않는다(뉴스분석.py를 여러
  스크립트가 import하는 기존 패턴과 동일).
- **`resolve_as_of_date(lookback_days=10)`**: KOSPI 지수 데이터 기준으로 가장 최근
  실제 거래일 하나만 구한다 — 주간분석.py의 `resolve_target_week()`과 달리 "그 주 전체
  거래일 목록"이 필요 없어(RS Score는 기준일 하나만 씀) 더 단순한 독립 버전으로 새로
  만들었다.
- **대상 종목**: `뉴스분석.fetch_market_data()`가 주는 전종목(KONEX·스팩 제외, 약
  2,875개) — 사용자가 "느려도 전종목 대상"으로 확정. 종목당 `fdr.DataReader(code,
  기준일-400일, 기준일)`을 1회 호출해 12개월치 종가 이력을 받으므로(기존
  `fetch_weekly_market_data()`의 10일치 호출보다 훨씬 넓은 구간), 전체 실행 시간이 그
  함수보다 상당히 길어질 수 있다(직접 측정 전이라 정확한 수치는 없음).
- **상장 1년 미만 제외**: 12개월 수익률 계산에 필요한 이력 자체가 365일보다 짧으면
  (FDR엔 상장일 필드가 없어 이력 길이로 판단) 최근 상장(또는 장기 거래정지)으로 보고
  제외 — 원 프로젝트와 동일한 자연스러운 처리.
- **`rsScore`는 그 실행에 계산 성공한 종목군 내 백분위(0~100)**다(원 프로젝트의
  `rs_percentile`과 동일한 정의 — 전체 시장에 대한 절대 기준이 아니라 "상장 1년 미만
  제외 후 전종목" 후보군 내 상대 순위). 화면에 보이는 "RS score 100점~90점"이 바로 이
  값이며, **백분위 90 이상만 필터링해 저장**한다. **원래 80으로 도입했다가 같은 날
  90으로 상향**(사용자 확정) — 80 기준 첫 실행에서 527개 중 364개가 카테고리 미분류로
  나와, 근거(그날의 뉴스)없이 이름만 보고 분류해야 하는 종목 수가 감당하기 어려울
  정도로 많았기 때문.
- **저장 위치**: MongoDB `rs_ranking` 컬렉션의 **단일 문서**(`_id: 'latest'`)에
  `{asOfDate, weekKey, rsRank: [{rank, code, name, rsScore, 카테고리?, 신규카테고리후보?}],
  updatedAt}`을 `$set`(upsert) — `weekly_indices`처럼 주차별로 문서를 쌓지 않는다.
  **이유**: "RS랭킹" 탭은 달력처럼 날짜/주차를 선택해 과거를 보는 화면이 아니라 "지금
  기준 RS 랭킹"만 보여주면 되도록 설계됐기 때문(사용자 결정) — 매 실행마다 `latest`
  문서 하나를 덮어써서 항상 가장 최근 계산 결과만 남긴다. `weekKey`는 참고용 메타데이터
  (주간분석.py의 `week_key(monday_of(as_of_date))`로 계산)일 뿐 조회 키로 쓰이지 않는다.
- **카테고리 원천은 2단계 병합**: **1순위 `fetch_global_category_map()`**(`ai_analysis`,
  저장된 모든 문서를 날짜 오름차순으로 훑어 종목명별 최신 카테고리를 모음 — 항상 가장
  최신 판단), **2순위 `fetch_category_cache_map(db)`**(`rs_category_cache` 컬렉션,
  `ai_analysis`에 한 번도 등장한 적 없는 RS 전용 종목을 위한 영속 폴백, 아래 "RS 랭킹
  카테고리 영속 캐시" 절 참고). `rs_ranking()`이 `{**cat_map_cache, **cat_map_ai}`로
  병합해 `ai_analysis` 쪽이 있으면 그걸로 덮어쓴다(사용자 확정 — "이미 `ai_analysis`에서
  분류된 종목은 그 카테고리를 그대로 사용"). 매칭에 쓰는 카테고리 목록은 `테마`/
  `거래대금`/`등락률`과 동일한 위 카테고리 목록(현재 32개, `저장분석.VALID_CATEGORIES`)
  이며, 별도 목록을 두지 않는다 — `import 저장분석`으로 이 상수를 그대로 재사용해 세
  번째 사본이 생기지 않는다.
- **"이미 분류된 종목은 스킵"의 의미**: 어떤 종목이 과거 `ai_analysis` 또는
  `rs_category_cache` 어딘가에 유효한 `카테고리`가 있으면 `주간분석.attach_categories()`
  가 그대로 채우므로 다시 판단할 필요가 없다 — 스크립트가 자동으로 스킵하는 효과.
  **둘 다에 없는 종목만** 이 함수들로는 못 찾는다 — 스크립트 자체는 Claude/Codex를
  호출하지 않으므로(기존 vol/rate 카테고리와 동일한 원칙) 새로 판단하지 못하고
  `카테고리` 필드 없이 남는다.
- **표준 워크플로우(기존 9번 항목과 동일한 패턴)**: `python rs랭킹.py` 실행 직후 Claude
  Code가 `rs_ranking.latest.rsRank`에서 `카테고리`가 없는 종목만 골라 본업·최근 뉴스
  기준으로 위 32개 목록 중 하나를 판단하고(불확실하면 WebSearch), 적합한 게 없으면
  `카테고리: '기타'` + `신규카테고리후보`로 표시한 뒤 사용자에게 새 카테고리 추가가
  필요한지 알린다. **이 분류 결과는 `rs_category_cache`에 `upsert`해 영속 저장**(`_id`=
  종목명, `{code, 카테고리, 신규카테고리후보?, classifiedAt, source:'claude_code_manual'}`)
  하고, 필요하면 `rs_ranking.latest.rsRank`도 같이 patch해 재실행 없이 바로 화면에
  반영한다 — `rs_category_cache`에 기록된 건 다음 실행 이후로도 `fetch_category_
  cache_map()`이 계속 찾아내므로, `rs_ranking.latest`에만 직접 patch했을 때(재실행마다
  덮어써서 사라짐)와 달리 영속적이다. **새 카테고리를 정식 추가할지는 항상 사용자가
  결정**하며 Claude Code가 임의로 목록을 늘리지 않는다(위 "카테고리 필드는 아래 32개
  값 중 하나만 쓴다" 절과 동일한 원칙) — 이 분류 스크립트 자체는 매번 새로 작성하는
  일회성 스크립트로 유지하고(9번 항목과 동일한 "마이그레이션 스크립트를 매번 새로
  작성" 관례), `rs랭킹.py`에 새 함수로 만들지 않는다.
- **RS 랭킹 카테고리 영속 캐시(`rs_category_cache`, 2026-07-11 도입, 위치·이름은
  주간분석.py에 있을 때와 동일)**: `_id`=종목명, `{code, 카테고리, 신규카테고리후보?,
  classifiedAt, source}` 구조(ARCHITECTURE.md "MongoDB 컬렉션" 표 참고).
  `fetch_category_cache_map(db)`는 조회 시점에 `저장분석.VALID_CATEGORIES`에 **현재**
  있는 값을 가진 문서만 반환한다(`$in` 필터) — 카테고리 목록이 나중에 개편(이름 변경·
  삭제)돼 저장 당시엔 유효했던 값이 더 이상 목록에 없으면 별도 삭제·수정 없이 이
  조회에서 자동으로 빠지고, 그 종목은 다시 "미분류"로 취급돼 재분류 대상이 된다(사용자
  요청 — "카테고리 숫자나 이름이 변경되면 변경사항도 자동으로 업데이트해서 분류").
  `report_stale_category_cache(db)`가 `rs_ranking()` 시작 시 이런 무효화된 문서를
  콘솔에 미리 보고한다(진단 전용, 아무것도 지우거나 고치지 않음 — 목록이 나중에
  원래대로 되돌아오면 그 문서도 자동으로 다시 유효해지는 복구성을 의도적으로 남겨둠).
  두 함수 모두 스크립트가 이미 열어둔 `db` 핸들을 그대로 받아 쓴다(`fetch_global_
  category_map()`처럼 별도 `MongoClient`를 새로 열지 않음). **2026-07-11, 첫 90점
  기준 실행(264개 중 미분류 150개)의 임시 `기타` 표시는 `rs_category_cache`에 시딩하지
  않았다** — 조사 없이 채운 placeholder(`신규카테고리후보` 없음)를 영속 캐시에 넣으면
  `기타`가 항상 `VALID_CATEGORIES`에 속해 위 조회 시점 필터링에도 걸리지 않아 "진짜
  분류됨"으로 영구히 굳어버리기 때문 — 나중에 그 150개를 실제로 WebSearch 섞어가며
  조사할 때(사용자가 이미 계획해둔 대로) 그 결과만 `rs_category_cache`에 upsert한다.
  `weekly_indices/2026-W28.rsRank`에 남아있는 기존 임시 `기타` patch는 그 주의
  스냅샷으로는 무해하므로 그대로 둔다(RS Score 계산·저장이 `rs_ranking` 컬렉션으로
  옮겨간 뒤에도 `weekly_indices`의 이 옛 필드 자체를 지우지는 않음 — 과거 데이터는
  백필/정리하지 않는 기존 원칙과 동일).
- **주차별 전종목 히스토리(`_id=weekKey`, 2026-07-11 추가)**: `'latest'` 문서와 같은
  `rs_ranking` 컬렉션 안에 `_id`를 주차(예: `"2026-W28"`)로 둔 문서를 추가로 저장한다 —
  `{asOfDate, weekKey, scores: [{code, name, rsScore}, ...계산 성공한 전종목(2026-07-11
  기준 약 2,626개), 카테고리 없음], updatedAt}`. `'latest'` 문서는 그 주 백분위 90 이상
  종목만(+카테고리) 담는 반면, 이 문서는 **백분위 임계값과 무관하게 계산에 성공한
  전종목**을 담는다 — "종목 분석" 탭의 "시장관심도"가 특정 종목의 RS Score 추이를
  보여주려면 그 종목이 어느 주엔 90 미만이라 `'latest'`(정확히는 그 주 시점의 top
  리스트)에서 빠졌더라도 그 주의 실제 점수를 알아야 하기 때문. 카테고리는 이 용도에
  필요 없어 넣지 않음(카테고리는 `'latest'` 리스트에만 있으면 충분). `_id`가 `'latest'`
  라는 리터럴 문자열과 절대 겹치지 않는 이유는 `weekKey` 포맷이 항상 `"YYYY-W##"`이기
  때문 — 한 컬렉션 안에 "매번 덮어써지는 최신 스냅샷 1건"과 "주마다 쌓이는 히스토리
  문서들"이 안전하게 공존한다.

### 종목스크리닝.py (2026-10-31 도입, "종목스크리닝" 탭 데이터 원천)
```bash
python 종목스크리닝.py            # 저장 (/종목스크리닝 스킬이 /종목서칭 실행 후 호출)
python 종목스크리닝.py --dry-run  # 저장 없이 주차·분류 결과만 미리보기
python 종목스크리닝.py --refresh-fin [weekKey] [--dry-run]  # 저장된 주차(기본 최신)의 종목별 실적(fin)만 DART로 다시 받아 갱신
```
- **입력**: `/종목서칭` 스킬(`~/.claude/commands/종목서칭.md`, 주식자동매매 프로젝트의
  `scratch_stock_search.py` — 일봉 종가 ≥ 50일선, 50일선 > 150일선·200일선, 시총 1,000억 이상, **최근 1년 내 액면병합 종목 제외**(2026-10-31 추가, `--merge-lookback-days`; 이미 저장된
  `stock_screening/2026-W44`는 이 조건 추가 전 저장분이라 해당 4종목 한국캐피탈·아스트·조일알미늄·DKME를
  수동으로 뺌, 73→69종목), **최근 20거래일 일평균 거래대금(KRX, NXT 미포함) 30억원 이상**(2026-11-13
  추가, `--min-avg-value-eok`/`--avg-value-days`, 0이면 끔 — W45 57종목 중 34개가 30억 미만이라 유동성 기준
  추가를 사용자가 결정. W44·W45는 소급하지 않고 W46부터 적용, 화면 조건 문구에 "(W46~)" 표기) 등)이
  `주식자동매매/분석결과/종목서칭_{기준일}.csv`로 저장한 결과 중 파일명 날짜가 가장 최근인 것.
  다른 프로젝트라 import 못 하고 경로로만 참조한다(`SEARCH_RESULT_DIR`). 기준일이 오늘보다 4일
  넘게 오래됐으면 중단하고 종목서칭 재실행을 요청한다.
- **저장 주차 규칙(사용자 지정)**: 한 주는 금요일에 끝난 것으로 본다 — **금·토·일에 실행하면
  이번 주 주차**(예: 2026-10-31 토 → `2026-W44`), **월~목에 실행하면 직전 주 주차**(예: 10/29 목 →
  `2026-W43`). `주간분석.week_key()`/`monday_of()`를 재사용하므로 weekKey 포맷은 다른 주차 문서와
  같다(`"YYYY-W##"`, 0 패딩 없음). 월~목 실행분은 그 주 기준일 데이터가 직전 주차 이름으로
  들어가므로 실제 기준일은 문서의 `asOfDate`에 따로 남긴다.
- **이미 그 주차 문서가 있으면 덮어쓰지 않고** `[알림] 이미 W## 주차 종목스크리닝을 했습니다`만
  출력하고 종료한다(분류·종목서칭 CSV 확인보다 먼저 검사). 덮어쓰기·강제 옵션은 없다 — 잘못 저장했으면
  사용자 확인 후 `stock_screening`에서 그 `_id` 문서를 직접 삭제하고 다시 실행한다.
- **업종 = 앱 공통 카테고리 32개**(`저장분석.VALID_CATEGORIES`, 위 "AI 분석 JSON 형식" 절의 규칙
  그대로). `rs랭킹.py`의 `fetch_category_cache_map()`(rs_category_cache)과
  `fetch_global_category_map()`(ai_analysis, 우선)를 재사용해 같은 2단계 병합으로 분류를 붙인다.
  **둘 다에 없는 종목이 있으면 저장하지 않고 `[분류 필요]` 목록을 출력한 뒤 종료 코드 2로 끝난다** —
  이 스크립트는 Claude를 호출하지 않으므로, Claude Code가 `rs랭킹.py` 표준 워크플로우와 동일하게
  (본업·최근 뉴스 기준, 불확실하면 WebSearch, 맞는 게 없으면 `기타`+`신규카테고리후보`, 새 카테고리
  추가는 사용자 결정) 분류해 `rs_category_cache`에 upsert한 뒤 스크립트를 다시 실행한다. 이 분류
  캐시는 RS랭킹과 공유한다(이름은 RS지만 종목명→카테고리 영속 캐시로 동일하게 쓰임).
- **저장 위치**: MongoDB `stock_screening` 컬렉션, 주차마다 문서 1개(`_id`=weekKey, `insert_one`) —
  `{weekKey, weekStart, asOfDate, condition, total, categoryCounts: [{category, count}, ...개수 내림차순],
  stocks: [{code, name, market, close, marcap, 카테고리, 신규카테고리후보?, fin?}, ...시총 내림차순], savedAt, finFetchedAt?}`.
  `api/getScreening.js`가 전부 읽어 (연도, 주차) 숫자 순으로 정렬해 반환하고, 프론트엔드
  `ScreeningView.jsx`가 주차 선택·종목 수 추이·업종 추이를 계산한다([FRONTEND.md](FRONTEND.md) 참고).
- **종목별 실적 `fin`(2026-10-31 도입, "실적 분포" 차트용)**: 저장할 때(그리고 `--refresh-fin`으로 기존 주차에) DART
  `fnlttSinglAcntAll`로 종목마다 **연간**(가장 최근 사업보고서의 당기 vs 전기 — 올해 보고서는 내년 3월에야 나오므로
  작년·재작년 순으로 프로브)과 **분기**(올해 3분기→반기→1분기 순으로 가장 먼저 있는 보고서의 당 분기 3개월 vs 전년 동기
  3개월, 올해가 없으면 작년)를 받아 `stocks[i].fin = {annual, quarter}`에 저장한다. 각 칸: `label`("2025 vs 2024" /
  "2026 2Q vs 2025 2Q"), `period`(분기만), `fsDiv`(CFS 우선·없으면 OFS), 원자료(억원: `revenue`·`revenuePrev`·
  `opIncome`·`opIncomePrev`·`netIncome`·`equity`), 파생값(`opGrowth`·`opMargin`·`roe`, %, 소수 첫째 자리), `skip`.
  - **DART 필드 의미(삼성전자로 직접 확인, 2026-10-31)**: 사업보고서 IS/BS는 `thstrm_amount`=당기(말)·`frmtrm_amount`=
    전기(말)라 **보고서 1건에 두 해가 같이 옴**. 반기·3분기 IS는 `thstrm_amount`=당 분기 3개월, **`frmtrm_q_amount`=전년 동기
    3개월**(`*_add_amount`는 누적). 1분기 IS는 3개월/누적 구분이 없을 수 있어 `frmtrm_q_amount` 우선·없으면 `frmtrm_amount`
    (1분기 보고서로는 아직 실측 못 함). 손익은 `sj_div` IS→CIS 순(같은 계정명이 자본변동표 SCE에도 있고, 손익계산서 없이
    포괄손익계산서(CIS) 하나만 내는 회사가 많음), 자본은 BS.
  - **계산식(파생값은 Python 한 곳에서만 계산, 프론트는 표시만 — `derive_metrics()`)**: `opGrowth`=(영업이익−전년)÷전년×100
    (전년 영업이익 > 0일 때만), `opMargin`=영업이익÷매출액×100, `roe`=당기순이익÷(지배기업소유주지분, 없으면 자본총계)×100
    — "종목 분석" 탭(`StockAnalysis.jsx`)의 ROE 정의와 같고 **분기도 연환산하지 않는다**(그래서 분기 ROE는 값이 작음).
  - **차트 제외 사유 `skip`(우선순위 순)**: `noData`(영업이익·전년·매출·순이익·자본 중 하나라도 없음 — 보험사처럼 매출 라인이
    없는 금융업, DART 전기 값이 빈 종목) > `prevOpLoss`(전년 영업이익 ≤ 0 — 흑자전환·적자지속) > `roeNegative`(ROE < 0).
    화면은 이 종목들을 차트에서 빼고 차트 아래에 사유별로 이름을 나열한다.
  - **계정명 후보는 `종목분석.py`의 상수에 W44 69종목 실측으로 확인한 표기를 더해 `종목스크리닝.py`에서만 확장**(종목 분석 탭·
    즉석분석 로직과 1:1로 맞춘 그쪽 상수는 안 건드림): 매출 `수익`(K-IFRS 1115 이후 가장 흔함)·`매출액(매출액)`, 순이익
    `연결당기순이익(손실)`·`반기순손익` 등과 지배기업 귀속 순이익 폴백(합계 줄 없는 회사), 자본 `지배기업지분` 등.
  - **실패 처리**: 종목별 조회는 3회 재시도, 끝내 실패하면 그 종목 `fin`만 비움. `--refresh-fin`은 실패 종목의 이전 `fin`을
    지우지 않고 유지(2026-11-01 W44 백필 중 네트워크 오류로 28종목이 한꺼번에 실패한 일이 있어 추가). `DART_API_KEY`·
    `_dart_corp_codes.json`이 없으면 경고 후 fin 없이 저장(corp_code 캐시를 새로 받는 경로는 KRX(FDR)를 호출하므로 여기선 안 탐).
  - **기간별 실적 `fin.hist`(2026-11-05 도입, "실적 비교표"용)**: `{annual: [...], quarter: [...]}`, 각 배열은 오래된 기간 → 최근
    기간. 칸: `period`("2025" / "2026 2Q"), `fsDiv`, `revenue`·`opIncome`·`netIncome`(억원)과 전년(동기) 값 `revenuePrev`·
    `opIncomePrev`·`netIncomePrev`(화면의 YoY 색칠용 — 보고서에 같이 실린 전기 값), 기말 자본 `equity`, `roe`(순이익÷기말 자본×100,
    분기도 연환산 안 함 — 위 `fin`과 같은 정의). 계정명 후보는 위와 같은 확장 상수.
    - **연간**: 최근 3개년(작년 사업보고서부터, 1~3월처럼 작년 보고서가 아직 없으면 한 해 더 거슬러 감). **분기**: 최근 8개
      분기(아직 미제출인 최신 분기는 건너뜀). **창(3개년·8개 분기)은 종목별 가장 최근 보고서부터 고정**하고 그 안에서 보고서가 없는
      기간은 담지 않는다 — 3년 이내 상장 종목은 상장 전 보고서가 DART에 없어 자연히 빠지고(사용자 지정 규칙: 보고서 있는 기간까지만
      표시), DART 누락(방림 2026 1Q, 2026-11-05 확인)도 그 칸만 빈다. 처음엔 "보고서 없는 기간이 나오면 상장 전으로 보고 중단"으로
      만들었다가 방림이 2개 분기만 나와 창 고정 방식으로 바꿈.
    - **4분기 = 사업보고서 − 3분기보고서 누적**(IS `thstrm_add_amount`=9개월 누적, `frmtrm_add_amount`=전년 9개월 누적 — 삼성전자
      2024 4Q 영업이익 6.49조로 검증). 연간·3분기 보고서의 CFS/OFS가 다르거나 3분기보고서가 없으면 그 4분기는 비운다. 4분기 자본은
      연말(사업보고서 BS) 값.
    - 같은 보고서를 산점도 `fin`과 함께 쓰므로 `make_report_fetcher()`가 종목별로 (연도, 보고서코드) 조회를 메모이즈한다.
    - 실적 발표 시즌엔 최신 분기를 낸 종목과 아직 안 낸 종목이 섞여 화면 열이 9개가 될 수 있다(2026-11-05 W44: 2026 3Q 1종목).
  - 호출량(hist 포함): 종목당 약 10~15회 × 69종목, 2026-11-05 W44 실측 약 265초. (hist 도입 전: 종목당 약 5~8회 × 69종목, 0.2초 간격으로 1~2분(DART 일 한도 20,000회 대비 미미). 종목코드→corp_code는
    `주도주분석.py`처럼 `_dart_corp_codes.json`의 `stock_code` 역매핑.
- **스킬 파일**: `~/.claude/commands/종목스크리닝.md`(`/종목스크리닝`, 같은 내용을 프로젝트
  `.claude/commands/종목스크리닝.md`에도 커밋해 둠 — 고치면 두 곳을 같이 고칠 것) — 0) `--dry-run`으로 이미 했는지
  확인 → 1) `/종목서칭` 절차 실행 → 2) `python 종목스크리닝.py` → 3) 미분류 분류·재실행 → 4) 결과 보고.

### 전종목실적.py (2026-11-21 도입, "종목스크리닝 실적 방식으로 전 종목, 이틀로 나눠서" 사용자 요청)

```bash
python 전종목실적.py --build-universe   # 대상 목록 → 전종목실적_universe.json (시가총액 내림차순)
python 전종목실적.py --part 1           # 1일차: 앞쪽 절반 / --part 2: 2일차 뒤쪽 절반
python 전종목실적.py --status           # 진행 현황
# 옵션: --limit N(시험) --max-calls N(기본 9500) --refetch(받은 종목도 다시) --dry-run
```

- **대상**: 주식자동매매 프로젝트의 KRX 일별시세 스냅샷(`/종목서칭`과 같은 `krx_daily_market_snapshot.pkl`) 마지막 거래일 기준
  코스피·코스닥(코넥스 제외), 시가총액 1,000억↑, 종가 1,000원↑, 최근 2거래일 연속 거래량 0 제외, 우선주·스팩·ETF·ETN·리츠 제외
  (제외 규칙은 `scratch_stock_search.py`의 `is_preferred`/`_EXCLUDE_NAME_PATTERN` 임포트). 2026-11-20 기준 1,176종목
  (코스피 555·코스닥 621) → 1일차 588 + 2일차 588.
- **실적 값은 `종목스크리닝.py`의 `fin`과 동일** — `fetch_annual_fin`/`fetch_quarter_fin`/`fetch_annual_hist`/`fetch_quarter_hist`를
  그대로 쓰고 DART 호출 래퍼만 따로 둔다(2026-11-21 HMM으로 W47 저장값과 완전 일치 확인).
- **왜 래퍼를 따로 두나**: `종목분석.fetch_financial_statement()`는 status 000이 아니면 전부 "보고서 없음"으로 처리해서,
  일 한도 초과(020)·키 오류(010/011/012/901) 이후 종목이 조용히 빈 실적으로 저장된다. 래퍼는 이 상태에서 즉시 멈추고
  (종료 코드 3), 이번 실행 HTTP 호출 수가 `--max-calls`에 닿아도 멈춘다.
- **DART 한도**: 개인 키 일 20,000회를 `/종목분석`·`/stockcard`·웹앱 즉석분석이 같이 쓰므로 하루 절반 이하만 쓴다.
  실측(2026-11-21) 종목당 HTTP 약 12회(연결 없으면 별도 재조회로 늘어남)·약 4초 → 하루분 588종목 ≈ 7,000회 ≈ 40분.
- **저장**: MongoDB `stock_fin`, `_id` = 종목코드, 종목 하나 받을 때마다 upsert. `status`: `ok`/`noCorp`(corp_code 매핑 없음)/
  `error`(3회 재시도 실패). 다시 실행하면 `ok`만 건너뛰고 나머지(`noCorp`·`error`·미수집)를 다시 시도한다 → 중간에 끊겨도
  이어받기, 캐시 갱신 후 `noCorp` 종목도 같은 명령으로 받힘(noCorp는 DART 호출 없이 매핑만 다시 봄).
- **corp_code 누락**: `_dart_corp_codes.json`은 한 번 받으면 갱신하지 않으므로 그 뒤 상장 종목이 빠진다(2026-07-03 캐시라
  한화머시너리앤서비스홀딩스·엘리스·인제니아테라퓨틱스 누락 → 2026-11-21 파일을 지우고 `종목분석.load_corp_codes()`로 재생성,
  3,942 → 3,989개, 기존 종목 매핑 변화 없음 확인). corpCode.xml 자체에 stock_code가 비어 있는 상장사도 있어(하나에어로 271160 =
  하나에어로다이내믹스 01025617, `company.json`으로 확인) `CORP_OVERRIDES`에 수동으로 넣는다. 전환우선주 `CJ4우(전환)`은
  `is_preferred`가 못 잡아 2026-11-20 목록에 들어갔다(매핑 없음으로 남음) — `--build-universe`에서 `우(전환)`을 따로 제외하도록 고침.
- 최근 상장 종목은 상장 후 보고서만 있어 `annual`이 없고 `hist`도 1~2개 분기뿐이다(정상).
- **수집 결과(2026-11-21)**: 1일차·2일차를 같은 날 실행(사용자 요청, 합계 HTTP 약 16,000회) → 1,175/1,176 `ok`(남은 1개는
  `CJ4우(전환)` 매핑 없음). 분기 1,171(2026 3Q 1,163 · 2Q 8), 연간 1,152.
- **`--summary`(웹앱 "실적 스크리닝" 탭용, 2026-11-21)**: `stock_fin`의 `fin.hist`를 `HIST_COLS` 순서 배열로 압축하고 카테고리
  (`rs랭킹.merge_category_maps()` — RS랭킹·종목스크리닝과 같은 병합 맵)를 붙여 `stock_fin_summary/latest` 문서 하나로 저장(약 785KB,
  원본 그대로면 약 3MB). 카테고리 없는 종목은 `기타`로 넣고 이름을 출력한다 → 아래 규칙대로 분류해 다시 실행.
  **수집(`--part`)이나 카테고리를 바꾼 뒤에는 반드시 `--summary`를 다시 실행해야 화면에 반영된다.** API가 CDN에 1시간 캐시하므로
  배포 환경에선 최대 1시간 늦게 보인다.
- **카테고리 분류(2026-11-21)**: 1,176종목 중 기존 맵에 있던 892개 외 283개를 `종목스크리닝.py` 미분류 절차와 같이 분류해
  `rs_category_cache`에 upsert(`source: 'claude_code_manual'`). 근거는 FDR `StockListing('KRX-DESC')`의 업종·주요제품 + 아래
  "AI 분석 JSON 형식" 절의 카테고리 규칙(의료기기 → `피부/미용`, 렌터카 → `자동차`, 진단키트 → `제약/바이오`(씨젠과 같게),
  PCB·전자소재 → `반도체`, 도시가스·LPG → `에너지/신재생`, 지주회사 → `지주사`, 방송사 → `엔터/게임`(CJ ENM과 같게)).
  43개는 `기타`+`신규카테고리후보`(전자부품 6, 제지/포장재 5, 광고·피혁/가죽원단·가구·건설기계/중장비부품 각 3 등 — 새 카테고리
  추가 여부는 사용자 결정 대기 — 이 중 `광고` 3종목은 2026-12-04 `광고` 카테고리 신설로 편입), 우양피앤엘은 사업 특정이 어려워 후보 없이 `기타`. 일회성 스크립트라 저장소에 두지 않음.
- **분기마다 갱신**: 분기·반기·사업보고서 제출 기한(5/15·8/14·11/14·3/31) 뒤에 `--part 1 --refetch`, 다음 날 `--part 2 --refetch`
  (하루 한도 때문에 이틀) → `--summary`. 시가총액·대상 종목을 새로 잡으려면 먼저 `--build-universe`(이때 2일 분할 경계가 바뀌므로
  양쪽 다 `--refetch`로 다시 받거나, 새 목록에서 빠진 종목은 화면에 안 나오는 것뿐이라 그대로 둬도 됨).
- 웹앱: "실적 스크리닝" 탭(아래 `--summary`, 화면은 [FRONTEND.md](FRONTEND.md) "EarningsScreeningView.jsx" 절).

### api/getStockMarketInterest.js (2026-07-11 도입)
- "종목 분석" 탭의 "시장관심도" 서브탭이 호출하는 전용 API(`?code=종목코드&name=종목명`
  둘 다 필수). 한 번의 호출로 아래 4가지를 계산해 반환한다 — 프론트엔드는 순수 표시만
  담당(`StockAnalysis.jsx`의 `MarketInterestView`).
  1. **최근 10주 RS Score 추이**: `rs_ranking` 컬렉션에서 `_id != 'latest'`인 주차별
     히스토리 문서들을 모아 `$filter`로 이 종목의 `{code, name, rsScore}`만 뽑고
     (`$arrayElemAt`으로 첫 매치만 추림), `weekKey`("YYYY-W##")를 (year, isoWeek) 튜플로
     파싱해 시간순 정렬한 뒤 최근 10개만 취한다 — `_id` 문자열 사전식 정렬이 시간순이
     아니라는 이 프로젝트의 고질적 함정(`주간분석.py`의 `get_previous_week_vol_ranks()`와
     동일한 이유)을 JS `parseWeekKey()`로 동일하게 우회. 그 주 계산 대상에서 아예 빠진
     경우(신규상장 등)는 `rsScore: null`로 표시.
  2. **최근 15거래일 등락률 상위 50 등장**: `stock_data` 컬렉션에서 `_id` 내림차순 최신
### PER밴드.py (2026-12-19 도입, "PER,PBR" 탭 — 사용자 요청 "인스타그램(주식은밥입니다)의 과거 4년 PER·PBR 비교와 같은 방식으로")
```bash
python PER밴드.py --weekly        # 주 1회(수동): 안 받은 종목만 DART 수집 → 요약 재계산 (아래 두 단계를 차례로)
python PER밴드.py --collect       # DART 수집만 → stock_valuation (이미 status ok인 종목은 건너뜀, --refetch로 다시)
python PER밴드.py --summary       # KRX 스냅샷 시가총액으로 밴드 계산 → stock_valuation_summary/latest
python PER밴드.py --status        # 옵션: --limit N, --max-calls N(기본 9500), --refetch, --dry-run
```
- **대상**: `전종목실적_universe.json` 그대로(실적 스크리닝 탭과 같은 종목). DART 호출 래퍼(`Dart` — 호출 수 상한·
  status 020/010/011/012/901 즉시 중단), `CORP_OVERRIDES`, Mongo 연결은 `전종목실적.py`에서 import해 쓴다.
- **계산 기준 = 시가총액 기준**(2026-12-19 사용자 결정). 인스타그램 054의 C11은 "수정 종가 ÷ 주당순이익", PBR은 "종가 ÷
  (지배자본 ÷ 유통주식수)"인데, 여기서는 전 종목에 액면분할·무상증자·감자 보정을 하지 않으려고 **시가총액 ÷ 지배주주 순이익·
  자본**으로 한다(현재 PER은 C08과 같은 정의). 자사주가 시가총액에 포함되므로 자사주 10% 회사는 주당 기준보다 약 11% 높게 나온다.
  - 기준 연도 A = 가장 최근 사업보고서 연도(올해−1, 없으면 올해−2), 밴드 = A−3 ~ A 4개년
  - 연도별 PER 저점·고점 = 그해 일별 시가총액 최저·최고 ÷ 그해 지배주주 순이익(적자 연도는 없음)
  - 연도별 PBR 저점·고점 = 그해 시가총액 최저·최고 ÷ 그해 말 지배주주 자본
  - 현재 PER = 최신 시가총액 ÷ 최근 4개 분기 순이익 = A년 연간 + (A+1)년 최신 분기 누적(`thstrm_add_amount`) − 전년 같은 기간
    누적(`frmtrm_add_amount`; 1Q는 add가 빈 회사가 있어 `thstrm_amount`/`frmtrm_q_amount` 폴백). A+1년 분기보고서가 없으면 A년 연간.
  - 현재 PBR = 최신 시가총액 ÷ 최신 분기말 지배주주 자본(없으면 A년 말)
  - 4년 범위 = 연도별 저점 중 최저 ~ 고점 중 최고(PER은 흑자 연도만). **값이 있는 연도가 2개 이상일 때만** 범위·위치 계산.
  - 위치(%) = (현재 − 4년 최저) ÷ (4년 최고 − 4년 최저) × 100, 반올림 정수 — 0 미만·100 초과 그대로 둔다.
- **DART 수집(종목당 약 3회)**: 사업보고서 A(A·A−1년 값) + A−2(A−2·A−3년; 없으면 A−1·A−3 보고서로 채움) + A+1년 분기보고서
  (3Q→반기→1Q 중 처음 있는 것). 각 보고서 연결(CFS) 우선, 없으면 별도(OFS). 그해 자기 보고서의 당기 값을 쓰고, 다음 해 보고서의
  전기 값은 빈칸만 채운다.
  - 계정: `account_id` `ifrs-full_ProfitLossAttributableToOwnersOfParent`(IS→CIS) / `ifrs-full_EquityAttributableToOwnersOfParent`
    (BS) 우선, 다음 `종목스크리닝.py`의 `NET_INCOME_FALLBACK`/`PARENT_EQUITY_NAMES` 계정명, 지배 귀속 줄이 없으면 전체 순이익
    (`ifrs-full_ProfitLoss`·`NET_INCOME_NAMES`)·자본총계(이 경우 `notes`에 "지배귀속 없음→전체"). SCE(자본변동표)도 같은 id를 써서
    sj_div를 IS/CIS·BS로 제한한다.
  - 2026-12-19 삼성전자 검증: 2025 지배순이익 44.26조, 2026 3Q 누적 193.58조, 전년 3Q 누적 24.97조 → 최근 4분기 212.87조.
- **시가총액**: 주식자동매매 `krx_daily_market_snapshot.pkl`(`/종목서칭`이 매주 갱신)의 `marketcap`(원, 0은 거래정지로 보고 제외).
  상장 전 연도는 그해 행이 없어 빠진다. 현재 시가총액 = 스냅샷 마지막 유효 거래일(`capDate`).
- **갱신(주 1회 수동)**: `/종목서칭`으로 스냅샷을 갱신한 뒤 `--weekly`. 분기·사업보고서 제출 기한(5/15·8/14·11/14·3/31)이 지난 뒤
  첫 실행은 `--weekly --refetch`(새 분기 누적·새 사업연도 반영, 약 3,500회 호출). 카테고리 없는 종목은 `기타`(실적 스크리닝과 같음).
- 한계: 결산월이 12월이 아닌 회사는 연도·분기 대응이 어긋날 수 있다. 순이익이 아주 작은 해는 PER이 수백~수천 배로 나와
  4년 범위를 크게 넓힌다(위치가 0% 쪽으로 몰림) — 화면에서 연도별 값을 펼쳐 확인.
- 웹앱: "PER,PBR" 탭([FRONTEND.md](FRONTEND.md) "ValuationView.jsx" 절), API는 `/api/getEarningsScreening?view=valuation`.

     15개 문서(=실제 데이터가 있는 거래일만이라 자연스럽게 "최근 15거래일"이 됨)를 가져와
     각 문서의 `rate` 배열에 이 종목 `code`가 있는지 확인 — 등장 횟수(count)와 등장 날짜
     (dates, 그 문서들의 `_id`) 반환.
  3. **카테고리**: `ai_analysis` 전체 이력을 `_id`(날짜) 오름차순으로 훑어 `종목명`이 일치
     하는 마지막(=가장 최근) `카테고리`를 채택(1순위, `rs랭킹.py`의
     `fetch_global_category_map()`과 동일한 우선순위 원칙). 못 찾으면 `rs_category_cache`
     문서(`_id`=종목명)로 폴백(2순위). **`저장분석.VALID_CATEGORIES`로 유효성을 재검증하지
     않는다** — 읽기 전용 표시 용도라 목록이 나중에 개편돼도 즉시 갱신될 필요가 없고,
     이 확인을 JS에도 옮기면 카테고리 목록의 네 번째 사본이 생기기 때문(`rs랭킹.py`가
     쓰기 시점에 이미 검증함).
  4. **카테고리 TOP5(등락률 기준) 등장**: 위 2번의 15거래일 각각에 대해 그날
     `ai_analysis.analysis.등락률`로 종목명→카테고리 매핑을 만들고, 그날 `stock_data.rate`
     항목들을 이 매핑으로 집계해 카운트 내림차순(동률은 카테고리 이름 오름차순)으로
     상위 5개(`기타` 제외)를 구한다 — `src/components/Analysis.jsx`의
     `aggregateByCategory()`와 정확히 동일한 알고리즘을 서버에서 재현한 것. 그 카테고리가
     그날 TOP5 안에 있으면 그 날짜를 등장일에 추가. 그날 `ai_analysis`에 카테고리 데이터
     자체가 없으면(아직 분석 안 한 날 등) 그 날짜는 집계 대상에서 제외(`aggregateByCategory`
     가 "카테고리 데이터 자체가 없으면 전부 기타로 보여주지 않고 숨긴다"는 원칙과 동일).

### ETF 구성종목 검색 기능 삭제 (2026-07-06)
- "ETF 분석" 탭에 있던 두 기능(종목명으로 구성 ETF 검색 + 주간 ETF 등락률 상위 15) 중
  **구성종목 검색만 삭제**하기로 사용자가 결정 — 랭킹 표는 별도 탭이 아니라 메인 화면의
  주간뷰(카테고리 비중 도넛 ~ 주간 종목 데이터 표 사이)로 옮겨 항상 같이 보이게 함
  (`EtfRankTable.jsx`, [FRONTEND.md](FRONTEND.md) 참고).
- 삭제된 것: `ETF분석.py`의 `refresh_etf_constituents()`/`_parse_holdings()`/
  `fetch_component_stock_price()`, `api/getEtfConstituents.js`, `src/components/EtfAnalysis.jsx`,
  MongoDB `etf_constituents` 컬렉션(더 이상 채우지 않음, 기존에 쌓여있던 문서도 없었음 —
  아래 참고), `kis_etf_test.py`(구성종목 API 전용 테스트 스크립트).
- **이 기능은 실제로 한 번도 정상 동작한 적이 없었음**: 2026-07-04 최초 구현 시점엔 VPN이
  `openapi.koreainvestment.com:9443` 자체를 막고 있어 `_parse_holdings()`를
  `NotImplementedError`로 남겨뒀었고, 2026-07-05 VPN 해제 후 필드명(`stck_shrn_iscd`/
  `hts_kor_isnm`/`etf_cnfg_issu_rlim`)까지 확인했으나 같은 ETF 코드를 반복 호출해도
  `output2`가 0건/30건으로 들쭉날쭉해 "평일 장중에 재확인한 뒤 전체 배치(~1,100회 KIS
  호출)를 실행"하기로 미뤄둔 상태였다 — 그 재확인·배치 실행 전에 기능 자체를 없애기로
  결정해, `etf_constituents` 컬렉션은 끝까지 빈 컬렉션으로 남았음(2026-07-06 확인).
  랭킹 계산(`etf_weekly_rank`)은 KIS를 전혀 쓰지 않고 FDR만으로 계산해 이 불안정성과
  무관하므로 그대로 유지·이전함.

### 종목분석.py (2026-06-22 도입, 2026-06-24 재무제표 전용으로 범위 축소, 2026-06-25 KIS 현재가 +
### MongoDB 저장으로 웹앱 "종목 분석" 탭과 자동 연동, 2026-06-27 `analyze_one()` 추출)
```bash
python 종목분석.py 종목명
# 예) python 종목분석.py 인지컨트롤스
```
- 단일 종목의 DART 재무제표 + KIS 현재가/시가총액/발행주식수를 받아오는 데이터 수집 스크립트.
  밸류에이션 계산·공시 목록·네이버 뉴스/웹 검색·기업 개요는 이 스크립트가 하지 않음(2026-06-24
  제거) — 사업 개요, 임원/최대주주 상세, SWOT·최종 투자의견, `.docx` 리포트 생성은 이 결과
  JSON과 dart-mcp/웹 검색을 보고 Claude Code가 직접 작성한다. 메인 화면의 "종목 분석" 탭
  기업개요 버튼이 이 출력 구조를 읽어 PER/PBR/ROE/EV·EBITDA와 적정주가를 계산한다
  (`CompanyOverviewView.jsx`). 실행이 끝나면 결과를 MongoDB `company_analysis` 컬렉션에도
  `_id=종목코드`로 upsert 저장하므로(2026-06-25), 수동 복사 없이 웹앱 검색창에 종목명을
  입력(자동완성 지원)하면 `/api/getCompanyOverview`가 바로 그 문서를 읽어 표시한다.
- **2026-06-27부터 이 스크립트를 수동 실행하지 않아도 됨**: 이 절 전체(corp_code 매핑,
  `find_latest_report`/`build_fetch_plan`, 계정명 후보 목록과 `extract_account`/`extract_eps`/
  `extract_account_like` 매칭 로직)가 `api/_dart.js`로 1:1 포팅돼 `api/analyzeCompany.js`
  (`GET ?name=종목명`)가 그대로 재사용한다 — 웹앱에서 아직 분석 안 한 종목을 검색하면
  서버가 즉석으로 DART+KIS를 호출해 분석하고 `company_analysis`에 저장한 뒤 곧바로 보여줌
  (Claude/LLM 미사용 — 전부 결정적 API 호출+산술 계산, `StockAnalysis.jsx`의 `analyzing`
  상태 참고). 이 스크립트 자체는 폐기되지 않음(수동 일괄 재분석·디버깅·로컬 JSON/`.docx`
  리포트 작성용으로 계속 유효) — 단지 "검색 전 필수 선행 작업"이라는 위치만 없어진 것.
  **corp_code 매핑은 Vercel엔 영속 파일시스템이 없어 로컬 `_dart_corp_codes.json` 캐싱
  패턴을 그대로 못 씀** — 대신 `기업코드동기화.py`가 그 파일을 MongoDB `dart_corp_codes`
  컬렉션(`{_id:'map', data:{...}}`)에 1회 옮겨두고, `api/_dart.js`는 항상 그 컬렉션만
  읽는다(corpCode.xml의 ZIP/XML 파싱을 JS로 새로 만들지 않음). 신규 상장사가 이 매핑에
  없을 수 있는 한계는 기존 스크립트의 "최초 1회 캐싱, 이후 자동 갱신 안 함" 정책과 동일 —
  필요하면 `_dart_corp_codes.json`을 갱신한 뒤 `기업코드동기화.py`를 재실행(재배포해야 Vercel
  warm 인스턴스에도 즉시 반영됨).
- DART Open API(`opendart.fss.or.kr`)를 **직접** 호출 — `.env.local`의 `DART_API_KEY` 필요
  (무료 발급, [opendart.fss.or.kr](https://opendart.fss.or.kr)). 대화 중에만 쓸 수 있는
  `dart-mcp` MCP 도구와는 별개이며, 그 도구가 내부적으로 감싸고 있는 것과 같은 공식 API를
  스크립트가 직접 호출하는 구조.
- **corp_code 매핑**: DART API는 종목명이 아니라 8자리 `corp_code`로 조회해야 해서, 최초
  실행 시 `corpCode.xml`(전체 상장사 목록)을 받아 `_dart_corp_codes.json`으로 캐싱(`.gitignore`
  처리됨, git 추적 안 함). 이후 실행은 이 캐시로 종목명→corp_code를 찾음 — `find_corp_code()`:
  1. 대소문자까지 정확히 일치 2. 대소문자만 다른 정확 일치(예: `sk하이닉스` 입력 → `SK하이닉스`)
  3. 그래도 없으면 부분일치, 후보가 여럿이면 입력값과 길이 차이가 가장 작은 회사명을 선택.
  **2단계(대소문자 무시 정확 일치)를 부분일치보다 먼저 보는 이유**(2026-06-25 버그 수정,
  [HISTORY.md](HISTORY.md) 참고): 부분일치만 썼을 때 `sk하이닉스` 입력이 무관한 짧은 회사명
  `이닉스`(종목코드 452400)에 먼저 매칭되고 실제 `SK하이닉스`(000660)는 매칭되지 않는 사고가
  있었음 — 짧은 회사명이 입력 문자열에 우연히 부분문자열로 포함된 경우였음.
  **거래소 약식 종목명이 DART 정식명과 전혀 안 겹치면서 하필 무관한 다른 회사명의 부분
  문자열이기도 한 경우는 위 1~3단계로도 못 막는다**(직접 확인, 2026-06-29 — `현대차`
  입력 시 부분일치가 정식명 `현대자동차`는 후보로 못 잡고(`현대차`가 `현대자동차`의
  연속된 부분문자열이 아님 — 현-대-자-동-차) 엉뚱한 `현대차증권`(005380이 아닌 001500,
  `현대차`를 그대로 포함)에 매칭돼 그 회사 재무데이터가 "현대차"라는 이름으로
  `company_analysis`에 잘못 저장되는 사고가 실제로 있었음 — `sk하이닉스`/`이닉스` 사고와
  같은 패턴이지만 둘 다 정상적인 한글 표기라 대소문자 일치로는 못 거름). **수정**:
  부분일치보다 먼저 확인하는 `CORP_NAME_ALIASES` 딕셔너리(`{'현대차': '현대자동차'}`)를
  추가해 알려진 충돌만 직접 매핑 — `api/_dart.js`의 `findCorpCode()`(즉석분석에서 쓰는
  JS 포팅 버전)에도 동일하게 추가함. 이미 잘못 저장됐던 `현대차`(005380, 올바른
  `현대자동차` corp_code로 재분석)와 `현대차증권`(001500, `name` 필드만 정정) 둘 다
  수동으로 바로잡았음 — 같은 패턴의 다른 약식명은 아직 전수 조사하지 않았으므로
  발견되는 대로 `CORP_NAME_ALIASES`에 추가하는 식으로 대응한다.
- **`corpCode.xml`에 같은 회사명이 폐지된 옛 상장사와 현재 상장사로 중복 등장하는 경우가
  있음**(2026-06-27 버그 수정 — 직접 확인). 예: `원텍`이 2022년 합병으로 폐지된
  `corp_code=00311270`(`stock_code=216280`)과 2025년 상장한 현재의 `corp_code=01407909`
  (`stock_code=336570`) 두 개로 동시에 존재 — `우리금융지주`·`미래에셋증권`·`삼성물산`·`SK`
  등 29개 종목명에서도 같은 충돌이 확인됨(흔한 패턴: 지주회사 전환·합병·재상장으로 옛
  상장사 entry가 같은 이름의 신규 상장사 entry와 같이 DART에 남음). `load_corp_codes()`가
  `corp_name`을 키로 쓰는 딱 한 dict만 만들다 보니 충돌 시 XML에 나오는 순서대로 그냥
  덮어썼는데, 이 순서가 corp_code 크기·최신 여부와 무관해서 폐지된 종목이 캐싱될 수도
  있었음(실제로 `원텍`은 폐지된 216280이 캐싱돼, 검색하면 "재무제표 공시가 없는
  종목입니다(최근 상장 등)"가 잘못 표시되는 버그로 발견됨 — corp_code 자체는 DART에
  존재하므로 회사 정보 조회는 되지만 그 corp_code엔 2022년 이후 제출된 보고서가 전혀
  없어서 발생). **수정**: 이름이 충돌하면 `FinanceDataReader`로 받은 KRX 현재 상장
  종목코드 목록과 대조해, 폐지된(비활성) `stock_code`가 이미 캐싱된 활성 종목코드를
  덮어쓰지 못하게 막음. 이 충돌은 DART corpCode.xml 자체의 구조적 특성이라 캐시를 다시
  받아도 또 발생할 수 있으므로, `load_corp_codes()`의 이 활성 종목 우선 로직은 임시
  패치가 아니라 영구 동작이다. 캐시가 의심스러우면 `_dart_corp_codes.json`을 지우고
  `python 종목분석.py 아무종목`을 한 번 실행해 새로 받은 뒤(자동으로 갱신되지 않음,
  최초 1회만 받아 영구 캐싱하는 구조), `python 기업코드동기화.py`로 MongoDB
  `dart_corp_codes`도 같이 갱신해야 함(이 둘은 손으로 동기화, 자동 연동 아님).
- **재무 데이터**: `fnlttSinglAcntAll.json`(단일회사 전체 재무제표)를 다음 순서로 가져옴
  (`find_latest_report()`/`build_fetch_plan()`):
  1. `find_latest_report()`가 오늘 날짜 기준 **실제 제출된 가장 최근 보고서**(연도 Y, 종류)를
     찾는다 — 사업보고서가 같은 '연도' 라벨이라도 실제로는 다음 해 3월에 제출되어 그 해
     1~3분기보고서보다 항상 늦으므로, 탐색 순서는 사업보고서→3분기→반기→1분기(연도
     내림차순으로 실제 DART 응답이 있는 첫 보고서를 채택).
  2. `build_fetch_plan()`이 그 결과에 따라 조회 범위를 정함:
     - 최신이 Y년 **1분기보고서** → Y-3,Y-2,Y-1년 사업보고서 + Y년 1분기보고서
     - 최신이 Y년 **반기보고서** → Y-3,Y-2,Y-1년 사업보고서 + Y년 1분기·반기보고서
     - 최신이 Y년 **3분기보고서** → Y-3,Y-2,Y-1년 사업보고서 + Y년 1분기·반기·3분기보고서
     - 최신이 Y년 **사업보고서**(연간 확정) → Y-3,Y-2,Y-1,Y년 사업보고서 4개년(분기 조회 불필요)
  - 연결(`CFS`) 기준, 없으면 별도(`OFS`)로 폴백.
  - **계정명이 보고서·기업마다 다름**(직접 확인): 사업보고서는 `당기순이익`, 분기·반기보고서는
    `분기순이익`/`반기순이익`을 쓰는 회사가 있어 `NET_INCOME_NAMES`에 후보를 다 나열해 찾음.
    화신은 '이익' 대신 '손익'을 써서 `당기순손익`으로 보고함(음수도 가능하다는 의미로 보임,
    직접 확인 2026-06-25) — 같은 회사의 분기보고서는 영업이익도 `영업손익`으로 써서
    `OPERATING_INCOME_NAMES`에 따로 후보를 둠. **현대차는 사업·분기·반기보고서 모두
    접두어 없는 표기를 전혀 안 쓰고 `연결당기순이익`/`연결분기순이익`/`연결반기순이익`만
    씀**(2025년 사업보고서·2026년 1분기보고서·2025년 반기보고서에서 직접 확인,
    2026-06-29 — PER이 `Infinity`로 나오는 버그로 발견, IS/CF/CIS/SCE 전 재무제표에서
    일관되게 이 표기만 등장) — `NET_INCOME_NAMES`에 세 표기를 추가로 후보에 둠. 지배주주지분도 `지배기업소유주지분`/
    `지배기업 소유주지분`(공백 차이)/`지배기업의 소유주에게 귀속되는 자본`/`지배기업의
    소유주지분`/`지배기업의 소유지분`(노바렉스·SK하이닉스에서 직접 확인, 2026-06-25) 다섯
    가지가 다 쓰여서 `PARENT_EQUITY_NAMES`로 같이 대응. **`지배기업 소유주지분`(공백 있는
    표기)은 재무상태표(BS) 외에 포괄손익계산서(CIS)의 총포괄손익 중 지배기업 귀속분(흐름)
    이름으로도 쓰여서 더 위험함** — 노바렉스에서 실제로 BS의 진짜 지배주주지분(약 2,002억)이
    아니라 CIS의 동명 항목(약 220억, 전혀 다른 의미)이 먼저 매칭되는 버그가 났었음(다른
    필드들과 달리 `extract_account()`가 그동안 `sj_div`를 보지 않고 이름만 봤기 때문). 이제
    `extract_account()`에 선택적 `sj_div` 인자를 추가해 지배주주지분 추출 시 `sj_div='BS'`로
    한정하도록 수정 — 비슷하게 이름이 겹치는 다른 계정이 또 나오면 같은 방식으로 대응.
  - **매출액**도 `매출액`/`영업수익` 둘 다 없이 `수익(매출액)`만 쓰는 회사가 있음(일지테크
    2025년 사업보고서에서 직접 확인, 2026-06-25 — 영업이익은 정상 추출됐는데 매출액만 `null`로
    나와서 발견). 달바글로벌은 한 술 더 떠 2024년 사업보고서엔 '액' 자체를 빼고 `매출`만 쓰고
    2025년엔 `매출액`을 씀 — 같은 회사도 보고연도에 따라 표기가 바뀜(직접 확인, 2026-06-25).
    `REVENUE_NAMES`로 후보를 같이 대응.
  - **차입금**(EV 계산 등 리포트 작성 시 참고용)은 재무상태표(`sj_div='BS'`)로 한정해서 합산함
    — 현금흐름표에도 `차입금의 차입`/`차입금의 상환` 같은 유사한 이름의 **흐름(flow)** 항목이
    있어, 필터 없이 부분일치만 하면 잔액(stock)과 흐름이 섞여 실제 자산총계보다 큰 말도 안
    되는 차입금이 나왔던 버그가 있었음(직접 검증 후 수정).
  - **기본 주당이익**은 DART가 직접 보고하는 값(가중평균주식수 반영이라 `당기순이익/발행주식수`
    보다 정확)을 그대로 저장 — EPS 계산은 더 이상 스크립트가 하지 않고 이 값을 보고 Claude
    Code가 필요시 계산. `EPS_NAMES` 상수로 연간·분기 양쪽에서 공통 추출(2026-06-25, 추세
    차트의 올해 분기 시점 EPS도 보여주려고 분기 쪽에도 추가). 계정명이 공백·`(손실)` 접미사
    유무로 4가지(`기본 주당이익`/`기본주당이익`/`기본 주당이익(손실)`/`기본주당이익(손실)`,
    마지막은 일지테크에서 직접 확인)에 더해, 분기보고서는 당기순이익처럼 `기본주당분기순이익`을
    따로 쓰는 회사도 있음(SK하이닉스 2026년 1분기보고서에서 직접 확인) — 반기보고서의
    `기본주당반기순이익`은 같은 패턴으로 추정되나 아직 직접 확인 사례가 없어 후보에 포함 안 함.
    달바글로벌은 '주당이익'이 아니라 어순이 다른 `기본주당순이익`/`기본주당순이익(손실)`
    ('이익' 앞에 '순' 추가)을 연간·분기 모두 일관되게 씀(직접 확인, 2026-06-25) — 이것도
    후보에 포함. **카카오처럼 그 기간에 중단영업이 있었던 회사는 단일 합계줄 없이 `계속영업
    기본주당순이익`+`중단영업 기본주당순이익`으로 나눠서만 보고함**(2025년 사업보고서·2026년
    1분기보고서 둘 다에서 직접 확인) — `extract_eps()`가 `EPS_NAMES`로 못 찾으면 이 두 계정을
    찾아 합산하는 폴백을 별도로 둠(계속영업 값만 있고 중단영업 계정 자체가 없으면 그 회사는
    중단영업이 없었다는 뜻이라 0으로 처리). **대한항공처럼 우선주가 있는 회사는 분기보고서에서
    `보통주기본주당이익`/`우선주기본주당순이익`으로 따로 보고하기도 함**(2026년 1분기보고서에서
    직접 확인 — 연간 사업보고서는 `기본주당이익(손실)` 단일 줄로 정상 보고됨) — `extract_eps()`가
    위 두 폴백으로도 못 찾으면 마지막으로 `보통주기본주당이익`(일반 투자자 기준)을 찾음. 우선주
    EPS는 일부러 후보에 안 넣음 — 같은 목록에 두면 API 응답 순서상 우선주 쪽이 먼저 나와 잘못
    매칭될 위험이 있음(`PARENT_EQUITY_NAMES`의 `sj_div` 한정과 같은 이유). **현대차도 우선주가
    있어 보통주·우선주 EPS를 따로 보고하지만, 표기가 대한항공과 또 다르게 갈림**(직접 확인,
    2026-06-29 — 위 NET_INCOME_NAMES 버그와 같은 날 같은 종목에서 발견): 2025년 사업보고서는
    `보통주기본주당이익(손실)`('손실' 접미사 있음), 2026년 1분기보고서는 `보통주 기본주당이익`
    (공백 있음, '손실' 접미사 없음)을 씀 — 기존 `보통주기본주당이익`(접미사·공백 둘 다 없는
    단일 표기) 하나만으론 둘 다 못 찾아서, `EPS_NAMES`와 같은 4가지 조합(공백·`(손실)` 접미사
    유무)으로 후보를 넓힘. 그래도 못 찾으면
    (공시 자체가 없는 회사도 있음, 직접 확인) `null`로 남음, 정상 동작.
  - **유형자산**도 일지테크 2025년 사업보고서엔 `유형자산` 라인 자체가 없고 `기초 유형자산`
    계정만 있음(직접 확인, 2026-06-25). 그 행의 전기(`frmtrm_amount`)·전전기(`bfefrmtrm_amount`)
    값이 각각 2024·2023년 사업보고서의 실제 `유형자산` 당기 값과 정확히 일치함을 대조 확인한 뒤
    `FIXED_ASSET_NAMES`(`['유형자산', '기초 유형자산']`)에 후보로 추가 — 이름은 "기초"(기간
    시작 시점)지만 실질적으로 그 해의 유형자산 BS 라인 역할을 하는 것으로 판단함. 다른 회사·
    연도에서 진짜 기초/기말이 둘 다 따로 보고되면 어느 쪽이 먼저 매칭될지 보장되지 않는 한계가
    있음(`extract_account()`는 candidate 목록 순서가 아니라 API 응답에 나온 순서로 첫 매칭을
    반환). 이런 식으로 못 찾으면(드물게 공시 자체가 없는 회사도 있음) 항목별로 `null`로 남음,
    정상 동작.
  - **재무상태표 세부 항목**(2026-06-24 추가, 종목 분석 탭 재무상태표 버튼용): 무형자산·
    유형자산·재고자산·매출채권·단기금융상품·선수금·자본금·자본잉여금·이익잉여금을
    `annual_financials`와 `quarterly_financials` 양쪽 모두에 추가(분기말 시점 스냅샷도 같은
    구조로 보고되므로 동일하게 추출). CAPEX 비중·재고자산 비중 등 비율 계산은 스크립트가
    하지 않고 이 원자료를 보고 화면/Claude Code가 계산.
    - **매출채권·재고자산도 회사·연도별로 계정명이 다름**(직접 확인): `매출채권` 외에
      `매출채권및기타채권`/`매출채권 및 기타채권`/`매출채권 및 기타유동채권`이 쓰이고
      (`ACCOUNTS_RECEIVABLE_NAMES`), 같은 회사도 보고연도에 따라 표기가 바뀔 수 있음(인지
      컨트롤스: 2023년 `매출채권 및 기타유동채권` → 2025년 `매출채권`). 재고자산도
      `재고자산`/`유동재고자산` 두 가지(`INVENTORY_NAMES`). 장기성매출채권(비유동)은
      의도적으로 후보에서 제외(단기/장기가 섞이면 비중 계산이 왜곡됨).
    - **자본잉여금**도 회사마다 다름: 삼성전자처럼 `자본잉여금` 합계줄 자체를 안 쓰고 세부
      항목인 `주식발행초과금`만 보고하는 경우가 있어 `CAPITAL_SURPLUS_NAMES`로 같이 대응.
      대한항공은 `자본잉여금`을 전혀 안 쓰고 `기타불입자본`만 씀(자본금+기타불입자본+
      이익잉여금+기타자본구성요소를 더하면 지배기업소유주지분과 정확히 일치함을 대조 확인,
      2026-06-25) — 이것도 후보에 포함.
    - **선수금**은 2018년 수익인식기준(K-IFRS 1115) 도입 이후 `계약부채`로 대체 표기하는
      회사가 있어 `ADVANCE_RECEIPTS_NAMES`로 같이 찾음 — 그래도 회사에 따라 둘 다 없으면(해당
      거래 자체가 없는 경우) `null`로 남음, 정상 동작.
    - **단기금융상품**도 보유하지 않는 회사는 계정 자체가 없어 `null`로 남음(정상 동작).
- **현재가·시가총액·발행주식수**(2026-06-25 추가, "종목 분석" 탭 기업개요 버튼의 PER/PBR/
  EV·EBITDA 계산용): DART에는 없는 데이터라 KIS Open API `inquire-price`(FHKST01010100,
  `get_kis_token()`/`fetch_kis_quote()`)를 별도로 호출 — `뉴스분석.py`/`api/candles.js`와
  같은 `FID_COND_MRKT_DIV_CODE=UN`(KRX+NXT 통합) 모드를 써서 NXT 체결분이 반영된 진짜
  현재가·거래대금을 받는다(직접 검증, 2026-06-25: 삼성전자 KRX단독 340,500원/거래대금
  15.8조 vs 통합 339,500원/27.4조). 결과는 `quote` 키에 `{price, marketCap_억원,
  sharesOutstanding}`로 저장. **시가총액은 KIS가 주는 `hts_avls` 필드를 안 쓰고 현재가×
  상장주식수로 직접 계산**함 — `hts_avls`를 공식 문서 표기대로(백만원) 해석해서 변환하면
  직접 계산한 값과 100배 차이가 나는 걸 발견해서(2026-06-25), 단위가 불확실한 필드 대신
  이미 정확히 아는 두 값으로 직접 계산. 종목분석.py는 (회사 결과 저장과는 별개로) KIS 토큰을
  캐싱하지 않고 매 실행마다 새로 발급함 — 수동으로 가끔 실행하는 스크립트라 1분당 1회 발급
  제한에 거의 안 걸림(뉴스분석.py처럼 매일 자동 실행되는 스크립트만 `kis_token` 컬렉션으로
  캐싱). `KIS_APP_KEY`/`KIS_APP_SECRET` 없으면 경고만 출력하고 `quote: null`로 계속 진행
  (DART 재무제표 수집은 영향 없음). **이 `quote`는 스크립트를 실행한 시점의 가격에 고정되는
  값이라, 웹앱이 화면에 보여줄 때는 그대로 쓰지 않는다** — 종목분석.py를 며칠 전에 실행해둔
  종목을 검색해도 PER/PBR이 그날 가격 그대로 멈춰 있는 문제가 있어서(사용자 제보, 2026-06-25),
  `api/getCompanyOverview.js`가 검색 시점에 KIS로 현재가를 다시 받아와 이 필드를 덮어쓰고,
  KIS 호출이 실패할 때만 이 저장된 값으로 폴백한다 — `api/candles.js`와 같은 "실시간 우선,
  실패 시 캐시 폴백" 패턴(아래 "현재가가 실시간으로 갱신되는 이유" 절 참고). 즉 이 JSON·MongoDB의
  `quote`는 이제 폴백 전용이고, 화면에 보이는 PER/PBR은 실제로는 검색하는 바로 그 순간의
  가격 기준이다.
- 결과: `종목분석결과/{종목명}_{YYYYMMDD}.json` 저장(`.gitignore` 처리됨) — `quote`(현재가·
  시가총액·발행주식수), `annual_financials`(연간 사업보고서 3~4개년), `quarterly_financials`
  (올해 진행 분기/반기), `latest_report`(최신 보고서 연도·종류) 필드. **같은 내용을 MongoDB
  `company_analysis` 컬렉션에도 `_id=종목코드`로 upsert 저장**(2026-06-25 추가) — `MONGODB_URI`가
  `.env.local`에 없으면 이 단계만 경고와 함께 건너뛰고 로컬 JSON 저장은 그대로 진행됨. 이
  MongoDB 저장 덕분에 웹앱 "종목 분석" 탭 검색창에서 종목명을 입력하면 별도 수동 작업 없이
  바로 조회됨(`api/getCompanyOverview.js`, [ARCHITECTURE.md](ARCHITECTURE.md) 참고).
- **이 스크립트가 수집하지 않는 것**(2026-06-24부터, 의도적 축소): 밸류에이션 비율 계산
  (PER·PBR·EV/EBITDA·적정주가 등 — 원자료(`quote`+재무제표)만 주고 계산은 화면/Claude Code가
  함), TTM 순이익, 공시 목록, 네이버 뉴스/웹 검색, 기업 개요·사업의 개요·임원/최대주주 현황 —
  리포트 작성 시 dart-mcp나 웹 검색으로 직접 보완 필요.
- **`analyze_one(name, corp, latest_year, latest_code, latest_label, kis_token=None)`**
  (2026-06-27 추출): `main()`의 "corp_code/최신 보고서를 이미 안 상태에서 재무제표 수집~
  저장까지" 부분만 뺀 함수 — `주도주분석.py`가 여러 종목을 일괄 처리할 때 이 함수를 바로
  호출해서 재사용한다(`corp_code` 조회·`find_latest_report` 프로브를 또 하지 않음).
  `kis_token`을 넘기면 그 토큰을 그대로 쓰고, 안 넘기면(단독 CLI 실행) 기존처럼 새로
  발급한다 — `main()` 자체의 동작(인자 처리, corp_code 조회, 출력 문구)은 전혀 안 바뀜.

### 주도주분석.py (2026-06-27 도입)
```bash
python 주도주분석.py            # 오늘 날짜로 실행
python 주도주분석.py 2026-06-25  # 특정 날짜로 실행
```
- `뉴스분석.py`가 그날 MongoDB `stock_data`에 저장한 `vol`(거래대금 상위 50) + `rate`
  (등락률 상위 50)을 `code` 기준으로 합쳐 중복 제거(겹치는 종목이 있어 보통 100개보다
  적음)한 뒤, 종목분석.py의 `analyze_one()`을 일괄 호출해 "주도주"(그날 시장을 움직인
  종목들)를 한 번에 재무분석한다. 사용자가 직접 `python 종목분석.py 종목명`을 하나씩
  실행할 필요가 없어짐 — 단, `뉴스분석.py`를 먼저 실행해 그 날짜의 `stock_data`가
  있어야 함.
- **이미 최신이면 건너뛴다**: `company_analysis`에 저장된 `latest_report`(연도·보고서
  종류)가 DART에 실제로 존재하는 최신 보고서와 정확히 같으면 재분석하지 않고 스킵 —
  같다는 건 `build_fetch_plan()`이 만드는 조회 범위도 똑같다는 뜻이라 다시 돌려도 같은
  결과만 나옴. 다르면(그 사이 새 분기·반기·사업보고서가 올라왔으면) 그 종목만 재분석해
  최신화한다. 한 번도 분석한 적 없는 종목은 그냥 새로 분석.
- **종목명 → corp_code 매칭은 이름 기반 퍼지매칭(`find_corp_code()`)이 아니라, `vol`/
  `rate`에 이미 있는 정확한 KRX 코드로 `_dart_corp_codes.json`의 `stock_code`를 역매핑**
  한다(직접 확인: "현대차"라는 표시명은 DART 정식명 "현대자동차"와 전혀 안 겹쳐 퍼지매칭도
  실패하지만, 코드 `005380`으로는 정확히 찾아짐 — 사람이 타이핑한 검색어의 오타를
  흡수하려고 만든 이름 매칭은 이미 정확한 코드를 아는 이 배치 스크립트에는 안 맞는 도구).
- **우선주(예: "삼성전자우", "현대차2우B")는 코드로도 이름으로도 DART corp_code 매핑에
  없음**(DART corpCode.xml은 발행회사 단위라 우선주 티커를 따로 안 줌, 직접 확인) — 코드
  매칭이 실패하면 우선주 접미사(`...우`, `...우B`, `...2우B` 등)를 뗀 이름의 **정확
  일치만** 한 번 더 시도한다(`삼성전자우`→`삼성전자`, `LG화학우`→`LG화학`처럼 흔히
  공통주 정식명과 약식 우선주명이 일치하는 경우는 해결됨). **이때 부분일치 폴백은 의도적으로
  안 씀** — 직접 테스트해보니 "현대차2우B"를 "현대차"로 뗀 뒤 부분일치를 타면 무관한
  "현대차증권"에 잘못 매칭됨("현대차"가 "현대차증권"의 부분문자열이라서, `sk하이닉스`→
  `이닉스` 사고와 같은 패턴) — 정확 일치만 허용해 틀린 회사로 잘못 매칭될 위험을 없애는
  대신, "현대차2우B"처럼 약식명이 정식명과 전혀 안 겹치는 경우는 못 찾고 건너뛴다(알려진
  한계, DART 계정명 변칙들을 다 못 잡는 것과 같은 성격).
- **KIS 접근토큰은 배치 전체에서 1번만 발급해 재사용**한다 — `종목분석.py`는 원래 "1분당
  1회 제한에 거의 안 걸리는 단독 실행" 전제로 토큰을 캐싱하지 않는데, 100개 종목을 그대로
  돌리면 거의 다 토큰 발급 실패로 `quote` 없이 끝남. `get_kis_token()`을 한 번만 호출해
  `analyze_one()`에 넘겨준다(그래도 실패하면 그 배치는 `quote` 없이 진행 — 화면에 보이는
  PER/PBR은 어차피 검색 시점에 KIS로 실시간 재조회되는 값이라 영향 없음).
- 실행 로그 마지막에 "분석 N건 / 스킵 N건 / 실패·건너뜀 N건" 요약이 출력됨.

---

## 데이터 수집 (FinanceDataReader)

`fdr.StockListing('KRX')` 1회 호출로 KRX 전종목(KOSPI/KOSDAQ, KONEX 제외)의
`Code, Name, Market, Close, Changes, ChagesRatio, Volume, Amount, Marcap`을 가져옴.
- **거래대금 상위 50**: `Amount` 내림차순
- **등락률 상위 50**: `Amount >= 300억` 필터 후 `ChagesRatio` 내림차순
- **상한가 판정**: `changeRate >= 29.5` (`isUpperLimit: true`)
- **전일 순위(prevRank)**: MongoDB에서 직전 거래일 `stock_data` 문서를 조회해 종목코드로 매칭 (없으면 NEW)
- **체결강도**: FDR로 계산 불가하여 컬럼 자체 제거됨 (HTS 엑셀 시절에는 있었음)
- **ETF/ETN/스팩 제외** (2026-06-21): `fetch_market_data()`에서 이름에 `스팩|기업인수목적`이
  들어간 행을 제외함. ETF/ETN은 직접 확인해본 결과 `fdr.StockListing('KRX')` 자체가 보통주/
  우선주만 반환해서(KODEX 200 등 주요 ETF 코드도 안 잡힘) 별도 필터가 필요 없었음 — 스팩만
  실제로 섞여 있었음(`Dept` 컬럼의 `SPAC(소속부없음)` 태그만으론 전부 안 잡혀서 이름 패턴
  사용, 관리종목으로 전환된 스팩까지 잡아냄). 기존 MongoDB `stock_data`/`ai_analysis`에 이미
  들어가 있던 스팩 1건(2026-06-19, 메리츠제2호스팩)도 같이 제거 + rank 재정렬함.

> ✅ **해결됨 — NXT(대체거래소) 거래량 포함 여부** (2026-06-19 미확인 → 2026-06-21 해결):
> FDR `StockListing('KRX')`는 NXT 체결분을 포함하지 않는 KRX 단독 수치임을 KIS Open API로
> 직접 확인했다(`FID_COND_MRKT_DIV_CODE`를 `J`/`NX`/`UN`으로 바꿔 같은 종목·날짜를 비교,
> `UN`=`J`+`NX` 정확히 일치). FDR 자체를 고칠 수는 없지만, 거래대금·등락률 상위 50을
> KIS 통합(UN) 데이터로 재보강하는 방식으로 해결함 — 아래 "KIS 통합(KRX+NXT) 거래대금·
> 등락률 보강" 참고.

### 토스증권 캔들 캐싱
- `fetch_candles(token, code, date_str)`로 종목당 1회, `interval=1d&count=85` 조회 (`before` 커서로 해당 날짜 지정)
- 85개를 가져오는 이유: 차트엔 최근 60거래일만 표시하지만, 20일선이 표시 구간 맨 왼쪽까지 끊김 없이
  그려지려면 19거래일치 선행 데이터가 더 필요해서 (`StockChartPanel.jsx`의 `VISIBLE_COUNT=60` 참고)
- Rate Limit(burst 5, 초당 1개 충전) 대비 종목당 1.1초 슬립

### 60일 신고가 대비 등락률 (`high60Rate`, 2026-06-21 도입)
- 거래대금·등락률 표의 "거래량" 열을 대체. `cache_candles()`가 이미 받아온 캔들(종목당 85개)에서
  첫 60개(`HIGH60_WINDOW`)의 **종가**(`closePrice`) 중 최고값을 "60일 신고가"로 보고
  `(현재가-60일최고가)/60일최고가*100`을 계산 — 캔들 캐싱과 같은 호출로 처리되어 API 추가
  호출이 없다. intraday 고가(`highPrice`)가 아니라 종가 기준(2026-06-21 결정 — 일시적
  꼬리(wick)를 신고가로 치지 않기 위함).
- 0%를 상한으로 클램프(현재가가 60일 신고가 이상이면 0%) — **토스 캔들의 종가는 KRX 단독이
  아니라 KIS UN(NXT 포함 통합가)과 일치함을 직접 확인**(2026-06-21, 000660의 2026-06-18
  종가가 토스·KIS UN 모두 2,699,000으로 일치, 같은 날 FDR만 KRX 단독인 2,685,000 — FDR이
  아니라 토스도 KRX 단독이라고 잘못 적어뒀던 걸 정정함). 그래도 토스와 KIS 간 반영 시점이
  미세하게 어긋날 가능성에 대비해 클램프는 유지.
- 토스 캔들 fetch 실패 종목은 `high60Rate: null`(프론트에서 '-' 표시).
- `cache_candles(vol, rate, date)` 호출을 `save_to_mongodb(...)`보다 먼저 하도록 `main()` 순서를
  바꿔서, 계산된 `high60Rate`가 vol/rate 딕셔너리에 채워진 뒤 저장되게 함.
- 과거 06-15~19도 1회성 스크립트로 백필함(2026-06-21) — 그 날짜들에 이미 캐싱돼 있던 `candles`
  컬렉션(해당 날짜 기준 85개)을 그대로 재사용해 API 호출 없이 계산. 종목별로 그 날짜의 캔들이
  캐싱 안 돼 있던 소수(06-15 1개, 06-17 2개)는 `high60Rate: null`로 남음.
- 계산 기준을 intraday 고가에서 종가로 바꾼 뒤(2026-06-21) 06-15~19를 같은 방식으로 재백필함
  — 필드 구조는 안 바뀌었지만 값 자체가 달라진 콘텐츠 변경이라, 스팩 제거·등락률 기준선
  수정 때와 동일한 이유로 `CACHE_VERSION`을 한 번 더 올렸다(7→8).

### KIS 캔들 조회 — 일봉/주봉 (`api/candles.js`, 2026-06-20 도입, 주봉은 같은 날 추가)
- 종목 클릭 시 Vercel이 **KIS(한국투자증권) Open API를 실시간으로 직접 호출**한다.
  토스와 달리 KIS는 IP 허용 목록 제한이 없음을 확인했음 (Vercel 프리뷰 배포에서 토큰 발급·조회
  성공으로 검증, 2026-06-20).
- 엔드포인트: `GET /uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice`
  (`tr_id: FHKST03010100`), 시작일~종료일 범위로 한 번에 최대 100개 캔들 반환. 같은 엔드포인트를
  `FID_PERIOD_DIV_CODE`로 일봉(`D`)/주봉(`W`) 전환해서 재사용한다.
- 프론트엔드가 보내는 `?period=D|W` 쿼리에 따라 `PERIOD_CONFIG`에서 조회 개수·범위를 다르게 잡음:
  - `D`(일봉): 캔들 85개, `FID_INPUT_DATE_1`은 대상일 기준 135캘린더일 전(85거래일 확보용 여유)
  - `W`(주봉): 캔들 75개, `FID_INPUT_DATE_1`은 대상일 기준 540캘린더일 전(75주 확보용 여유)
  - 둘 다 `FID_INPUT_DATE_2`는 대상일
- 접근토큰은 `/oauth2/tokenP`로 발급하며 **1분당 1회 발급 제한**이 있어 MongoDB `kis_token`
  컬렉션에 캐싱 후 만료(`expires_in`, 보통 24시간) 전까지 재사용한다.
- 응답(`output2`)의 `stck_bsop_date/stck_oprc/stck_hgpr/stck_lwpr/stck_clpr/acml_vol`을
  프론트엔드가 기대하는 `{timestamp, openPrice, highPrice, lowPrice, closePrice, volume}` 형태로
  변환하고, 날짜 내림차순(최신순)으로 정렬해 `PERIOD_CONFIG`의 개수만큼 잘라서 반환한다.
- KIS 호출이 실패하면(네트워크 오류, 상장폐지 등) **일봉(`D`)일 때만** 기존 토스 캐시(`candles`
  컬렉션)로 폴백한다 — 이 캐시는 위 "토스증권 캔들 캐싱" 절차로 여전히 매일 채워지지만 일봉만
  보관하므로, 주봉(`W`)은 KIS 실패 시 폴백 없이 빈 배열을 반환한다.
- 이 전환으로 "그날 거래대금/등락률 상위 50에 든 종목만 캔들 조회 가능"하던 한계가 사실상
  해소됨 (KIS는 캐싱 없이 아무 종목이나 즉시 조회 가능).

### 기업개요 현재가 실시간 조회 (`api/getCompanyOverview.js`, 2026-06-25 도입)
- 종목분석.py가 MongoDB `company_analysis`에 저장하는 `quote`는 그 스크립트를 실행한
  시점의 가격에 고정된다. 검색은 며칠 뒤에도 그대로일 수 있는데 `quote`는 안 바뀌니, "오늘
  검색했는데 PER이 며칠 전 가격 기준"인 문제가 생김(사용자 제보, 2026-06-25).
- 해결: `?code=` 단건 조회 시 저장된 문서를 반환하기 전에 **KIS Open API
  `inquire-price`(FHKST01010100, `FID_COND_MRKT_DIV_CODE=UN`)로 현재가를 실시간으로 다시
  받아와 `quote` 필드를 덮어씀** — `종목분석.py`의 `fetch_kis_quote()`와 동일한 엔드포인트·
  파라미터(시가총액도 `hts_avls` 대신 현재가×상장주식수로 직접 계산, 같은 이유). KIS 호출이
  실패하면(네트워크 오류 등) 그 에러를 무시하고 저장된(스크립트 실행 시점) `quote`로 폴백 —
  `api/candles.js`와 같은 "실시간 우선, 실패 시 캐시 폴백" 패턴.
- 목록 조회(`code` 없이 호출, 검색 자동완성용)는 KIS를 부르지 않는다 — 이름·종목코드만
  필요해서 매번 KIS를 호출할 이유가 없음.
- 접근토큰 발급·캐싱(`api/_kis.js`)은 `api/candles.js`와 **같은 코드를 공유**한다(원래
  candles.js에만 있던 `getKisToken()`을 `_kis.js`로 옮기고 두 라우트가 같이 import,
  2026-06-25) — 파일명 앞 `_`는 Vercel이 라우트로 인식하지 않게 하는 관례(과거
  `api/_toss.js`와 같음, [HISTORY.md](HISTORY.md) 참고). MongoDB `kis_token` 컬렉션도
  그대로 공유하므로, candles.js 호출로 이미 캐싱된 토큰이 있으면 getCompanyOverview.js도
  새로 발급받지 않고 재사용함 — 종목분석.py(캐싱 안 함, 1분당 1회 제한에 자주 걸림)와 달리
  이 두 Vercel 라우트는 토큰 만료(보통 24시간) 전까지는 거의 재발급이 필요 없음.

### 코스피·코스닥 지수 수집
- `fetch_indices()`: 최근 7일 범위로 `KS11`(코스피)/`KQ11`(코스닥)을 조회해 마지막 두 행의 `Close`로
  `close`, `change(포인트)`, `changeRate(%)`를 직접 계산 (FDR이 포인트 변동을 안 주므로 직접 차감)
- 과거 날짜 백필 시엔 `end`를 해당 날짜로 고정한 별도 호출 필요 (스크립트엔 "오늘" 전용 버전만 있음 — 과거 날짜 백필은 1회성으로 직접 작성해 실행함, 2026-06-19 기준 6/15~18 백필 완료)

### KIS 통합(KRX+NXT) 거래대금·등락률 보강 (`뉴스분석.py`, 2026-06-21 도입)
- FDR `StockListing('KRX')`는 KRX 거래소 단독 수치라 대체거래소 NXT(넥스트레이드)에서 체결된
  거래량·거래대금·종가가 빠져 있음을 KIS로 직접 검증함: `inquire-daily-itemchartprice`의
  `FID_COND_MRKT_DIV_CODE`를 `J`(KRX만)/`NX`(NXT만)/`UN`(통합)으로 바꿔 같은 종목·날짜를
  조회하면 **`UN` = `J` + `NX`가 거래량·거래대금 모두 정확히 일치**(삼성전자로 검증).
  종가도 더 늦게 마감하는 NXT 쪽 값이 그날의 진짜 최종 종가로 나옴.
- 종목 1개당 1~2회 호출해야 해서 전종목(약 2,696개)을 다 보강하긴 비효율적(추정 26~35분) —
  대신 **2단계 필터**로 후보를 추린다(2026-06-24 재설계):
  1. **1단계(사전 후보 풀)**: `RATE_PRECHECK_MIN_AMOUNT`(거래대금 30억 이상, FDR 단독 기준,
     평소 500개 안팎)로 넓게 추려 KIS로 보강한다(`enrich_with_kis()`).
  2. **2단계(최종 컷오프)**: 보강(또는 NXT 미거래 시 FDR 폴백) 후의 **통합 거래대금**이
     `RATE_MIN_AMOUNT`(300억) 이상인 종목만 남겨서 그중 등락률 상위 50을 뽑는다
     (`build_vol_rate_from_enriched()`). 거래대금 상위 50은 이 컷오프 없이 보강된 후보
     전체에서 그대로 뽑는다(원래도 최소 거래대금 기준이 없는 "무조건 상위 50"이라 영향 없음 —
     오늘 데이터 기준 거래대금 50등 컷오프 자체가 1,113억원으로 300억보다 훨씬 높음).
  - 1단계를 `RATE_MIN_AMOUNT`(300억)가 아니라 훨씬 낮은 `RATE_PRECHECK_MIN_AMOUNT`(30억)로
    잡는 이유: FDR `Amount`는 KRX 단독 거래대금이라, NXT 비중이 큰 종목은 실제(KRX+NXT
    통합) 거래대금이 300억을 넘어도 FDR 기준으론 한참 못 미칠 수 있다 — 2026-06-24 직접
    확인(에이프릴바이오 FDR 206.6억→KIS통합 794.6억/+285%, 로켓헬스케어 FDR 40.1억→KIS통합
    370.3억/+823%, 삼천당제약 FDR 297.7억→KIS통합 520.0억/+75%). 1단계 기준에서 300억을
    그대로 쓰면 이런 종목은 KIS 보강 자체를 못 받고 등락률 상위 50에서 통째로 누락된다.
- KIS 토큰은 `api/candles.js`의 `getKisToken`과 동일한 MongoDB `kis_token` 컬렉션을
  공유해서 캐싱한다(발급 1분당 1회 제한을 Vercel 쪽과 같이 지켜야 함).
- **UN 모드의 함정**: NXT에서 전혀 거래되지 않는 종목(우선주 등 일부)은 `UN`이 빈
  `output2`를 반환함(직접 확인). 이 경우 **`J`로 재조회하지 않고 바로 FDR(KRX 단독) 값으로
  폴백**한다 — `J`로 다시 KIS를 호출해도 FDR과 같은 KRX 단독 값일 뿐이라(직접 검증함),
  UN에 데이터가 있는 종목만 KIS를 쓰고 없는 종목은 KIS를 추가로 부르지 않는다(불필요한
  API 호출·호출 제한 소모 방지, 2026-06-21 결정).
- **등락률 기준선은 전일 UN 종가가 아니라 전일 KRX 단독(J) 종가**(2026-06-21 수정): 실제
  HTS 화면(SK하이닉스/삼성전자/삼성전기/SK스퀘어)과 대조해보니 현재가는 통합(UN) 최종가가
  맞는데 등락률/대비는 달랐다 — 예) SK하이닉스 06-19: HTS 대비 +70,000(전일 **J** 종가
  2,685,000 기준)인데, 전일 **UN** 종가(2,699,000) 기준으로 계산하면 +56,000이 나와서
  틀림. KRX의 공식 종가가 익일 가격제한폭 등 규제 기준이 되는 "전일종가"라서, NXT에서
  더 늦게 체결된 가격과 무관하게 등락률 기준선은 항상 KRX 단독 종가를 쓰는 것으로 보임.
  `fetch_kis_prev_close()`가 별도로 `J` 모드를 조회해 전일 종가를 가져옴 — 성공 종목당
  KIS 호출이 1회(UN)에서 2회(UN+J)로 늘어남.
- **호출 제한(`EGW00201`, "초당 거래건수를 초과하였습니다")**: 종목 사이 0.12초씩 쉬어도
  실제로 종종 걸림(직접 확인) — 걸리면 1초 쉬고 최대 3회 재시도한다.
- 종목 단위 호출 실패(상장정지·데이터 지연 등)는 그 종목만 FDR(KRX 단독) 값으로 폴백해서
  명단에서 빠지지 않게 한다. KIS 전체를 못 쓰면(키 없음·토큰 발급 실패) 기존 FDR 전용
  함수(`build_vol_list`/`build_rate_list`)로 통째로 폴백한다.
- 검증 결과(2026-06-19 기준, 180개 후보): UN에 데이터가 있는 133개는 KIS 성공·NXT
  미거래로 UN이 빈 47개는 FDR 폴백. SK하이닉스 거래대금이 FDR 단독 20.8조원 → KIS
  통합 34.7조원으로, 거래대금·등락률 상위 50 종목 구성 자체가 FDR 단독과 달라짐
  (NXT 비중이 큰 종목이 순위 상승).
- **한계**: 1단계 후보군 자체가 FDR(KRX 단독) 거래대금 30억(`RATE_PRECHECK_MIN_AMOUNT`)
  기준으로 뽑히므로, 이보다 더 작은 FDR 거래대금에서 극단적인 NXT 비중(2026-06-24 기준
  관찰된 최대치 +823%보다 훨씬 큰 경우)을 가진 종목이 나오면 이론상 여전히 누락될 수 있다
  (전종목을 다 보강하지 않는 한 100% 보장은 불가능한 트레이드오프). 30억은 2026-06-24
  실제 누락 사례(가장 작은 게 37.4억) 기준으로 여유를 둔 값.
- 과거 5개 날짜(06-15~19)도 1회성 스크립트로 백필함(2026-06-21). FDR `StockListing`은
  "오늘" 스냅샷만 줘서 과거 날짜의 RATE_MIN_AMOUNT 기준 후보군을 새로 못 뽑으므로, **이미
  저장돼 있던 그 날짜의 거래대금·등락률 top50 합집합(날짜당 53~80개)을 후보로 재사용**해
  KIS로 재계산·재정렬했다. `prevRank`는 이번 백필 배치 내에서 재정렬된 직전 날짜 순위를
  다시 따라가도록 재계산(06-15만 예외 — 그 이전 날짜가 백필 범위 밖이라 기존 값 유지 불가,
  prevRank 없음). 상장주식수(시가총액 계산용)는 단기간에 거의 안 바뀌므로 오늘자 FDR
  값을 그대로 재사용. 06-15~17은 원래 `vol`이 50개가 아니라 30개만 저장돼 있던 기존
  이력 버그도 이번 백필로 50개로 메워짐. `CACHE_VERSION`은 4→5로 한 번 더 올렸다(데이터
  내용만 바뀐 경우도 캐시 무효화가 필요해서, 스팩 제거 때와 동일한 이유).
  → 위 "등락률 기준선" 수정 직후 같은 방식으로 한 번 더 재백필함(`CACHE_VERSION` 5→6).

---

## 데이터 구조 (JavaScript / Python 공통)

**vol 항목:**
```javascript
{ rank, prevRank, code, name, price, change, changeRate, volume, marketCap, tradingVolume, high60Rate }
// prevRank: null = 신규, sector 필드 없음 (WICS 제거됨)
// marketCap: 억원 단위, tradingVolume: 백만원 단위 (둘 다 2026-06-21부터, FDR 원 단위에서 변환)
// → 단위가 100배 차이나서 거래대금 표의 "거래대금/시가총액" 열(Tables.jsx VolTable의
//   `ratio = tradingVolume/marketCap`, 구 Cards.jsx CardA, 2026-06-22 표로 이동)은 둘을
//   그대로 나눈 값이라 실제 회전율의 100배로 부풀려진 숫자임 (의도된 동작 — 보정하지
//   않기로 결정함, 2026-06-21)
// high60Rate: 60일 신고가 대비 등락률(%), 0 이하만 나옴(0 = 신고가), null = 캔들 데이터 없음
//   (Tables.jsx 표에선 표시만 하고 volume은 더 이상 표 컬럼에 안 씀 — 필드 자체는 유지)
```

**rate 항목:**
```javascript
{ rank, code, name, price, change, changeRate, isUpperLimit, volume, high60Rate }
// contractStrength 필드 제거됨 (FDR 전환 시 더 이상 제공 불가)
```

**indices 필드** (stock_data 문서에 같이 저장됨, 일간):
```javascript
{ kospi: { close, change, changeRate }, kosdaq: { close, change, changeRate } }
// change = 포인트 변동(부호 포함), changeRate = %
```

**weekly_indices 컬렉션** (`_id`가 주차 키, 주간분석.py가 채움):
```javascript
{
  _id: "2026-W25",
  kospi: { close, change, changeRate }, kosdaq: { close, change, changeRate },
  // close/change는 그 주 마지막 거래일 기준, changeRate는 전주 마지막 거래일 종가 대비 %
  vol: [ { rank, prevRank, code, name, price, change, changeRate, volume, marketCap, tradingVolume,
           카테고리?, 신규카테고리후보? } ],   // 50개, 2026-06-27 추가(카테고리는 같은 날 추가)
  rate: [ { rank, code, name, price, change, changeRate, isUpperLimit, volume,
            카테고리?, 신규카테고리후보? } ],  // 50개, 2026-06-27 추가(카테고리는 같은 날 추가)
  lastTradingDate: "2026-06-19",  // 그 주 마지막 실제 거래일(YYYY-MM-DD), 2026-06-27 추가
}
// vol/rate/lastTradingDate는 2026-06-27 이전에 저장된 주차에는 없을 수 있음(백필 안 함) —
// 일간 stock_data와 달리 high60Rate 필드는 없음(이번 기능 범위에서 제외, DATA_PIPELINE.md의
// "주간분석.py" 절 참고). isUpperLimit은 일간과 의미가 다름 — "그 주에 하루라도 일간
// 상한가를 쳤는지"이며, 주간 누적 changeRate 자체가 ±30%를 넘는다는 뜻이 아니다.
// 카테고리/신규카테고리후보는 그 주 일간 ai_analysis에서 종목명으로 매칭해 채운 값으로,
// 매칭 안 되는 종목은 필드 자체가 없음(옵셔널) — 일간 stock_data에는 이 필드가 전혀 없음
// (일간은 카테고리를 ai_analysis 쪽에서만 들고 프론트에서 매칭, 주간은 ai_analysis를 다시
// 못 만들므로 weekly_indices 저장 시점에 미리 매칭해 박아둠 — "주간분석.py" 절 8번 참고).
```

**localStorage 구조:**
```
analysis_dates       → JSON 배열 ["2026-06-17", ...]
analysis_YYYY-MM-DD  → JSON { vol:[...], rate:[...], date:"...", indices:{...}, _v: CACHE_VERSION }
```

> ⚠️ **stock_data 스키마를 바꿀 때마다 `src/utils.js`의 `CACHE_VERSION`을 올려야 한다.**
> 캐시에 `_v`가 같이 저장되고, `App.jsx`의 `loadAnalysis()`가 `_v !== CACHE_VERSION`이면
> localStorage를 무시하고 `/api/getData`에서 새로 받아온다. 안 올리면 이미 캐싱된 날짜는
> 새 필드(예: indices)가 영원히 안 보이는 버그가 생긴다 (2026-06-18 실제로 겪은 버그).
> 필드를 추가할 때만이 아니라 **기존 필드의 값 단위를 바꿀 때도 마찬가지** — marketCap/
> tradingVolume을 억원/백만원 단위로 바꾸면서(2026-06-21) `CACHE_VERSION`을 2→3으로 올림.
> 이미 MongoDB에 저장된 과거 문서들은 원 단위로 남아있던 2건(2026-06-18, 19)만 1회성
> 스크립트로 변환해 백필함 — 그보다 더 오래된 문서(06-15~17)는 신기하게도 이미 억원/백만원
> 단위였음(FDR 전환 전 HTS 엑셀 시절 단위가 그대로 남아있던 것으로 추정). 앞으로 다른 과거
> 날짜를 새로 채울 일이 있으면 단위가 섞여있을 수 있으니 값 크기(예: marketCap > 10억)로
> 변환 여부를 먼저 확인할 것.
> **필드 추가/단위 변경 같은 스키마 변화가 아니어도, MongoDB의 기존 문서 내용 자체를 고친
> 경우(예: 스팩 종목 제거 + rank 재정렬, 2026-06-21)에도 똑같이 올려야 한다** — 안 그러면
> 이미 옛 데이터를 캐싱해둔 브라우저는 MongoDB가 고쳐진 뒤에도 옛 localStorage 캐시를 그대로
> 보여준다(실제로 겪음: 스팩 제거 후에도 화면에 계속 보임 → `CACHE_VERSION` 3→4로 해결).

---

## AI 분석 JSON 형식 (Claude Code 생성)

```json
{
  "date": "2026-06-17",
  "indices": {
    "kospi":  { "close": 7003.74, "change": 32.39, "changeRate": 0.46 },
    "kosdaq": { "close": 893.29, "change": -1.0, "changeRate": -0.11 }
  },
  "analysis": {
    "테마": [
      { "테마": "반도체/AI", "주요종목": "SK하이닉스(+5%), SK스퀘어(+6%)", "핵심재료": "250만닉스 달성, GAM 슈퍼사이클" }
    ],
    "거래대금": [
      { "종목명": "SK하이닉스", "상승원인": "...", "테마섹터": "반도체/HBM/AI인프라", "카테고리": "반도체" },
      { "종목명": "OO장비", "상승원인": "...", "테마섹터": "이차전지 장비", "카테고리": "기타", "신규카테고리후보": "이차전지장비" }
    ],
    "등락률": [
      { "종목명": "한솔테크닉스", "상승률": "+18.9%", "상승원인": "...", "테마섹터": "전선/전력인프라", "카테고리": "전력인프라" }
    ]
  }
}
```

> **`indices`(최상위, `date` 바로 다음 키)에는 그날의 코스피/코스닥 지수를 넣는다**(2026-10-03,
> 사용자 요청, 2026-10-02 분석결과부터 적용). 값은 MongoDB `stock_data/_id=date`의
> `indices.kospi|kosdaq`에서 `close`/`change`/`changeRate` 3개만 소수 둘째 자리로 반올림해
> 복사(`trend`/`signals`는 제외, 임의 계산·추정 금지). `analysis` 안이 아니라 최상위이므로
> MongoDB `ai_analysis`에는 저장되지 않는다(`저장분석.py`는 `date`/`analysis`만 읽음). Claude가
> 파일을 쓸 때 빠뜨려도 `python 저장분석.py` 실행 시 `sync_json_file()`이 같은
> 값을 파일에 채워 넣는다(이미 같은 값이면 건드리지 않음).

> **종목 상승률 표기 규칙**(2026-10-03, 사용자 요청, 2026-10-02 분석결과부터 적용):
> - 종목의 상승·하락률을 글(`상승원인`·`핵심재료`·`주요종목` 등)에 적을 땐 **소수점 아래
>   첫째 자리까지만**(예: `+18.9%`, `-1.2%`) — `+29.95%`처럼 둘째 자리 이상은 쓰지 않는다.
>   뉴스데이터 `changeRate`를 반올림해 쓰고(`+29.95%`→`+30.0%`), 기사의 "대" 표현("4%대")처럼
>   원래 소수점이 없는 표기는 그대로 둔다. 코스피/코스닥 **지수** 값은 해당 없음(소수 둘째 자리 유지).
> - **`등락률` 배열 1~10위 항목에는 `상승률` 필드**(`"+18.9%"` 형식 문자열, `종목명` 바로 다음
>   키)를 적는다. 11위 이하는 적지 않는다. 값은 뉴스데이터 `changeRate`에서 가져오며 `python
>   저장분석.py`가 `fill_top_rates()`로 비어 있거나 다른 값을 자동으로 채워 넣는다(저장 전에
>   채우므로 MongoDB `ai_analysis`에도 같이 들어감; 프론트 `AiCard`는 이 필드를 안 쓰므로 화면 영향 없음).
>   본문 글의 2자리 소수는 자동 변환하지 않으므로(지수·기타 수치와 구분 불가) 쓸 때 직접 줄인다.
> - 유튜브 카드(`유튜브카드.py`)의 종목 등락률 표시도 `.1f`로 맞춤(지수 카드는 `.2f` 유지). 16:9 테마 카드의
>   `주요종목`은 `…`로 자르지 않고 줄바꿈하며, 종목명과 상승률이 줄 사이에서 갈라지지 않도록
>   종목 단위(`_stocks_nowrap()`)로 묶는다(2026-10-03).

> ⚠️ **`테마` 배열을 쓸 때 지킬 규칙** (2026-06-22 정리, 프론트엔드가 이 배열을 표(테마/
> 핵심재료/주요종목 3열)로 렌더링하기 때문):
> - **`테마` 필드는 15자 이내 짧은 태그**로 작성(예: `반도체/AI`, `차익실현`, `LG/피지컬AI`).
>   단 줄인다고 회사·그룹명을 통째로 빼서 의미가 모호해지면 안 됨 — 예) `LG그룹/피지컬AI`를
>   `그룹/피지컬AI`로 줄이면 어느 그룹인지 알 수 없어지므로 금지, `LG/피지컬AI`처럼 식별자는
>   살리고 부수적인 글자만 줄인다.
> - **내용이 겹치는 테마는 하나로 합친다** — 예) "SK하이닉스 시총 1위" 이슈와 "반도체수출
>   188% 폭증에 따른 코스닥 소부장 강세"가 같은 날 같이 나오면 `반도체/시총1위` 하나로 묶고
>   주요종목에 대표 종목들을 같이 나열한다. `반도체/X`, `반도체/Y`처럼 같은 업종 접두어를 가진
>   항목을 여러 개 늘어놓지 않는다.
> - **`테마` 배열은 최대 6개까지만 작성한다**(2026-06-24, 사용자 요청 — `Analysis.jsx`의
>   `ThemeTable`도 `MAX_THEMES=6`으로 7번째부터 자르므로, 7개 이상 만들어도 화면엔 어차피 안
>   보인다). 후보가 6개를 넘으면 비중·등락률이 작거나 겹치는 테마부터 합치거나 제외한다.
> - **`카테고리` 필드는 아래 32개 값 중 하나만 쓴다**(2026-06-25 도입, 일자 간 테마
>   비교·추이 집계용 — `테마` 필드는 자유 텍스트라 날마다 표현이 달라 그 자체로는 집계가 안
>   됨, [FRONTEND.md](FRONTEND.md)의 "거래대금 카테고리 TOP5 추이" 절 참고): `반도체`,
>   `반도체장비`, `2차전지`, `제약/바이오`, `조선/해운`, `방산/우주항공`, `금융/증권`, `건설/시멘트`,
>   `AI/클라우드`, `로봇`, `에너지/신재생`, `전력인프라`, `화장품`, `호텔/유통`, `자동차`,
>   `지주사`, `피부/미용`, `식품`, `패션/의류`, `신용정보`, `교육`, `IT보안`, `엔터/게임`, `철강/피팅밸브`,
>   `정유/화학`, `의료AI`, `통신`, `디스플레이`, `가전`, `사료`, `광고`, `기타`. **평소엔 이 목록의 카테고리 이름·정의는 수정할 수
>   있지만, 새 카테고리를 추가하거나 기존 카테고리를 제거하지는 않는다**(2026-06-27 정정 —
>   한 번은 "자유롭게 추가·삭제 가능"이라고 했었는데, 추가는 바로 아래 "신규 카테고리 후보
>   표시" 절차를 거치는 정식 결정으로만 하기로 사용자가 다시 확정함). 새 업종이 나타나도
>   목록에 바로 추가하지 않고 우선 `기타`로 분류한다. **`반도체` vs `반도체장비`**(2026-06-27
>   도입 — 거래대금 상위 50에 반도체 칩 제조사와 반도체 제조용 장비 회사가 둘 다 자주
>   동시에 오르내리는데, 둘을 한 카테고리로 묶으면 "그날 정말 메모리/파운드리가 주도했는지,
>   장비주(소부장)가 주도했는지" 구분이 안 돼서 14개에서 분리): SK하이닉스·삼성전자처럼
>   반도체를 직접 설계·제조(파운드리 포함)하거나 패키징·테스트를 대리 수행하는(OSAT) 회사는
>   `반도체`, 원익IPS·한미반도체·피에스케이·테스·HPSP처럼 반도체 제조 공정에 쓰이는
>   장비(식각·증착·세정·검사·테스트 등)를 만들어 파는 회사는 `반도체장비`로 분류한다.
>   기판(PCB)·소재(MLCC 등) 회사는 장비를 직접 만들지 않으므로 `반도체장비`가 아니라
>   `반도체`(또는 더 안 맞으면 `기타`)로 분류. AI 관련 테마가 반도체와 겹칠 때는
>   메모리/파운드리 등 반도체 종목이 주도하면 `반도체`로 분류한다(소프트웨어·플랫폼·
>   데이터센터 종목이 주도하면 `AI`, 로봇 하드웨어 종목이 주도하면 `로봇` — 아래
>   "`AI` vs `로봇`" 절 참고). `전력인프라`는 변압기·전선·배전·ESS처럼 전력
>   인프라 자체가 핵심인 경우(예: AI데이터센터向 전력 수요 확대)에 쓰고, 태양광·풍력처럼
>   발전원이 핵심이면 `에너지/신재생`을 쓴다(처음 13개 초안에는 없었으나, 과거 분석 9건을
>   백필하며 `전선/전력인프라` 계열 테마가 9일 중 5일에서 반복 등장하는 걸 확인하고 추가함,
>   2026-06-25 — 이때는 아직 "정식 추가 절차"가 없던 시점의 예외).
> - **2026-06-27, 사용자 지시로 15개→19개 목록 개편**(이름만 바꾼 것 4건 + 분리 2건 +
>   신규 추가 2건 — `반도체장비`·`전력/전선인프라`와 마찬가지로 "신규 카테고리 후보" 대기
>   절차 없이 사용자가 직접 지정한 예외):
>   - **이름만 변경(분류 기준은 그대로)**: `바이오/제약` → `제약/바이오`,
>     `지주사/지분가치재평가` → `지주사`.
>   - **이름 변경 + 포함 범위 명확화**: `전력/전선인프라` → `전력인프라`(이름에 전선까지
>     포함됨을 분명히 함 — LS전선·한솔테크닉스 등 전선 제조 관련주는 모두 `전력인프라`),
>     `건설/건자재` → `건설`(시멘트·레미콘·철근 등 건자재 관련주도 모두 `건설`로 통합,
>     별도 `건자재` 카테고리를 두지 않음).
>   - **`AI/로봇` → `AI` + `로봇` 분리**: AI 소프트웨어·플랫폼·데이터센터·AI 반도체 설계
>     (장비·제조 자체가 핵심이면 위 `반도체`/`반도체장비`가 우선)가 핵심인 종목은 `AI`,
>     두산로보틱스·레인보우로보틱스 등 로봇 하드웨어(산업용·협동·휴머노이드 로봇 제조)가
>     핵심인 종목은 `로봇`로 분류한다. 한 종목이 둘 다 걸치면(예: 피지컬AI 로봇) 그날
>     `상승원인`이 AI 소프트웨어/플랫폼 쪽을 가리키면 `AI`, 로봇 하드웨어 자체의 수주·양산
>     이슈를 가리키면 `로봇`을 쓴다.
>   - **`화장품/유통` → `화장품` + `호텔/유통` 분리**(사용자 지정): 화장품 브랜드사·
>     ODM/OEM 제조사(예: 아모레퍼시픽, LG생활건강, 코스맥스, 한국콜마)는 `화장품`,
>     호텔·백화점·대형마트·편의점·카지노 관련주(예: 호텔신라, 신세계, 이마트, GS리테일,
>     강원랜드)는 모두 `호텔/유통`으로 분류.
>   - **`피부/미용` 신규 추가**: 미용·피부 시술용 의료기기 제조사(예: 클래시스,
>     제이시스메디칼, 비올, 원텍, 루트로닉) 및 미용 시술·의료 서비스 관련주가 핵심.
>     화장품 브랜드·제조사는 기기가 아니므로 `화장품`을 우선 적용하고, 더마코스메틱처럼
>     구분이 애매하면 그날 `상승원인`이 "기기·시술" 쪽이면 `피부/미용`, "브랜드·판매" 쪽이면
>     `화장품`을 쓴다.
>   - **`우주항공` 신규 추가**: 위성·발사체(로켓)·민간 우주산업 관련주가 핵심(예: 컨텍,
>     인텔리안테크). 무기·전투기 등 방산 본업이 핵심이면 `방산`을 우선 적용하고, 위성·
>     발사체·우주개발 사업 비중이 핵심이면 `우주항공`을 쓴다. **`한국항공우주`(KAI)는
>     완제기(전투기·훈련기 등 군용기) 제작이 본업이라 `우주항공`이 아니라 `방산`으로
>     분류한다**(2026-07-06 수정 — 이름에 "항공우주"가 들어 있고 위성·발사체 관련
>     보도도 일부 있어 처음엔 `우주항공`으로 잘못 분류했다가, 위 규칙을 다시 확인하고
>     `방산`으로 정정한 사고가 실제로 있었음, 2026-W27 `weekly_indices` 문서에서 정정).
>     이름만 보고 판단하지 말고 본업(완제기 방산 제작 vs 위성·발사체) 기준으로 고른다.
>   - 위 변경 전(2026-06-27 이전)에 이미 저장된 분석은 옛 카테고리 이름(`바이오/제약`,
>     `지주사/지분가치재평가`, `건설/건자재`, `AI/로봇`, `전력/전선인프라`, `화장품/유통`)
>     그대로 두고 백필하지 않는다(반도체/반도체장비 분리 때와 같은 원칙) — **2026-06-27
>     이후 분석부터** 새 이름을 쓴다.
> - **2026-06-28, 사용자 지시로 19개→21개 목록 개편 — `식품`·`IT보안` 신규 추가**(주간
>   카테고리 비중 도넛 차트의 "기타" 범례에서 `삼양식품`(라면 등 식품 제조)·`엑스게이트`
>   (네트워크 방화벽·NAC 등 보안 장비)가 신규카테고리후보로 뜬 걸 보고 사용자가 정식
>   추가를 결정 — `반도체장비`·`우주항공`·`피부/미용`과 같은 "대기 절차 없이 사용자가
>   바로 추가를 지시한 예외"): `식품`은 라면·과자·음료·주류 등 식품·음료 제조사가 핵심
>   (예: 삼양식품), `IT보안`은 방화벽·NAC·백신 등 네트워크/정보보안 솔루션·장비 회사가
>   핵심(예: 엑스게이트). 같은 날 같은 "기타" 후보 목록에 있었던 `소룩스`(LED 조명)·
>   `보해양조`(소주 등 주류)는 사용자가 신규 카테고리 추가 대상에서 제외하고 그냥
>   `기타`로 남기기로 결정함 — 보해양조는 주류라 `식품`과 겹칠 법도 하지만, 사용자가
>   `식품`은 삼양식품에만 적용하고 보해양조는 `기타`로 남기는 쪽을 선택(2026-06-28
>   확정) — **`식품`·`IT보안` 모두 신규 추가이므로 이전(2026-06-28 이전)에 이미 저장된
>   분석·주간 데이터는 백필하지 않는다**(기존 신규 카테고리 추가 때와 같은 원칙).
> - **2026-06-29, 사용자 지시로 21개→24개 목록 개편 — `엔터테인먼트`·`게임`·`철강`
>   신규 추가 + `LG전자` 재분류**(그날 거래대금·등락률 상위 50의 "기타" 후보 중
>   `하이브`(신규카테고리후보 엔터테인먼트)·`크래프톤`(신규카테고리후보 게임)·
>   `현대제철`(신규카테고리후보 철강)·`LG전자`(신규카테고리후보 가전/전자) 4건을 보고
>   사용자가 앞의 3건은 정식 추가로, `LG전자`는 신규 카테고리 없이 기존 `로봇`으로
>   재분류하기로 결정): `엔터테인먼트`는 음반·콘텐츠 제작, 연예기획(아티스트 매니지먼트),
>   드라마/영화 제작 등 엔터테인먼트 본업 회사가 핵심(예: 하이브), `게임`은 게임 개발·
>   배급사가 핵심(예: 크래프톤), `철강`은 철강 제조(고로/전기로)·압연·가공 등 철강 자체가
>   본업인 회사가 핵심(예: 현대제철) — 자동차·조선 등 다른 카테고리에 부품·소재를
>   공급하는 역할이 아니라 철강업 자체가 본업인 경우에만 적용한다. **`LG전자`처럼 사업이
>   여러 갈래로 다각화된 대기업은 그날의 `상승원인`이 가리키는 사업부가 기존 목록에 있으면
>   새 카테고리를 만들지 않고 그 카테고리로 분류한다**(2026-06-29 결정 — 이날은 AI·로봇
>   기반 버티컬팜 신사업이 상승원인이라 `가전/전자`라는 신규 카테고리 대신 기존 `로봇`을
>   적용함). **`엔터테인먼트`·`게임`·`철강` 모두 신규 추가이므로 이전(2026-06-29 이전)에
>   이미 저장된 분석·주간 데이터는 백필하지 않는다**(기존 신규 카테고리 추가 때와 같은
>   원칙).
> - **2026-07-04, 삼화전자(자성소재)·파인엠텍(IT부품)·파세코(생활가전)·금호전기(조명/전기전자)
>   4건은 신규카테고리후보가 있었지만 정식 추가하지 않고 `기타`로 남기기로 사용자가 결정**
>   (소룩스·보해양조 때와 같은 패턴 — 후보가 쌓였다고 자동으로 추가하지 않고 매번 사용자
>   판단으로 결정).
> - **2026-07-08, 사용자 지시로 24개→28개 목록 개편**(`반도체장비`·`우주항공`·`피부/미용`과
>   같은 "대기 절차 없이 사용자가 직접 지정한 예외" — 이번엔 이름 변경 1건 + 병합 1건 +
>   신규 추가 5건):
>   - **이름 변경(분류 기준 확장)**: `조선` → `조선/해운`(조선업체뿐 아니라 HMM·흥아해운
>     같은 해운(선사)사도 이 카테고리로 포괄 — 조선(선박 건조)과 해운(선박 운항)은 본래
>     다른 업종이지만, 사용자가 하나로 묶기로 결정).
>   - **`엔터테인먼트` + `게임` → `엔터/게임` 병합**: 두 카테고리를 그대로 유지하는
>     대신 하나로 합침(사용자 지정) — 하이브·에스엠 등 엔터사와 크래프톤·NC 등
>     게임사가 모두 이 카테고리 하나로 분류된다.
>   - **`정유/화학` 신규 추가**: S-Oil·흥구석유(정유)·효성화학(석유화학)처럼 원유 정제·
>     석유화학 제품 생산이 본업인 회사가 핵심. 이전엔 각각 `기타`+`신규카테고리후보`
>     (`정유`/`석유화학`)로 대기 중이었음.
>   - **`의료AI` 신규 추가**: 레몬헬스케어처럼 의료 마이데이터·의료 AI 인프라가 본업인
>     회사가 핵심. 이전엔 `기타`+`신규카테고리후보`(`의료AI`)로 대기 중이었음.
>   - **`항공` 신규 추가**: 대한항공처럼 항공 여객·화물 운송이 본업인 회사가 핵심.
>   - **`통신` 신규 추가**: SK텔레콤처럼 이동통신 서비스가 본업인 회사가 핵심.
>   - **`디스플레이` 신규 추가**: LG디스플레이처럼 OLED·LCD 등 디스플레이 패널 제조가
>     본업인 회사가 핵심.
>   - **KT&G는 신규 카테고리 없이 기존 `지주사`로 재분류**(사용자 결정) — 담배(궐련)
>     제조가 본업이라 `기타`+`신규카테고리후보`(`담배`)로 대기 중이었으나, 담배 전용
>     카테고리를 만드는 대신 지주회사 성격(자회사 KT&G생명과학 등 계열 구조)에 맞춰
>     `지주사`로 편입하기로 함 — `LG전자`를 신규 카테고리 없이 기존 `로봇`으로 재분류한
>     2026-06-29 사례와 같은 패턴("사업이 다각화된 대기업은 새 카테고리를 만들지 않고
>     기존 목록에서 가장 가까운 카테고리로 편입할 수 있음").
>   - **금호전기·PS일렉트로닉스·성호전자는 신규카테고리후보 없이 그냥 `기타`로 유지**
>     (사용자 결정, 2026-06-28 소룩스·보해양조·2026-07-04 4건과 같은 "후보가 쌓여도
>     자동으로 추가하지 않는다" 패턴) — 이후 이 세 종목이 다시 상위 50에 등장해도
>     `신규카테고리후보`를 채우지 않고 `기타`만 쓴다(다시 카테고리가 필요해 보이면 그때
>     사용자가 별도로 지시).
>   - **이 개편 전(2026-07-08 이전)에 이미 저장된 분석은 옛 카테고리 이름(`조선`,
>     `엔터테인먼트`, `게임`) 그대로 두고 백필하지 않는다**(반도체/반도체장비 분리 때와
>     같은 원칙) — **2026-07-08 이후 분석부터** 새 이름·새 카테고리를 쓴다.
> - **2026-07-14, 사용자 지시로 28개→30개 목록 개편**(`정유/화학`·`의료AI`·`항공`·`통신`·
>   `디스플레이`와 같은 "대기 절차 없이 사용자가 직접 지정한 예외" — 이번엔 신규 추가
>   2건 + 기존 카테고리 정의 확장 2건):
>   - **`가전` 신규 추가**: 위닉스(제습기)·코웨이(정수기·공기청정기 렌탈)처럼 생활가전
>     제조·렌탈이 본업인 회사가 핵심. 이전엔 각각 `기타`+`신규카테고리후보`(`생활가전`)로
>     대기 중이었음.
>   - **`사료` 신규 추가**: 한일사료처럼 배합사료 제조가 본업인 회사가 핵심. 이전엔
>     `기타`+`신규카테고리후보`(`사료/축산`)로 대기 중이었음.
>   - **`피부/미용` 정의 확장 — 의료기기 전반 포괄**: 기존엔 "미용·피부 시술용
>     의료기기"(클래시스·원텍 등)로 한정했으나, 레메디(의료용 X선 영상기기 제조)처럼
>     미용·피부 시술과 무관한 일반 의료기기 회사도 새 카테고리를 만드는 대신 이 카테고리로
>     편입하기로 사용자가 결정함(`LG전자`를 `로봇`으로, `KT&G`를 `지주사`로 편입한 기존
>     "사업 다각화 대기업은 기존 목록에서 가장 가까운 카테고리로 편입" 패턴과 유사하게,
>     여기서는 "의료기기"라는 업종 자체를 기존 `피부/미용` 카테고리 정의 안에 흡수함).
>     2026-07-12 RS랭킹 미분류 조사에서도 인바디가 같은 "의료기기" 신규카테고리후보로
>     나온 적이 있어([[project_rs_ranking_category_backlog]] 참고), 인바디처럼 이후
>     발견되는 일반 의료기기 회사도 새 카테고리 없이 `피부/미용`으로 분류한다.
>   - **`통신` 정의 확장 — 광통신 부품 포함**: 기존엔 "SK텔레콤처럼 이동통신 서비스가
>     본업"으로 한정했으나, 빛과전자(광다이오드 등 광통신 부품 제조)처럼 통신 서비스가
>     아니라 통신 인프라용 부품을 만드는 회사도 새 카테고리 없이 이 카테고리로 편입하기로
>     사용자가 결정함.
>   - **이 개편 전(2026-07-14 이전)에 이미 저장된 분석은 옛 분류(`기타`+
>     `신규카테고리후보`) 그대로 두고 백필하지 않는다**(반도체/반도체장비 분리 때와 같은
>     원칙) — **2026-07-14 이후 분석부터** 새 카테고리·확장된 정의를 쓴다. 단
>     2026-07-14 당일 분석(레메디·빛과전자·위닉스·코웨이·한일사료 5건)은 저장 직후
>     사용자 결정이 나와 예외적으로 직접 갱신함(`분석결과_2026-07-14.json` 파일과
>     MongoDB `ai_analysis` 문서 모두 수정 후 `저장분석.py` 재실행, 2026-06-25 예외
>     백필과 같은 패턴).
> - **2026-10-31, 사용자 지시로 30개→28개 목록 개편 — `방산`·`우주항공`·`항공` → `방산/우주항공`
>   하나로 통합**(이름 변경 + 병합 3→1, "대기 절차 없이 사용자가 직접 지정한 예외"):
>   - `방산/우주항공`은 무기·전투기 등 방산 본업, 위성·발사체·항공기 부품 등 우주항공 사업,
>     항공 여객·화물 운송(대한항공·에어부산·티웨이홀딩스·한국공항 등)을 모두 포괄한다. 그동안의
>     "KAI는 `우주항공`이 아니라 `방산`" 같은 둘 사이 구분 규칙(위 2026-06-27 `우주항공` 항목)은
>     더 이상 필요 없다(둘 다 `방산/우주항공`).
>   - **2026-10-31 이전에 이미 저장된 분석·주간·월간 데이터는 옛 이름(`방산`/`우주항공`/`항공`)
>     그대로 두고 백필하지 않는다**(반도체/반도체장비 분리 때와 같은 원칙, 사용자 결정 "앞으로
>     실행할 때부터") — 그래서 일간 카테고리 TOP5 추이 표·카테고리 도넛 등 저장된 일간 분석을 날짜별로
>     집계하는 화면은 개편일 앞뒤로 옛 이름 행과 새 이름 행이 따로 보인다(의도된 동작, 장애 아님).
>   - **"지금 기준"으로 카테고리를 읽는 곳은 옛 이름을 새 이름으로 바꿔서 쓴다**:
>     `저장분석.LEGACY_CATEGORY_ALIASES`(`{'방산','우주항공','항공'} → '방산/우주항공'`)를
>     `rs랭킹.py`의 `fetch_global_category_map()`(ai_analysis)·`fetch_category_cache_map()`
>     (rs_category_cache, 옛 이름 문서도 무효화하지 않고 매핑)이 적용한다 — RS랭킹 탭과
>     종목스크리닝(둘 다 이 두 함수를 거침)에서 옛 이름·새 이름이 섞여 업종이 쪼개지는 것을 막고,
>     rs_category_cache의 옛 이름 종목(아스트·한국공항·대성하이텍 등)을 다시 분류하지 않아도 된다.
>     **이미 저장된 `rs_ranking.latest`와 `stock_screening` 문서는 다음 실행 전까지 옛 이름 그대로**다.
>     새 분석을 저장할 때(`validate_categories`)는 옛 이름을 받지 않고 `방산/우주항공`만 허용한다.
> - **2026-10-31, 사용자 지시로 28개→29개 — `패션/의류` 신규 추가**: 신규카테고리후보로 쌓여 있던
>   `패션/의류`(TBH글로벌·비비안·인디에프·코데즈컴바인·한섬)와 `의류/섬유`(씨싸이트·영원무역·
>   영원무역홀딩스·온타이드) 9종목을 한 카테고리로 정식 채택(같은 날 대기 후보 정리 중 사용자 지정).
>   의류·패션 브랜드와 의류 제조·섬유 업체가 핵심. 같은 계열이지만 이름이 다른 `섬유/의류`(방림,
>   가공직물)·`의류제조`(기도산업)·`패션플랫폼`(딜리셔스)은 채택 대상에 명시되지 않아 후보 그대로 `기타`.
>   - **백필하지 않는 원칙은 그대로** — 이미 저장된 `ai_analysis`(코데즈컴바인 2026-09-02의
>     `기타`+`패션/의류`)는 수정하지 않고, `rs_category_cache`의 8종목(코데즈컴바인 제외)만
>     `카테고리`를 `패션/의류`로 바꾸고 후보 필드를 제거했다.
>   - **`저장분석.resolve_category()`**: `기타`+`신규카테고리후보`인데 그 후보가 지금 `VALID_CATEGORIES`
>     에 있으면 그 카테고리로 해석한다(옛 이름 변환표 `LEGACY_CATEGORY_ALIASES`와 함께 `rs랭킹.py`의 두
>     카테고리 읽기 함수가 사용) — 그래서 코데즈컴바인처럼 저장분이 `기타`+`패션/의류`인 종목도
>     RS랭킹·종목스크리닝에서는 `패션/의류`로 나온다. 후보 이름이 정식 이름과 다른 경우(`의류/섬유`)는
>     이 규칙에 안 걸리므로 캐시 문서를 직접 바꿔야 한다. **새 분석 저장 시** `기타`+`신규카테고리후보`가 이미
>     정식 카테고리 이름이면 `validate_categories()`가 거부한다("카테고리에 바로 쓸 것").
> - **2026-10-31, 사용자 지시로 29개→30개 — `신용정보` 신규 추가 + 종목스크리닝 `기타` 6종목 재분류**
>   (종목스크리닝 W44의 `기타` 16종목을 보고 사용자가 지정, "대기 절차 없이 사용자가 직접 지정한 예외"):
>   - **`신용정보` 신규 추가**: 개인·기업 신용정보 제공·신용평가(CB)가 본업인 회사가 핵심(NICE평가정보·
>     나이스디앤비). 이전엔 둘 다 `기타`+`신규카테고리후보`(`신용정보`)로 대기 중이었음.
>   - **기존 카테고리로 편입**: 에스원→`IT보안`(보안 서비스), 방림→`패션/의류`(가공직물·섬유, 후보
>     `섬유/의류`), 골프존홀딩스→`지주사`, 지어소프트→`호텔/유통`(후보 `IT서비스`였음).
>   - 이 6종목은 `rs_category_cache`에 반영했고(에스원·지어소프트는 신규 upsert), 이미 저장된
>     `stock_screening/2026-W44` 문서의 이 6종목 업종도 같이 갱신했다(대한항공·아스트의 옛 업종명은
>     사용자 요청으로 그대로). 일간 분석(`ai_analysis`)은 평소처럼 백필하지 않는다.
>   - **카테고리 맵 병합 규칙 변경 — `rs랭킹.merge_category_maps()`**: 기본은 1순위 `ai_analysis`, 2순위
>     `rs_category_cache`지만, **ai_analysis 쪽이 `기타`인데 캐시에 `기타`가 아닌 분류가 있으면 캐시를
>     쓴다**(골프존홀딩스는 캐시가 이미 `지주사`였지만 2026-06-30 일간 분석의 `기타`가 이겨 계속 `기타`로
>     나오던 문제). RS랭킹 계산(`rs_ranking()`)과 `종목스크리닝.py`가 같은 함수를 쓴다.
> - **2026-10-31, 사용자 지시로 30개→31개 — 이름 변경 3건 + `교육` 신설 + 종목스크리닝 `기타` 10종목 전부
>   재분류, W44부터 적용**(종목스크리닝 W44의 남은 `기타` 10종목을 보고 사용자가 지정):
>   - **이름 변경(분류 기준 확장)**: `AI` → **`AI/클라우드`**(클라우드·IT인프라·데이터센터 포함 — 가비아·
>     케이아이엔엑스), `건설` → **`건설/시멘트`**(건자재·시멘트·레미콘 포함, 서산), `철강` →
>     **`철강/피팅밸브`**(철강 제조 + 계장용 피팅·밸브 부품 포함, 디케이락). 위 규칙 본문에서 `AI`·`건설`·
>     `철강`이라고 쓴 곳(예: "`AI` vs `로봇`", "건설 — 건자재 통합")은 각각 새 이름을 가리킨다.
>   - **`교육` 신규 추가**: 교육 서비스·교육 콘텐츠·에듀테크가 본업인 회사가 핵심(디지털대성). 후보
>     `교육`으로 쌓여 있던 아이스크림에듀·이퓨쳐는 `resolve_category()`가 자동으로 `교육`으로 해석한다.
>   - **기존 카테고리로 편입**: 롯데렌탈→`자동차`(렌터카), 유니퀘스트→`반도체`, 넥사다이내믹스→`화장품`,
>     조일알미늄→`2차전지`, DKME→`정유/화학`. (넥사다이내믹스는 조사 시점엔 OLED/LCD 본딩장비 업체라
>     `디스플레이장비` 후보였으나 사용자가 `화장품`으로 지정 — 사업 내용과 무관하게 사용자 결정을 따름.)
>   - **`방산/우주항공` 통합을 W44에도 적용**: 앞선 통합 때 옛 이름으로 남겨뒀던 `stock_screening/2026-W44`의
>     한국공항(`항공`)·아스트(`우주항공`)도 `방산/우주항공`으로 바꿈.
>   - **적용 방식**: ① `저장분석.VALID_CATEGORIES` 개편 — 새 분석 저장 시 옛 이름 `AI`/`건설`/`철강`은 거부,
>     ② `LEGACY_CATEGORY_ALIASES`에 세 건 추가(`rs랭킹.py` 읽기 경로가 옛 이름 문서를 새 이름으로 변환,
>     rs_category_cache의 옛 이름 문서도 재분류 없이 사용), ③ 10종목은 `rs_category_cache`에 반영,
>     ④ `stock_screening/2026-W44`는 라이브 맵(`merge_category_maps`)으로 전 종목 업종을 다시 계산해 갱신
>     (73종목 중 15개 변경, `기타` 0개). **저장된 일간·주간·월간 분석(`ai_analysis` 등)은 옛 이름 그대로
>     백필하지 않는다** — `AI`·`건설`·`철강`은 자주 쓰이는 카테고리라 일간 카테고리 TOP5 추이 표·
>     카테고리 도넛에서 개편일(2026-10-31) 앞뒤로 옛 이름 행과 새 이름 행이 따로 보인다(의도된 동작).
> - **2026-12-04, 사용자 지시로 31개→32개 — `광고` 신규 추가**(RS랭킹 미분류 조사에서 와이즈버즈가 `광고` 후보로
>   추가되며 후보가 6종목이 된 것을 보고 사용자가 정식 추가 결정): 광고대행·디지털 광고 플랫폼(매체 렙·애드테크)·
>   옥외/디지털 사이니지 광고처럼 광고가 본업인 회사가 핵심(제일기획, KT나스미디어, 애드포러스, 드림인사이트,
>   현대퓨처넷, 와이즈버즈). **적용 방식**: ① `저장분석.VALID_CATEGORIES`에 추가, ② `rs_category_cache`의
>   `기타`+후보 `광고` 6건을 `광고`로 바꾸고 후보 필드 삭제, ③ `rs_ranking/latest`(와이즈버즈) patch,
>   ④ `python 전종목실적.py --summary` 재실행(실적 스크리닝 탭 3종목). 저장된 일간·주간 분석은 백필하지 않지만
>   `기타`+후보 `광고`로 저장된 문서는 `resolve_category()`가 읽을 때 자동으로 `광고`로 해석한다. 2026-12-02 일간에서
>   `AI/클라우드`로 분류된 매드업(AI 광고 솔루션)도 그대로 둔다.
> - **새 카테고리가 필요해 보이면 정식으로 추가하기 전까지 `기타` + `신규카테고리후보`
>   필드로 표시한다**(2026-06-27 도입). `거래대금`/`등락률` 항목 중 기존 32개 어디에도 잘
>   안 맞는 종목은 `카테고리`를 `기타`로 두고, `신규카테고리후보` 필드에 제안하는 카테고리
>   이름을 적는다(예: `"카테고리": "기타", "신규카테고리후보": "이차전지장비"`). `카테고리`가
>   `기타`가 아닌 항목에는 이 필드를 쓰지 않는다(`저장분석.py`가 검사). 이 필드가 있는
>   종목은 도넛 차트(`CategoryPieCarousel`)의 "기타" 범례를 펼쳤을 때 종목명이 빨간색
>   (`var(--c-up)`)으로 표시돼, 어떤 종목들이 새 카테고리 후보로 쌓이고 있는지 한눈에
>   보여준다 — 목록에 실제로 새 카테고리를 추가할지는 이걸 보고 사용자가 결정하며(실제로
>   `반도체장비`가 이 절차 없이 사용자가 직접 지정해 추가된 사례, 2026-06-27 — 신규 후보로
>   먼저 쌓인 적은 없었지만 같은 "사용자가 결정" 원칙은 동일하게 적용됨), Claude Code가
>   임의로 목록을 늘리지 않는다.
> - **`핵심재료`는 50자 이내, 명사형으로 끝나는 구(句) 나열**(예: `SK하이닉스 시총1위 등극,
>   반도체수출 188% 폭증`) — `~했다`, `~입니다`, `~했습니다` 같은 문장형 종결을 쓰지 않고,
>   글자수 제한 안에서 문장(구)이 끊기지 않게 완결되도록 쓴다.
> - **`주요종목`은 `종목명(+%)` 형태만 쉼표로 나열**(예: `SK하이닉스(+7.1%), SK스퀘어(+19.4%)`)
>   — 괄호 안에 부가 설명을 넣지 않는다. 소수점은 한 자리까지만 표기.
> - **`거래대금`/`등락률` 배열은 `종목명`·`상승원인`·`테마섹터`(+ 아래 `카테고리`,
>   `신규카테고리후보`) 필드만 작성**(2026-06-22 `한줄요약`·`트리거` 필드 표시 제거 —
>   `Analysis.jsx`의 `AiCard`가 이제 `상승원인`만 렌더링). `상승원인`에는 "얼마에 마감"처럼
>   가격·마감만 적지 말고 구체적 촉발
>   사건/뉴스와 그 결과(시세·수급 반응)를 함께 자유 문장으로 담는다 — 옛 `트리거` 필드가
>   하던 역할을 `상승원인` 하나로 합친 것. `한줄요약`·`트리거` 필드는 더 이상 생성하지 않는다.
> - **`거래대금`·`등락률` 배열의 모든 종목은 `카테고리`를 반드시 채운다**(2026-06-26 도입,
>   2026-06-27부터 필수 규칙으로 강화 — `테마`의 `카테고리`와 동일한 위 목록을 그대로
>   재사용, [FRONTEND.md](FRONTEND.md)의 "거래대금·등락률 카테고리 비중" 절 참고). 애매하면
>   비워두는 대신 `기타`를 명시적으로 적는다 — `저장분석.py`가 MongoDB에 저장하기 직전에
>   50개 항목 전부 `카테고리`가 있고 목록 안의 값인지 검사하며, 하나라도 비어있거나 목록
>   밖 값이면 어떤 종목이 문제인지 출력하고 저장 자체를 거부한다(`validate_categories()`,
>   `VALID_CATEGORIES` 상수). **위 21개 목록을 바꾸면(추가/삭제/이름 변경) `저장분석.py`의
>   `VALID_CATEGORIES`도 손으로 같이 바꿔야 한다** — 두 곳이 자동으로 동기화되지 않으므로,
>   목록만 바꾸고 이 상수를 안 고치면 새 카테고리로 분류한 정상적인 분석도 저장이 막힌다
>   (`종목분석.py`의 DART 계정명 후보 목록들과 같은 "문서·코드 손으로 동기화" 패턴).
>   2026-06-27 이전에 이미 저장된 날짜(6/15~6/24 등)는
>   이 필드가 비어있어도 백필하지 않음(사용자 확정) — 프론트엔드가 두 배열 다 `카테고리`가
>   하나도 없는 날짜는 차트 섹션 자체를 숨기는 처리로 그 날짜들을 계속 커버한다. **단
>   2026-06-25는 사용자 요청으로 예외적으로 직접 백필함**(MongoDB `ai_analysis` 문서를
>   스크립트로 직접 갱신 + `분석결과/분석결과_2026-06-25.json` 파일도 동일 내용으로 동기화).
>   같은 종목이 `테마`/`거래대금`/`등락률`에 여러 번 나와도 각각 `카테고리` 값이 다를 수
>   있음(분류 맥락이 다름 — `테마`는 "그날의 테마 묶음" 기준, `거래대금`/`등락률`은 "그
>   종목 자체의 섹터" 기준) — 일치시키려 애쓰지 않는다. **같은 종목이 다른 날 분석에서
>   이전과 다른 카테고리로 분류돼도 됨**(2026-06-27 재확인, 사용자 요청) — 분석하는 그
>   시점에 가장 부합하는 카테고리에 배치하면 되고, 그 종목을 예전엔 어떻게 분류했는지
>   찾아보거나 맞추려 하지 않는다(한 종목의 "진짜 섹터"가 영구히 고정돼 있다고 가정하지
>   않음 — 사업 구조·시장이 주목하는 포인트가 바뀌면 분류도 자연스럽게 같이 바뀔 수 있음).
>   **한 종목이 여러 카테고리에 동시에 부합하면 그날의 `상승원인`(왜 그날 거래대금/등락률
>   상위에 올랐는지 분석한 뉴스)을 기준으로 가장 부합하는 카테고리 하나를 고른다**(2026-06-27
>   재확인) — 예: 2차전지 장비주가 반도체 업종 전반 강세에 묻어 같이 오른 날이면 `반도체`가
>   아니라 `2차전지`로, 그날 실제 상승 원인이 가리키는 섹터를 따른다.