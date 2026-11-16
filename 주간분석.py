"""
코스피·코스닥 이번 주(월~금) 변동률 + 거래대금·등락률 상위 50 종목 + ETF 등락률 상위 15 계산
+ MongoDB 저장 스크립트
사용법: python 주간분석.py
       (아무 때나 실행 가능. 가장 최근 1주일치만 다시 계산해 weekly_indices에 upsert한다)
       python 주간분석.py --save 2026-W46
       (Claude가 분석결과/주간분석결과_2026-W46.json을 쓴 뒤 실행 — weekly_indices.analysis 저장 →
        웹앱 주간뷰 "핫한 테마" 표 + 망각 weekly 카드 생성, 2026-11-16)
결과:
  - MongoDB weekly_indices 컬렉션에 해당 주차 1건
    {kospi, kosdaq: {close, change, changeRate}, vol, rate: [...50개], lastTradingDate,
     etfRank: [...15개]} 저장
    (vol/rate는 뉴스분석.py와 동일하게 KIS 통합(KRX+NXT) 보강을 거침, 2026-06-27 추가)
    (vol/rate 각 항목에 그 주 일간 ai_analysis에서 찾은 카테고리도 채움 — 매칭 안 되는
    종목은 필드 자체가 없음, 웹앱 "주간 거래대금·등락률 카테고리 비중" 도넛에 쓰임,
    2026-06-27 추가)
    (etfRank는 최소 순자산(AUM) 100억원 이상 ETF의 그 주 등락률 상위 15개 — 원래
    별도 스크립트였던 ETF분석.py의 랭킹 계산 로직을 여기로 흡수함, 2026-07-06. ETF분석.py가
    하던 구성종목(holdings) 역색인 갱신 기능은 웹앱 "ETF 분석" 탭 자체를 접으면서 함께
    삭제함 — KIS ETF 구성종목 API 응답이 불안정했던 문제([HISTORY.md](HISTORY.md) 참고)
    라기보다 "구성종목 검색" 기능 자체를 유지할 필요가 없다고 판단해 정리한 것)
  - 웹앱 달력의 그 주 주차(W##) 칸이 kospi/kosdaq을 읽어 표시하고, 그 주차를 클릭하면
    카테고리 비중 도넛과 주간 종목 데이터 표 사이에 etfRank 표도 함께 보여줌
  - MongoDB 저장 직후 유튜브카드.generate_weekly_shorts_cards(week, entry) 자동 호출 →
    Youtube/{week}/shorts/ 폴더에 9:16 쇼츠 카드(.html+.png) 생성(2026-08-02 도입, try/except라
    실패해도 위 저장 자체는 안 막힘). 주간분석엔 뉴스 분석(상승원인)이 없어 일간 쇼츠의
    "등락률 상위 종목 뉴스" 카드 대신 상승원인 없이 순위·종목명·등락률·카테고리만 보여주는
    카드를 3개씩(일간은 2개씩) 묶어 만든다 — 16:9 카드는 만들지 않음(쇼츠 전용).

RS Score(상대강도) 랭킹은 2026-07-11부터 이 스크립트가 아니라 별도 rs랭킹.py가 계산·
저장한다(웹앱 "RS랭킹" 탭 전용, 주간뷰에는 표시하지 않기로 사용자가 결정) — 자세한
내용은 rs랭킹.py와 DATA_PIPELINE.md "rs랭킹.py" 절 참고.
"""

import os
import sys
import time
from datetime import datetime, timedelta
import FinanceDataReader as fdr
from dotenv import load_dotenv
from pymongo import MongoClient

import json

import 뉴스분석  # KIS 통합(KRX+NXT) 보강 로직 재사용 — get_kis_token/_fetch_kis_daily/
                  # fetch_market_data/임계값 상수. import만 해도 main()은 실행 안 됨
                  # (if __name__=='__main__' 가드, 주도주분석.py가 종목분석.py를 임포트하는
                  # 기존 패턴과 동일).
import 저장분석  # 주간 digest의 mood 분류를 일간과 동일한 기준으로 재사용 —
                  # classify_mood/MOOD_STRONG/MOOD_MILD. import만 해도 main()은 실행 안 됨
                  # (동일한 if __name__=='__main__' 가드 패턴).

if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

load_dotenv('.env.local')

MONGODB_URI = os.getenv('MONGODB_URI')

LOOKBACK_DAYS = 21  # 이번 주 + 비교 기준인 지난 주 종가 확보용 여유(휴일 감안 3주치)


