"""
PER·PBR 밴드 — 최근 4개 사업연도의 PER·PBR 범위와 현재 값 비교 (2026-12-19 도입, 사용자 요청 —
"실적스크리닝 옆 탭에 PER,PBR 탭, 인스타그램(주식은밥입니다)의 과거 4년 PER·PBR 비교와 같은 방식으로")

사용법:
  python PER밴드.py --collect        # 1) DART 수집(아직 안 받은 종목만) → stock_valuation 컬렉션
  python PER밴드.py --summary        # 2) KRX 스냅샷 시가총액으로 밴드 계산 → stock_valuation_summary/latest
  python PER밴드.py --weekly         # 주 1회: --collect 후 --summary (분기보고서 시즌이 지났으면 --refetch 같이)
  python PER밴드.py --status
  옵션: --limit N  --max-calls N(기본 9500)  --refetch  --dry-run

대상: 전종목실적_universe.json(실적 스크리닝 탭과 같은 종목 — 코스피·코스닥, 시총 1,000억↑, 종가 1,000원↑,
  최근 2거래일 연속 거래량 0 제외, 우선주·스팩·ETF·ETN·리츠 제외).

계산 기준 = "시가총액 기준"(사용자 결정 2026-12-19). 주당 가격÷EPS 대신 시가총액÷순이익으로 계산해 액면분할·
무상증자·감자에 영향받지 않는다. 자사주도 시가총액에 들어가므로 자사주가 많은 회사는 주당 기준보다 조금 높게 나온다.
  - 기준 연도 A = 가장 최근 사업보고서 연도, 밴드 연도 = A-3 ~ A (4개년)
  - 그해 PER 저점·고점 = 그해 일별 시가총액 최저·최고 ÷ 그해 지배주주 순이익 (적자면 없음)
  - 그해 PBR 저점·고점 = 그해 일별 시가총액 최저·최고 ÷ 그해 말 지배주주 자본
  - 현재 PER = 최신 시가총액 ÷ 최근 4개 분기 지배주주 순이익(A년 연간 + 올해 누적 − 작년 같은 기간 누적)
  - 현재 PBR = 최신 시가총액 ÷ 최신 분기말 지배주주 자본
  - 위치(%) = (현재 − 4년 최저) ÷ (4년 최고 − 4년 최저) × 100  (0 미만 = 4년 최저보다 쌈, 100 초과 = 최고보다 비쌈)
DART 계정: account_id(ifrs-full_ProfitLossAttributableToOwnersOfParent / EquityAttributableToOwnersOfParent) 우선,
  없으면 계정명(종목스크리닝.py 후보), 지배 귀속 줄이 없으면 전체 순이익·자본총계(별도재무제표 회사 등).
시가총액: 주식자동매매 KRX 일별시세 스냅샷(/종목서칭이 매주 갱신)의 marketcap.
"""

import argparse
import json
import os
import pickle
import sys
import time
from datetime import date, datetime

import requests

import 종목스크리닝 as scr
import 전종목실적 as allfin  # Dart 래퍼, 대상 목록, CORP_OVERRIDES 재사용

COLLECTION = 'stock_valuation'
SUMMARY_COLLECTION = 'stock_valuation_summary'
BAND_YEARS = 4
ANNUAL = '11011'
QUARTERS = (('11014', '3Q'), ('11012', '2Q'), ('11013', '1Q'))
IS_DIVS = ('IS', 'CIS')

NI_IDS = ['ifrs-full_ProfitLossAttributableToOwnersOfParent']
NI_TOTAL_IDS = ['ifrs-full_ProfitLoss']
EQ_IDS = ['ifrs-full_EquityAttributableToOwnersOfParent']
EQ_TOTAL_IDS = ['ifrs-full_Equity']


# ── 계정 추출 ──────────────────────────────────────────────────────────────────
def _pick(items, sj_divs, ids=(), names=()):
    for sj in sj_divs:
        for it in items:
            if it.get('sj_div') != sj:
                continue
            if (it.get('account_id') in ids or it.get('account_nm') in names) and scr._num(it.get('thstrm_amount')) is not None:
                return it
    return None


def ni_row(items):
    """(행, 지배여부). 지배주주 귀속 순이익 → 없으면 전체 순이익."""
    it = _pick(items, IS_DIVS, NI_IDS, scr.NET_INCOME_FALLBACK)
    if it:
        return it, True
    return _pick(items, IS_DIVS, NI_TOTAL_IDS, scr.NET_INCOME_NAMES), False


