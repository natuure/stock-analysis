import { useEffect, useMemo, useState } from 'react';

// 상단 "PER,PBR" 탭(2026-12-19 도입). 실적 스크리닝과 같은 종목(시총 1,000억↑ 약 1,175개)의 현재 PER·PBR을
// 최근 4개 사업연도의 PER·PBR 범위(연도별 시가총액 최저·최고 ÷ 그해 순이익·자본)와 비교한다.
// 데이터: /api/getEarningsScreening?view=valuation → stock_valuation_summary/latest(PER밴드.py --summary,
// DATA_PIPELINE.md "PER밴드.py" 절). 위치(%) = (현재 − 4년 최저) ÷ (4년 최고 − 4년 최저) × 100.
const MARKETS = [
  { key: 'all', label: '전체' },
  { key: 'KOSPI', label: '코스피' },
  { key: 'KOSDAQ', label: '코스닥' },
];
const STOCK_COLS = [
  { key: 'cap', label: '시총' },
  { key: 'per', label: '현재 PER' },
  { key: 'perBand', label: 'PER 4년 범위', sort: false },
  { key: 'perPos', label: 'PER 위치' },
  { key: 'pbr', label: '현재 PBR' },
  { key: 'pbrBand', label: 'PBR 4년 범위', sort: false },
  { key: 'pbrPos', label: 'PBR 위치' },
];
const THEME_COLS = [
  { key: 'n', label: '종목수' },
  { key: 'perPos', label: 'PER 위치 중앙값' },
  { key: 'pbrPos', label: 'PBR 위치 중앙값' },
  { key: 'per', label: 'PER 중앙값' },
  { key: 'pbr', label: 'PBR 중앙값' },
  { key: 'cheap', label: 'PER 4년 최저 아래' },
];
const PAGE = 50;
const OTHER = '기타';

const median = (arr) => {
  const v = arr.filter(x => x != null).sort((a, b) => a - b);
  if (!v.length) return null;
  const m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
};
function compare(ka, kb, dir) {
  if (ka === kb) return 0;
  if (ka == null) return 1;
  if (kb == null) return -1;
  return dir === 'desc' ? kb - ka : ka - kb;
}
const fmtCap = (eok) => (eok >= 10000 ? `${(eok / 10000).toFixed(1)}조` : `${eok.toLocaleString()}억`);
const fmtAmt = (eok) => (eok == null ? '–' : Math.abs(eok) >= 10000 ? `${(eok / 10000).toFixed(1)}조` : `${eok.toLocaleString()}억`);
const fmtPer = (v) => (v == null ? '–' : v >= 100 ? Math.round(v).toLocaleString() : v.toFixed(1));
const fmtPbr = (v) => (v == null ? '–' : v.toFixed(2));

// 위치 배경 — 낮을수록(4년 범위 아래쪽) 파랑, 높을수록 빨강. 25~75%는 색 없음.
function posStyle(p) {
  if (p == null) return undefined;
  if (p < 0) return { background: '#cfe3ff' };
  if (p <= 25) return { background: '#e8f3ff' };
  if (p > 100) return { background: '#ffd6d6' };
  if (p >= 75) return { background: '#fff0f0' };
  return undefined;
}
function PosText({ p }) {
  if (p == null) return <span className="es-muted">–</span>;
  const cls = p < 0 ? 'es-down vb-strong' : p > 100 ? 'es-up vb-strong' : p <= 25 ? 'es-down' : p >= 75 ? 'es-up' : '';
  return <span className={cls}>{p}%</span>;
}

