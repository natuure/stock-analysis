"""
망각 인스타그램 캐러셀 제작기. 일별 산출물을 읽기 전용으로 소비한다.

  python 인스타그램망각.py 2026-11-09            # dry-run: 미리보기 패키지 생성(기본)
  python 인스타그램망각.py 2026-11-09 --publish  # 운영 설정이 켜진 계정만 업로드 대기로 표시
  python 인스타그램망각.py 2026-11-09 --mark-published today  # 게시 확인 후 상태 기록
  python 인스타그램망각.py 2026-11-14 --weekly   # 토요일 날짜: 그 주(월~금) weekly 카드 → 망각/2026-11-14/weekly/

순위 집계 기준과 추적 시세 기준을 분리한다.
  순위: 분석결과/뉴스데이터_*.json rate (stock_data와 동일, KIS UN 종가 / 전일 KRX 종가)
  추적: KIS J(KRX 정규장). FID_ORG_ADJ_PRC '1'=실제 종가, '0'=수정종가
"""

import argparse
import base64
import html
import io
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(ROOT, 'instagram_manggak.json')
with open(CONFIG_PATH, encoding='utf-8') as _f:
    OUTPUT_ROOT = json.load(_f)['output_dir']
STATE_PATH = os.path.join(OUTPUT_ROOT, 'state.json')
ANALYSIS_DIR = os.path.join(ROOT, '분석결과')

WIDTH, HEIGHT = 1080, 1350
TOP_N = 20
PER_SLIDE = 5
MINUS = '−'
DAYS_KO = ['월', '화', '수', '목', '금', '토', '일']
POSTS = {'today': None, 'm3': 3, 'm6': 6}
READY, REVIEW = 'ready', 'review_required'
STOCK_LEVEL_ISSUE = re.compile(r'\([0-9A-Z]{6}\) (거래정지|상장폐지|오늘 시세 없음|기준일 시세 없음)')
FLAT_EPSILON = 0.005

RANK_SCOPE_REAL = 'KOSPI·KOSDAQ 보통주·우선주, 스팩·ETF 제외, KRX+NXT 거래대금 300억원 이상'
RANK_SCOPE_WEEKLY = 'KOSPI·KOSDAQ 보통주·우선주, 스팩·ETF 제외, KRX+NXT 주간 거래대금 {amount}억원 이상'
WEEKLY_THEMES = 6
MATERIAL_MAX = 50
RANK_SCOPE_BACKFILL ='KRX 단독 근사 거래대금 300억원 이상, 현재 상장 종목으로 사후 재구성'
PRICE_BASIS = 'KRX 정규장 종가 · 누적은 수정종가(분할·병합 반영, 현금배당 제외)'
NEWS_UNVERIFIED = '관련 뉴스 미확인'

SOURCE_NAMES = {
    'yna.co.kr': '연합뉴스', 'yonhapnewstv.co.kr': '연합뉴스TV', 'hankyung.com': '한국경제',
    'mk.co.kr': '매일경제', 'edaily.co.kr': '이데일리', 'mt.co.kr': '머니투데이',
    'sedaily.com': '서울경제', 'fnnews.com': '파이낸셜뉴스', 'asiae.co.kr': '아시아경제',
    'heraldcorp.com': '헤럴드경제', 'newsis.com': '뉴시스', 'news1.kr': '뉴스1',
    'chosun.com': '조선일보', 'joongang.co.kr': '중앙일보', 'donga.com': '동아일보',
    'etnews.com': '전자신문', 'dt.co.kr': '디지털타임스', 'thebell.co.kr': '더벨',
    'newspim.com': '뉴스핌', 'ajunews.com': '아주경제', 'bizwatch.co.kr': '비즈워치',
    'infostockdaily.co.kr': '인포스탁데일리', 'sbsbiz.co.kr': 'SBS Biz', 'wowtv.co.kr': '한국경제TV',
}


# ── 날짜 ────────────────────────────────────────────────────────────────────

def subtract_months(date_str, months):
    """달력 기준 N개월 전. 해당 월에 같은 일자가 없으면 월말."""
    d = datetime.strptime(date_str, '%Y-%m-%d')
    month_index = d.year * 12 + (d.month - 1) - months
    year, month = month_index // 12, month_index % 12 + 1
    next_first = datetime(year + (month == 12), month % 12 + 1, 1)
    last_day = (next_first - timedelta(days=1)).day
    return f'{year:04d}-{month:02d}-{min(d.day, last_day):02d}'


def resolve_base_date(date_str, months, trading_days):
    """목표일 또는 그 이전 가장 가까운 거래일을 B로 반환한다."""
    target = subtract_months(date_str, months)
    candidates = [d for d in trading_days if d <= target]
    return target, (max(candidates) if candidates else None)


def fmt_date(date_str):
    d = datetime.strptime(date_str, '%Y-%m-%d')
    return f'{d.year}.{d.month:02d}.{d.day:02d}({DAYS_KO[d.weekday()]})'


def fmt_date_short(date_str):
    d = datetime.strptime(date_str, '%Y-%m-%d')
    return f'{d.month}월 {d.day}일'


# ── 계산 ────────────────────────────────────────────────────────────────────

def period_return(close_b, close_d):
    return (close_d / close_b - 1) * 100


def official_change(close, change):
    """KRX 공식 전일 대비값으로 등락률 계산(기준가 = 종가 - 대비)."""
    base = close - change
    return change, (change / base * 100 if base else None)


def vs_index(stock_return, index_return):
    return stock_return - index_return


def direction(value):
    if value is None:
        return 'none'
    if abs(value) < FLAT_EPSILON:
        return 'flat'
    return 'up' if value > 0 else 'down'


def summarize(rows):
    returns = [r['period_return'] for r in rows if r['period_return'] is not None]
    compared = [r for r in rows if r['vs_index'] is not None]
    dirs = [direction(v) for v in returns]
    return {
        'up': dirs.count('up'),
        'flat': dirs.count('flat'),
        'down': dirs.count('down'),
        'excluded': len(rows) - len(returns),
        'median': statistics.median(returns) if returns else None,
        'beat_index': sum(1 for r in compared if r['vs_index'] > 0),
        'comparable': len(compared),
    }


# ── 표기 ────────────────────────────────────────────────────────────────────

def fmt_signed(value, digits=2):
    if value is None:
        return '—'
    rounded = round(value, digits)
    if rounded == 0:
        return f'{0:.{digits}f}'
    sign = '+' if rounded > 0 else MINUS
    return f'{sign}{abs(rounded):,.{digits}f}'


def fmt_pct(value):
    return '—' if value is None else f'{fmt_signed(value)}%'


def fmt_pp(value):
    return '—' if value is None else f'{fmt_signed(value)}%p'


def fmt_won(value):
    return '—' if value is None else f'{round(value):,}원'


def fmt_signed_won(value):
    return '—' if value is None else f'{fmt_signed(value, 0)}원'


def fmt_eok(million):
    return '—' if million is None else f'{round(million / 100):,}억원'


def fmt_index(value):
    return f'{value:,.2f}'


def tone(value):
    return {'up': 'up', 'down': 'down'}.get(direction(value), 'flat')


# ── 뉴스 문구 ────────────────────────────────────────────────────────────────

NO_MATERIAL = re.compile(r'(뚜렷한|별도|개별)\s*(개별\s*)?재료는?\s*(확인되지|없)|재료는 확인되지')
LEAD_NOTE = re.compile(r'^이날\s+별도\s+공시는\s+확인되지\s+않았지만\s*')
CLAUSE_STOP = re.compile(r'[+\-−]\d+(\.\d+)?%|상한가|장중|통합\s*[+\-−]|정규장|NXT|마감|유의|과열')
INLINE_TAIL = re.compile(r'\s*(장중|정규장|통합\s*[+\-−]|NXT|[+\-−]\d+(\.\d+)?%|\d+(\.\d+)?%\s*(급등|상승|올랐)).*$')
PAST_TAIL = re.compile(r'\s*(에|으로|로)?\s*(힘입어\s*)?(동반\s*)?(급등|강세|상승|올랐|매수세가 유입)[^ ]*\s*(를 보였다|보였다)?\.?$')
DANGLING = re.compile(r'(과|와|연속|에 이어|속에서도)$')
CONNECTIVE_AT = re.compile(r'(되며|맞물리며|꼽히며|이어지며|몰리며|커지며|더해지며|본격화하며)(?=\s)')
SOURCE_FRAGMENT = re.compile(r'(소식|기대감?)에\s+\S+(\s\S+)?(으로|로)$')
ENDINGS = [
    (r'기대가? 부각되며$', '기대 부각'), (r'부각되며$', '부각'), (r'부각되고$', '부각'),
    (r'맞물리며$', '맞물림'), (r'맞물려$', '맞물림'), (r'꼽히며$', '꼽힘'), (r'더해지며$', '더해짐'),
    (r'더해져$', '더해짐'), (r'이어지며$', '이어짐'), (r'몰리며$', '몰림'), (r'커지고$', '커짐'),
    (r'커지며$', '커짐'), (r'확인되며$', '확인'), (r'본격화하며$', '본격화'), (r'되며$', '됨'),
    (r'기대로$', '기대'), (r'매수에$', '매수'), (r'\)에$', ')'),
]


def clean_reason(text):
    '''상승원인에서 수치 꼬리와 전망성 문구를 덜어 카드용 재료 한 줄을 만든다.'''
    if not text or NO_MATERIAL.search(text):
        return None
    first = re.split(r'(?<=다)\.\s*', text.strip())[0].rstrip('.')
    first = LEAD_NOTE.sub('', first)
    kept = []
    for clause in re.split(r',\s*', first):
        if kept and CLAUSE_STOP.search(clause):
            break
        kept.append(clause)
    line = INLINE_TAIL.sub('', ', '.join(kept)).strip().rstrip(',')
    line = re.sub(r'\s*\([^)]*[+\-−]\d[^)]*%[^)]*\)', '', line)
    line = re.sub(r'\s*상한가.*$', '', line)
    line = PAST_TAIL.sub('', line).strip()
    if DANGLING.search(line):
        hits = list(CONNECTIVE_AT.finditer(line))
        line = line[:hits[-1].end()] if hits else DANGLING.sub('', line).strip()
    line = shorten_line(SOURCE_FRAGMENT.sub(r'\1', line))
    for pattern, repl in ENDINGS:
        replaced = re.sub(pattern, repl, line)
        if replaced != line:
            return replaced
    return line or None


