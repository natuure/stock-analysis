import json
import os
import tempfile
import unittest
from unittest import mock

import 인스타그램망각 as M


class FakeSrc:
    delisted = {'999990': {'market': 'KOSDAQ', 'date': '2026-10-01', 'reason': '합병'}}

    def __init__(self, prices):
        self.prices = prices

    def market_of(self, code):
        return 'KOSDAQ'

    def price_on(self, code, day):
        return self.prices[(code, day)]


def quote(close, adj=None, change=0.0, volume=100.0, day='20260101'):
    return {'ok': True, 'name': None, 'last_date': day, 'close': close, 'adj_close': close if adj is None else adj,
            'change': change, 'volume': volume, 'trading_value_won': 1.0}


class Calc(unittest.TestCase):
    INDICES = {'kosdaq': {'name': '코스닥', 'return': 5.0}, 'kospi': {'name': '코스피', 'return': 1.0}}

    def row(self, prices, code='000001', rate=20.0):
        src = FakeSrc(prices)
        return M.track_row({'rank': 1, 'changeRate': rate}, code, '가상', 'B', 'D', src, self.INDICES, {})

    def test_handoff_example(self):
        r = self.row({('000001', 'B'): quote(10000), ('000001', 'D'): quote(8000, change=200)})
        self.assertAlmostEqual(r['period_return'], -20.0)
        self.assertEqual(M.fmt_pct(r['period_return']), '−20.00%')
        self.assertEqual(M.fmt_signed_won(r['today_change']), '+200원')
        self.assertEqual(M.fmt_pct(r['today_rate']), '+2.56%')
        self.assertEqual(M.fmt_pp(r['vs_index']), '−25.00%p')
        self.assertFalse(r['capital_change'])

    def test_past_news_requires_named_article(self):
        prices = {('000001', 'B'): quote(10000), ('000001', 'D'): quote(8000, change=200)}
        src = FakeSrc(prices)
        reasons = {'가상': {'상승원인': '수주 공시가 부각되며 +20.0% 급등'}}
        hit = M.track_row({'rank': 1, 'changeRate': 20.0}, '000001', '가상', 'B', 'D', src, self.INDICES, reasons,
                          {'가상': [{'title': '가상 수주 공시', 'description': ''}]})
        miss = M.track_row({'rank': 1, 'changeRate': 20.0}, '000001', '가상', 'B', 'D', src, self.INDICES, reasons,
                           {'가상': [{'title': '다른 회사 소식', 'description': ''}]})
        self.assertEqual(hit['news_line'], '수주 공시가 부각되며 급등')
        self.assertIsNone(miss['news_line'])

    def test_split_uses_adjusted(self):
        r = self.row({('000001', 'B'): quote(477000, adj=265061), ('000001', 'D'): quote(172600, change=-8300)})
        self.assertTrue(r['capital_change'])
        self.assertAlmostEqual(r['period_return'], (172600 / 265061 - 1) * 100)
        self.assertEqual(r['base_close'], 477000)

    def test_delisted_kept_with_reason(self):
        r = self.row({('999990', 'B'): quote(5000), ('999990', 'D'): {'ok': False, 'name': None, 'last_date': '20260930', 'error': None}}, code='999990')
        self.assertEqual(r['missing_reason'], '상장폐지(2026-10-01)')
        self.assertIsNone(r['period_return'])
        self.assertEqual(r['base_close'], 5000)

    def test_missing_quote(self):
        r = self.row({('000001', 'B'): quote(5000), ('000001', 'D'): {'ok': False, 'name': None, 'last_date': '20260930', 'error': None}})
        self.assertIn('오늘 시세 없음', r['missing_reason'])

    def test_suspended(self):
        r = self.row({('000001', 'B'): quote(5000), ('000001', 'D'): quote(5000, volume=0)})
        self.assertIn('거래정지', r['missing_reason'])
        self.assertIsNone(r['period_return'])

    def test_summary_denominator(self):
        rows = [{'period_return': 10.0, 'vs_index': 1.0}, {'period_return': -5.0, 'vs_index': -1.0},
                {'period_return': 0.0, 'vs_index': None}, {'period_return': None, 'vs_index': None}]
        s = M.summarize(rows)
        self.assertEqual((s['up'], s['flat'], s['down'], s['excluded']), (1, 1, 1, 1))
        self.assertEqual((s['beat_index'], s['comparable']), (1, 2))
        self.assertEqual(s['median'], 0.0)


class Headline(unittest.TestCase):
    def test_direction(self):
        down, up = {'return': -5.0}, {'return': 3.0}
        self.assertEqual(M.market_headline(3, down, down), '3개월 동안 시장은 이만큼 빠졌어요')
        self.assertEqual(M.market_headline(6, up, up), '6개월 동안 시장은 이만큼 올랐어요')
        self.assertEqual(M.market_headline(3, up, down), '3개월 동안 시장은 이만큼 움직였어요')