// 4년 범위 막대 — 회색 띠 = 4년 최저~최고, 점 = 현재. 현재가 범위 밖이면 축을 넓혀 점을 띠 바깥에 찍는다.
function BandBar({ lo, hi, cur, pos, fmt }) {
  if (lo == null || hi == null) return <span className="es-muted vb-na">{cur == null ? '–' : '4년 범위 없음'}</span>;
  const min = Math.min(lo, cur ?? lo), max = Math.max(hi, cur ?? hi);
  const span = max - min || 1;
  const x = (v) => ((v - min) / span) * 100;
  const color = pos == null ? '#8b95a1' : pos < 0 || pos <= 25 ? 'var(--c-down)' : pos > 100 || pos >= 75 ? 'var(--c-up)' : '#4e5968';
  return (
    <div className="vb-bar" title={`4년 범위 ${fmt(lo)} ~ ${fmt(hi)} · 현재 ${fmt(cur)}`}>
      <div className="vb-track">
        <div className="vb-band" style={{ left: `${x(lo)}%`, width: `${Math.max(x(hi) - x(lo), 1)}%` }} />
        {cur != null && <div className="vb-dot" style={{ left: `${x(cur)}%`, background: color }} />}
      </div>
      <div className="vb-labels"><span>{fmt(lo)}</span><span>{fmt(hi)}</span></div>
    </div>
  );
}

function aggregate(list) {
  return {
    n: list.length,
    perPos: median(list.map(s => s.perPos)),
    pbrPos: median(list.map(s => s.pbrPos)),
    per: median(list.map(s => s.per)),
    pbr: median(list.map(s => s.pbr)),
    cheap: list.filter(s => s.perPos != null && s.perPos < 0).length,
  };
}

// 종목을 눌렀을 때 펼치는 연도별 표(행 = 연도 + 현재)
function YearDetail({ s, cols }) {
  const rows = s.y.map(r => Object.fromEntries(cols.map((k, i) => [k, r[i]])));
  return (
    <div className="es-detail">
      <table className="es-detail-table">
        <thead>
          <tr><th>{s.n}</th><th>지배주주 순이익</th><th>PER 저점</th><th>PER 고점</th><th>PBR 저점</th><th>PBR 고점</th></tr>
        </thead>
        <tbody>
          {rows.map(r => (
            <tr key={r.year}>
              <th>{r.year}</th>
              <td className={r.ni != null && r.ni < 0 ? 'es-down' : ''}>{fmtAmt(r.ni)}</td>
              <td>{r.perLo == null ? (r.ni != null && r.ni <= 0 ? '적자' : '–') : fmtPer(r.perLo)}</td>
              <td>{r.perHi == null ? (r.ni != null && r.ni <= 0 ? '적자' : '–') : fmtPer(r.perHi)}</td>
              <td>{fmtPbr(r.pbrLo)}</td>
              <td>{fmtPbr(r.pbrHi)}</td>
            </tr>
          ))}
          <tr className="vb-now">
            <th>현재</th>
            <td className={s.ni != null && s.ni < 0 ? 'es-down' : ''}>{fmtAmt(s.ni)}</td>
            <td colSpan={2}>{s.per == null ? (s.ni != null && s.ni <= 0 ? '적자' : '–') : fmtPer(s.per)}</td>
            <td colSpan={2}>{fmtPbr(s.pbr)}</td>
          </tr>
        </tbody>
      </table>
      <div className="es-detail-note">
        연도별 = 그해 시가총액 최저·최고 ÷ 그해 지배주주 순이익(PER)·연말 지배주주 자본(PBR) ·
        현재 = 최신 시가총액 ÷ 최근 4개 분기 순이익({s.p})·최신 분기말 자본({fmtAmt(s.eq)})
      </div>
    </div>
  );
}

