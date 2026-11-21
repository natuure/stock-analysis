import { useEffect, useMemo, useState } from 'react';
import EarningsTable, { fmtAmt, yoyOf, cellStyle, UP_BG, DOWN_BG, stepOf } from './EarningsTable';

// 상단 "실적 스크리닝" 탭(2026-11-21 도입). 시총 1,000억↑ 전 종목(약 1,175개)의 DART 실적을
// 테마별 요약표 → 종목 순위표(종목을 누르면 최근 8개 분기 펼침) → 테마 분기 추이 히트맵 순으로 보여준다.
// 데이터: /api/getEarningsScreening → stock_fin_summary/latest(전종목실적.py --summary, DATA_PIPELINE.md
// "전종목실적.py" 절). 종목별 기간 값은 histCols 순서 배열로 오고, 지표·합계는 필터와 같이 바뀌어야 해서 여기서 계산한다.
const MODES = [
  { key: 'quarter', label: '최근 분기' },
  { key: 'ttm', label: '최근 4분기 합' },
  { key: 'annual', label: '최근 연간' },
];
const MARKETS = [
  { key: 'all', label: '전체' },
  { key: 'KOSPI', label: '코스피' },
  { key: 'KOSDAQ', label: '코스닥' },
];
const STOCK_COLS = [
  { key: 'cap', label: '시총' },
  { key: 'rev', label: '매출' },
  { key: 'revY', label: '매출 YoY' },
  { key: 'op', label: '영업이익' },
  { key: 'opY', label: '영업이익 YoY' },
  { key: 'margin', label: '영업이익률' },
  { key: 'ni', label: '순이익' },
  { key: 'roe', label: 'ROE' },
];
const THEME_COLS = [
  { key: 'n', label: '종목수' },
  { key: 'rev', label: '매출 합' },
  { key: 'revY', label: '매출 YoY' },
  { key: 'op', label: '영업이익 합' },
  { key: 'opY', label: '영업이익 YoY' },
  { key: 'margin', label: '영업이익률' },
  { key: 'profitRatio', label: '흑자 비율' },
];
const PAGE = 50;
const MIN_REV = 100; // "매출 100억 이상만" (억원, 선택한 기준 기간의 매출)
const OTHER = '기타';
// 영업이익률이 이보다 크면 비교 대상에서 뺀다 — SK스퀘어처럼 지분법이익·배당이 영업수익/영업이익에 잡히는 지주형
// 회사는 이익률이 수천 %로 나와(2026 3Q SK스퀘어 2,605%) 정렬 맨 위를 차지하기 때문. 표에는 "100%↑"로 표시.
const MARGIN_CAP = 100;

const toObj = (cols, arr) => Object.fromEntries(cols.map((k, i) => [k, arr[i]]));
const qIndex = (period) => {
  const m = /^(\d{4}) (\d)Q$/.exec(period || '');
  return m ? Number(m[1]) * 4 + Number(m[2]) : null;
};
const sumOf = (ps, k) => (ps.every(p => p[k] != null) ? ps.reduce((s, p) => s + p[k], 0) : null);
const marginOf = (rev, op) => (rev != null && rev > 0 && op != null ? (op / rev) * 100 : null);