PAST_RATE = re.compile(r'\s*[+\-−]?\d+(\.\d+)?%(?=\s*(급등|상승|올랐))')
PAST_INTRADAY = re.compile(r'\s*장중\s.*$')
PAST_ENDINGS = [
    (r'상한가를 기록했다$', '상한가'), (r'급등했다$', '급등'), (r'올랐다$', '상승'), (r'상승했다$', '상승'),
    (r'강세를 보였다$', '강세'), (r'유입됐다$', '유입'), (r'경신했다$', '경신'), (r'마감했다$', '마감'),
    (r'발표했고$', '발표'),
]
NEWS_LINE_MAX = 64  # 카드에서 뉴스 문구가 2줄 안에 드는 길이
NEWS_LINE_MIN = 20
NEWS_CUTS = [
    (r'이어지는 가운데', '이어짐'), (r'한 가운데', ''), (r'된 가운데', ''), (r'된 데다', ''),
    (r'겹치며', '겹침'), (r'더해지며', '더해짐'), (r'맞물리며', '맞물림'), (r'부각되며', '부각'),
]


def shorten_line(line):
    '''길면 첫 쉼표, 연결 표현, 단어 경계 순으로 줄인다.'''
    if len(line) > NEWS_LINE_MAX and ',' in line:
        line = line.split(',')[0]
    if len(line) <= NEWS_LINE_MAX:
        return line
    cuts = [line[:m.start()] + repl for pattern, repl in NEWS_CUTS for m in re.finditer(pattern, line)]
    fits = [c for c in cuts if NEWS_LINE_MIN <= len(c) <= NEWS_LINE_MAX]
    return max(fits, key=len) if fits else line[:NEWS_LINE_MAX - 1].rsplit(' ', 1)[0] + '…'


def past_reason(text):
    '''과거 편 '그때 뉴스': 당시 상승 이유를 끝까지 살리고 수치만 덜어 낸다.'''
    if not text or NO_MATERIAL.search(text):
        return None
    line = re.split(r'(?<=다)\.\s*', text.strip())[0].rstrip('.')
    line = PAST_RATE.sub('', line)
    if PAST_INTRADAY.search(line):
        line = PAST_INTRADAY.sub(' 상승', line)
    line = shorten_line(line)
    for pattern, repl in PAST_ENDINGS:
        line = re.sub(pattern, repl, line)
    return line.strip() or None


def _strip_html(text):
    return html.unescape(re.sub(r'<[^>]+>', '', text or ''))


def find_evidence(name, articles):
    """기존 뉴스 매칭에서 종목명이 실제 언급된 기사만 근거로 쓴다(제목 언급 우선)."""
    in_title = [a for a in articles if name in _strip_html(a.get('title'))]
    in_desc = [a for a in articles if name in _strip_html(a.get('description'))]
    return in_title or in_desc


def classify_evidence(line, evidence):
    '''정리된 재료 문구와 공개 시각으로 표기를 정한다. 마감 전 근거가 없으면 원인처럼 쓰지 않는다.'''
    timings = {e['timing'] for e in evidence}
    if '장 마감 전 공개' not in timings:
        return '마감 후 보도' if '장 마감 후 공개' in timings else '공개 시각 미확인'
    blob = ' '.join(e['title'] + e['description'] for e in evidence)
    if '공시' in (line or '') and re.search(r'공시|단일판매|공급계약', blob):
        return '공시'
    return '기대감' if re.search(r'기대|부각|수혜|전망', line or '') else '보도'


def source_name(url):
    host = urlparse(url or '').netloc.lower().removeprefix('www.')
    for domain, label in SOURCE_NAMES.items():
        if host == domain or host.endswith('.' + domain):
            return label
    return host or None


def timing_label(pub_iso, date_str):
    if not pub_iso:
        return '공개 시각 미확인'
    close = f'{date_str}T15:30'
    return '장 마감 전 공개' if pub_iso[:16] <= close else '장 마감 후 공개'


# ── 입력 ────────────────────────────────────────────────────────────────────

def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def load_day(date_str):
    news_path = os.path.join(ANALYSIS_DIR, f"뉴스데이터_{date_str.replace('-', '')}.json")
    analysis_path = os.path.join(ANALYSIS_DIR, f'분석결과_{date_str}.json')
    day = {'date': date_str, 'news_path': news_path, 'analysis_path': analysis_path,
           'raw': None, 'analysis': None}
    if os.path.exists(news_path):
        day['raw'] = load_json(news_path)
    if os.path.exists(analysis_path):
        day['analysis'] = load_json(analysis_path).get('analysis')
    return day


class Sources:
    """시세·지수·시장 구분 조회. 프로젝트의 KIS 토큰과 Naver 지수 조회를 재사용한다."""

    def __init__(self):
        import 뉴스분석 as N
        from pymongo import MongoClient
        self.N = N
        self.client = MongoClient(N.MONGODB_URI)
        self.db = self.client.get_default_database()
        self.token = N.get_kis_token(self.db)
        self.markets = {}
        self.delisted = {}
        self.market_error = None
        self._load_markets()

    def close(self):
        self.client.close()

    def _load_markets(self):
        import FinanceDataReader as fdr
        try:
            listing = fdr.StockListing('KRX')
            for _, r in listing.iterrows():
                self.markets[str(r['Code'])] = str(r['Market'])
            removed = fdr.StockListing('KRX-DELISTING')
            for _, r in removed.iterrows():
                self.delisted[str(r['Symbol'])] = {
                    'market': str(r['Market']), 'date': str(r['DelistingDate'])[:10],
                    'reason': None if str(r['Reason']) == 'nan' else str(r['Reason']),
                }
        except Exception as e:
            self.market_error = repr(e)[:200]

    def market_of(self, code):
        raw = self.markets.get(code) or (self.delisted.get(code) or {}).get('market')
        if raw in ('KOSPI',):
            return 'KOSPI'
        if raw in ('KOSDAQ', 'KOSDAQ GLOBAL'):
            return 'KOSDAQ'
        return None

    def daily(self, code, mrkt, end, adj, lookback=14):
        import requests
        N = self.N
        d2 = datetime.strptime(end, '%Y-%m-%d')
        d1 = d2 - timedelta(days=lookback)
        for _ in range(3):
            r = requests.get(
                f'{N.KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice',
                headers={
                    'Content-Type': 'application/json; charset=UTF-8',
                    'authorization': f'Bearer {self.token}', 'appkey': N.KIS_APP_KEY,
                    'appsecret': N.KIS_APP_SECRET, 'tr_id': 'FHKST03010100', 'custtype': 'P',
                },
                params={
                    'FID_COND_MRKT_DIV_CODE': mrkt, 'FID_INPUT_ISCD': code,
                    'FID_INPUT_DATE_1': d1.strftime('%Y%m%d'), 'FID_INPUT_DATE_2': d2.strftime('%Y%m%d'),
                    'FID_PERIOD_DIV_CODE': 'D', 'FID_ORG_ADJ_PRC': adj,
                }, timeout=10,
            )
            data = r.json()
            time.sleep(0.13)
            if data.get('msg_cd') == 'EGW00201':
                time.sleep(1)
                continue
            if data.get('rt_cd') != '0':
                return {'rows': [], 'name': None, 'error': data.get('msg1')}
            rows = [x for x in (data.get('output2') or []) if x.get('stck_bsop_date')]
            rows.sort(key=lambda x: x['stck_bsop_date'])
            return {'rows': rows, 'name': (data.get('output1') or {}).get('hts_kor_isnm'), 'error': None}
        return {'rows': [], 'name': None, 'error': 'KIS 호출 제한'}

    def price_on(self, code, date_str):
        """date_str의 실제·수정 종가. 제공자가 돌려준 최종 거래일이 해당 날짜인지 검사한다."""
        want = date_str.replace('-', '')
        raw, adj = self.daily(code, 'J', date_str, '1'), self.daily(code, 'J', date_str, '0')
        raw_row = raw['rows'][-1] if raw['rows'] else None
        adj_row = adj['rows'][-1] if adj['rows'] else None
        if not raw_row or raw_row['stck_bsop_date'] != want:
            return {'ok': False, 'name': raw.get('name'), 'last_date': raw_row['stck_bsop_date'] if raw_row else None,
                    'error': raw.get('error')}
        adj_ok = bool(adj_row and adj_row['stck_bsop_date'] == want)
        return {
            'ok': True, 'name': raw.get('name'), 'last_date': want,
            'close': float(raw_row['stck_clpr']),
            'adj_close': float(adj_row['stck_clpr']) if adj_ok else None,
            'change': float(raw_row['prdy_vrss']) * (-1 if raw_row['prdy_vrss_sign'] in ('4', '5') and float(raw_row['prdy_vrss']) > 0 else 1),
            'volume': float(raw_row['acml_vol']),
            'trading_value_won': float(raw_row['acml_tr_pbmn']),
        }

    def consolidated_value(self, code, date_str):
        """오늘 편 거래대금: 순위와 같은 UN 기준(백만원). NXT 미거래 종목은 J로 대체."""
        want = date_str.replace('-', '')
        for mrkt, label in (('UN', 'KIS UN'), ('J', 'KIS J')):
            rows = self.daily(code, mrkt, date_str, '1')['rows']
            if rows and rows[-1]['stck_bsop_date'] == want:
                return float(rows[-1]['acml_tr_pbmn']) / 1_000_000, label
        return None, None

    def index_series(self, end, days=200):
        out = {}
        for key, ticker in (('kospi', 'KS11'), ('kosdaq', 'KQ11')):
            df = self.N.fetch_index_history(ticker, days=days, end=end)
            out[key] = {idx.strftime('%Y-%m-%d'): float(val) for idx, val in df['Close'].items()}
        return out

    def weekly_doc(self, week):
        return self.db['weekly_indices'].find_one({'_id': week}) or {}

    def weekly_value(self, code, start, end):
        """주간 거래대금(백만원): 주간분석과 같은 UN 일별 합계. NXT 미거래 종목은 J로 대체."""
        lo, hi = start.replace('-', ''), end.replace('-', '')
        for mrkt, label in (('UN', 'KIS UN 주간 합계'), ('J', 'KIS J 주간 합계')):
            rows = [r for r in self.daily(code, mrkt, end, '1')['rows'] if lo <= r['stck_bsop_date'] <= hi]
            if rows and rows[-1]['stck_bsop_date'] == hi:
                return sum(float(r['acml_tr_pbmn']) for r in rows) / 1_000_000, label
        return None, None

    def stored_indices(self, date_str):
        doc = self.db['stock_data'].find_one({'_id': date_str}, {'indices': 1, 'rate': {'$slice': 20}, 'backfilled': 1})
        return doc or {}

    def naver_articles(self, name):
        found = {}
        for query in [q.format(name=name) for q in self.N.NEWS_QUERIES] + [name]:
            try:
                for item in self.N._call_naver(query):
                    found.setdefault(_strip_html(item.get('title')), item)
            except Exception:
                pass
            time.sleep(0.05)
        return found