def week_key(d):
    """src/utils.js의 weekKeyFromDate와 동일한 규칙(달력 연도 + ISO 주차)."""
    iso_week = d.isocalendar()[1]
    return f'{d.year}-W{iso_week}'


def monday_of(d):
    """d가 속한 주의 월요일."""
    return d - timedelta(days=d.weekday())


def weekly_change(ticker):
    """ticker의 가장 최근 월~금 주 변동률 1건을 (weekKey, {close,change,changeRate})로 반환.
    이번 주에 아직 거래일이 없으면(주말·휴일에 실행 등) 직전 완결된 주로 자동 이동한다."""
    today = datetime.now().date()
    df = 뉴스분석.fetch_index_history(ticker, days=LOOKBACK_DAYS, end=today)
    if df.empty:
        return None

    this_monday = monday_of(today)
    while df.loc[str(this_monday):].empty:
        this_monday -= timedelta(days=7)
    prev_monday = this_monday - timedelta(days=7)

    this_week = df.loc[str(this_monday):]
    prev_week = df.loc[str(prev_monday):str(this_monday - timedelta(days=1))]
    if prev_week.empty:
        return None

    close      = float(this_week['Close'].iloc[-1])   # 이번 주(월~금, 진행 중이면 그날까지) 마지막 종가
    prev_close = float(prev_week['Close'].iloc[-1])    # 지난 주 마지막 거래일(금) 종가
    change = close - prev_close
    return week_key(this_monday), {
        'close': close,
        'change': change,
        'changeRate': change / prev_close * 100,
    }


# ── 주간 거래대금·등락률 상위 50 (2026-06-27 추가) ───────────────────────────
# 뉴스분석.py가 하루치를 하는 것과 같은 2단계(FDR 넓은 후보 → KIS 통합 보강)를 한 주
# 단위로 적용한다. FDR fdr.DataReader(종목별 과거시세)에는 StockListing 스냅샷에 있는
# Amount(거래대금) 필드가 없어(직접 확인) Volume×Close 일별 합산으로 근사하고, 최종 순위는
# KIS 통합(UN) 거래대금 합계로 매긴다. 임계값(RATE_PRECHECK_MIN_AMOUNT/RATE_MIN_AMOUNT)은
# 일간 값을 그 주 실제 거래일 수만큼 곱해 스케일링한다(공휴일로 거래일이 줄면 임계값도 같이
# 낮아짐 — "휴장일 제외" 요구사항).

def resolve_target_week(lookback_days=LOOKBACK_DAYS):
    """이번 주(또는 거래일이 아직 없으면 가장 최근 완결된 주)의 월요일과 실제 거래일
    목록을 KOSPI 지수 데이터 기준으로 1회 계산한다. weekly_change()와 별개로 호출—
    지수 자체의 변동률 계산 로직은 그대로 두고 건드리지 않기 위함.
    반환: (week_key_str, trading_dates: list[date]) 또는 데이터가 없으면 None."""
    today = datetime.now().date()
    df = 뉴스분석.fetch_index_history('KS11', days=lookback_days, end=today)
    if df.empty:
        return None
    this_monday = monday_of(today)
    while df.loc[str(this_monday):].empty:
        this_monday -= timedelta(days=7)
    this_week_df = df.loc[str(this_monday):]
    trading_dates = [ts.date() for ts in this_week_df.index]
    return week_key(this_monday), trading_dates