def eq_row(items):
    it = _pick(items, ('BS',), EQ_IDS, scr.PARENT_EQUITY_NAMES)
    if it:
        return it, True
    return _pick(items, ('BS',), EQ_TOTAL_IDS, ['자본총계']), False


def val(it, *fields):
    if not it:
        return None
    for f in fields:
        v = scr._num(it.get(f))
        if v is not None:
            return v
    return None


# ── DART 수집 ──────────────────────────────────────────────────────────────────
def fetch_valuation(dart, corp_code, today):
    get = dart.fetcher(corp_code)
    years, notes = {}, []

    def take_annual(y):
        items, div = get(y, ANNUAL)
        if not items:
            return None
        ni, ni_parent = ni_row(items)
        eq, eq_parent = eq_row(items)
        for yy, field, own in ((y, 'thstrm_amount', True), (y - 1, 'frmtrm_amount', False)):
            cur = years.setdefault(str(yy), {})
            for key, row in (('ni', ni), ('eq', eq)):
                v = val(row, field)
                # 그해 자기 보고서 값(당기)을 우선, 다음 해 보고서의 전기 값은 빈칸만 채운다
                if v is not None and (own or cur.get(key) is None):
                    cur[key] = v
            cur.setdefault('fsDiv', div)
        if not (ni_parent and eq_parent):
            notes.append(f'{y} 지배귀속 없음→전체')
        return div

    # 1) 가장 최근 사업보고서 연도 A
    A = None
    for y in (today.year - 1, today.year - 2):
        if take_annual(y):
            A = y
            break
    if A is None:
        return {'baseYear': None, 'years': {}, 'ttm': None, 'notes': ['사업보고서 없음']}
    # 2) A-2 보고서(A-2, A-3) — 없으면 A-1·A-3 보고서로 빈칸 채우기
    if not take_annual(A - 2):
        take_annual(A - 1)
        take_annual(A - 3)
    band = [str(y) for y in range(A - BAND_YEARS + 1, A + 1)]
    years = {y: years[y] for y in band if y in years}

    # 3) 최근 4개 분기 순이익 — A+1년(없으면 끝) 분기보고서
    ttm = {'period': f'{A} 연간', 'ni': years.get(str(A), {}).get('ni'), 'eq': years.get(str(A), {}).get('eq')}
    q_year = A + 1
    if q_year <= today.year:
        for code, label in QUARTERS:
            items, div = get(q_year, code)
            if not items:
                continue
            ni, _ = ni_row(items)
            eq, _ = eq_row(items)
            # 3Q·반기는 thstrm_add_amount(누적), 1Q는 add가 비어 있는 회사가 있어 thstrm_amount로 폴백
            ytd = val(ni, 'thstrm_add_amount') if label != '1Q' else val(ni, 'thstrm_add_amount', 'thstrm_amount')
            ytd_prev = val(ni, 'frmtrm_add_amount') if label != '1Q' else val(ni, 'frmtrm_add_amount', 'frmtrm_q_amount', 'frmtrm_amount')
            fy = years.get(str(A), {}).get('ni')
            q_eq = val(eq, 'thstrm_amount')
            if q_eq is not None:
                ttm['eq'] = q_eq
            if ytd is not None and ytd_prev is not None and fy is not None:
                ttm.update(period=f'{q_year} {label}', ni=fy + ytd - ytd_prev, ytd=ytd, ytdPrev=ytd_prev)
            else:
                ttm['period'] = f'{A} 연간 ({q_year} {label} 누적 없음)'
            break
    return {'baseYear': A, 'years': years, 'ttm': ttm, 'notes': notes}


def get_collection(name=COLLECTION):
    return allfin.get_collection().database[name]