# ── 게시물 조립 ──────────────────────────────────────────────────────────────

def attach_news_meta(evidence, naver_items, date_str):
    """저장된 기사에는 제목·요약만 있어, 조회 가능한 경우에만 Naver에서 날짜·링크를 붙인다."""
    enriched = []
    for art in evidence:
        title = _strip_html(art.get('title'))
        item = naver_items.get(title)
        rec = {'title': title, 'description': _strip_html(art.get('description')),
               'source': None, 'published_at': None, 'link': None}
        if item:
            try:
                rec['published_at'] = parsedate_to_datetime(item['pubDate']).strftime('%Y-%m-%dT%H:%M')
            except Exception:
                pass
            link = item.get('originallink') or item.get('link')
            rec['link'], rec['source'] = link, source_name(link)
        rec['timing'] = timing_label(rec['published_at'], date_str)
        enriched.append(rec)
    return enriched


def today_indices(date_str, src, series, issues):
    """표지용 당일 지수. stock_data 값을 쓰고 Naver 지수 종가와 대조한다."""
    stored = src.stored_indices(date_str).get('indices') or {}
    out = {}
    for key, name in (('kospi', '코스피'), ('kosdaq', '코스닥')):
        item = stored.get(key) or {}
        close, rate, live = item.get('close'), item.get('changeRate'), series[key].get(date_str)
        if close is None or rate is None or live is None or abs(close - live) > 0.005:
            issues.append(f'{name} {date_str} 지수 불일치: stock_data {close}, Naver {live}')
        out[key] = {'name': name, 'close': close, 'change_rate': rate}
    return out


def build_today(date_str, src, series, issues):
    day = load_day(date_str)
    if not day['raw'] or not day['analysis']:
        issues.append(f'{date_str} 뉴스데이터 또는 분석결과 파일 없음')
        return None
    raw = day['raw']
    rate = raw['rate'][:TOP_N]
    vol_map = {v['code']: v for v in raw.get('vol') or []}
    reasons = {x['종목명']: x for x in day['analysis'].get('등락률', [])}
    rows = []
    for s in rate:
        code, name = str(s['code']), s['name']
        analysis = reasons.get(name, {})
        articles = raw.get('news', {}).get(name) or []
        evidence = find_evidence(name, articles)
        naver = src.naver_articles(name) if evidence else {}
        meta = attach_news_meta(evidence, naver, date_str)
        reason = clean_reason(analysis.get('상승원인')) if evidence else None
        meta.sort(key=lambda e: e['timing'] != '장 마감 전 공개')
        value, value_source = None, None
        if code in vol_map:
            value, value_source = vol_map[code].get('tradingVolume'), '뉴스데이터 vol'
        if value is None:
            value, value_source = src.consolidated_value(code, date_str)
        rows.append({
            'rank': s['rank'], 'code': code, 'name': name, 'market': src.market_of(code),
            'change_rate': s['changeRate'], 'close_ranked': s['price'],
            'trading_value_million': value, 'trading_value_source': value_source,
            'category': analysis.get('카테고리'), 'reason_source': analysis.get('상승원인'),
            'news_line': reason or NEWS_UNVERIFIED,
            'news_kind': classify_evidence(reason, meta) if reason else None,
            'evidence': meta[:5],
        })
        if value is None:
            issues.append(f'{name}({code}) 거래대금 조회 실패')
    themes = pick_themes(day['analysis'].get('테마') or [], rows)
    return {
        'post_type': 'today', 'date': date_str, 'rank_scope': RANK_SCOPE_REAL,
        'rank_basis': 'KIS UN 종가(KRX+NXT), 등락률 기준선은 전일 KRX 종가',
        'rows': rows, 'themes': themes, 'source_kind': '저장본',
        'theme_board': theme_board(day['analysis'].get('테마') or [], raw),
        'indices': today_indices(date_str, src, series, issues),
        'source_paths': [day['news_path'], day['analysis_path']],
    }


THEME_STOCK = re.compile(r'([^,()]+)\(([+\-−]?\d+(?:\.\d+)?)%\)')


def theme_board(themes, raw, limit=6, top=3):
    """테마별 등락률 상위 종목. 소수 둘째 자리 표기를 위해 등락률은 뉴스데이터 원값을 우선한다."""
    rates = {s['name']: s['changeRate'] for key in ('vol', 'rate') for s in raw.get(key) or []}
    board = []
    for t in themes[:limit]:
        stocks = []
        for name, rate in THEME_STOCK.findall(t.get('주요종목') or ''):
            name = name.strip()
            stocks.append({'name': name, 'change_rate': rates.get(name, float(rate.replace('−', '-')))})
        stocks.sort(key=lambda s: -s['change_rate'])
        if stocks:
            board.append({'theme': t['테마'], 'material': t.get('피드재료') or t.get('핵심재료') or '', 'stocks': stocks[:top]})
    return board


def pick_themes(themes, rows):
    """분석의 테마 중 TOP 20에서 2종목 이상 확인된 것만, 없으면 카테고리로 묶는다."""
    picked = []
    for t in themes:
        members = [r['name'] for r in rows if r['name'] in (t.get('주요종목') or '')]
        if len(members) >= 2:
            picked.append({'theme': t['테마'], 'material': t['핵심재료'], 'members': members, 'basis': '분석 테마'})
    if not picked:
        groups = {}
        for r in rows:
            if r.get('category') and r['category'] != '기타' and r['news_line'] != NEWS_UNVERIFIED:
                groups.setdefault(r['category'], []).append(r)
        for category, members in groups.items():
            if len(members) >= 2:
                picked.append({'theme': category, 'material': members[0]['news_line'],
                               'members': [m['name'] for m in members], 'basis': '카테고리'})
    picked.sort(key=lambda x: -len(x['members']))
    return picked[:3]


def week_of_saturday(sat_str):
    """토요일 날짜 → (주차 키, 월요일, 금요일). 주차 키는 주간분석.week_key와 같은 규칙(달력 연도 + ISO 주차)."""
    sat = datetime.strptime(sat_str, '%Y-%m-%d')
    if sat.weekday() != 5:
        raise SystemExit(f'{sat_str}은 토요일이 아닙니다. weekly 카드는 그 주 토요일 날짜로 만듭니다.')
    monday = sat - timedelta(days=5)
    return f'{monday.year}-W{monday.isocalendar()[1]}', monday.strftime('%Y-%m-%d'), (sat - timedelta(days=1)).strftime('%Y-%m-%d')


def weekly_analysis_path(week):
    return os.path.join(ANALYSIS_DIR, f'주간분석결과_{week}.json')


def check_weekly_analysis(analysis, top_names, issues):
    """Claude가 쓴 주간분석결과가 일간 테마 규칙(DATA_PIPELINE.md)과 카드 요구를 지키는지 본다."""
    themes = analysis.get('테마') or []
    if len(themes) != WEEKLY_THEMES:
        issues.append(f'주간 테마 {len(themes)}개(필요 {WEEKLY_THEMES}개)')
    for t in themes:
        if len(t.get('테마') or '') > 15:
            issues.append(f'테마명 15자 초과: {t.get("테마")}')
        if len(t.get('핵심재료') or '') > MATERIAL_MAX:
            issues.append(f'핵심재료 {MATERIAL_MAX}자 초과: {t.get("테마")}')
        if not THEME_STOCK.findall(t.get('주요종목') or ''):
            issues.append(f'주요종목 형식 오류: {t.get("테마")}')
    written = {x.get('종목명') for x in analysis.get('등락률') or [] if x.get('상승원인')}
    missing = [n for n in top_names if n not in written]
    if missing:
        issues.append('주간 상승원인 없음: ' + ', '.join(missing))


def weekly_indices(doc, series, monday, last_day, issues):
    """표지용 주간 지수. weekly_indices 값을 Naver 지수 종가·직전 주 종가로 다시 계산해 대조한다."""
    out = {}
    for key, name in (('kospi', '코스피'), ('kosdaq', '코스닥')):
        item = doc.get(key) or {}
        close, rate = item.get('close'), item.get('changeRate')
        closes = series[key]
        prev = [d for d in closes if d < monday]
        live = closes.get(last_day)
        live_rate = (live / closes[prev[-1]] - 1) * 100 if live is not None and prev else None
        if close is None or rate is None or live is None or abs(close - live) > 0.005 or abs(rate - live_rate) > 0.005:
            issues.append(f'{name} 주간 지수 불일치: weekly_indices {close}({rate}), Naver {live}({live_rate})')
        out[key] = {'name': name, 'close': close, 'change_rate': rate}
    return out