def fetch_weekly_market_data(trading_dates):
    """전종목 유니버스는 뉴스분석.fetch_market_data()로 얻고(KONEX·스팩 제외 동일), 종목별로
    fdr.DataReader(code, 그 주 시작 10일 전, 그 주 마지막 거래일) 1회 호출해 주간 거래대금
    근사치(Volume×Close 일별 합산), 주간 거래량 합계, 주간 등락률 근사치(주 시작 전 마지막
    종가 대비)를 계산한다. 새로 상장했거나 그 주에 거래가 없는 종목은 건너뛴다. 이 근사치는
    KIS 보강 대상 후보 풀을 추리는 데만 쓰고 최종 순위는 KIS 통합 데이터로 매긴다."""
    universe = 뉴스분석.fetch_market_data()
    week_start, week_end = trading_dates[0], trading_dates[-1]
    fetch_start = week_start - timedelta(days=10)

    result = []
    total = len(universe)
    for i, (_, r) in enumerate(universe.iterrows(), start=1):
        if i % 500 == 0:
            print(f'  주간 FDR 히스토리 수집 중... ({i}/{total})')
        code = r['Code']
        try:
            hist = fdr.DataReader(code, fetch_start, week_end)
        except Exception:
            continue
        if hist.empty:
            continue
        this_week = hist.loc[str(week_start):str(week_end)]
        if this_week.empty:
            continue
        prior = hist.loc[:str(week_start - timedelta(days=1))]
        anchor_close = float(prior['Close'].iloc[-1]) if not prior.empty else None
        last_close = float(this_week['Close'].iloc[-1])
        amount_approx = float((this_week['Volume'] * this_week['Close']).sum())
        volume_sum = float(this_week['Volume'].sum())
        change_approx = (last_close - anchor_close) if anchor_close else 0.0
        rate_approx = (change_approx / anchor_close * 100) if anchor_close else 0.0
        result.append({
            'code': code,
            'name': r['Name'],
            'stocks': float(r['Stocks']),
            'weeklyAmountApprox': amount_approx,
            'weeklyVolumeApprox': volume_sum,
            'weeklyCloseApprox': last_close,
            'weeklyChangeApprox': change_approx,
            'weeklyChangeRateApprox': rate_approx,
        })
    return result


def filter_weekly_candidates(weekly_data, threshold):
    return [s for s in weekly_data if s['weeklyAmountApprox'] >= threshold]


def enrich_weekly_with_kis(candidates, trading_dates, week_anchor_date_str, db):
    """후보 종목별로 뉴스분석._fetch_kis_daily(UN)을 그 주(+여유) 범위로 1회 호출해 받은
    일별 행 중 trading_dates에 속하는 행만 합산하고(거래대금·거래량 합계, 주 마지막 거래일
    통합 종가), 등락률 기준선(주 시작 전 마지막 거래일 종가)은 뉴스분석._fetch_kis_daily(J)로
    따로 받는다(일간과 동일한 이유 — 등락률은 항상 KRX 공식 전일종가 기준).
    상한가 표시는 "그 주에 하루라도 일간 등락률 29.5% 이상을 친 날이 있는지"로 판정 —
    이미 받은 UN 행들의 종가를 연속으로 비교하고(주 첫째 날만 J 기준선과 비교) 추가 KIS
    호출 없이 계산한다(2026-06-27 사용자 확정 — 주간 누적 등락률엔 일간 ±30% 한도 개념이
    그대로 적용되지 않아 재정의함).
    종목별 호출 실패는 그 종목만 FDR 근사치로 폴백(명단에서 빠지지 않음). KIS를 전혀 못 쓰면
    (키 없음·토큰 발급 실패) None을 반환해 main()이 FDR 전용 경로로 폴백하게 한다."""
    if not 뉴스분석.KIS_APP_KEY or not 뉴스분석.KIS_APP_SECRET or not MONGODB_URI:
        print('[경고] KIS_APP_KEY/SECRET 또는 MONGODB_URI 없음 — FDR 전용으로 폴백')
        return None
    try:
        token = 뉴스분석.get_kis_token(db)
    except Exception as e:
        print(f'[경고] KIS 토큰 발급 실패, FDR 전용으로 폴백: {e}')
        return None

    trading_date_strs = {d.strftime('%Y%m%d') for d in trading_dates}
    week_start_str = trading_dates[0].strftime('%Y%m%d')
    enriched = []
    ok = fallback = 0
    for s in candidates:
        code = s['code']
        item = {'code': code, 'name': s['name']}
        try:
            un_rows_all = 뉴스분석._fetch_kis_daily(token, code, 'UN', week_anchor_date_str, lookback_days=15)
            time.sleep(0.12)
            j_rows_all = 뉴스분석._fetch_kis_daily(token, code, 'J', week_anchor_date_str, lookback_days=15)
            un_rows = [row for row in un_rows_all if row['stck_bsop_date'] in trading_date_strs]
            if not un_rows:
                raise ValueError('이번 주 통합 데이터 없음(거래정지 등)')
            j_prev_rows = [row for row in j_rows_all if row['stck_bsop_date'] < week_start_str]
            anchor_close = float(j_prev_rows[-1]['stck_clpr']) if j_prev_rows else None

            last_close = float(un_rows[-1]['stck_clpr'])
            trading_value = sum(float(row['acml_tr_pbmn']) for row in un_rows) / 1_000_000  # 백만원
            volume_sum = sum(float(row['acml_vol']) for row in un_rows)
            change = (last_close - anchor_close) if anchor_close else 0.0
            change_rate = (change / anchor_close * 100) if anchor_close else 0.0

            # 일별 등락률(상한가 판정용) — 주 첫째 날은 J 기준선, 그 이후는 UN 연속 비교
            daily_rates = []
            prev_close = anchor_close
            for row in un_rows:
                close = float(row['stck_clpr'])
                if prev_close:
                    daily_rates.append((close - prev_close) / prev_close * 100)
                prev_close = close
            hit_upper_limit = any(r >= 뉴스분석.UPPER_LIMIT_RATE for r in daily_rates)

            item.update(
                price=last_close,
                change=change,
                changeRate=change_rate,
                volume=volume_sum,
                tradingVolume=trading_value,
                marketCap=last_close * s['stocks'] / 100_000_000,
                isUpperLimit=hit_upper_limit,
            )
            ok += 1
        except Exception:
            item.update(
                price=s['weeklyCloseApprox'],
                change=s['weeklyChangeApprox'],
                changeRate=s['weeklyChangeRateApprox'],
                volume=s['weeklyVolumeApprox'],
                tradingVolume=s['weeklyAmountApprox'] / 1_000_000,
                marketCap=s['weeklyCloseApprox'] * s['stocks'] / 100_000_000,
                isUpperLimit=False,
            )
            fallback += 1
        enriched.append(item)
        time.sleep(0.12)

    print(f'주간 KIS 통합 보강: {len(candidates)}개 후보 중 {ok}개 성공, {fallback}개 FDR 폴백')
    return enriched