def collect(args):
    uni = allfin.load_universe()
    targets = uni['stocks']
    col = get_collection()
    if not args.refetch:
        done = {d['_id'] for d in col.find({'status': 'ok'}, {'_id': 1})}
        targets = [s for s in targets if s['code'] not in done]
    if args.limit:
        targets = targets[:args.limit]
    print(f'[수집] 대상 {len(targets)}종목, 호출 상한 {args.max_calls}회', flush=True)
    if not targets:
        return 0
    code_to_corp = scr.load_code_to_corp()
    for code, corp_code in allfin.CORP_OVERRIDES.items():
        code_to_corp.setdefault(code, {'corp_code': corp_code, 'stock_code': code})

    dart, today, t0 = allfin.Dart(args.max_calls), date.today(), time.time()
    n_ok = n_fail = n_nocorp = 0
    stopped = None
    for i, s in enumerate(targets, 1):
        base = {'code': s['code'], 'name': s['name'], 'fetchedAt': datetime.now()}
        corp = code_to_corp.get(s['code'])
        if not corp:
            doc, n_nocorp = {**base, 'status': 'noCorp'}, n_nocorp + 1
            print(f"  {s['name']}({s['code']}): DART corp_code 매핑 없음")
        else:
            doc = None
            for attempt in range(1, scr.FIN_RETRIES + 1):
                try:
                    doc = {**base, 'status': 'ok', 'corpCode': corp['corp_code'],
                           **fetch_valuation(dart, corp['corp_code'], today)}
                    break
                except allfin.DartStop as e:
                    stopped = str(e)
                    break
                except (requests.RequestException, ValueError) as e:
                    if attempt == scr.FIN_RETRIES:
                        doc, n_fail = {**base, 'status': 'error', 'error': str(e)[:200]}, n_fail + 1
                        print(f"  {s['name']}({s['code']}): 조회 실패 — {e}")
                    else:
                        time.sleep(2 * attempt)
            if stopped:
                print(f"\n[중단] {s['name']}({s['code']}) 앞에서 멈춤 — {stopped}")
                break
            n_ok += doc['status'] == 'ok'
        if not args.dry_run:
            col.replace_one({'_id': s['code']}, {'_id': s['code'], **doc}, upsert=True)
        elif i <= 5:
            print(json.dumps(doc, ensure_ascii=False, default=str)[:600])
        if i % 50 == 0 or i == len(targets):
            el = time.time() - t0
            print(f'  {i}/{len(targets)}, HTTP {dart.calls}회 (종목당 {dart.calls / i:.1f}), {el / 60:.1f}분, '
                  f'남은 예상 {el / i * (len(targets) - i) / 60:.0f}분', flush=True)
    print(f'이번 실행: 성공 {n_ok}, 매핑없음 {n_nocorp}, 실패 {n_fail}, HTTP {dart.calls}회'
          + (' (dry-run)' if args.dry_run else ''))
    return 3 if stopped else 0


# ── 요약(밴드 계산) ─────────────────────────────────────────────────────────────
def load_marketcaps(years):
    """{연도: DataFrame(일자 × 종목코드) 시가총액(원)}, 최신일, 최신 시가총액 Series."""
    import pandas as pd
    with open(allfin.SNAPSHOT_PATH, 'rb') as f:
        snap = pickle.load(f)
    days = sorted(k for k, v in snap.items() if not v.empty and v['marketcap'].sum() > 0)
    out = {}
    for y in years:
        ds = [d for d in days if d[:4] == str(y)]
        if ds:
            out[str(y)] = pd.DataFrame({d: snap[d]['marketcap'] for d in ds}).T
    last = days[-1]
    return out, f'{last[:4]}-{last[4:6]}-{last[6:]}', snap[last]['marketcap']


def _r(v, nd=1):
    return None if v is None else round(v, nd)


def position(cur, lo, hi):
    if cur is None or lo is None or hi is None or hi <= lo:
        return None
    return round((cur - lo) / (hi - lo) * 100)