def build_weekly(sat_str, src, series, issues):
    week, monday, friday = week_of_saturday(sat_str)
    doc = src.weekly_doc(week)
    path = weekly_analysis_path(week)
    if not doc.get('rate'):
        issues.append(f'weekly_indices {week} 등락률 없음 — python 주간분석.py 먼저 실행')
        return None
    if not os.path.exists(path):
        issues.append(f'{path} 없음 — 주간 테마·상승원인을 먼저 작성')
        return None
    last_day = doc.get('lastTradingDate')
    if not last_day or not monday <= last_day <= friday:
        issues.append(f'{week} 마지막 거래일 {last_day}가 {monday}~{friday} 밖')
        return None
    days = [d for d in sorted(series['kospi']) if monday <= d <= friday]
    analysis = load_json(path).get('analysis') or {}
    rate = doc['rate'][:TOP_N]
    check_weekly_analysis(analysis, [s['name'] for s in rate], issues)
    vol_map = {v['code']: v for v in doc.get('vol') or []}
    reasons = {x['종목명']: x for x in analysis.get('등락률') or []}
    rows = []
    for s in rate:
        code, name = str(s['code']), s['name']
        value, value_source = s.get('tradingVolume'), 'weekly_indices rate'
        if value is None and code in vol_map:
            value, value_source = vol_map[code].get('tradingVolume'), 'weekly_indices vol'
        if value is None:
            value, value_source = src.weekly_value(code, monday, last_day)
        if value is None:
            issues.append(f'{name}({code}) 주간 거래대금 조회 실패')
        reason = (reasons.get(name) or {}).get('상승원인')
        rows.append({
            'rank': s['rank'], 'code': code, 'name': name, 'market': src.market_of(code),
            'change_rate': s['changeRate'], 'close_ranked': s['price'],
            'trading_value_million': value, 'trading_value_source': value_source,
            'category': (reasons.get(name) or {}).get('카테고리') or s.get('카테고리'), 'reason_source': reason,
            'news_line': shorten_line(reason.strip().rstrip('.')) if reason else NEWS_UNVERIFIED,
            'news_kind': None,  # 주중 상한가 표시는 쓰지 않음(2026-11-16 사용자 결정 — 주간에는 불필요)
            'evidence': [],
        })
    span = f'{fmt_date(monday)}–{fmt_date(last_day)[5:]}'
    side = f'{monday[5:].replace("-", ".")}–{last_day[5:].replace("-", ".")} 주간'
    return {
        'post_type': 'weekly', 'series': 'weekly', 'date': sat_str, 'week': week,
        'week_start': monday, 'last_trading_date': last_day, 'trading_days': days,
        'rank_scope': RANK_SCOPE_WEEKLY.format(amount=300 * len(days)),
        'rank_basis': 'KIS UN 주간 거래대금 합계, 등락률은 직전 주 마지막 KRX 종가 대비 이번 주 마지막 UN 종가',
        'labels': {'cover_date': span, 'heading': '이번 주 등락률 상위 20', 'side': side},
        'rows': rows, 'themes': pick_themes(analysis.get('테마') or [], rows), 'source_kind': '주간분석',
        'theme_board': theme_board(analysis.get('테마') or [], doc),
        'indices': weekly_indices(doc, series, monday, last_day, issues),
        'source_paths': [f'MongoDB weekly_indices/{week}', path],
    }


def build_past(date_str, months, src, series, trading_days, issues):
    post = f'm{months}'
    target, base = resolve_base_date(date_str, months, trading_days)
    if not base:
        issues.append(f'{post}: {target} 이전 거래일을 찾지 못함')
        return None
    day = load_day(base)
    if not day['raw']:
        issues.append(f'{post}: {day["news_path"]} 없음 — 해당 거래일 순위 자료가 필요')
        return None
    raw = day['raw']
    backfilled = bool(raw.get('backfilled'))
    indices = {}
    for key, name in (('kospi', '코스피'), ('kosdaq', '코스닥')):
        b, d = series[key].get(base), series[key].get(date_str)
        if b is None or d is None:
            issues.append(f'{post}: {name} 지수 종가 누락(B {b}, D {d})')
            indices[key] = {'name': name, 'base_close': b, 'current_close': d, 'return': None}
        else:
            indices[key] = {'name': name, 'base_close': b, 'current_close': d, 'return': period_return(b, d)}
    reasons = {x['종목명']: x for x in (day['analysis'] or {}).get('등락률', [])}
    rows = []
    for s in raw['rate'][:TOP_N]:
        code, name = str(s['code']), s['name']
        rows.append(track_row(s, code, name, base, date_str, src, indices, reasons, raw.get('news')))
    for r in rows:
        if r['missing_reason']:
            issues.append(f"{post}: {r['name']}({r['code']}) {r['missing_reason']}")
    summary = summarize(rows)
    summary['base_median'] = statistics.median(r['base_change_rate'] for r in rows)
    source_kind = '재구성' if backfilled else '저장본'
    return {
        'post_type': post, 'months': months, 'calendar_target': target,
        'base_date': base, 'current_date': date_str, 'source_kind': source_kind,
        'rank_scope': RANK_SCOPE_BACKFILL if backfilled else RANK_SCOPE_REAL,
        'rank_basis': 'FDR 일별 시세 재구성(KRX 단독)' if backfilled else 'KIS UN 종가(KRX+NXT), 등락률 기준선은 전일 KRX 종가',
        'price_basis': PRICE_BASIS, 'indices': indices, 'rows': rows, 'summary': summary,
        'source_paths': [day['news_path'], day['analysis_path']],
    }


def track_row(s, code, name, base, current, src, indices, reasons, news=None):
    b, d = src.price_on(code, base), src.price_on(code, current)
    evidence = find_evidence(name, (news or {}).get(name) or [])
    row = {
        'rank': s['rank'], 'code': code, 'name': name, 'current_name': d.get('name') or b.get('name'),
        'market': src.market_of(code), 'base_change_rate': s['changeRate'],
        'base_close': b.get('close'), 'current_close': d.get('close'),
        'base_adj_close': b.get('adj_close'), 'current_adj_close': d.get('adj_close'),
        'today_change': None, 'today_rate': None, 'period_return': None, 'vs_index': None,
        'capital_change': None, 'missing_reason': None,
        'reason_source': (reasons.get(name) or {}).get('상승원인'),
        'news_line': past_reason((reasons.get(name) or {}).get('상승원인')) if evidence else None,
        'evidence': [{'title': _strip_html(a.get('title')), 'description': _strip_html(a.get('description'))} for a in evidence[:3]],
    }
    reason = None
    if not b['ok']:
        reason = f"기준일 시세 없음(최종 {b.get('last_date') or '미확인'})"
    if not d['ok']:
        info = src.delisted.get(code)
        reason = f"상장폐지({info['date']})" if info else f"오늘 시세 없음(최종 {d.get('last_date') or '미확인'})"
    elif d['volume'] == 0:
        reason = '거래정지(오늘 거래 없음)'
    if d['ok'] and d['volume'] > 0:
        row['today_change'], row['today_rate'] = official_change(d['close'], d['change'])
    if b['ok'] and d['ok'] and d['volume'] > 0:
        if b.get('adj_close') and d.get('adj_close'):
            row['capital_change'] = (b['adj_close'] != b['close']) or (d['adj_close'] != d['close'])
            row['period_return'] = period_return(b['adj_close'], d['adj_close'])
        else:
            reason = '수정종가 확인 불가'
    row['missing_reason'] = reason
    index = indices.get(row['market'].lower()) if row['market'] else None
    if row['period_return'] is not None and index and index.get('return') is not None:
        row['vs_index'] = vs_index(row['period_return'], index['return'])
    return row


# ── 렌더링 ──────────────────────────────────────────────────────────────────