def build_weekly_vol_rate_from_enriched(enriched, prev_ranks, rate_min_amount_million, top=50):
    vol = sorted(enriched, key=lambda s: s['tradingVolume'], reverse=True)[:top]
    for rank, s in enumerate(vol, start=1):
        s['rank'] = rank
        s['prevRank'] = prev_ranks.get(s['code'])

    rate_eligible = [s for s in enriched if s['tradingVolume'] >= rate_min_amount_million]
    rate_sorted = sorted(rate_eligible, key=lambda s: s['changeRate'], reverse=True)[:top]
    rate = [{
        'rank': i + 1,
        'code': s['code'],
        'name': s['name'],
        'price': s['price'],
        'change': s['change'],
        'changeRate': s['changeRate'],
        'isUpperLimit': s['isUpperLimit'],
        'volume': s['volume'],
        # 망각 weekly 카드가 종목별 주간 거래대금(백만원)을 보여 주려고 저장(2026-11-16). 웹앱 표는 안 씀.
        'tradingVolume': s['tradingVolume'],
    } for i, s in enumerate(rate_sorted)]
    return vol, rate


# ── 주간 거래대금·등락률 카테고리 비중 (2026-06-27 추가) ──────────────────────
# 주간분석.py는 Claude/Codex를 호출하지 않으므로 카테고리를 직접 분류할 수 없다. 대신 그 주
# 거래일들에 대해 이미 만들어진 일간 ai_analysis(Claude/Codex 생성, 저장분석.py가 저장)에서
# 종목명별 카테고리를 모아 재사용한다 — 일간 표의 "거래대금·등락률 카테고리 비중"
# 도넛(`CategoryPieCarousel`)이 하는 매칭(날짜의 vol/rate를 ai_analysis.거래대금/등락률과
# 종목명으로 매칭)을 한 주 단위로 적용한 것.

def fetch_weekly_category_map(trading_dates):
    """그 주 거래일들의 ai_analysis에서 종목명별 카테고리를 모아
    {종목명: {'카테고리':..., '신규카테고리후보':...}}로 반환한다. 같은 종목이 그 주 여러
    날 다른 카테고리로 분류돼 있으면 더 최근 날짜의 분류로 덮어쓴다(날짜 오름차순으로 순회
    — "분석하는 시점에 가장 부합하는 카테고리를 쓰고 과거와 맞추지 않는다"는 일간 원칙을
    한 주 내에서도 그대로 적용). 그 주에 ai_analysis가 하나도 없으면(아직 분석 안 함,
    또는 카테고리 도입 전인 2026-06-25 이전 주) 빈 dict를 반환 — 프론트엔드가 일간과
    동일하게 카테고리 차트 섹션 자체를 숨기게 된다."""
    if not MONGODB_URI:
        return {}
    date_strs = sorted(d.strftime('%Y-%m-%d') for d in trading_dates)
    client = MongoClient(MONGODB_URI)
    docs = list(client.get_default_database()['ai_analysis'].find({'_id': {'$in': date_strs}}))
    client.close()
    docs.sort(key=lambda d: d['_id'])

    cat_map = {}
    for doc in docs:
        analysis = doc.get('analysis', {})
        for key in ('거래대금', '등락률'):
            for item in analysis.get(key, []):
                name = item.get('종목명')
                cat = item.get('카테고리')
                if name and cat:
                    cat_map[name] = {'카테고리': cat, '신규카테고리후보': item.get('신규카테고리후보')}
    return cat_map