// 기준 기간 하나의 지표. 분기는 그 종목의 최신 분기, 4분기 합은 연속된 최근 4개 분기(전년 값도 4개 분기의 전년 동기 합),
// 연간은 최신 사업보고서. ROE는 순이익 ÷ 기말 자본(분기도 연환산 안 함 — 종목스크리닝 실적 분포와 같은 정의).
function metricsOf(s, mode) {
  const { quarter: q, annual: a } = s.fin.hist;
  let p;
  if (mode === 'annual') p = a[a.length - 1];
  else if (mode === 'quarter') p = q[q.length - 1];
  else {
    const last4 = q.slice(-4);
    const idx = last4.map(x => qIndex(x.period));
    if (last4.length < 4 || idx.some((v, i) => v == null || (i && v !== idx[i - 1] + 1))) return null;
    const eq = last4[3].equity;
    const ni = sumOf(last4, 'netIncome');
    p = {
      period: `${last4[0].period}~${last4[3].period.slice(5)}`,
      revenue: sumOf(last4, 'revenue'), revenuePrev: sumOf(last4, 'revenuePrev'),
      opIncome: sumOf(last4, 'opIncome'), opIncomePrev: sumOf(last4, 'opIncomePrev'),
      netIncome: ni, netIncomePrev: sumOf(last4, 'netIncomePrev'), equity: eq,
      roe: ni != null && eq != null && eq > 0 ? Math.round((ni / eq) * 1000) / 10 : null,
    };
  }
  if (!p) return null;
  return {
    period: p.period, rev: p.revenue, revP: p.revenuePrev, op: p.opIncome, opP: p.opIncomePrev,
    ni: p.netIncome, roe: p.roe, margin: marginOf(p.revenue, p.opIncome),
    revY: yoyOf(p.revenue, p.revenuePrev), opY: yoyOf(p.opIncome, p.opIncomePrev),
  };
}

// YoY 정렬 키 — EarningsTable과 같은 순서(흑전 > 증가율 > 적전 > 적지)
const yoyKey = (y) => (!y ? null : y.tag === '흑전' ? Infinity : y.tag === '적전' ? -Infinity : y.tag === '적지' ? -1e12 : y.pct);

function compare(ka, kb, dir) {
  if (ka === kb) return 0;
  if (ka == null) return 1; // 값 없는 종목은 정렬 방향과 상관없이 맨 아래
  if (kb == null) return -1;
  return dir === 'desc' ? kb - ka : ka - kb;
}

const fmtPct = (v) => (v == null ? '–' : `${v.toFixed(1)}%`);
const fmtCap = (eok) => (eok >= 10000 ? `${(eok / 10000).toFixed(1)}조` : `${eok.toLocaleString()}억`);
function YoyText({ y }) {
  if (!y) return <span className="es-muted">–</span>;
  if (y.tag) return <span className={y.tag === '흑전' ? 'es-up' : y.tag === '적전' ? 'es-down' : 'es-muted'}>{y.tag}</span>;
  return <span className={y.pct > 0 ? 'es-up' : y.pct < 0 ? 'es-down' : ''}>{y.pct > 0 ? '+' : ''}{Math.round(y.pct).toLocaleString()}%</span>;
}
function yoyBg(y) {
  if (!y) return undefined;
  if (y.tag === '흑전') return { background: UP_BG[2] };
  if (y.tag === '적전') return { background: DOWN_BG[2] };
  if (y.tag || Math.abs(y.pct) < 5) return undefined;
  return { background: (y.pct > 0 ? UP_BG : DOWN_BG)[stepOf(Math.abs(y.pct))] };
}

// 테마(카테고리)별 합계. 합계는 그 값이 있는 종목만, YoY·영업이익률은 당기·전년(또는 매출·영업이익)이 둘 다 있는 종목만 모아 계산.
function aggregate(rows) {
  const has = (k) => rows.filter(r => r.m && r.m[k] != null);
  const sum = (list, k) => list.reduce((s, r) => s + r.m[k], 0);
  const pair = (a, b) => rows.filter(r => r.m && r.m[a] != null && r.m[b] != null);
  const revPair = pair('rev', 'revP'), opPair = pair('op', 'opP'), mPair = pair('rev', 'op');
  const opList = has('op');
  return {
    n: rows.length,
    rev: has('rev').length ? sum(has('rev'), 'rev') : null,
    op: opList.length ? sum(opList, 'op') : null,
    revY: revPair.length ? yoyOf(sum(revPair, 'rev'), sum(revPair, 'revP')) : null,
    opY: opPair.length ? yoyOf(sum(opPair, 'op'), sum(opPair, 'opP')) : null,
    margin: mPair.length ? marginOf(sum(mPair, 'rev'), sum(mPair, 'op')) : null,
    profitRatio: opList.length ? (opList.filter(r => r.m.op > 0).length / opList.length) * 100 : null,
  };
}
const themeKey = (t, key) => (key === 'revY' || key === 'opY' ? yoyKey(t[key]) : t[key]);