class PastNews(unittest.TestCase):
    def test_keeps_reason_and_removes_rate(self):
        self.assertEqual(M.past_reason('자사주 매입 소식에 19.1% 급등했다.'), '자사주 매입 소식에 급등')
        self.assertEqual(M.past_reason('공급계약을 공시하며 상한가를 기록했다. 코스피는 0.1% 올랐다.'), '공급계약을 공시하며 상한가')
        self.assertEqual(M.past_reason('실적 개선 기대에 장중 13%대까지 오르고 14.4%로 마감했다.'), '실적 개선 기대에 상승')

    def test_no_material(self):
        self.assertIsNone(M.past_reason('계열 강세 속에 16.1% 급등했다. 당일 개별 재료는 확인되지 않았다.'))

    def test_long_line_cut_at_connective(self):
        line = M.past_reason('2분기 매출·영업이익이 전년 대비 크게 늘며 역대 최대 실적을 기록한 가운데 스마트 농기계·로봇 사업 기대감이 겹치며 산업용 로봇 테마 매수세가 유입')
        self.assertEqual(line, '2분기 매출·영업이익이 전년 대비 크게 늘며 역대 최대 실적을 기록한 가운데 스마트 농기계·로봇 사업 기대감이 겹침')

    def test_long_line_without_connective_stops_at_word(self):
        line = M.shorten_line('가나다라마바 ' * 20)
        self.assertLessEqual(len(line), M.NEWS_LINE_MAX)
        self.assertTrue(line.endswith('가나다라마바…'))

    def test_today_line_is_limited(self):
        line = M.clean_reason('모회사 수주 소식과 업황 회복 기대가 함께 부각되며 데이터센터 전력 설비 투자 확대 수혜주로 꼽힌 데다 '
                              '해외 고객사 다변화 전망까지 더해지며 상승세를 이어 가는 흐름이 강하게 나타나는 모습이다')
        self.assertLessEqual(len(line), M.NEWS_LINE_MAX)


class ThemeBoard(unittest.TestCase):
    THEMES = [{'테마': '항공', '주요종목': '가(+1.0%), 나(+30.0%), 다(+5.0%), 라(+9.0%)', '핵심재료': '재료'},
              {'테마': '빈칸', '주요종목': '', '핵심재료': '재료'}]

    def test_top_three_by_raw_rate(self):
        raw = {'vol': [{'name': '나', 'changeRate': 29.95}], 'rate': [{'name': '라', 'changeRate': 9.04}]}
        board = M.theme_board(self.THEMES, raw)
        self.assertEqual(len(board), 1)
        self.assertEqual([(s['name'], s['change_rate']) for s in board[0]['stocks']], [('나', 29.95), ('라', 9.04), ('다', 5.0)])

    def test_feed_material_overrides_web_material(self):
        themes = [dict(self.THEMES[0], 피드재료='짧은 재료'), self.THEMES[0]]
        self.assertEqual([b['material'] for b in M.theme_board(themes, {})], ['짧은 재료', '재료'])

    def test_today_has_six_slides_and_board_second(self):
        rows = [{'rank': i + 1, 'name': f'종목{i}', 'change_rate': 1.0, 'market': 'KOSPI', 'trading_value_million': 100,
                 'news_kind': None, 'news_line': '뉴스'} for i in range(20)]
        indices = {k: {'name': k, 'close': 1.0, 'change_rate': 0.1} for k in ('kospi', 'kosdaq')}
        post = {'rows': rows, 'date': '2026-11-10', 'indices': indices, 'rank_scope': '범위',
                'theme_board': M.theme_board(self.THEMES, {})}
        slides = M.today_slides(post, 'manggak')
        self.assertEqual(len(slides), 6)
        self.assertIn('핫한 테마', slides[1])
        self.assertNotIn('겹쳐서 보인 재료', ''.join(slides))


class Dates(unittest.TestCase):
    DAYS = ['2026-02-27', '2026-05-08', '2026-08-07', '2026-11-09']

    def test_month_end_clamp(self):
        self.assertEqual(M.subtract_months('2026-05-31', 3), '2026-02-28')
        self.assertEqual(M.subtract_months('2026-03-31', 1), '2026-02-28')

    def test_weekend_rolls_back(self):
        self.assertEqual(M.resolve_base_date('2026-11-09', 3, self.DAYS), ('2026-08-09', '2026-08-07'))
        self.assertEqual(M.resolve_base_date('2026-11-09', 6, self.DAYS), ('2026-05-09', '2026-05-08'))

    def test_month_end_holiday(self):
        self.assertEqual(M.resolve_base_date('2026-05-31', 3, self.DAYS), ('2026-02-28', '2026-02-27'))