CSS = """
:root{--paper:#fbfbf9;--ink:#14181f;--body:#3a404a;--muted:#6b717c;--rule:#d9dbd7;--amber:#f0b24a;--tag:#9a5f12;
--night:#10141b;--series:#14181f;--up:#c8242f;--down:#1d5fc4;--up-n:#ff7a7a;--down-n:#79adff;--flat:#6b717c}
.s-m3{--night:#102325;--series:#183735}
.s-m6{--night:#10322f;--series:#1c5650}
*{box-sizing:border-box;margin:0;padding:0;word-break:keep-all}
html,body{width:1080px;height:1350px;font-family:P,sans-serif;font-variant-numeric:tabular-nums}
.slide{width:1080px;height:1350px;padding:64px 72px 52px;display:flex;flex-direction:column;overflow:hidden;background:var(--paper);color:var(--ink)}
.top{display:flex;justify-content:space-between;align-items:baseline;padding-bottom:22px;border-bottom:3px solid var(--series)}
.mark{font-size:42px;font-weight:800}
.note{font-size:28px;font-weight:700;color:var(--series)}
.page{font-size:28px;font-weight:600;color:var(--muted)}
.foot{display:flex;justify-content:space-between;font-size:26px;font-weight:500;color:var(--muted);padding-top:20px;border-top:1px solid var(--rule)}
.up{color:var(--up)}.down{color:var(--down)}.flat{color:var(--flat)}

.cover{background:var(--night);color:#fff}
.cover .top{border-bottom-color:rgba(255,255,255,.9)}
.cover .note{font-weight:500;color:rgba(255,255,255,.66)}
.cover .page,.cover .foot{color:rgba(255,255,255,.66)}
.cover .foot{border-top-color:rgba(255,255,255,.24)}
.cover .up{color:var(--up-n)}.cover .down{color:var(--down-n)}.cover .flat{color:rgba(255,255,255,.75)}
.head{flex:1;min-height:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.date{font-size:68px;font-weight:700;color:var(--amber);line-height:1.2}
h1{font-size:106px;font-weight:800;line-height:1.16;margin-top:30px;white-space:nowrap}
h1.q{font-size:96px}
.span{font-size:60px;font-weight:600;line-height:1.3;margin-top:26px;white-space:nowrap}
.idx{display:flex;border-top:1px solid rgba(255,255,255,.32);border-bottom:1px solid rgba(255,255,255,.32)}
.idx>div{flex:1;padding:50px 0 52px;text-align:center}
.idx>div:first-child{border-right:1px solid rgba(255,255,255,.32)}
.idx .n{font-size:38px;font-weight:600;color:rgba(255,255,255,.75)}
.idx .v{font-size:88px;font-weight:800;line-height:1.2;margin-top:10px}
.idx .r{font-size:52px;font-weight:700;line-height:1.25;margin-top:4px}
.idx .r.t{font-size:36px;font-weight:500;line-height:1.75;color:rgba(255,255,255,.75)}
.scope{font-size:28px;font-weight:500;line-height:1.4;color:rgba(255,255,255,.66);height:152.4px;padding:34px 0 0;text-align:center;text-wrap:balance}

.title{display:flex;justify-content:space-between;align-items:baseline;padding:26px 0 18px}
.title .t{font-size:64px;font-weight:800}
.title .s{font-size:30px;font-weight:500;color:var(--muted)}
.lead{font-size:30px;font-weight:500;color:var(--muted);padding-bottom:20px}
.rows,.themes{flex:1;min-height:0;display:flex;flex-direction:column;border-top:1px solid var(--rule)}
.row,.theme{flex:1;min-height:0;display:flex;align-items:center;border-bottom:1px solid var(--rule);overflow:hidden}
.rows .row:last-child,.themes .theme:last-child{border-bottom:0}
.rank{width:104px;flex:none;font-size:64px;font-weight:400;color:var(--muted);line-height:1}
.main{flex:1;min-width:0}
.l1{display:flex;align-items:baseline;justify-content:space-between;gap:20px;white-space:nowrap}
.who{display:flex;align-items:baseline;gap:14px}
.name{font-size:42px;font-weight:800;line-height:1.2}
.mk{font-size:28px;font-weight:500;color:var(--muted)}
.rate{font-size:50px;font-weight:800;line-height:1.1}
.meta{font-size:28px;font-weight:500;color:var(--muted);line-height:1.3;margin-top:2px}
.split{display:flex;justify-content:space-between;gap:16px;white-space:nowrap}
.news{font-size:30px;font-weight:500;color:var(--body);line-height:1.32;margin-top:8px}
.kind{font-weight:700;color:var(--tag);margin-right:12px}
.miss{font-size:28px;font-weight:600;color:var(--down);line-height:1.3;margin-top:2px}
.no{width:104px;flex:none;font-size:48px;font-weight:400;color:var(--muted)}
.tn{font-size:52px;font-weight:800;line-height:1.2}
.tm{font-size:36px;font-weight:500;color:var(--body);line-height:1.36;margin-top:14px}
.ts{font-size:30px;font-weight:600;color:var(--tag);line-height:1.36;margin-top:14px}

.board{flex:1;min-height:0;display:flex;flex-direction:column;border-top:1px solid var(--rule)}
.board>div{flex:1;min-height:0;display:flex;align-items:center;border-bottom:1px solid var(--rule)}
.board>.sec{flex:none;display:block;font-size:36px;font-weight:700;padding:22px 0 0;border-bottom:0}
.cell{flex:1;text-align:center}
.mkt .cell+.cell,.counts .cell+.cell{border-left:1px solid var(--rule)}
.cell .l{font-size:34px;font-weight:600;color:var(--muted)}
.cell .big{font-size:84px;font-weight:800;line-height:1.2;margin-top:4px}
.cell .sm{font-size:30px;font-weight:500;color:var(--muted);margin-top:2px}
.counts .big{font-size:68px}
.median{justify-content:space-between}
.median .l{font-size:36px;font-weight:700}
.median .sm{font-size:30px;font-weight:500;color:var(--muted);margin-top:6px}
.median .big{font-size:92px;font-weight:800;line-height:1.1}
.basis{font-size:28px;font-weight:500;color:var(--muted);line-height:1.36;padding:16px 0}

.grid6{flex:1;min-height:0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));gap:20px;padding:4px 0 22px}
.tb{min-height:0;display:flex;flex-direction:column;border:2px solid var(--rule);border-radius:16px;padding:0 16px 8px;overflow:hidden;background:#fff}
.tb-n{height:92px;flex:none;display:flex;align-items:center;justify-content:center;text-align:center;font-size:34px;font-weight:800;line-height:1.16;border-bottom:2px solid var(--series)}
.tb-m{flex:none;padding:12px 0;font-size:28px;font-weight:500;color:var(--body);line-height:1.28;text-align:center;overflow-wrap:anywhere;text-wrap:balance;border-bottom:1px solid var(--rule)}
.tb-s{flex:1;min-height:0;display:flex;flex-direction:column;justify-content:center}
.tb-name{font-size:25px;font-weight:700;line-height:1.2;overflow-wrap:anywhere}
.tb-r{font-size:22px;font-weight:700;line-height:1.2}

.cta{background:var(--logo-bg,#fbe9d8);color:#1d1b19}
.cta .top{border-bottom-color:#1d1b19}
.cta .mark{visibility:hidden}
.cta .note{color:#8a5a12}
.cta .page,.cta .foot{color:#7a6c5e}
.cta .foot{border-top-color:#e2cdb8}
.cta-body{flex:1;min-height:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.logo{width:660px;display:block}
.cta-h{font-size:66px;font-weight:800;line-height:1.26;margin-top:28px}
.cta-h em{font-style:normal;color:#e0a100}
.cta-list{width:100%;margin-top:52px;border-top:1px solid #e2cdb8}
.cta-list>div{display:flex;align-items:baseline;gap:28px;padding:24px 8px;border-bottom:1px solid #e2cdb8;text-align:left}
.cta-list>div>b{width:150px;flex:none;font-size:38px;font-weight:800}
.cta-list>div>span{font-size:32px;font-weight:500;color:#4a4038;line-height:1.36}
"""


BRAND = {'mascot': None, 'face': None, 'font_css': '', 'logo': None, 'logo_bg': None}
LOGO_CROP = (130, 20, 1250, 960)  # 1254×1254 원본에서 글자와 흩어지는 입자만 남긴다
FONT_WEIGHTS = {400: 'Regular', 500: 'Medium', 600: 'SemiBold', 700: 'Bold', 800: 'ExtraBold'}
FONT_READY_JS = """() => Promise.all([400,500,600,700,800].map(w => document.fonts.load(w + ' 40px P')))
  .then(() => document.fonts.ready).then(() => [400,500,600,700,800].every(w => document.fonts.check(w + ' 40px P')))"""
# 시차·주식은밥입니다와 같은 자간 규칙: 한글–한글 −8%, 숫자 옆 −7%, 영문·기호·공백 0
SPACING_JS = r"""() => {
  const HAN = /[ㄱ-ㆎ가-힣]/, DIG = /[0-9]/, NUMP = /[,.%]/;
  const kind = (s, i) => {
    const c = s[i];
    if (c === undefined) return 'x';
    if (HAN.test(c)) return 'h';
    if (DIG.test(c)) return 'd';
    if (NUMP.test(c) && (DIG.test(s[i - 1] || '') || DIG.test(s[i + 1] || ''))) return 'd';
    return 'x';
  };
  const gap = (a, b) => (a === 'x' || b === 'x') ? 0 : (a === 'h' && b === 'h') ? -0.08 : -0.07;
  const nodes = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let t; (t = w.nextNode());) if (t.textContent.trim() && !t.parentElement.closest('style,script')) nodes.push(t);
  for (const t of nodes) {
    const s = t.textContent;
    const frag = document.createDocumentFragment();
    let run = '', runLs = null;
    const flush = () => {
      if (!run) return;
      if (runLs === 0) frag.appendChild(document.createTextNode(run));
      else { const e = document.createElement('span'); e.setAttribute('style', `letter-spacing:${runLs}em`); e.textContent = run; frag.appendChild(e); }
      run = '';
    };
    for (let i = 0; i < s.length; i++) {
      const ls = gap(kind(s, i), kind(s, i + 1));
      if (ls !== runLs) { flush(); runLs = ls; }
      run += s[i];
    }
    flush();
    t.parentNode.replaceChild(frag, t);
  }
}"""


def _data_uri(image, fmt='PNG'):
    buf = io.BytesIO()
    image.save(buf, fmt)
    return f'data:image/{fmt.lower()};base64,' + base64.b64encode(buf.getvalue()).decode()


def _load_fonts(config):
    faces = []
    for weight, name in FONT_WEIGHTS.items():
        with open(os.path.join(config['font_dir'], f'Pretendard-{name}.woff2'), 'rb') as f:
            data = base64.b64encode(f.read()).decode()
        faces.append(f"@font-face{{font-family:P;src:url(data:font/woff2;base64,{data}) format('woff2');font-weight:{weight}}}")
    return ''.join(faces)


def _cut_logo(crop):
    '''크림색 바탕을 투명하게 걷어 낸 로고와 그 바탕색을 돌려준다.
    바탕색(가장자리 중앙값)을 알고 있으므로 픽셀마다 p = a·fg + (1−a)·bg 를 풀어 알파를 구한다.'''
    import numpy as np
    from PIL import Image
    px = np.asarray(crop, dtype=np.float32)
    edge = np.concatenate([px[0], px[-1], px[:, 0], px[:, -1]])
    bg = np.median(edge, axis=0)
    alpha = np.clip(((bg - px) / np.maximum(bg, 1)).max(axis=2), 0, 1)
    alpha = np.clip((alpha - 0.06) / 0.94, 0, 1)  # 종이 결 잡티 제거
    a = np.maximum(alpha, 1e-3)[..., None]
    fg = np.clip((px - (1 - a) * bg) / a, 0, 255)
    rgba = np.dstack([fg, alpha * 255]).astype(np.uint8)
    return '#%02x%02x%02x' % tuple(int(round(v)) for v in bg), _data_uri(Image.fromarray(rgba, 'RGBA'))


def prepare_brand(config):
    """글꼴과 프로필 미리보기용 얼굴 이미지를 읽는다. 카드 본문에는 마스코트를 쓰지 않는다."""
    from PIL import Image
    BRAND['font_css'] = _load_fonts(config)
    logo = config.get('logo_path')
    if logo and os.path.exists(logo):
        im = Image.open(logo).convert('RGB')
        BRAND['logo_bg'], BRAND['logo'] = _cut_logo(im.crop(LOGO_CROP))
    else:
        print(f'[경고] 로고 파일 없음: {logo} — 오늘 편 CTA 장을 생략합니다')
    path = config.get('mascot_path')
    if not path or not os.path.exists(path):
        print(f'[경고] 마스코트 파일 없음: {path}')
        return
    BRAND['face'] = _data_uri(Image.open(path).convert('RGB').crop((250, 90, 910, 750)).resize((240, 240), Image.LANCZOS))


def _top(n, total, note=''):
    middle = f'<span class="note">{esc(note)}</span>' if note else ''
    return f'<div class="top"><span class="mark">망각</span>{middle}<span class="page">{n}/{total}</span></div>'


def _foot(handle):
    return f'<div class="foot"><span>@{esc(handle)}</span><span>투자 권유가 아닌 기록이에요</span></div>'