// 종목 행을 눌렀을 때 펼치는 최근 8개 분기 표(행 = 지표, 열 = 분기). 색은 EarningsTable과 같은 규칙.
function QuarterDetail({ stock }) {
  const qs = stock.fin.hist.quarter;
  if (!qs.length) return <div className="es-detail-empty">분기 보고서가 없습니다.</div>;
  const rows = [
    { key: 'revenue', label: '매출' },
    { key: 'opIncome', label: '영업이익' },
    { key: 'margin', label: '영업이익률' },
    { key: 'netIncome', label: '순이익' },
    { key: 'roe', label: 'ROE' },
  ];
  return (
    <div className="es-detail">
      <table className="es-detail-table">
        <thead>
          <tr><th>{stock.name}</th>{qs.map(p => <th key={p.period}>{p.period}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map(r => (
            <tr key={r.key}>
              <th>{r.label}</th>
              {qs.map(p => {
                if (r.key === 'margin') {
                  const m = marginOf(p.revenue, p.opIncome);
                  return <td key={p.period}>{fmtPct(m)}</td>;
                }
                if (r.key === 'roe') {
                  return <td key={p.period} style={cellStyle('roe', 'quarter', p) || undefined}>{p.roe == null ? '–' : p.roe.toFixed(1)}</td>;
                }
                const y = yoyOf(p[r.key], p[`${r.key}Prev`]);
                return (
                  <td key={p.period} style={cellStyle(r.key, 'quarter', p) || undefined}>
                    <span className="scr-et-v">{fmtAmt(p[r.key])}</span>
                    {y && <em className="scr-et-y">{y.tag || `${y.pct > 0 ? '+' : ''}${Math.round(y.pct).toLocaleString()}%`}</em>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="es-detail-note">금액 억원(1조 이상은 조) · 배경 = 전년 동기 대비 증감(빨강 증가 / 파랑 감소) · ROE는 분기 순이익 ÷ 기말 자본(연환산 안 함)</div>
    </div>
  );
}

export default function EarningsScreeningView() {
  const [summary, setSummary] = useState(null);
  const [status, setStatus] = useState('loading');
  const [mode, setMode] = useState('quarter');
  const [market, setMarket] = useState('all');
  const [cat, setCat] = useState('all');
  const [query, setQuery] = useState('');
  const [minRev, setMinRev] = useState(false);
  const [sort, setSort] = useState({ key: 'op', dir: 'desc' });
  const [themeSort, setThemeSort] = useState({ key: 'op', dir: 'desc' });
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState(null);

  useEffect(() => {
    fetch('/api/getEarningsScreening')
      .then(r => r.json())
      .then(({ summary }) => { setSummary(summary); setStatus('ready'); })
      .catch(() => setStatus('error'));
  }, []);

  const stocks = useMemo(() => {
    if (!summary) return [];
    const cols = summary.histCols;
    return summary.stocks.map(s => ({
      code: s.c, name: s.n, market: s.mk, marcap: s.cap, 카테고리: s.cat,
      fin: { hist: { quarter: s.q.map(r => toObj(cols, r)), annual: s.a.map(r => toObj(cols, r)) } },
    }));
  }, [summary]);

  // 시장·매출 필터까지 적용한 행(테마 요약표의 모집단). 테마·검색은 아래 순위표에만 적용.
  const base = useMemo(() => stocks
    .filter(s => market === 'all' || s.market === market)
    .map(s => ({ s, m: metricsOf(s, mode) }))
    .filter(r => !minRev || (r.m && r.m.rev != null && r.m.rev >= MIN_REV)), [stocks, market, mode, minRev]);

  // 분기 기준에서 가장 많은 종목의 최신 분기(예: 2026 3Q) — 이보다 오래된 분기를 쓰는 종목엔 표시를 붙인다.
  const mainPeriod = useMemo(() => {
    const cnt = {};
    base.forEach(r => { if (r.m) cnt[r.m.period] = (cnt[r.m.period] || 0) + 1; });
    return Object.entries(cnt).sort((a, b) => b[1] - a[1])[0]?.[0] || null;
  }, [base]);

  const themes = useMemo(() => {
    const groups = {};
    base.forEach(r => { (groups[r.s.카테고리] ||= []).push(r); });
    const list = Object.entries(groups).map(([name, rows]) => ({ name, ...aggregate(rows) }));
    const named = list.filter(t => t.name !== OTHER)
      .sort((a, b) => compare(themeKey(a, themeSort.key), themeKey(b, themeSort.key), themeSort.dir));
    return [...named, ...list.filter(t => t.name === OTHER)];
  }, [base, themeSort]);
  const total = useMemo(() => aggregate(base), [base]);

  const ranked = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = base.filter(r => (cat === 'all' || r.s.카테고리 === cat) && (!q || r.s.name.toLowerCase().includes(q)));
    const keyOf = (r) => {
      if (sort.key === 'cap') return r.s.marcap;
      if (!r.m) return null;
      if (sort.key === 'margin' && r.m.margin > MARGIN_CAP) return null;
      return sort.key === 'revY' || sort.key === 'opY' ? yoyKey(r.m[sort.key]) : r.m[sort.key];
    };
    return [...list].sort((a, b) => compare(keyOf(a), keyOf(b), sort.dir));
  }, [base, cat, query, sort]);

  const resetPage = () => { setLimit(PAGE); setOpen(null); };
  const clickSort = (key) => {
    setSort(s => (s.key === key ? { key, dir: s.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: 'desc' }));
    resetPage();
  };
  const clickThemeSort = (key) => setThemeSort(s => (s.key === key ? { key, dir: s.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: 'desc' }));
  const pickCat = (c) => { setCat(prev => (prev === c ? 'all' : c)); resetPage(); };
  const arrow = (st, key) => (st.key === key ? (st.dir === 'desc' ? ' ▼' : ' ▲') : '');

  const body = () => {
    if (status === 'loading') return <div className="tab-placeholder">불러오는 중...</div>;
    if (status === 'error') return <div className="tab-placeholder">조회 중 오류가 발생했습니다.</div>;
    if (!summary) return <div className="tab-placeholder">실적 데이터가 아직 없습니다. python 전종목실적.py --summary 를 먼저 실행해 주세요.</div>;

    const catStocks = cat === 'all' ? [] : base.filter(r => r.s.카테고리 === cat).map(r => r.s);
    const modeLabel = MODES.find(m => m.key === mode).label;
    return (
      <>
        <p className="scr-conditions">대상: {summary.condition} · {summary.universeAsOf} 기준 · DART 정기보고서(연결 우선, 없으면 별도)</p>

        <div className="scr-summary">
          <div className="card scr-stat">
            <div className="scr-stat-label">수집 종목</div>
            <div className="scr-stat-value">{summary.count.toLocaleString()}<small>개</small></div>
            <div className="scr-stat-sub flat">대상 {summary.universeCount.toLocaleString()}개</div>
          </div>
          <div className="card scr-stat">
            <div className="scr-stat-label">{modeLabel} 기준</div>
            <div className="scr-stat-value scr-stat-text">{mode === 'ttm' ? '4개 분기' : mainPeriod || '-'}</div>
            <div className="scr-stat-sub flat">{mode === 'ttm' ? (mainPeriod || '') : '종목 대부분의 최신 기간'}</div>
          </div>
          <div className="card scr-stat">
            <div className="scr-stat-label">DART 수집일</div>
            <div className="scr-stat-value scr-stat-text">{summary.fetchedTo ? summary.fetchedTo.slice(5).replace('-', '.') : '-'}</div>
            <div className="scr-stat-sub flat">분기보고서 시즌마다 갱신</div>
          </div>
        </div>

        <div className="es-controls card">
          <div className="es-control-row">
            <span className="es-control-label">기준 기간</span>
            <div className="scr-earn-tabs">
              {MODES.map(m => (
                <button key={m.key} className={`scr-week-btn${mode === m.key ? ' active' : ''}`}
                  onClick={() => { setMode(m.key); resetPage(); }}>{m.label}</button>
              ))}
            </div>
          </div>
          <div className="es-control-row">
            <span className="es-control-label">시장</span>
            <div className="scr-earn-tabs">
              {MARKETS.map(m => (
                <button key={m.key} className={`scr-chip-btn${market === m.key ? ' active' : ''}`}
                  onClick={() => { setMarket(m.key); resetPage(); }}>{m.label}</button>
              ))}
            </div>
            <label className="es-check">
              <input type="checkbox" checked={minRev} onChange={e => { setMinRev(e.target.checked); resetPage(); }} />
              매출 {MIN_REV}억 이상만
            </label>
          </div>
          <div className="es-control-row es-chips-row">
            <span className="es-control-label">테마</span>
            <div className="es-chips">
              <button className={`scr-chip-btn${cat === 'all' ? ' active' : ''}`} onClick={() => { setCat('all'); resetPage(); }}>
                전체 {base.length}
              </button>
              {themes.map(t => (
                <button key={t.name} className={`scr-chip-btn${cat === t.name ? ' active' : ''}`} onClick={() => pickCat(t.name)}>
                  {t.name} {t.n}
                </button>
              ))}
            </div>
          </div>
        </div>

        <h3 className="sec-subtitle">테마별 실적 ({modeLabel}) <span className="es-hint">행을 누르면 아래 순위표가 그 테마로 바뀝니다</span></h3>
        <div className="card">
          <div className="scr-et-wrap es-wrap">
            <table className="scr-et-table es-table">
              <thead>
                <tr>
                  <th className="scr-et-name">테마</th>
                  {THEME_COLS.map(c => (
                    <th key={c.key} className="scr-et-period" onClick={() => clickThemeSort(c.key)}>{c.label}{arrow(themeSort, c.key)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr className="es-total">
                  <td className="scr-et-name"><b>전체</b></td>
                  <ThemeCells t={total} />
                </tr>
                {themes.map(t => (
                  <tr key={t.name} className={`es-click${cat === t.name ? ' es-selected' : ''}`} onClick={() => pickCat(t.name)}>
                    <td className="scr-et-name"><b>{t.name}</b></td>
                    <ThemeCells t={t} />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="es-note">금액 억원(1조 이상은 조) · YoY와 영업이익률은 전년 값(또는 매출)이 있는 종목만 합산 · 흑자 비율 = 영업이익 &gt; 0 종목 비중</div>
        </div>

        <h3 className="sec-subtitle">
          종목 순위 — {cat === 'all' ? '전체' : cat} ({ranked.length.toLocaleString()}개)
          <span className="es-hint">열 제목: 큰 순 ↔ 작은 순 · 종목을 누르면 분기 추이</span>
        </h3>
        <div className="card">
          <div className="es-search-row">
            <input className="es-search" type="search" placeholder="종목명 검색" value={query}
              onChange={e => { setQuery(e.target.value); resetPage(); }} />
            {cat !== 'all' && <button className="scr-chip-btn active" onClick={() => pickCat(cat)}>{cat} ✕</button>}
          </div>
          <div className="scr-et-wrap es-wrap es-rank-wrap">
            <table className="scr-et-table es-table">
              <thead>
                <tr>
                  <th className="scr-et-name">종목</th>
                  {STOCK_COLS.map(c => (
                    <th key={c.key} className="scr-et-period" onClick={() => clickSort(c.key)}>{c.label}{arrow(sort, c.key)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ranked.slice(0, limit).map((r, i) => (
                  <StockRow key={r.s.code} r={r} rank={i + 1} mainPeriod={mode === 'ttm' ? null : mainPeriod}
                    open={open === r.s.code} onToggle={() => setOpen(o => (o === r.s.code ? null : r.s.code))} />
                ))}
              </tbody>
            </table>
          </div>
          {ranked.length > limit && (
            <button className="es-more" onClick={() => setLimit(l => l + PAGE)}>
              더 보기 ({limit.toLocaleString()} / {ranked.length.toLocaleString()})
            </button>
          )}
        </div>

        <h3 className="sec-subtitle">테마 분기 추이{cat !== 'all' ? ` — ${cat}` : ''}</h3>
        <div className="card">
          {cat === 'all'
            ? <div className="scr-earn-empty">위에서 테마를 고르면 그 테마 종목들의 기간별 실적 히트맵이 여기에 나옵니다.</div>
            : <EarningsTable key={cat} stocks={catStocks} defaultKind="quarter" />}
        </div>
      </>
    );
  };

  return (
    <main className="screening">
      <h2 className="sec-title">
        실적 스크리닝<span className="sec-sub">시총 1,000억↑ 전 종목 · DART 실적</span>
      </h2>
      {body()}
    </main>
  );
}

function ThemeCells({ t }) {
  return (
    <>
      <td>{t.n.toLocaleString()}</td>
      <td>{fmtAmt(t.rev)}</td>
      <td style={yoyBg(t.revY)}><YoyText y={t.revY} /></td>
      <td>{fmtAmt(t.op)}</td>
      <td style={yoyBg(t.opY)}><YoyText y={t.opY} /></td>
      <td>{fmtPct(t.margin)}</td>
      <td>{t.profitRatio == null ? '–' : `${Math.round(t.profitRatio)}%`}</td>
    </>
  );
}

function StockRow({ r, rank, mainPeriod, open, onToggle }) {
  const { s, m } = r;
  const stale = m && mainPeriod && m.period !== mainPeriod;
  return (
    <>
      <tr className={`es-click${open ? ' es-selected' : ''}`} onClick={onToggle}>
        <td className="scr-et-name">
          <b><i className="es-rank">{rank}</i>{s.name}</b>
          <span>{s.카테고리} · {s.market === 'KOSPI' ? '코스피' : '코스닥'}{stale ? ` · ${m.period}` : ''}</span>
        </td>
        <td>{fmtCap(s.marcap)}</td>
        {!m ? <td colSpan={STOCK_COLS.length - 1} className="es-muted es-na">이 기준 기간의 보고서 없음</td> : (
          <>
            <td>{fmtAmt(m.rev)}</td>
            <td style={yoyBg(m.revY)}><YoyText y={m.revY} /></td>
            <td className={m.op != null && m.op < 0 ? 'es-down' : ''}>{fmtAmt(m.op)}</td>
            <td style={yoyBg(m.opY)}><YoyText y={m.opY} /></td>
            {m.margin > MARGIN_CAP
              ? <td className="es-muted" title={`영업이익률 ${m.margin.toFixed(0)}% — 지분법이익 등이 영업이익에 포함된 지주형 회사로 보여 이익률 비교·정렬에서 제외`}>{MARGIN_CAP}%↑</td>
              : <td className={m.margin != null && m.margin < 0 ? 'es-down' : ''}>{fmtPct(m.margin)}</td>}
            <td className={m.ni != null && m.ni < 0 ? 'es-down' : ''}>{fmtAmt(m.ni)}</td>
            <td className={m.roe != null && m.roe < 0 ? 'es-down' : ''}>{m.roe == null ? '–' : `${m.roe.toFixed(1)}%`}</td>
          </>
        )}
      </tr>
      {open && (
        <tr className="es-detail-row">
          <td colSpan={STOCK_COLS.length + 1}><QuarterDetail stock={s} /></td>
        </tr>
      )}
    </>
  );
}