export default function ValuationView() {
  const [summary, setSummary] = useState(null);
  const [status, setStatus] = useState('loading');
  const [market, setMarket] = useState('all');
  const [cat, setCat] = useState('all');
  const [query, setQuery] = useState('');
  const [profitOnly, setProfitOnly] = useState(false);
  const [sort, setSort] = useState({ key: 'perPos', dir: 'asc' });
  const [themeSort, setThemeSort] = useState({ key: 'perPos', dir: 'asc' });
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState(null);

  useEffect(() => {
    fetch('/api/getEarningsScreening?view=valuation')
      .then(r => r.json())
      .then(({ summary }) => { setSummary(summary); setStatus('ready'); })
      .catch(() => setStatus('error'));
  }, []);

  const base = useMemo(() => (summary ? summary.stocks : [])
    .filter(s => market === 'all' || s.mk === market)
    .filter(s => !profitOnly || s.per != null), [summary, market, profitOnly]);

  const themes = useMemo(() => {
    const groups = {};
    base.forEach(s => { (groups[s.cat] ||= []).push(s); });
    const list = Object.entries(groups).map(([name, rows]) => ({ name, ...aggregate(rows) }));
    const named = list.filter(t => t.name !== OTHER)
      .sort((a, b) => compare(a[themeSort.key], b[themeSort.key], themeSort.dir));
    return [...named, ...list.filter(t => t.name === OTHER)];
  }, [base, themeSort]);
  const total = useMemo(() => aggregate(base), [base]);

  const ranked = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = base.filter(s => (cat === 'all' || s.cat === cat) && (!q || s.n.toLowerCase().includes(q)));
    return [...list].sort((a, b) => compare(a[sort.key], b[sort.key], sort.dir));
  }, [base, cat, query, sort]);

  const resetPage = () => { setLimit(PAGE); setOpen(null); };
  // 위치·PER·PBR은 낮은 순(싼 순)이 먼저, 시총은 큰 순이 먼저
  const firstDir = (key) => (key === 'cap' || key === 'n' || key === 'cheap' ? 'desc' : 'asc');
  const flip = (st, key) => (st.key === key ? { key, dir: st.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: firstDir(key) });
  const clickSort = (key) => { setSort(s => flip(s, key)); resetPage(); };
  const clickThemeSort = (key) => setThemeSort(s => flip(s, key));
  const pickCat = (c) => { setCat(prev => (prev === c ? 'all' : c)); resetPage(); };
  const arrow = (st, key) => (st.key === key ? (st.dir === 'desc' ? ' ▼' : ' ▲') : '');

  const body = () => {
    if (status === 'loading') return <div className="tab-placeholder">불러오는 중...</div>;
    if (status === 'error') return <div className="tab-placeholder">조회 중 오류가 발생했습니다.</div>;
    if (!summary) return <div className="tab-placeholder">PER·PBR 데이터가 아직 없습니다. python PER밴드.py --weekly 를 먼저 실행해 주세요.</div>;
    const [y0, y1] = summary.bandYears || [];
    return (
      <>
        <p className="scr-conditions">대상: {summary.condition} · {summary.universeAsOf} 기준 · DART 사업·분기보고서(연결 우선, 없으면 별도) 지배주주 기준</p>

        <div className="scr-summary">
          <div className="card scr-stat">
            <div className="scr-stat-label">수집 종목</div>
            <div className="scr-stat-value">{summary.count.toLocaleString()}<small>개</small></div>
            <div className="scr-stat-sub flat">대상 {summary.universeCount.toLocaleString()}개</div>
          </div>
          <div className="card scr-stat">
            <div className="scr-stat-label">비교 기간</div>
            <div className="scr-stat-value scr-stat-text">{y0}~{y1}</div>
            <div className="scr-stat-sub flat">최근 4개 사업연도</div>
          </div>
          <div className="card scr-stat">
            <div className="scr-stat-label">시가총액 기준일</div>
            <div className="scr-stat-value scr-stat-text">{summary.capDate ? summary.capDate.slice(5).replace('-', '.') : '-'}</div>
            <div className="scr-stat-sub flat">매주 갱신</div>
          </div>
        </div>

        <div className="es-controls card">
          <div className="es-control-row">
            <span className="es-control-label">시장</span>
            <div className="scr-earn-tabs">
              {MARKETS.map(m => (
                <button key={m.key} className={`scr-chip-btn${market === m.key ? ' active' : ''}`}
                  onClick={() => { setMarket(m.key); resetPage(); }}>{m.label}</button>
              ))}
            </div>
            <label className="es-check">
              <input type="checkbox" checked={profitOnly} onChange={e => { setProfitOnly(e.target.checked); resetPage(); }} />
              최근 4분기 흑자만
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

        <h3 className="sec-subtitle">테마별 위치 <span className="es-hint">행을 누르면 아래 표가 그 테마로 바뀝니다</span></h3>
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
          <div className="es-note">위치 0% = 4년 중 가장 쌌던 수준, 100% = 가장 비쌌던 수준 · 0% 미만은 4년 최저보다 싸고 100% 초과는 최고보다 비쌈 · 중앙값은 값이 있는 종목만</div>
        </div>

        <h3 className="sec-subtitle">
          종목별 PER·PBR — {cat === 'all' ? '전체' : cat} ({ranked.length.toLocaleString()}개)
          <span className="es-hint">열 제목: 낮은 순 ↔ 높은 순 · 종목을 누르면 연도별 값</span>
        </h3>
        <div className="card">
          <div className="es-search-row">
            <input className="es-search" type="search" placeholder="종목명 검색" value={query}
              onChange={e => { setQuery(e.target.value); resetPage(); }} />
            {cat !== 'all' && <button className="scr-chip-btn active" onClick={() => pickCat(cat)}>{cat} ✕</button>}
          </div>
          <div className="scr-et-wrap es-wrap es-rank-wrap">
            <table className="scr-et-table es-table vb-table">
              <thead>
                <tr>
                  <th className="scr-et-name">종목</th>
                  {STOCK_COLS.map(c => (
                    <th key={c.key} className="scr-et-period" onClick={c.sort === false ? undefined : () => clickSort(c.key)}>
                      {c.label}{arrow(sort, c.key)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ranked.slice(0, limit).map((s, i) => (
                  <StockRow key={s.c} s={s} rank={i + 1} cols={summary.yCols}
                    open={open === s.c} onToggle={() => setOpen(o => (o === s.c ? null : s.c))} />
                ))}
              </tbody>
            </table>
          </div>
          {ranked.length > limit && (
            <button className="es-more" onClick={() => setLimit(l => l + PAGE)}>
              더 보기 ({limit.toLocaleString()} / {ranked.length.toLocaleString()})
            </button>
          )}
          <div className="es-note">
            시가총액 기준: PER = 시가총액 ÷ 지배주주 순이익, PBR = 시가총액 ÷ 지배주주 자본(액면분할·무상증자 영향 없음, 자사주 포함) ·
            4년 범위 = 연도별 저점 중 최저 ~ 고점 중 최고(PER은 흑자 연도만, 2개 연도 이상일 때만 위치 계산) · 막대의 점 = 현재
          </div>
        </div>
      </>
    );
  };

  return (
    <main className="screening">
      <h2 className="sec-title">
        PER·PBR<span className="sec-sub">현재 vs 최근 4년 범위 · 시총 1,000억↑ 전 종목</span>
      </h2>
      {body()}
    </main>
  );
}

function ThemeCells({ t }) {
  const p = (v) => (v == null ? null : Math.round(v));
  return (
    <>
      <td>{t.n.toLocaleString()}</td>
      <td style={posStyle(p(t.perPos))}><PosText p={p(t.perPos)} /></td>
      <td style={posStyle(p(t.pbrPos))}><PosText p={p(t.pbrPos)} /></td>
      <td>{fmtPer(t.per)}</td>
      <td>{fmtPbr(t.pbr)}</td>
      <td>{t.cheap ? `${t.cheap}개` : '–'}</td>
    </>
  );
}

function StockRow({ s, rank, cols, open, onToggle }) {
  return (
    <>
      <tr className={`es-click${open ? ' es-selected' : ''}`} onClick={onToggle}>
        <td className="scr-et-name">
          <b><i className="es-rank">{rank}</i>{s.n}</b>
          <span>{s.cat} · {s.mk === 'KOSPI' ? '코스피' : '코스닥'}</span>
        </td>
        <td>{fmtCap(s.cap)}</td>
        <td>{s.per == null ? <span className="es-muted">{s.ni != null && s.ni <= 0 ? '적자' : '–'}</span> : fmtPer(s.per)}</td>
        <td className="vb-cell"><BandBar lo={s.perLo} hi={s.perHi} cur={s.per} pos={s.perPos} fmt={fmtPer} /></td>
        <td style={posStyle(s.perPos)}><PosText p={s.perPos} /></td>
        <td>{fmtPbr(s.pbr)}</td>
        <td className="vb-cell"><BandBar lo={s.pbrLo} hi={s.pbrHi} cur={s.pbr} pos={s.pbrPos} fmt={fmtPbr} /></td>
        <td style={posStyle(s.pbrPos)}><PosText p={s.pbrPos} /></td>
      </tr>
      {open && (
        <tr className="es-detail-row">
          <td colSpan={STOCK_COLS.length + 1}><YearDetail s={s} cols={cols} /></td>
        </tr>
      )}
    </>
  );
}