def _doc(series, inner, handle, cover=False, extra=''):
    cls = f'slide s-{series}' + (' cover' if cover else '') + (f' {extra}' if extra else '')
    style = f' style="--logo-bg:{BRAND["logo_bg"]}"' if extra == 'cta' and BRAND['logo_bg'] else ''
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>'
            f'<div class="{cls}"{style}>{inner}{_foot(handle)}</div></body></html>')


CTA_SERIES = set()  # 보류(2026-11-11). 마지막 CTA 장을 붙일 시리즈: 'today', 'm3', 'm6'


def has_cta(series):
    return series in CTA_SERIES and bool(BRAND['logo'])


def cta_slide(series, n, total, handle):
    '''today·m3·m6 공통 마지막 장: 로고와 저장·팔로우 안내. 문구는 시리즈와 무관하게 같다.'''
    body = (f'<div class="cta-body"><img class="logo" src="{BRAND["logo"]}" alt="망각">'
            '<div class="cta-h">까먹을까 봐<br><em>적어 뒀어요</em></div>'
            '<div class="cta-list">'
            '<div><b>저장</b><span>나중에 다시 꺼내 보기 쉬워요</span></div>'
            '<div><b>팔로우</b><span>거래일마다 오늘의 상위 20과<br>3·6개월 뒤 결과를 올려요</span></div>'
            '</div></div>')
    return _doc(series, _top(n, total, '까먹기 전에 저장해 두세요') + body, handle, extra='cta')


def _no_break_dot(text):
    '''가운뎃점 앞뒤에서 줄이 갈라지지 않게 한다.'''
    return esc(text).replace('·', '\u2060·\u2060')


def _title(left, right=''):
    side = f'<span class="s">{esc(right)}</span>' if right else ''
    return f'<div class="title"><span class="t">{esc(left)}</span>{side}</div>'


def esc(v):
    return html.escape(str(v)) if v is not None else ''


def today_slides(post, handle):
    """today 6장. weekly 도 같은 양식이라 post['labels']로 날짜·제목 문구만 바꿔 쓴다."""
    rows, date_str, series = post['rows'], post['date'], post.get('series', 'today')
    closed = f'{fmt_date(date_str)} 마감'
    labels = post.get('labels') or {'cover_date': closed, 'heading': '오늘의 등락률 상위 20', 'side': closed}
    total = 7 if has_cta(series) else 6
    halves = ''.join(
        f'<div><div class="n">{esc(i["name"])}</div>'
        f'<div class="v">{esc(fmt_index(i["close"]) if i["close"] is not None else "—")}</div>'
        f'<div class="r {tone(i["change_rate"])}">{esc(fmt_pct(i["change_rate"]))}</div></div>'
        for i in post['indices'].values())
    slides = [_doc(series, _top(1, total, '까먹을까 봐 적어 뒀어요')
                   + f'<div class="head"><div class="date">{esc(labels["cover_date"])}</div><h1>{esc(labels["heading"])}</h1></div>'
                   + f'<div class="idx">{halves}</div><div class="scope">집계 범위: {_no_break_dot(post["rank_scope"])}</div>',
                   handle, cover=True)]
    cards = ''
    for t in post['theme_board']:
        stocks = ''.join(
            f'<div class="tb-s"><div class="tb-name">{esc(s["name"])}</div>'
            f'<div class="tb-r {tone(s["change_rate"])}">{esc(fmt_pct(s["change_rate"]))}</div></div>'
            for s in t['stocks'])
        cards += f'<div class="tb" data-check="row"><div class="tb-n"><span>{esc(t["theme"])}</span></div><div class="tb-m">{esc(t["material"])}</div>{stocks}</div>'
    slides.append(_doc(series, _top(2, total) + _title('핫한 테마', labels['side'])
                       + f'<div class="grid6">{cards}</div>', handle))
    for i in range(4):
        chunk = rows[i * PER_SLIDE:(i + 1) * PER_SLIDE]
        items = ''
        for r in chunk:
            kind = f'<span class="kind">{esc(r["news_kind"])}</span>' if r['news_kind'] else ''
            items += (f'<div class="row" data-check="row"><div class="rank">{r["rank"]}</div><div class="main">'
                      f'<div class="l1"><span class="name">{esc(r["name"])}</span>'
                      f'<span class="rate {tone(r["change_rate"])}">{esc(fmt_pct(r["change_rate"]))}</span></div>'
                      f'<div class="meta">{esc(r["market"] or "—")} · 거래대금 {esc(fmt_eok(r["trading_value_million"]))}</div>'
                      f'<div class="news">{kind}<span>{esc(r["news_line"])}</span></div></div></div>')
        slides.append(_doc(series, _top(i + 3, total) + _title(f'{chunk[0]["rank"]}–{chunk[-1]["rank"]}위', labels['side'])
                           + f'<div class="rows">{items}</div>', handle))
    if has_cta(series):
        slides.append(cta_slide(series, total, total, handle))
    return slides


def market_headline(months, kospi, kosdaq):
    """두 지수 방향이 같으면 방향을 제목에 바로 쓴다."""
    moves = {direction(kospi['return']), direction(kosdaq['return'])}
    verb = {frozenset({'down'}): '빠졌어요', frozenset({'up'}): '올랐어요'}.get(frozenset(moves), '움직였어요')
    return f'{months}개월 동안 시장은 이만큼 {verb}'


def past_slides(post, handle):
    months, rows, s = post['months'], post['rows'], post['summary']
    badge, series = f'{months}개월 전', f'm{months}'
    total = 7 if has_cta(series) else 6
    span = f'{fmt_date(post["base_date"])} → {fmt_date(post["current_date"])}'
    counts_line = f'상승 {s["up"]}' + (f' · 보합 {s["flat"]}' if s['flat'] else '') + f' · 하락 {s["down"]}' + (f' · 제외 {s["excluded"]}' if s['excluded'] else '')
    halves = (f'<div><div class="n">그날 상승률 중간값</div><div class="v {tone(s["base_median"])}">{esc(fmt_pct(s["base_median"]))}</div>'
              f'<div class="r t">20종목 기준</div></div>'
              f'<div><div class="n">{months}개월 뒤 누적 중간값</div><div class="v {tone(s["median"])}">{esc(fmt_pct(s["median"]))}</div>'
              f'<div class="r t">{esc(counts_line)}</div></div>')
    slides = [_doc(series, _top(1, total, '다시 꺼내 봤어요')
                   + f'<div class="head"><div class="date">{months}개월 전 많이 오른 20종목</div><h1 class="q">그 종목, 지금 얼마예요?</h1><div class="span">{esc(span)}</div></div>'
                   + f'<div class="idx">{halves}</div><div class="scope">순위 집계: {_no_break_dot(post["rank_scope"])}</div>',
                   handle, cover=True)]
    kospi, kosdaq = post['indices']['kospi'], post['indices']['kosdaq']
    markets = ''.join(
        f'<div class="cell"><div class="l">{esc(i["name"])}</div>'
        f'<div class="big {tone(i["return"])}">{esc(fmt_pct(i["return"]))}</div>'
        f'<div class="sm">{esc(fmt_index(i["base_close"]) if i["base_close"] else "—")} → '
        f'{esc(fmt_index(i["current_close"]) if i["current_close"] else "—")}</div></div>'
        for i in (kospi, kosdaq))
    counts = ''.join(
        f'<div class="cell"><div class="l">{esc(lbl)}</div><div class="big {cls}">{val}</div></div>'
        for lbl, val, cls in (('상승', s['up'], 'up'), ('보합', s['flat'], 'flat'), ('하락', s['down'], 'down'), ('산출 제외', s['excluded'], 'flat')))
    board = (f'<div class="board"><div class="mkt">{markets}</div><div class="sec">그때 많이 오른 20종목은</div><div class="counts">{counts}</div>'
             f'<div class="median"><div><div class="l">20종목 누적 등락률 중앙값</div>'
             f'<div class="sm">소속시장 지수 상회 {s["beat_index"]}/{s["comparable"]}종목</div></div>'
             f'<div class="big {tone(s["median"])}">{esc(fmt_pct(s["median"]))}</div></div></div>'
             f'<div class="basis">{esc(post["price_basis"])}<br>그날 등락률·순위: {esc(post["rank_basis"])}</div>')
    slides.append(_doc(series, _top(2, total, badge) + _title(market_headline(months, kospi, kosdaq))
                       + f'<div class="lead">{esc(span)}</div>' + board, handle))
    for i in range(4):
        chunk = rows[i * PER_SLIDE:(i + 1) * PER_SLIDE]
        items = ''
        for r in chunk:
            shown = r['name'] if not r['current_name'] or r['current_name'] == r['name'] else f'{r["name"]}→{r["current_name"]}'
            market = (r['market'] or '—') + (' · 수정종가' if r['capital_change'] else '')
            today = f'{fmt_signed_won(r["today_change"])}({fmt_pct(r["today_rate"])})'
            miss = ''
            if r['missing_reason'] and r['today_change'] is None:
                # 오늘 시세가 없으면(거래정지·상장폐지 등) 별도 줄 대신 '오늘' 칸에 짧게 표시 — 줄이 늘어 칸이 넘치는 것 방지
                today = r['missing_reason'].split('(')[0]
            elif r['missing_reason']:
                miss = f'<div class="miss">{esc(r["missing_reason"])}</div>'
            items += (f'<div class="row" data-check="row"><div class="rank">{r["rank"]}</div><div class="main">'
                      f'<div class="l1"><span class="who"><span class="name">{esc(shown)}</span><span class="mk">{esc(market)}</span></span>'
                      f'<span class="rate {tone(r["period_return"])}">{esc(fmt_pct(r["period_return"]))}</span></div>'
                      f'<div class="meta split"><span>그날 <span class="{tone(r["base_change_rate"])}">{esc(fmt_pct(r["base_change_rate"]))}</span>'
                      f' · {esc(fmt_won(r["base_close"]))} → {esc(fmt_won(r["current_close"]))}</span>'
                      f'<span>오늘 <span class="{tone(r["today_change"])}">{esc(today)}</span></span></div>{miss}'
                      f'<div class="news"><span class="kind">그때 뉴스</span><span>{esc(r["news_line"] or NEWS_UNVERIFIED)}</span></div></div></div>')
        slides.append(_doc(series, _top(i + 3, total, badge) + _title(f'그날 {chunk[0]["rank"]}–{chunk[-1]["rank"]}위', '오른쪽 숫자는 기간 누적')
                           + f'<div class="rows">{items}</div>', handle))
    if has_cta(series):
        slides.append(cta_slide(series, total, total, handle))
    return slides


