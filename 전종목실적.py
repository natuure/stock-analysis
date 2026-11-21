"""
전 종목 DART 실적 일괄 수집 (2026-11-21 도입, 사용자 요청 — "종목스크리닝 실적 분석 방식으로 전 종목, 이틀로 나눠서")

사용법:
  python 전종목실적.py --build-universe        # 1) 대상 종목 목록(전종목실적_universe.json) 만들기
  python 전종목실적.py --part 1                # 2) 1일차: 목록 앞쪽 절반(시가총액 큰 순) 수집
  python 전종목실적.py --part 2                # 3) 2일차: 뒤쪽 절반 수집
  python 전종목실적.py --status                # 진행 현황만 출력
  옵션: --limit N(이번 실행 최대 종목 수, 시험용)  --max-calls N(이번 실행 HTTP 호출 상한, 기본 9500)
        --refetch(이미 받은 종목도 다시 받기)  --dry-run(Mongo 저장 안 함)

대상(--build-universe): 주식자동매매 프로젝트의 KRX 일별시세 스냅샷(/종목서칭과 같은 데이터)의 마지막 유효 거래일 기준
  코스피·코스닥(코넥스 제외), 시가총액 1,000억 이상, 종가 1,000원 이상, 최근 2거래일 연속 거래량 0 제외,
  우선주·스팩·ETF·ETN·리츠 제외. 2026-11-20 기준 1,176종목.

실적 계산은 종목스크리닝.py의 fin과 완전히 같다(fetch_annual_fin / fetch_quarter_fin / fetch_annual_hist /
fetch_quarter_hist 재사용). 다른 점은 DART 호출 래퍼뿐:
  - HTTP 호출 수를 세고 --max-calls에 닿으면 그 종목 앞에서 멈춘다(DART 개인 키 일 한도 20,000회 —
    /종목분석·/stockcard·웹앱 즉석분석이 같은 키를 쓰므로 하루 절반 이하만 쓴다).
  - DART status 020(사용 한도 초과)·010/011/012/901(키 문제)이면 즉시 중단한다. 종목분석.fetch_financial_statement는
    이런 응답을 "보고서 없음"으로 삼켜서, 그대로 쓰면 한도 초과 이후 종목이 조용히 빈 실적으로 저장된다.
저장: MongoDB stock_fin 컬렉션, _id = 종목코드, 종목 하나 받을 때마다 바로 upsert → 중간에 끊겨도 다시 실행하면
이미 받은 종목은 건너뛰고 이어서 받는다.
"""

import argparse
import json
import os
import pickle
import sys
import time
from datetime import date, datetime

import requests

import 종목스크리닝 as scr  # fetch_*_fin/hist, load_code_to_corp, MONGODB_URI, 출력 인코딩 설정 재사용
import 종목분석

UNIVERSE_PATH = '전종목실적_universe.json'
AUTO_DIR = r'C:\Users\USER\Desktop\Claude\주식\주식자동매매'
SNAPSHOT_PATH = os.path.join(AUTO_DIR, '분석결과', 'raw_data', 'krx_daily_market_snapshot.pkl')
COLLECTION = 'stock_fin'
PARTS = 2
DEFAULT_MAX_CALLS = 9500
# DART corpCode.xml에 stock_code가 비어 있어 캐시로는 못 찾는 상장사 — company.json으로 직접 확인한 값(2026-11-21)
CORP_OVERRIDES = {
    '271160': '01025617',  # 하나에어로 = (주)하나에어로다이내믹스, corpCode.xml엔 stock_code 공란
}
FATAL_STATUS = {'010': '등록되지 않은 키', '011': '사용할 수 없는 키', '012': '접근할 수 없는 IP',
                '020': '요청 제한 초과(일 한도)', '901': '키 기간 만료'}


class DartStop(Exception):
    """DART가 한도 초과/키 오류를 돌려줬거나 이번 실행 호출 상한에 닿음 — 수집을 멈춰야 함."""