def attach_categories(items, cat_map):
    """vol/rate 항목에 cat_map에서 찾은 카테고리를 채운다. 매칭 안 되는 종목(그 주 어느
    날의 일간 거래대금·등락률 상위 50에도 없었던 경우 등)은 필드를 아예 안 붙인다 —
    프론트엔드의 aggregateByCategory()가 일간과 동일하게 매칭 실패를 '기타'로 폴백하므로
    여기서 직접 '기타'를 채우지 않는다(그러면 모든 항목이 항상 카테고리를 갖게 돼,
    "그 주에 카테고리 데이터가 전혀 없다"는 신호(cat_map 비어있음)와 구분이 안 됨)."""
    for s in items:
        info = cat_map.get(s['name'])
        if not info:
            continue
        s['카테고리'] = info['카테고리']
        if info['카테고리'] == '기타' and info.get('신규카테고리후보'):
            s['신규카테고리후보'] = info['신규카테고리후보']


def get_previous_week_vol_ranks(week_key_str):
    """직전 주(weekly_indices 중 vol 필드가 있고 (year, iso주차)가 week_key_str보다 작은
    가장 최근 문서)의 거래대금 순위를 {종목코드: 순위}로 반환. weekly_indices의 _id는
    "2026-W9" 형태라 문자열 정렬이 시간순이 아니므로(DATA_PIPELINE.md에 문서화된 함정),
    전체 문서를 가져와 (year, iso주차) 튜플로 직접 비교한다."""
    if not MONGODB_URI:
        return {}

    def parse_key(k):
        y, w = k.split('-W')
        return int(y), int(w)

    target = parse_key(week_key_str)
    client = MongoClient(MONGODB_URI)
    docs = list(client.get_default_database()['weekly_indices'].find({'vol': {'$exists': True}}))
    client.close()
    candidates = [d for d in docs if parse_key(d['_id']) < target]
    if not candidates:
        return {}
    prev = max(candidates, key=lambda d: parse_key(d['_id']))
    return {s['code']: s['rank'] for s in prev['vol']}


# ── 주간 ETF 등락률 상위 15 (원래 별도 ETF분석.py였던 랭킹 계산 로직을 흡수, 2026-07-06) ──
# ETF분석.py가 하던 두 가지 일(랭킹 계산 + KIS로 구성종목 역색인 갱신) 중 랭킹 계산만 여기로
# 옮기고, 구성종목 갱신은 "ETF 분석" 탭의 구성종목 검색 기능 자체를 없애면서 함께 삭제했다
# (etf_constituents 컬렉션도 더 이상 채우지 않음). resolve_target_week()을 그대로 재사용해
# vol/rate와 같은 주(weekly_indices._id)에 합쳐지도록 한다.

ETF_MIN_MARKET_CAP = 100  # 최소 순자산(AUM) 100억원 — fdr.StockListing('ETF/KR')의 MarCap
                          # 컬럼은 원 단위가 아니라 억원 단위로 내려온다(직접 확인, 2026-07-04 —
                          # KODEX 200의 MarCap이 273942로 나오는데 이는 27.4조원에 해당).
                          # 레버리지·테마 ETF의 반짝 변동성이 랭킹을 독점하지 않도록 하는 필터
                          # (사용자 확정).


def fetch_etf_universe():
    """fdr.StockListing('ETF/KR')로 현재 상장된 ETF 전체 유니버스를 받아
    {code, name, marCap} 리스트로 변환한다. marCap은 억원 단위(위 ETF_MIN_MARKET_CAP 설명
    참고). 원본의 Category 컬럼은 1~7의 내부 분류 코드일 뿐 사람이 읽을 수 있는 이름이
    아니라(직접 확인 — "KODEX 200"과 "TIGER 200"이 둘 다 1인 반면 "KODEX 레버리지"는 3,
    매핑표를 찾지 못함) 사용하지 않는다."""
    df = fdr.StockListing('ETF/KR')
    result = []
    for _, r in df.iterrows():
        result.append({
            'code': r['Symbol'],
            'name': r['Name'],
            'marCap': float(r['MarCap']),
        })
    return result