def render(slides, out_dir):
    from playwright.sync_api import sync_playwright
    overflow = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={'width': WIDTH, 'height': HEIGHT})
        for i, doc in enumerate(slides, start=1):
            pg.set_content(doc.replace('</style>', BRAND['font_css'] + '</style>', 1), wait_until='load')
            fonts_ok = pg.evaluate(FONT_READY_JS)
            pg.evaluate(SPACING_JS)
            bad = pg.evaluate("""() => { const out=[];
              const s=document.querySelector('.slide');
              if(s.scrollHeight>s.clientHeight+1) out.push('slide');
              document.querySelectorAll('[data-check]').forEach((e,i)=>{ if(e.scrollHeight>e.clientHeight+1) out.push('row'+i); });
              document.querySelectorAll('.l1,.split,.top,.title').forEach((e,i)=>{ if(e.scrollWidth>e.clientWidth+1) out.push('r1-'+i); });
              document.querySelectorAll('.head>*').forEach((e,i)=>{ if(e.getBoundingClientRect().width>936.5) out.push('head-'+i); });
              const lines = e => { const s=getComputedStyle(e); return Math.round((e.clientHeight-parseFloat(s.paddingTop)-parseFloat(s.paddingBottom))/parseFloat(s.lineHeight)); };
              document.querySelectorAll('.tb-m').forEach((e,i)=>{ if(lines(e)>3) out.push('material-'+i); });
              document.querySelectorAll('.tb-name').forEach((e,i)=>{ if(lines(e)>1) out.push('name-'+i); });
              return out; }""")
            if not fonts_ok:
                bad.append('font')
            if bad:
                overflow.append({'slide': i, 'elements': bad})
            pg.screenshot(path=os.path.join(out_dir, f'{i:02d}.png'))
        browser.close()
    return overflow


# ── 캡션 ────────────────────────────────────────────────────────────────────

TAGS_TODAY = '#등락률상위 #오늘의특징주 #특징주 #급등주 #상한가 #장마감 #시황 #코스피 #코스닥 #국내주식 #주식 #주식기록 #망각 #잠깐이'
TAGS_PAST = '#주식복기 #종목복기 #등락률상위 #특징주 #급등주 #수익률 #코스피 #코스닥 #국내주식 #주식 #주식기록 #망각 #잠깐이'


def today_caption(post):
    d, rows = post['date'], post['rows']
    kospi, kosdaq = post['indices']['kospi'], post['indices']['kosdaq']
    lines = [f'{fmt_date_short(d)} 마감 기록이에요. 까먹기 전에 적어 뒀어요.', '']
    lines.append(f'코스피는 {fmt_index(kospi["close"])}({fmt_pct(kospi["change_rate"])}), '
                 f'코스닥은 {fmt_index(kosdaq["close"])}({fmt_pct(kosdaq["change_rate"])})로 끝났어요.')
    lines.append('많이 오른 종목은 ' + ', '.join(f'{r["name"]} {fmt_pct(r["change_rate"])}' for r in rows[:3]) + '였어요.')
    if post['themes']:
        lines += ['', '여러 종목에서 겹쳐 보인 이야기예요.']
        lines += [f'· {t["theme"]}: {t["material"]} ({", ".join(t["members"])})' for t in post['themes']]
    lines += ['', f'집계 범위: {post["rank_scope"]}']
    sources = collect_sources(rows)
    if sources:
        lines.append('뉴스 출처: ' + ' / '.join(sources))
    lines += ['', '3개월 뒤에 다시 꺼내 볼게요. 저장해 두세요.', '투자 권유가 아닌 기록이에요.', '', TAGS_TODAY]
    return '\n'.join(lines)


TAGS_WEEKLY = '#주간증시 #주간등락률 #이번주특징주 #특징주 #급등주 #상한가 #시황 #코스피 #코스닥 #국내주식 #주식 #주식기록 #망각 #잠깐이'


def weekly_caption(post):
    rows = post['rows']
    kospi, kosdaq = post['indices']['kospi'], post['indices']['kosdaq']
    span = f'{fmt_date_short(post["week_start"])}~{fmt_date_short(post["last_trading_date"])}'
    lines = [f'{span} 한 주 기록이에요. 까먹기 전에 적어 뒀어요.', '']
    lines.append(f'코스피는 {fmt_index(kospi["close"])}({fmt_pct(kospi["change_rate"])}), '
                 f'코스닥은 {fmt_index(kosdaq["close"])}({fmt_pct(kosdaq["change_rate"])})로 한 주를 마쳤어요.')
    lines.append('이번 주 많이 오른 종목은 ' + ', '.join(f'{r["name"]} {fmt_pct(r["change_rate"])}' for r in rows[:3]) + '였어요.')
    if post['themes']:
        lines += ['', '여러 종목에서 겹쳐 보인 이야기예요.']
        lines += [f'· {t["theme"]}: {t["material"]} ({", ".join(t["members"])})' for t in post['themes']]
    lines += ['', f'집계 범위: {post["rank_scope"]}', '등락률은 직전 주 마지막 종가 대비예요.',
              '', '다음 주에도 적어 둘게요. 저장해 두세요.', '투자 권유가 아닌 기록이에요.', '', TAGS_WEEKLY]
    return '\n'.join(lines)


def collect_sources(rows, limit=5):
    seen, out = set(), []
    for r in rows:
        if not r.get('news_kind'):
            continue
        for e in r.get('evidence', []):
            if e.get('source') and e.get('published_at') and e['source'] not in seen:
                seen.add(e['source'])
                out.append(f'{e["source"]} {e["published_at"][5:10].replace("-", ".")}')
                break
        if len(out) >= limit:
            break
    return out


def past_caption(post):
    b, d, s = post['base_date'], post['current_date'], post['summary']
    kospi, kosdaq = post['indices']['kospi'], post['indices']['kosdaq']
    lines = [f'{fmt_date_short(b)} 순위표를 다시 꺼냈어요. 그날 상위 20종목을 {fmt_date_short(d)} 종가로 확인했어요.', '']
    lines.append(f'같은 기간 코스피는 {fmt_pct(kospi["return"])}, 코스닥은 {fmt_pct(kosdaq["return"])}였어요.')
    excluded = f', 산출 제외 {s["excluded"]}' if s['excluded'] else ''
    lines.append(f'20종목은 상승 {s["up"]}, 보합 {s["flat"]}, 하락 {s["down"]}{excluded}이고, 누적 등락률 중앙값은 {fmt_pct(s["median"])}예요.')
    lines.append(f'소속시장 지수보다 강했던 종목은 {s["beat_index"]}/{s["comparable"]}종목이에요.')
    compared = [r for r in post['rows'] if r['vs_index'] is not None]
    if compared:
        best, worst = max(compared, key=lambda r: r['vs_index']), min(compared, key=lambda r: r['vs_index'])
        for label, r in (('지수보다 가장 강했던 종목', best), ('가장 약했던 종목', worst)):
            lines += ['', f'{label}: {r["name"]}', f'누적 {fmt_pct(r["period_return"])}, 지수 대비 {fmt_pp(r["vs_index"])}']
            lines.append(f'그때 뉴스: {r["news_line"] or NEWS_UNVERIFIED}')
    basis = ('순위는 KRX 단독 시세로 나중에 다시 집계했어요.' if post['source_kind'] == '재구성'
             else '그날 등락률은 KRX+NXT 통합 종가 기준이에요.')
    lines += ['', '종가와 오늘 변동은 KRX 정규장, 누적은 수정종가 기준이에요(분할·병합 반영, 현금배당 제외).', basis,
              '', '다음 기록도 저장해 두세요.', '투자 권유가 아닌 기록이에요.', '', f'#{post["months"]}개월전 ' + TAGS_PAST]
    return '\n'.join(lines)


# ── 검증·상태 ────────────────────────────────────────────────────────────────

def check_numbers(slides, caption, post):
    """표시 문자열이 이미지 원본 HTML과 캡션에 같은 값으로 들어갔는지 대조한다."""
    text = html.unescape(re.sub(r'<[^>]+>', ' ', ' '.join(slides)))
    errors = []
    same_day = post['post_type'] in ('today', 'weekly')
    for r in post['rows']:
        expected = [fmt_pct(r['change_rate'])] if same_day else [
            fmt_pct(r['base_change_rate']), fmt_pct(r['period_return']), fmt_won(r['base_close']), fmt_won(r['current_close'])]
        errors += [f'{r["name"]} 이미지에 {v} 없음' for v in expected if v != '—' and v not in text]
    if same_day:
        for i in post['indices'].values():
            if i['close'] is None or fmt_index(i['close']) not in text or fmt_pct(i['change_rate']) not in text:
                errors.append(f'{i["name"]} 표지 지수 불일치')
    else:
        for i in post['indices'].values():
            if fmt_pct(i['return']) not in text or fmt_pct(i['return']) not in caption:
                errors.append(f'{i["name"]} 지수 수치 불일치')
        if fmt_pct(post['summary']['median']) not in caption:
            errors.append('중앙값 캡션 불일치')
        if fmt_pct(post['summary']['base_median']) not in text:
            errors.append('그날 중간값 표지 불일치')
    return errors


def check_config(config):
    required = ['까먹을까 봐 적어 뒀어요.', '오늘 많이 오른 20종목과 그날의 뉴스',
                '3개월, 6개월 뒤엔 얼마나 움직였을까요?', '코스피·코스닥 수익률과 나란히 봐요.']
    return (config.get('brand') == '망각' and config.get('profile_bio') == required
            and config.get('display_name', '').startswith('망각')
            and config.get('instagram_handle') == config['publish'].get('account_username'))


def load_state():
    return load_json(STATE_PATH) if os.path.exists(STATE_PATH) else {}