# ── 1) 대상 종목 목록 ───────────────────────────────────────────────────────────
def build_universe():
    import pandas as pd
    import FinanceDataReader as fdr
    sys.path.insert(0, AUTO_DIR)
    from scratch_stock_search import is_preferred, _EXCLUDE_NAME_PATTERN  # /종목서칭과 같은 제외 규칙

    with open(SNAPSHOT_PATH, 'rb') as f:
        snap = pickle.load(f)
    days = sorted(k for k, v in snap.items() if not v.empty and v['marketcap'].sum() > 0)
    d_prev, d_last = days[-2], days[-1]
    last = snap[d_last]
    cand = last.index[(last['marketcap'] >= 1000e8) & (last['close'] >= 1000)]
    vol = pd.DataFrame({d_prev: snap[d_prev]['volume'], d_last: last['volume']}).reindex(cand).fillna(0)
    cand = cand[~(vol == 0).all(axis=1).values]

    lst = fdr.StockListing('KRX')
    name_map, mkt_map = dict(zip(lst['Code'], lst['Name'])), dict(zip(lst['Code'], lst['Market']))
    stocks = []
    for c in cand:
        name, mkt = name_map.get(c, c), mkt_map.get(c, '')
        if not mkt.startswith(('KOSPI', 'KOSDAQ')):
            continue
        # '우(전환)'(전환우선주, 예: CJ4우(전환))는 is_preferred가 못 잡아 따로 뺀다(2026-11-21 1일차에서 발견)
        if (pd.Series([name]).str.contains(_EXCLUDE_NAME_PATTERN, regex=True).iloc[0] or is_preferred(name, c)
                or '우(전환)' in name):
            continue
        stocks.append({'code': c, 'name': name, 'market': 'KOSDAQ' if mkt.startswith('KOSDAQ') else 'KOSPI',
                       'close': int(last.at[c, 'close']), 'marcap': round(float(last.at[c, 'marketcap']) / 1e8)})
    stocks.sort(key=lambda s: -s['marcap'])
    data = {'asOfDate': f'{d_last[:4]}-{d_last[4:6]}-{d_last[6:]}',
            'condition': '코스피·코스닥, 시가총액 1,000억 이상, 종가 1,000원 이상, 최근 2거래일 연속 거래량 0 제외, '
                         '우선주·스팩·ETF·ETN·리츠 제외',
            'builtAt': datetime.now().isoformat(timespec='seconds'), 'stocks': stocks}
    with open(UNIVERSE_PATH, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    by_mkt = {}
    for s in stocks:
        by_mkt[s['market']] = by_mkt.get(s['market'], 0) + 1
    print(f"대상 {len(stocks)}종목 저장 → {UNIVERSE_PATH} (기준일 {data['asOfDate']}, {by_mkt})")


def load_universe():
    if not os.path.exists(UNIVERSE_PATH):
        sys.exit(f'[오류] {UNIVERSE_PATH}가 없습니다. 먼저 --build-universe를 실행하세요.')
    with open(UNIVERSE_PATH, encoding='utf-8') as f:
        return json.load(f)


def part_slice(stocks, part):
    n = len(stocks)
    size = -(-n // PARTS)
    return stocks[(part - 1) * size: part * size]


# ── 2) DART 호출 래퍼(호출 수 계산 + 한도 초과 감지) ─────────────────────────────────
class Dart:
    def __init__(self, max_calls):
        self.calls = 0
        self.max_calls = max_calls

    def _one(self, corp_code, year, reprt_code, div):
        if self.calls >= self.max_calls:
            raise DartStop(f'이번 실행 호출 상한 {self.max_calls}회 도달')
        self.calls += 1
        r = requests.get(f'{종목분석.DART_BASE}/fnlttSinglAcntAll.json', params={
            'crtfc_key': 종목분석.DART_API_KEY, 'corp_code': corp_code,
            'bsns_year': year, 'reprt_code': reprt_code, 'fs_div': div}, timeout=10)
        data = r.json()  # ValueError → 종목 단위 재시도
        status = data.get('status')
        if status in FATAL_STATUS:
            raise DartStop(f"DART status {status} — {FATAL_STATUS[status]}: {data.get('message')}")
        return data['list'] if status == '000' and data.get('list') else None

    def fetcher(self, corp_code):
        """종목스크리닝.make_report_fetcher와 같은 메모이즈 get(year, code) → (items, fs_div). 연결(CFS) 없으면 별도(OFS)."""
        cache = {}

        def get(year, code):
            key = (year, code)
            if key not in cache:
                res = ([], 'CFS')
                for div in ('CFS', 'OFS'):
                    items = self._one(corp_code, year, code, div)
                    time.sleep(scr.DART_SLEEP)
                    if items:
                        res = (items, div)
                        break
                cache[key] = res
            return cache[key]
        return get


def fetch_fin(dart, corp_code, today):
    get = dart.fetcher(corp_code)
    return {'annual': scr.fetch_annual_fin(get, today),
            'quarter': scr.fetch_quarter_fin(get, today),
            'hist': {'annual': scr.fetch_annual_hist(get, today),
                     'quarter': scr.fetch_quarter_hist(get, today)}}


# ── 3) 수집 ────────────────────────────────────────────────────────────────────
def get_collection():
    from pymongo import MongoClient
    if not scr.MONGODB_URI:
        sys.exit('[오류] MONGODB_URI가 없습니다 (.env.local 확인).')
    return MongoClient(scr.MONGODB_URI).get_default_database()[COLLECTION]


def done_codes(col):
    # noCorp는 다시 실행할 때마다 재시도한다(DART 호출 없이 매핑만 다시 봄 — 캐시 갱신·CORP_OVERRIDES 추가 후 바로 받도록)
    return {d['_id'] for d in col.find({'status': 'ok'}, {'_id': 1})}


def collect(args):
    uni = load_universe()
    targets = part_slice(uni['stocks'], args.part) if args.part else uni['stocks']
    col = get_collection()
    if not args.refetch:
        done = done_codes(col)
        targets = [s for s in targets if s['code'] not in done]
    if args.limit:
        targets = targets[:args.limit]
    label = f'{args.part}/{PARTS}일차' if args.part else '전체'
    print(f'[{label}] 이번 실행 대상 {len(targets)}종목, 호출 상한 {args.max_calls}회', flush=True)
    if not targets:
        return 0
    if not 종목분석.DART_API_KEY:
        sys.exit('[오류] DART_API_KEY가 없습니다 (.env.local 확인).')
    code_to_corp = scr.load_code_to_corp()
    if not code_to_corp:
        sys.exit(f'[오류] {종목분석.CORP_CODE_CACHE}가 없습니다.')
    for code, corp_code in CORP_OVERRIDES.items():
        code_to_corp.setdefault(code, {'corp_code': corp_code, 'stock_code': code})

    dart, today, t0 = Dart(args.max_calls), date.today(), time.time()
    n_ok = n_fail = n_nocorp = 0
    stopped = None
    for i, s in enumerate(targets, 1):
        base = {'code': s['code'], 'name': s['name'], 'market': s['market'], 'marcap': s['marcap'],
                'close': s['close'], 'universeAsOf': uni['asOfDate'], 'fetchedAt': datetime.now()}
        corp = code_to_corp.get(s['code'])
        if not corp:
            doc = {**base, 'status': 'noCorp', 'fin': None}
            n_nocorp += 1
            print(f"  {s['name']}({s['code']}): DART corp_code 매핑 없음")
        else:
            doc = None
            for attempt in range(1, scr.FIN_RETRIES + 1):
                try:
                    doc = {**base, 'status': 'ok', 'corpCode': corp['corp_code'],
                           'fin': fetch_fin(dart, corp['corp_code'], today)}
                    break
                except DartStop as e:
                    stopped = str(e)
                    break
                except (requests.RequestException, ValueError) as e:
                    if attempt == scr.FIN_RETRIES:
                        doc = {**base, 'status': 'error', 'error': str(e)[:200], 'fin': None}
                        n_fail += 1
                        print(f"  {s['name']}({s['code']}): 조회 실패({attempt}회) — {e}")
                    else:
                        time.sleep(2 * attempt)
            if stopped:
                print(f"\n[중단] {s['name']}({s['code']}) 앞에서 멈춤 — {stopped}")
                break
            if doc['status'] == 'ok':
                n_ok += 1
        if not args.dry_run:
            col.replace_one({'_id': s['code']}, {'_id': s['code'], **doc}, upsert=True)
        if i % 20 == 0 or i == len(targets):
            el = time.time() - t0
            print(f'  {i}/{len(targets)} 완료, HTTP {dart.calls}회 (종목당 {dart.calls / i:.1f}회), {el / 60:.1f}분 경과, '
                  f'남은 예상 {el / i * (len(targets) - i) / 60:.0f}분', flush=True)
    print(f'\n이번 실행: 성공 {n_ok}, 매핑없음 {n_nocorp}, 실패 {n_fail}, HTTP {dart.calls}회, {(time.time() - t0) / 60:.1f}분'
          + (' (dry-run: 저장 안 함)' if args.dry_run else ''))
    print_status(col, uni)
    return 3 if stopped else 0


def print_status(col, uni):
    codes = [s['code'] for s in uni['stocks']]
    docs = {d['_id']: d['status'] for d in col.find({'_id': {'$in': codes}}, {'status': 1})}
    print(f"\n[현황] 대상 {len(codes)}종목 (기준일 {uni['asOfDate']})")
    for p in range(1, PARTS + 1):
        sl = [s['code'] for s in part_slice(uni['stocks'], p)]
        cnt = {}
        for c in sl:
            st = docs.get(c, '미수집')
            cnt[st] = cnt.get(st, 0) + 1
        print(f'  {p}일차 {len(sl)}종목: {cnt}')


# ── 4) 웹앱 "실적 스크리닝" 탭용 요약 문서 ─────────────────────────────────────────
# stock_fin 원본(종목당 약 2.5KB)을 그대로 내려주면 1,175종목 약 3MB라, 화면에 필요한 기간별 값만 배열로 압축해
# stock_fin_summary(_id='latest') 문서 하나로 만든다. 지표(최근 분기·4분기 합·연간, YoY, 테마별 합계)는 필터와 같이
# 바뀌어야 하므로 프론트엔드(EarningsScreeningView.jsx)가 이 배열에서 계산한다.
SUMMARY_COLLECTION = 'stock_fin_summary'
HIST_COLS = ['period', 'revenue', 'revenuePrev', 'opIncome', 'opIncomePrev', 'netIncome', 'netIncomePrev', 'equity', 'roe']


def build_summary(args):
    import rs랭킹
    uni = load_universe()
    col = get_collection()
    db = col.database
    cat_map = rs랭킹.merge_category_maps(rs랭킹.fetch_category_cache_map(db), rs랭킹.fetch_global_category_map())
    docs = {d['_id']: d for d in col.find({'status': 'ok'})}
    stocks, no_cat, fetched = [], [], []
    for s in uni['stocks']:
        d = docs.get(s['code'])
        if not d:
            continue
        hist = (d.get('fin') or {}).get('hist') or {}
        cat = cat_map.get(s['name']) or {}
        if not cat.get('카테고리'):
            no_cat.append(s['name'])
        row = {'c': s['code'], 'n': s['name'], 'mk': s['market'], 'cap': s['marcap'], 'cat': cat.get('카테고리') or '기타',
               'q': [[p.get(k) for k in HIST_COLS] for p in hist.get('quarter', [])],
               'a': [[p.get(k) for k in HIST_COLS] for p in hist.get('annual', [])]}
        stocks.append(row)
        fetched.append(d['fetchedAt'])
    doc = {'_id': 'latest', 'universeAsOf': uni['asOfDate'], 'condition': uni['condition'],
           'universeCount': len(uni['stocks']), 'count': len(stocks), 'histCols': HIST_COLS,
           'fetchedFrom': min(fetched).strftime('%Y-%m-%d') if fetched else None,
           'fetchedTo': max(fetched).strftime('%Y-%m-%d') if fetched else None,
           'builtAt': datetime.now().isoformat(timespec='seconds'), 'stocks': stocks}
    size = len(json.dumps(doc, ensure_ascii=False, default=str).encode('utf-8'))
    print(f"요약 {len(stocks)}/{len(uni['stocks'])}종목, JSON 약 {size / 1024:.0f}KB, 카테고리 없음 {len(no_cat)}개 {no_cat[:10]}")
    if no_cat:
        print('  → 카테고리 없는 종목은 "기타"로 들어감. DATA_PIPELINE.md 카테고리 규칙대로 분류해 rs_category_cache에 넣고 다시 실행.')
    if args.dry_run:
        print('(dry-run: 저장 안 함)')
        return
    db[SUMMARY_COLLECTION].replace_one({'_id': 'latest'}, doc, upsert=True)
    print(f'{SUMMARY_COLLECTION}/latest 저장 완료')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build-universe', action='store_true')
    ap.add_argument('--summary', action='store_true', help='웹앱 실적 스크리닝 탭용 stock_fin_summary 문서 생성')
    ap.add_argument('--part', type=int, choices=range(1, PARTS + 1))
    ap.add_argument('--status', action='store_true')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--max-calls', type=int, default=DEFAULT_MAX_CALLS)
    ap.add_argument('--refetch', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if args.build_universe:
        build_universe()
    elif args.summary:
        build_summary(args)
    elif args.status:
        print_status(get_collection(), load_universe())
    elif args.part:
        sys.exit(collect(args))
    else:
        ap.error('--build-universe, --part 1|2, --summary, --status 중 하나를 지정하세요.')


if __name__ == '__main__':
    main()