def etf_weekly_change(code, week_start, week_end):
    """해당 ETF의 그 주(week_start~week_end) 마지막 종가 vs 그 전 마지막 종가로 등락률을
    계산한다. fetch_weekly_market_data()와 동일한 윈도잉(과거 10일 여유를 두고 조회해
    주 시작 전 마지막 종가를 anchor로 삼음). 히스토리가 부족하면(신규 상장 등) None."""
    try:
        hist = fdr.DataReader(code, week_start - timedelta(days=10), week_end)
    except Exception:
        return None
    if hist.empty:
        return None
    this_week = hist.loc[str(week_start):str(week_end)]
    if this_week.empty:
        return None
    prior = hist.loc[:str(week_start - timedelta(days=1))]
    if prior.empty:
        return None
    anchor_close = float(prior['Close'].iloc[-1])
    last_close = float(this_week['Close'].iloc[-1])
    if not anchor_close:
        return None
    change = last_close - anchor_close
    return {
        'price': last_close,
        'change': change,
        'changeRate': change / anchor_close * 100,
    }


def etf_weekly_rank(db, top=15):
    resolved = resolve_target_week()
    if resolved is None:
        print('[경고] ETF 주간 랭킹을 계산할 거래일이 없어 건너뜁니다.')
        return None
    target_week, trading_dates = resolved
    week_start, week_end = trading_dates[0], trading_dates[-1]

    universe = fetch_etf_universe()
    eligible = [e for e in universe if e['marCap'] and e['marCap'] >= ETF_MIN_MARKET_CAP]
    print(f'ETF 유니버스 {len(universe)}개 중 최소 AUM(100억) 이상 {len(eligible)}개 대상으로 계산...')

    ranked = []
    for i, e in enumerate(eligible, start=1):
        if i % 200 == 0:
            print(f'  ETF 주간 등락률 계산 중... ({i}/{len(eligible)})')
        change = etf_weekly_change(e['code'], week_start, week_end)
        if change is None:
            continue
        ranked.append({**e, **change})

    ranked.sort(key=lambda s: s['changeRate'], reverse=True)
    top_ranked = ranked[:top]
    for rank, s in enumerate(top_ranked, start=1):
        s['rank'] = rank

    etf_rank = [{
        'rank': s['rank'],
        'code': s['code'],
        'name': s['name'],
        'price': s['price'],
        'change': s['change'],
        'changeRate': s['changeRate'],
        'marCap': s['marCap'],
    } for s in top_ranked]

    if db is not None:
        db['weekly_indices'].update_one({'_id': target_week}, {'$set': {'etfRank': etf_rank}}, upsert=True)
        print(f'MongoDB 저장 완료: weekly_indices/{target_week}.etfRank ({len(etf_rank)}개)')
    else:
        print('[경고] MONGODB_URI 없음 — ETF 랭킹 MongoDB 저장 건너뜀')

    print(f'ETF 주간 등락률 상위 {len(etf_rank)}개 산출 완료 ({len(eligible)}개 후보 중 {len(ranked)}개 계산 성공)')
    return target_week, etf_rank


# ── 주간 digest 생성 (저장분석.py의 일간 digest와 같은 방식, 2026-07-26 추가) ──────────
# 일간 digest(build_digest/save_digest)는 Claude/Codex가 만든 analysis.테마/상승원인을
# 그대로 담지만, 주간분석.py는 AI를 호출하지 않아 그 데이터 자체가 없다. 대신 이미 계산한
# entry['vol'](거래대금 top50)의 changeRate로 mood/avg_change_rate/up_ratio를 저장분석.py와
# 동일한 기준(classify_mood/MOOD_STRONG/MOOD_MILD)으로 구하고, top_movers는 상승원인 없이
# 종목명·카테고리(attach_categories로 이미 채워진 값)·changeRate만 담는다.

WEEKLY_TOP_MOVERS_PER_LIST = 6  # 저장분석.TOP_MOVERS_PER_LIST와 동일한 개수


def compute_weekly_market_stats(vol):
    rates = [s['changeRate'] for s in vol if 'changeRate' in s]
    if not rates:
        return None, None
    avg_change_rate = sum(rates) / len(rates)
    up_ratio = sum(1 for r in rates if r > 0) / len(rates)
    return round(avg_change_rate, 2), round(up_ratio, 2)