class News(unittest.TestCase):
    def test_no_material(self):
        self.assertIsNone(M.clean_reason('뚜렷한 개별 재료는 확인되지 않았지만 거래량 급증, +16.1% 마감'))

    def test_strip_tail(self):
        line = M.clean_reason('금융권 투자 확대 기대로 기술이 부각되며 +21.6% 급등')
        self.assertNotIn('21.6', line)
        self.assertTrue(line.endswith('부각'))

    def test_evidence_requires_name(self):
        arts = [{'title': '다른 회사 소식', 'description': ''}, {'title': '안랩 강세', 'description': ''}]
        self.assertEqual([a['title'] for a in M.find_evidence('안랩', arts)], ['안랩 강세'])


class Evidence(unittest.TestCase):
    def ev(self, timing, text='안랩 공시 단일판매'):
        return {'title': text, 'description': '', 'timing': timing}

    def test_no_disclosure_phrase_is_not_disclosure(self):
        line = M.clean_reason('통합을 앞두고 재편 기대가 부각되며 상한가(+30.0%), 별도 신규 수주나 호재 공시 없이 57% 급등해 과열 유의')
        self.assertNotIn('공시', line)
        self.assertEqual(M.classify_evidence(line, [self.ev('장 마감 전 공개')]), '기대감')

    def test_disclosure(self):
        self.assertEqual(M.classify_evidence('지분 보유 공시로 부각', [self.ev('장 마감 전 공개')]), '공시')

    def test_after_close_not_presented_as_cause(self):
        self.assertEqual(M.classify_evidence('기대 부각', [self.ev('장 마감 후 공개')]), '마감 후 보도')

    def test_no_dangling_fragment(self):
        self.assertTrue(M.clean_reason('후공정 기대와 저가 매수가 맞물리며 저스템·주성엔지니어링과 동반 강세, 통합 +12.8%').endswith('맞물림'))
        self.assertEqual(M.clean_reason('수요 증가 기대로 장중 13%대 급등 후 일부 반납해 +7.4%'), '수요 증가 기대')


class Status(unittest.TestCase):
    def test_stock_level_issue_only_matches_per_stock_gaps(self):
        self.assertTrue(M.STOCK_LEVEL_ISSUE.search('m6: 가상(000001) 상장폐지(2026-10-01)'))
        self.assertFalse(M.STOCK_LEVEL_ISSUE.search('기준일 순위가 사후 재구성본: 당시 상장폐지 종목 누락 가능'))


class Publish(unittest.TestCase):
    def test_gate_and_no_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, 'c.json')
            base = {'brand': '망각', 'instagram_handle_candidate': 'manggak', 'publish': {'enabled': False, 'account_username': None}}
            with open(cfg, 'w', encoding='utf-8') as f:
                json.dump(base, f)
            with mock.patch.object(M, 'CONFIG_PATH', cfg), mock.patch.object(M, 'OUTPUT_ROOT', tmp), mock.patch.object(M, 'STATE_PATH', os.path.join(tmp, 's.json')):
                self.assertEqual(M.publish('2026-11-09'), 2)
                base['publish'] = {'enabled': True, 'account_username': 'manggak'}
                with open(cfg, 'w', encoding='utf-8') as f:
                    json.dump(base, f)
                M.save_state({'manggak|2026-11-09|today': {'status': 'ready'}, 'manggak|2026-11-09|m3': {'status': 'published'}, 'manggak|2026-11-09|m6': {'status': 'review_required'}})
                M.publish('2026-11-09')
                M.publish('2026-11-09')
                s = M.load_state()
                self.assertEqual(s['manggak|2026-11-09|today']['status'], 'upload_pending')
                self.assertEqual(s['manggak|2026-11-09|m3']['status'], 'published')
                self.assertEqual(s['manggak|2026-11-09|m6']['status'], 'review_required')


class Weekly(unittest.TestCase):
    def test_saturday_maps_to_week(self):
        self.assertEqual(M.week_of_saturday('2026-11-14'), ('2026-W46', '2026-11-09', '2026-11-13'))

    def test_non_saturday_rejected(self):
        with self.assertRaises(SystemExit):
            M.week_of_saturday('2026-11-13')

    def test_analysis_rules(self):
        theme = {'테마': 'AI기판/PCB', '주요종목': '티엘비(+65.5%)', '핵심재료': '기판 수요'}
        ok = {'테마': [dict(theme) for _ in range(6)], '등락률': [{'종목명': '티엘비', '상승원인': '기판 수요'}]}
        issues = []
        M.check_weekly_analysis(ok, ['티엘비'], issues)
        self.assertEqual(issues, [])
        bad = {'테마': [dict(theme, 핵심재료='가' * 51)], '등락률': []}
        M.check_weekly_analysis(bad, ['티엘비'], issues)
        self.assertEqual(len(issues), 3)  # 테마 개수, 핵심재료 길이, 상승원인 누락


class Config(unittest.TestCase):
    def test_brand_and_bio(self):
        self.assertTrue(M.check_config(M.load_json(M.CONFIG_PATH)))


if __name__ == '__main__':
    unittest.main()