def build_summary(args):
    import rs랭킹
    uni = allfin.load_universe()
    col = get_collection()
    db = col.database
    cat_map = rs랭킹.merge_category_maps(rs랭킹.fetch_category_cache_map(db), rs랭킹.fetch_global_category_map())
    docs = {d['_id']: d for d in col.find({'status': 'ok'})}
    all_years = sorted({int(y) for d in docs.values() for y in (d.get('years') or {})})
    caps, cap_date, cap_now = load_marketcaps(all_years)
    print(f'시가총액 기준일 {cap_date}, 연도 {all_years}')

    stocks, fetched, base_years = [], [], {}
    for s in uni['stocks']:
        d = docs.get(s['code'])
        if not d or not d.get('baseYear'):
            continue
        code = s['code']
        mc = cap_now.get(code)
        mc = float(mc) if mc is not None and mc > 0 else s['marcap'] * 1e8
        rows = []
        for y, v in sorted(d['years'].items()):
            frame = caps.get(y)
            if frame is None or code not in frame.columns:
                continue
            ser = frame[code]
            ser = ser[ser > 0]
            if ser.empty:
                continue
            lo, hi = float(ser.min()), float(ser.max())
            ni, eq = v.get('ni'), v.get('eq')
            per_ok, pbr_ok = ni is not None and ni > 0, eq is not None and eq > 0
            rows.append([int(y),
                         _r(lo / ni) if per_ok else None, _r(hi / ni) if per_ok else None,
                         _r(lo / eq, 2) if pbr_ok else None, _r(hi / eq, 2) if pbr_ok else None,
                         round(ni / 1e8) if ni is not None else None])
        ttm = d.get('ttm') or {}
        ni, eq = ttm.get('ni'), ttm.get('eq')
        per = _r(mc / ni) if ni and ni > 0 else None
        pbr = _r(mc / eq, 2) if eq and eq > 0 else None
        per_lows, per_highs = [r[1] for r in rows if r[1] is not None], [r[2] for r in rows if r[2] is not None]
        pbr_lows, pbr_highs = [r[3] for r in rows if r[3] is not None], [r[4] for r in rows if r[4] is not None]
        per_lo, per_hi = (min(per_lows), max(per_highs)) if len(per_lows) >= 2 else (None, None)
        pbr_lo, pbr_hi = (min(pbr_lows), max(pbr_highs)) if len(pbr_lows) >= 2 else (None, None)
        cat = (cat_map.get(s['name']) or {}).get('카테고리') or '기타'
        stocks.append({
            'c': code, 'n': s['name'], 'mk': s['market'], 'cap': round(mc / 1e8), 'cat': cat,
            'per': per, 'pbr': pbr, 'perLo': per_lo, 'perHi': per_hi, 'pbrLo': pbr_lo, 'pbrHi': pbr_hi,
            'perPos': position(per, per_lo, per_hi), 'pbrPos': position(pbr, pbr_lo, pbr_hi),
            'ni': round(ni / 1e8) if ni is not None else None, 'eq': round(eq / 1e8) if eq is not None else None,
            'p': ttm.get('period'), 'y': rows})
        fetched.append(d['fetchedAt'])
        base_years[d['baseYear']] = base_years.get(d['baseYear'], 0) + 1
    main_base = max(base_years, key=base_years.get) if base_years else None
    doc = {'_id': 'latest', 'universeAsOf': uni['asOfDate'], 'condition': uni['condition'],
           'universeCount': len(uni['stocks']), 'count': len(stocks), 'capDate': cap_date,
           'bandYears': [main_base - BAND_YEARS + 1, main_base] if main_base else None,
           'yCols': ['year', 'perLo', 'perHi', 'pbrLo', 'pbrHi', 'ni'],
           'fetchedFrom': min(fetched).strftime('%Y-%m-%d') if fetched else None,
           'fetchedTo': max(fetched).strftime('%Y-%m-%d') if fetched else None,
           'builtAt': datetime.now().isoformat(timespec='seconds'), 'stocks': stocks}
    size = len(json.dumps(doc, ensure_ascii=False, default=str).encode('utf-8'))
    n_per = sum(1 for x in stocks if x['perPos'] is not None)
    n_pbr = sum(1 for x in stocks if x['pbrPos'] is not None)
    print(f"요약 {len(stocks)}/{len(uni['stocks'])}종목, 약 {size / 1024:.0f}KB, 기준연도 분포 {base_years}, "
          f"PER 위치 {n_per}개 · PBR 위치 {n_pbr}개")
    if args.dry_run:
        for x in stocks[:3]:
            print(json.dumps(x, ensure_ascii=False))
        print('(dry-run: 저장 안 함)')
        return
    db[SUMMARY_COLLECTION].replace_one({'_id': 'latest'}, doc, upsert=True)
    print(f'{SUMMARY_COLLECTION}/latest 저장 완료')


def print_status():
    uni = allfin.load_universe()
    col = get_collection()
    codes = [s['code'] for s in uni['stocks']]
    cnt = {}
    for d in col.find({'_id': {'$in': codes}}, {'status': 1}):
        cnt[d['status']] = cnt.get(d['status'], 0) + 1
    cnt['미수집'] = len(codes) - sum(cnt.values())
    print(f"대상 {len(codes)}종목: {cnt}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--collect', action='store_true')
    ap.add_argument('--summary', action='store_true')
    ap.add_argument('--weekly', action='store_true')
    ap.add_argument('--status', action='store_true')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--max-calls', type=int, default=allfin.DEFAULT_MAX_CALLS)
    ap.add_argument('--refetch', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if args.status:
        print_status()
    elif args.collect:
        sys.exit(collect(args))
    elif args.summary:
        build_summary(args)
    elif args.weekly:
        rc = collect(args)
        build_summary(args)
        sys.exit(rc)
    else:
        ap.error('--collect, --summary, --weekly, --status 중 하나를 지정하세요.')


if __name__ == '__main__':
    main()
