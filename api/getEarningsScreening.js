const { MongoClient } = require('mongodb');

let client = null;
async function getDb() {
  if (!client) {
    client = new MongoClient(process.env.MONGODB_URI);
    await client.connect();
  }
  return client.db();
}

// "실적 스크리닝" 탭 전용(2026-11-21 도입) — 전종목실적.py --summary가 만드는 stock_fin_summary/latest
// 문서 하나를 그대로 반환한다. 종목별 기간 값은 histCols 순서의 배열(q = 최근 8개 분기, a = 최근 3개년)로
// 압축돼 있고, 지표·테마별 합계 계산은 프론트엔드(EarningsScreeningView.jsx)가 한다.
// 데이터는 분기보고서 시즌에만 바뀌므로 CDN에 1시간 캐시한다.
module.exports = async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  if (req.method === 'OPTIONS') return res.status(200).end();
  if (req.method !== 'GET') return res.status(405).end();

  try {
    const db = await getDb();
    // ?view=valuation → "PER,PBR" 탭(2026-12-19 도입, PER밴드.py --summary가 만드는 stock_valuation_summary/latest).
    // Vercel Hobby 함수 12개 제한 때문에 새 파일 대신 이 함수에 붙였다.
    const coll = req.query && req.query.view === 'valuation' ? 'stock_valuation_summary' : 'stock_fin_summary';
    const doc = await db.collection(coll).findOne({ _id: 'latest' });
    if (!doc) return res.json({ summary: null });
    res.setHeader('Cache-Control', 's-maxage=3600, stale-while-revalidate=86400');
    return res.json({ summary: doc });
  } catch (e) {
    return res.status(500).json({ error: e.message });
  }
};