def pick_weekly_top_movers(vol, rate, count=WEEKLY_TOP_MOVERS_PER_LIST):
    movers = []
    seen = set()
    for lst in (vol, rate):
        for s in lst[:count]:
            name = s.get('name')
            if not name or name in seen:
                continue
            seen.add(name)
            movers.append({
                '종목명': name,
                '카테고리': s.get('카테고리', ''),
                'changeRate': s.get('changeRate'),
            })
    return movers


def build_weekly_digest(week, entry):
    vol, rate = entry.get('vol', []), entry.get('rate', [])
    avg_change_rate, up_ratio = compute_weekly_market_stats(vol)
    mood = 저장분석.classify_mood(avg_change_rate, up_ratio) if avg_change_rate is not None else '정보없음'

    return {
        'week': week,
        'lastTradingDate': entry.get('lastTradingDate'),
        'kospi': entry.get('kospi'),
        'kosdaq': entry.get('kosdaq'),
        'mood': mood,
        'avg_change_rate': avg_change_rate,
        'up_ratio': up_ratio,
        'top_movers': pick_weekly_top_movers(vol, rate),
    }


def save_weekly_digest(week, entry):
    digest = build_weekly_digest(week, entry)
    os.makedirs('digests', exist_ok=True)
    out_path = os.path.join('digests', f'weekly_digest_{week}.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(digest, f, ensure_ascii=False, indent=2)
    print(f'주간 digest 저장 완료: {out_path}')
    print(f"mood={digest['mood']} avg_change_rate={digest['avg_change_rate']} up_ratio={digest['up_ratio']}")


def save_to_mongodb(week, entry):
    if not MONGODB_URI:
        print('[경고] MONGODB_URI 없음 — MongoDB 저장 건너뜀')
        return
    client = MongoClient(MONGODB_URI)
    col = client.get_default_database()['weekly_indices']
    col.update_one({'_id': week}, {'$set': entry}, upsert=True)
    client.close()
    print(f'MongoDB 저장 완료: weekly_indices/{week}')


def save_weekly_analysis(week):
    """Claude가 쓴 분석결과/주간분석결과_{week}.json을 weekly_indices/{week}.analysis에 저장하고 망각 weekly
    카드까지 만든다(2026-11-16, 사용자 요청 — "웹앱에서도 뉴스분석처럼 핫한 테마 6개"). 일간의
    `python 저장분석.py`(ai_analysis 저장 → 카드)와 같은 자리. 웹앱은 ?week= 응답의 analysis.테마를 핫한 테마 표로 그린다.
    규칙 위반(테마 개수·글자 수·상승원인 누락)이 있으면 저장하지 않는다."""
    import 인스타그램망각
    path = 인스타그램망각.weekly_analysis_path(week)
    if not os.path.exists(path):
        print(f'[오류] {path} 없음 — 주간 테마·상승원인을 먼저 작성하세요.')
        return False
    client = MongoClient(MONGODB_URI)
    col = client.get_default_database()['weekly_indices']
    doc = col.find_one({'_id': week}) or {}
    if not doc.get('rate') or not doc.get('lastTradingDate'):
        client.close()
        print(f'[오류] weekly_indices/{week}에 등락률이 없습니다 — python 주간분석.py 먼저 실행하세요.')
        return False
    analysis = 인스타그램망각.load_json(path).get('analysis') or {}
    issues = []
    인스타그램망각.check_weekly_analysis(analysis, [s['name'] for s in doc['rate'][:인스타그램망각.TOP_N]], issues)
    if issues:
        client.close()
        print('[거부] 주간분석결과 규칙 위반 — 고친 뒤 다시 실행하세요:\n  ' + '\n  '.join(issues))
        return False
    col.update_one({'_id': week}, {'$set': {'analysis': {'테마': analysis['테마'], '등락률': analysis['등락률']}}})
    client.close()
    print(f'MongoDB 저장 완료: weekly_indices/{week}.analysis (테마 {len(analysis["테마"])}개)')

    last = datetime.strptime(doc['lastTradingDate'], '%Y-%m-%d').date()
    saturday = (monday_of(last) + timedelta(days=5)).strftime('%Y-%m-%d')
    try:
        report = 인스타그램망각.run_weekly(saturday)
        print(f"망각 weekly 카드: {report['posts']['weekly']['status']} — {os.path.join(인스타그램망각.OUTPUT_ROOT, saturday, 'weekly')}")
    except (Exception, SystemExit) as e:
        print(f'경고: 망각 weekly 카드 생성 실패({e}) — MongoDB 저장은 정상 완료됨.')
    return True


def main():
    print('코스피·코스닥 이번 주(월~금) 변동률 계산 중...')
    kospi  = weekly_change('KS11')
    kosdaq = weekly_change('KQ11')

    if not kospi and not kosdaq:
        print('[오류] 최근 거래일 데이터가 부족해 계산할 수 없습니다.')
        return

    week  = (kospi or kosdaq)[0]
    entry = {}
    if kospi:
        entry['kospi'] = kospi[1]
    if kosdaq:
        entry['kosdaq'] = kosdaq[1]

    k, q = entry.get('kospi'), entry.get('kosdaq')
    if k and q:
        print(f"{week}: 코스피 {k['changeRate']:+.2f}%, 코스닥 {q['changeRate']:+.2f}%")

    resolved = resolve_target_week()
    if resolved is None:
        print('[경고] 주간 거래대금/등락률을 계산할 거래일이 없어 건너뜁니다.')
    else:
        target_week, trading_dates = resolved
        n_days = len(trading_dates)
        print(f'주간 거래대금·등락률 상위 50 산출 중... (이번 주 실제 거래일 {n_days}일)')
        rate_precheck_min = 뉴스분석.RATE_PRECHECK_MIN_AMOUNT * n_days
        rate_min          = 뉴스분석.RATE_MIN_AMOUNT * n_days
        week_anchor_date_str = trading_dates[-1].strftime('%Y-%m-%d')

        market_data = fetch_weekly_market_data(trading_dates)
        print(f'주간 FDR 히스토리 수집 완료: {len(market_data)}개 종목')
        candidates = filter_weekly_candidates(market_data, rate_precheck_min)

        client = MongoClient(MONGODB_URI) if MONGODB_URI else None
        db = client.get_default_database() if client is not None else None
        prev_ranks = get_previous_week_vol_ranks(target_week)
        enriched = enrich_weekly_with_kis(candidates, trading_dates, week_anchor_date_str, db) if db is not None else None
        if client is not None:
            client.close()

        if enriched is not None:
            vol, rate = build_weekly_vol_rate_from_enriched(enriched, prev_ranks, rate_min / 1_000_000)
            cat_map = fetch_weekly_category_map(trading_dates)
            attach_categories(vol, cat_map)
            attach_categories(rate, cat_map)
            entry['vol']  = vol
            entry['rate'] = rate
            entry['lastTradingDate'] = week_anchor_date_str
            matched = sum(1 for s in vol + rate if '카테고리' in s)
            print(f'주간 거래대금 상위 {len(vol)}개, 등락률 상위 {len(rate)}개 종목 산출 완료'
                  f' (일간 분석에서 카테고리 매칭 {matched}/{len(vol) + len(rate)})')
        else:
            print('[경고] KIS 보강 실패 — 이번 실행에서는 주간 거래대금/등락률을 저장하지 않습니다.')

    save_to_mongodb(week, entry)
    save_weekly_digest(week, entry)

    try:
        import 유튜브카드
        유튜브카드.generate_weekly_shorts_cards(week, entry)
    except Exception as e:
        print(f'경고: 주간 유튜브 쇼츠 카드 생성 실패({e}) — MongoDB 저장/digest는 정상 완료됨.')

    print('주간 ETF 등락률 상위 15 산출 중...')
    etf_client = MongoClient(MONGODB_URI) if MONGODB_URI else None
    etf_db = etf_client.get_default_database() if etf_client is not None else None
    etf_weekly_rank(etf_db)
    if etf_client is not None:
        etf_client.close()

    print('웹앱 달력의 이번 주 주차(W##) 칸에 반영됩니다.')

    # 망각 weekly 카드(2026-11-16): 주간 테마·상승원인은 AI 산출물이라 여기서 바로 만들 수 없다.
    # 일간(뉴스분석 → 분석결과 작성 → 저장분석이 카드 생성)과 같은 순서로 다음 단계를 안내한다.
    if resolved is not None:
        saturday = monday_of(resolved[1][0]) + timedelta(days=5)
        print(f'다음 단계: Claude Code가 분석결과/주간분석결과_{week}.json(테마 6개·등락률 상위 20 상승원인)을 작성한 뒤 '
              f'`python 주간분석.py --save {week}` → 웹앱 주간 핫한 테마 저장 + 망각/{saturday}/weekly/ 카드 생성')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--save':
        sys.exit(0 if save_weekly_analysis(sys.argv[2]) else 1)
    main()