def save_state(state):
    os.makedirs(OUTPUT_ROOT, exist_ok=True)
    with open(STATE_PATH, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def state_key(account, date_str, post):
    return f'{account}|{date_str}|{post}'


def write_json(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def run(date_str):
    config = load_json(CONFIG_PATH)
    account = config['publish'].get('account_username') or config['instagram_handle']
    handle = account
    prepare_brand(config)
    state = load_state()
    out_root = os.path.join(OUTPUT_ROOT, date_str)
    src = Sources()
    report = {'date': date_str, 'mode': 'dry-run', 'config_ok': check_config(config),
              'market_source': 'FDR StockListing 조회 시점 소속시장(기간 중 이전상장 여부 미검증)',
              'market_error': src.market_error, 'posts': {}}
    try:
        series = src.index_series(date_str)
        trading_days = sorted(series['kospi'])
        if date_str not in trading_days:
            raise SystemExit(f'{date_str}은 지수 데이터상 거래일이 아니거나 아직 확정되지 않았습니다.')
        for post_key, months in POSTS.items():
            issues = []
            key = state_key(account, date_str, post_key)
            if state.get(key, {}).get('status') == 'published':
                report['posts'][post_key] = {'status': 'skipped_published'}
                continue
            post = build_today(date_str, src, series, issues) if months is None else build_past(date_str, months, src, series, trading_days, issues)
            if post is None:
                report['posts'][post_key] = {'status': REVIEW, 'issues': issues}
                state[key] = {'status': REVIEW}
                continue
            if months is not None:
                verify_indices(post, src, issues)
            slides = today_slides(post, handle) if months is None else past_slides(post, handle)
            caption = today_caption(post) if months is None else past_caption(post)
            out_dir = os.path.join(out_root, post_key)
            os.makedirs(out_dir, exist_ok=True)
            overflow = render(slides, out_dir)
            with open(os.path.join(out_dir, 'caption.txt'), 'w', encoding='utf-8') as f:
                f.write(caption)
            write_json(os.path.join(out_dir, 'data.json'), post)
            number_errors = check_numbers(slides, caption, post)
            review = list(issues) + [f'레이아웃 넘침 {o}' for o in overflow] + number_errors
            notes = []
            if post['source_kind'] == '재구성':
                (notes if config.get('allow_reconstructed_rank') else review).append('기준일 순위가 사후 재구성본(backfilled): 당시 상장폐지 종목 누락 가능, KRX 단독 근사 거래대금 필터, '
                              '당일 KIS 통합 순위 스냅샷 없음. 필요 자료: 기준일 전종목 KRX+NXT 시세 또는 보관 스냅샷')
            hard = [m for m in review if not STOCK_LEVEL_ISSUE.search(m)]
            status = REVIEW if hard else READY
            report['posts'][post_key] = {
                'status': status, 'source_kind': post['source_kind'], 'source_paths': post['source_paths'],
                'rank_scope': post['rank_scope'], 'rank_basis': post['rank_basis'],
                'base_date': post.get('base_date'), 'calendar_target': post.get('calendar_target'),
                'issues': review, 'notes': notes,
            }
            state[key] = {'status': status}
            print(f'{post_key}: {status} ({len(review)}건)')
    finally:
        src.close()
    os.makedirs(out_root, exist_ok=True)
    write_json(os.path.join(out_root, 'validation.json'), report)
    feed_preview(out_root, config, report)
    save_state(state)
    return report


def run_weekly(sat_str):
    """토요일 날짜 폴더에 weekly 6장. 일간 run()과 같은 검증·상태 기록을 쓰고, validation.json에는 weekly 칸만 갱신한다."""
    config = load_json(CONFIG_PATH)
    account = config['publish'].get('account_username') or config['instagram_handle']
    prepare_brand(config)
    state = load_state()
    out_root = os.path.join(OUTPUT_ROOT, sat_str)
    key = state_key(account, sat_str, 'weekly')
    report_path = os.path.join(out_root, 'validation.json')
    report = load_json(report_path) if os.path.exists(report_path) else {
        'date': sat_str, 'mode': 'dry-run', 'config_ok': check_config(config), 'posts': {}}
    if state.get(key, {}).get('status') == 'published':
        report['posts']['weekly'] = {'status': 'skipped_published'}
        return report
    _, monday, friday = week_of_saturday(sat_str)
    src = Sources()
    issues = []
    try:
        series = src.index_series(friday, days=40)
        post = build_weekly(sat_str, src, series, issues)
    finally:
        src.close()
    if post is None:
        report['posts']['weekly'] = {'status': REVIEW, 'issues': issues}
        state[key] = {'status': REVIEW}
    else:
        slides, caption = today_slides(post, account), weekly_caption(post)
        out_dir = os.path.join(out_root, 'weekly')
        os.makedirs(out_dir, exist_ok=True)
        overflow = render(slides, out_dir)
        with open(os.path.join(out_dir, 'caption.txt'), 'w', encoding='utf-8') as f:
            f.write(caption)
        write_json(os.path.join(out_dir, 'data.json'), post)
        review = issues + [f'레이아웃 넘침 {o}' for o in overflow] + check_numbers(slides, caption, post)
        status = REVIEW if [m for m in review if not STOCK_LEVEL_ISSUE.search(m)] else READY
        report['posts']['weekly'] = {'status': status, 'week': post['week'], 'source_paths': post['source_paths'],
                                     'rank_scope': post['rank_scope'], 'rank_basis': post['rank_basis'], 'issues': review}
        state[key] = {'status': status}
    print(f"weekly: {report['posts']['weekly']['status']} ({len(report['posts']['weekly'].get('issues', []))}건)")
    os.makedirs(out_root, exist_ok=True)
    write_json(report_path, report)
    save_state(state)
    return report


def feed_preview(out_root, config, report):
    """게시 순서(오늘→3개월→6개월)대로 올렸을 때의 프로필 격자. 최신 게시물이 왼쪽에 온다."""
    from PIL import Image
    from playwright.sync_api import sync_playwright
    cells = ''
    for post_key in ('m6', 'm3', 'today'):
        cover = os.path.join(out_root, post_key, '01.png')
        if not os.path.exists(cover):
            continue
        with Image.open(cover) as im:
            uri = _data_uri(im.convert('RGB').resize((540, 675), Image.LANCZOS), 'JPEG')
        waiting = report['posts'].get(post_key, {}).get('status') == REVIEW
        flag = '<div class="flag">검토 대기</div>' if waiting else ''
        cells += f'<div class="cell"><img src="{uri}">{flag}</div>'
    avatar = BRAND['face'] or ''
    bio = '<br>'.join(esc(x) for x in config['profile_bio'])
    doc = (f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>'
           '*{box-sizing:border-box;margin:0;padding:0;word-break:keep-all}'
           'body{width:1080px;background:#0c1014;color:#f5f5f5;font-family:"Malgun Gothic",sans-serif}'
           '.p{display:flex;gap:64px;padding:56px 72px 48px;align-items:center}'
           '.p img{width:220px;height:220px;border-radius:50%;background:#fff;object-fit:cover}'
           '.u{font-size:38px;font-weight:800}.d{font-size:28px;font-weight:700;margin-top:10px}'
           '.c{font-size:27px;font-weight:700;margin-top:18px}.b{font-size:27px;line-height:1.45;margin-top:18px}'
           '.g{display:grid;grid-template-columns:repeat(3,1fr);gap:4px}'
           '.cell{position:relative;aspect-ratio:3/4;overflow:hidden}.cell img{width:100%;height:100%;object-fit:cover;display:block}'
           '.flag{position:absolute;right:10px;top:10px;background:#d3263a;color:#fff;font-size:24px;font-weight:800;padding:4px 12px;border-radius:8px}'
           f'</style></head><body><div class="p"><img src="{avatar}"><div>'
           f'<div class="u">{esc(config["instagram_handle"])}</div><div class="d">{esc(config["display_name"])}</div>'
           f'<div class="c">게시물 3 &nbsp; 팔로워 0 &nbsp; 팔로우 0</div><div class="b">{bio}</div></div></div>'
           f'<div class="g">{cells}</div></body></html>')
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={'width': WIDTH, 'height': 900})
        pg.set_content(doc, wait_until='load')
        pg.screenshot(path=os.path.join(out_root, 'feed_preview.png'), full_page=True)
        browser.close()


def verify_indices(post, src, issues):
    for label, day in (('B', post['base_date']), ('D', post['current_date'])):
        doc = src.stored_indices(day).get('indices') or {}
        for key, values in post['indices'].items():
            stored = (doc.get(key) or {}).get('close')
            live = values['base_close'] if label == 'B' else values['current_close']
            if stored is None or live is None or abs(stored - live) > 0.005:
                issues.append(f'{values["name"]} {label}({day}) 지수 불일치: stock_data {stored}, Naver {live}')


def publish(date_str):
    config = load_json(CONFIG_PATH)
    pub = config['publish']
    if not pub.get('enabled') or not pub.get('account_username'):
        print('발행 비활성: instagram_manggak.json의 publish.enabled와 account_username을 설정해야 합니다.')
        return 2
    state = load_state()
    for post in POSTS:
        key = state_key(pub['account_username'], date_str, post)
        entry = state.get(key, {})
        if entry.get('status') == READY:
            state[key] = {'status': 'upload_pending'}
            print(f'업로드 대기: {post}')
        else:
            print(f'건너뜀: {post} ({entry.get("status")})')
    save_state(state)
    return 0


def mark_published(date_str, post):
    config = load_json(CONFIG_PATH)
    account = config['publish'].get('account_username') or config['instagram_handle']
    state = load_state()
    state[state_key(account, date_str, post)] = {'status': 'published'}
    save_state(state)
    return 0


def main():
    if sys.stdout.encoding != 'utf-8':
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    os.chdir(ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument('date')
    parser.add_argument('--publish', action='store_true')
    parser.add_argument('--mark-published', choices=list(POSTS) + ['weekly'])
    parser.add_argument('--weekly', action='store_true', help='토요일 날짜로 그 주 weekly 카드 생성')
    args = parser.parse_args()
    if args.weekly:
        run_weekly(args.date)
        return 0
    if args.mark_published:
        return mark_published(args.date, args.mark_published)
    if args.publish:
        return publish(args.date)
    run(args.date)
    return 0


if __name__ == '__main__':
    sys.exit(main())
