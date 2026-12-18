// 결과 보고서 (명세 docs/specs/03-screens.md 의 S-07).
//
// 결과 조회 응답(M5)과 실제값(M6)으로 HTML 한 장과 CSV 를 만든다.
// 브라우저와 Node 어디서나 돌도록 의존성 없이, 파일이나 네트워크를 건드리지 않는 순수 함수로만 썼다.
// 화면 문구와 표 구성은 docs/dashboard/html/f4_summary.html(결과 요약)을 따르고,
// 그림에 남은 옛 말은 docs/dashboard/README.md 의 "화면 문구"로 바꿨다.

export const LEVELS = ['NONE', 'SMALL', 'MEDIUM', 'LARGE'];
export const LEVEL_NAMES = { NONE: '무대응', SMALL: '덜 바꿈', MEDIUM: '중간', LARGE: '많이 바꿈' };

// 요약 숫자 (명세 6.4). 앞의 여덟 개는 명세, 뒤의 둘은 "제안" 칸이다
export const SUMMARY_FIELDS = [
  'relocations', 'out_of_order', 'blocked', 'load_time_s', 'exit_wait_avg_s', 'exit_wait_max_s',
  'departures', 'moved', 'amr_work_s', 'amr_distance_m',
];

const MINUS = '\u2212';
export const BEFORE_ACTUAL = '실제값 기록 전';

export class ReportError extends Error {
  constructor(message) {
    super(message);
    this.name = 'ReportError';
  }
}

// ---------------------------------------------------------------- 값 다듬기

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

/** 시뮬레이션 시각(초) → `D+1 14:32`. 하루는 86400초, 계획의 첫 차가 0 이다 */
export function formatClock(s) {
  if (!isNum(s)) return '-';
  const t = Math.round(s / 60) * 60;
  const day = Math.floor(t / 86400);
  const rest = t - day * 86400;
  const hh = String(Math.floor(rest / 3600)).padStart(2, '0');
  const mm = String(Math.floor((rest % 3600) / 60)).padStart(2, '0');
  return `D+${day} ${hh}:${mm}`;
}

/** 초 → `2시간 22분`. 분 단위로 반올림한다. 부호는 붙이지 않는다 */
export function formatDuration(s) {
  if (!isNum(s)) return '-';
  const min = Math.round(Math.abs(s) / 60);
  const h = Math.floor(min / 60);
  const m = min % 60;
  if (h && m) return `${h}시간 ${m}분`;
  if (h) return `${h}시간`;
  return `${m}분`;
}

/** m → `412 km`. 10 km 아래는 소수 한 자리 */
export function formatKm(m) {
  if (!isNum(m)) return '-';
  const km = Math.abs(m) / 1000;
  return `${km >= 10 ? Math.round(km).toLocaleString('ko-KR') : km.toFixed(1).replace(/\.0$/, '')} km`;
}

const count = (n, unit) => (isNum(n) ? `${n.toLocaleString('ko-KR')}${unit}` : '-');
const sign = (n) => (n > 0 ? '+' : n < 0 ? MINUS : '');

/** 차이를 `+11분`, `−3회`, 0 이면 `동일` 로 */
function signed(diff, fmt, zeroWord = '동일') {
  if (!isNum(diff)) return '-';
  if (fmt(diff) === fmt(0)) return zeroWord;
  return `${sign(diff)}${fmt(diff)}`;
}

/** 시간이 줄었으면 `2시간 22분 단축`, 늘었으면 `10분 늘어남` */
function saved(diff) {
  if (!isNum(diff)) return '-';
  if (formatDuration(diff) === formatDuration(0)) return '동일';
  return diff > 0 ? `${formatDuration(diff)} 단축` : `${formatDuration(diff)} 늘어남`;
}

function escapeHtml(v) {
  return String(v ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// ---------------------------------------------------------------- 입력 읽기

function jobOf(orderResult, level) {
  return (orderResult.jobs || []).find((j) => j && j.level === level) || null;
}

function summaryOf(job) {
  return job && job.status === 'DONE' && job.summary ? job.summary : null;
}

/**
 * 보고서에 쓸 값만 모은다. 다른 화면(React 등)에서 이 결과로 직접 그려도 된다.
 * 실제값은 두 번째 인자로 주거나, 결과 조회 응답의 `actual` 칸(지우 님 안내: level, summary, 기록 전에는 null)에서 읽는다.
 * 실제값이 없으면(기록 전) 고른 단계는 추천 단계로 하고 실제값은 비운다.
 */
export function reportModel(orderResult, actualArg = undefined) {
  if (!orderResult || typeof orderResult !== 'object' || !Array.isArray(orderResult.jobs)) {
    throw new ReportError('결과 조회 응답에 jobs 목록이 없습니다.');
  }
  for (const j of orderResult.jobs) {
    if (!j || !LEVELS.includes(j.level)) {
      throw new ReportError(`jobs 의 level 은 ${LEVELS.join(', ')} 가운데 하나여야 합니다: ${j && j.level}`);
    }
  }
  const actual = actualArg !== undefined ? actualArg : (orderResult.actual ?? null);
  if (actual && !LEVELS.includes(actual.level)) {
    throw new ReportError(`실제값의 level 은 ${LEVELS.join(', ')} 가운데 하나여야 합니다: ${actual.level}`);
  }
  const level = actual ? actual.level : (orderResult.recommendation && orderResult.recommendation.level) || null;
  const chosen = level ? jobOf(orderResult, level) : null;
  const noneJob = jobOf(orderResult, 'NONE');
  return {
    orderId: orderResult.order_id ?? null,
    baseS: orderResult.base_s ?? null,
    status: orderResult.status ?? null,
    recommendation: orderResult.recommendation ?? null,
    level,
    chosenStatus: chosen ? chosen.status : null,
    failureReason: chosen && chosen.status === 'FAILED' ? chosen.failure_reason || null : null,
    none: summaryOf(noneJob),
    predicted: summaryOf(chosen),
    actual: actual && actual.summary ? actual.summary : null,
    assignments: chosen && Array.isArray(chosen.assignments) ? chosen.assignments : [],
    moves: chosen && Array.isArray(chosen.moves)
      ? chosen.moves.map((m, i) => [m, i]).sort((a, b) => (a[0].order ?? 0) - (b[0].order ?? 0) || a[1] - b[1]).map(([m]) => m)
      : [],
  };
}

/** 세 값(무대응, 예측값, 실제값)에 나오는 배를 계획 출항 순서로 */
function shipsOf(model) {
  const byShip = new Map();
  for (const key of ['none', 'predicted', 'actual']) {
    for (const s of (model[key] && model[key].ships) || []) {
      if (!byShip.has(s.ship)) byShip.set(s.ship, s.planned_s);
    }
  }
  return [...byShip.entries()].sort((a, b) => (a[1] ?? 0) - (b[1] ?? 0) || String(a[0]).localeCompare(String(b[0])))
    .map(([ship, planned]) => ({ ship, planned }));
}

function shipIn(summary, ship) {
  return ((summary && summary.ships) || []).find((s) => s.ship === ship) || null;
}

const field = (summary, name) => (summary && isNum(summary[name]) ? summary[name] : null);
const diff = (a, b) => (isNum(a) && isNum(b) ? a - b : null);

// ---------------------------------------------------------------- 결과 요약 표 (f4_summary.html)

function shipCell(s) {
  if (!s) return { text: '-', cls: '' };
  const cls = s.on_time ? 'ok' : 'bad';
  if (s.on_time && s.expected_s === s.planned_s) return { text: '정시', cls };
  return { text: `${formatClock(s.expected_s)} · ${s.on_time ? '정시' : '지연'}`, cls };
}

/** 표의 줄. 화면 문구는 f4 의 차례를 따르고, 데이터에 없는 "선적 완료 시각" 대신 "선적 소요 시간"을 쓴다 */
export function comparisonRows(model) {
  const { none, predicted, actual } = model;
  const rows = [];
  const lt = (s) => field(s, 'load_time_s');
  rows.push({
    label: '선적 소요 시간',
    values: [none, predicted, actual].map((s) => ({ text: formatDuration(lt(s)), cls: '' })),
    error: signed(diff(lt(actual), lt(predicted)), formatDuration),
    vsNone: saved(diff(lt(none), lt(actual))),
  });
  for (const { ship, planned } of shipsOf(model)) {
    const [n, p, a] = [none, predicted, actual].map((s) => shipIn(s, ship));
    rows.push({
      label: `${ship} 출항 (계획 ${formatClock(planned)})`,
      values: [n, p, a].map(shipCell),
      error: signed(diff(a && a.expected_s, p && p.expected_s), formatDuration),
      vsNone: saved(diff(n && n.expected_s, a && a.expected_s)),
    });
  }
  const simple = [
    ['재배치 차량', 'moved', (v) => count(v, '대'), (d) => signed(d, (x) => count(Math.abs(x), '대'))],
    ['AMR 작업 시간', 'amr_work_s', (v) => (v === 0 ? '0' : formatDuration(v)), (d) => signed(d, formatDuration)],
    ['옮겨 세움', 'relocations', (v) => count(v, '회'), (d) => signed(d, (x) => count(Math.abs(x), '회'))],
    ['AMR 이동 거리', 'amr_distance_m', formatKm, (d) => signed(d, formatKm)],
  ];
  for (const [label, name, fmt, fmtDiff] of simple) {
    const [n, p, a] = [none, predicted, actual].map((s) => field(s, name));
    rows.push({
      label,
      values: [n, p, a].map((v) => ({ text: v === null ? '-' : fmt(v), cls: '' })),
      error: fmtDiff(diff(a, p)),
      vsNone: fmtDiff(diff(a, n)),
    });
  }
  if (!actual) {
    for (const r of rows) {
      r.values[2] = { text: '기록 전', cls: 'mut' };
      r.error = '-';
      r.vsNone = '-';
    }
  }
  return rows;
}

/** 위의 큰 숫자 세 개: 단축 시간, 배 출항, 재배치 차량 */
export function headlineCards(model) {
  const { none, predicted, actual } = model;
  const lt = (s) => field(s, 'load_time_s');
  const cards = [];
  const savedActual = diff(lt(none), lt(actual));
  const savedPredicted = diff(lt(none), lt(predicted));
  cards.push({
    label: '단축 시간',
    value: !actual ? '기록 전' : isNum(savedActual) ? `${savedActual < 0 ? MINUS : ''}${formatDuration(savedActual)}` : '-',
    sub: isNum(savedPredicted) ? `예측 ${savedPredicted < 0 ? MINUS : ''}${formatDuration(savedPredicted)}` : '',
  });
  const ships = shipsOf(model);
  const focus = ships.find(({ ship }) => { const s = shipIn(none, ship); return s && !s.on_time; }) || ships[0];
  if (focus) {
    const a = shipIn(actual, focus.ship) || null;
    const n = shipIn(none, focus.ship);
    let sub = '';
    if (n) {
      const late = isNum(n.expected_s) && isNum(n.planned_s) ? n.expected_s - n.planned_s : null;
      sub = n.on_time ? '무대응 시 정시 출항' : `무대응 시 ${isNum(late) && late > 0 ? `${formatDuration(late)} ` : ''}지연`;
    }
    const value = !actual ? '기록 전' : a ? (a.on_time ? '정시 출항' : '지연 출항') : '-';
    cards.push({ label: `${focus.ship} 출항`, value, sub });
  } else {
    cards.push({ label: '선박 출항', value: actual ? '-' : '기록 전', sub: '' });
  }
  const movedA = field(actual, 'moved');
  const movedP = field(predicted, 'moved');
  cards.push({ label: '재배치 차량', value: actual ? count(movedA, '대') : '기록 전', sub: isNum(movedP) ? `예측 ${count(movedP, '대')}` : '' });
  return cards;
}

// ---------------------------------------------------------------- CSV

function csvCell(v) {
  if (v === null || v === undefined) return '';
  const s = String(v);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function toCsv(header, rows) {
  return [header, ...rows].map((r) => r.map(csvCell).join(',')).join('\n') + '\n';
}

/**
 * 무대응·예측값·실제값 비교. 한 줄에 지표 하나. 값은 다듬지 않은 원래 단위(초, m, 대, 회)다.
 * error = actual - predicted, vs_none = actual - none. 배마다 expected_s 와 on_time 줄이 있다.
 */
export function comparisonCsv(model) {
  const header = ['metric', 'ship', 'none', 'predicted', 'actual', 'error', 'vs_none'];
  const { none, predicted, actual } = model;
  const rows = [];
  for (const name of SUMMARY_FIELDS) {
    const [n, p, a] = [none, predicted, actual].map((s) => field(s, name));
    if (n === null && p === null && a === null) continue;
    rows.push([name, '', n, p, a, diff(a, p), diff(a, n)]);
  }
  for (const { ship, planned } of shipsOf(model)) {
    const [n, p, a] = [none, predicted, actual].map((s) => shipIn(s, ship));
    const ex = (s) => (s && isNum(s.expected_s) ? s.expected_s : null);
    const ot = (s) => (s && typeof s.on_time === 'boolean' ? s.on_time : null);
    rows.push(['planned_s', ship, planned, planned, planned, null, null]);
    rows.push(['expected_s', ship, ex(n), ex(p), ex(a), diff(ex(a), ex(p)), diff(ex(a), ex(n))]);
    rows.push(['on_time', ship, ot(n), ot(p), ot(a), null, null]);
  }
  return toCsv(header, rows);
}

/**
 * 생산계획 수정(칸 배정, assignments). docs/dashboard/api.md 의 `assignments[].vin 또는 seq, slot` 이고,
 * docs/simulation.md 의 parking_assignment.csv 와 같은 내용이다 (제목 `vin,slot` 또는 `seq,slot`).
 * 모두 vin 이 있으면 `vin,slot`, 모두 seq 만 있으면 `seq,slot`, 섞여 있으면 `vin,seq,slot` 이다.
 * 마지막 경우도 Unreal 은 읽는다 (vin 이 있으면 vin 으로, 비었으면 seq 로 찾는다).
 */
export function assignmentsCsv(model) {
  const list = model.assignments;
  const hasVin = (a) => a.vin !== undefined && a.vin !== null && a.vin !== '';
  if (list.every(hasVin)) return toCsv(['vin', 'slot'], list.map((a) => [a.vin, a.slot]));
  if (!list.some(hasVin)) return toCsv(['seq', 'slot'], list.map((a) => [a.seq ?? null, a.slot]));
  return toCsv(['vin', 'seq', 'slot'], list.map((a) => [hasVin(a) ? a.vin : null, a.seq ?? null, a.slot]));
}

/** 재배치 목록(moves). docs/dashboard/api.md 의 `moves[]` 그대로 `order,vin,from_slot,to_slot`, order 순서 */
export function movesCsv(model) {
  return toCsv(['order', 'vin', 'from_slot', 'to_slot'], model.moves.map((m) => [m.order, m.vin, m.from_slot, m.to_slot]));
}

// ---------------------------------------------------------------- HTML

export const REPORT_STYLE = `
/* 팀 대시보드 테마(docs/dashboard/README.md "테마")를 흰 바탕으로 옮긴 것. 배치와 숫자 강조는 docs/dashboard/html/f4_summary.html.
   강조색 선, 패널 왼쪽 세로선 3px, 결과 요약 위쪽 선 3px, 버튼 규칙, 지역 색은 같고, 글자색만 흰 바탕에서 읽히게 짙게 했다.
   스타일은 여기 한 곳이다 (페이지와 "HTML 내보내기" 파일이 같이 쓴다) */
:root{--page:#F3F5F8;--sheet:#FFFFFF;--accent:#FFB300;--accent-text:#9A6700;--text:#1A1F27;--sub:#5F6B7A;--line:#E3E6EA;
 --ok:#1B7F4B;--bad:#C62828;--soft:#8A5A00;--card:#FFF8E6;--us:#4F8EF7;--eu:#22A77A;--me:#DB7A26}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--page);color:var(--text);font-family:Pretendard,"Pretendard Variable","Malgun Gothic","Apple SD Gothic Neo",sans-serif;
 font-size:14px;font-feature-settings:"tnum";padding:32px 16px;min-height:100vh}
/* 결과 요약: 바탕 위에 위쪽 강조색 선 3px */
.sheet{max-width:1420px;margin:0 auto;padding:26px 34px;border-top:3px solid var(--accent);background:var(--sheet);
 box-shadow:0 1px 3px rgba(16,24,40,.08)}
h1{font-size:22px;font-weight:700;letter-spacing:1.5px;color:var(--accent-text)}
/* 패널 제목: 왼쪽 세로선 3px */
h2{font-size:15px;font-weight:700;letter-spacing:1.5px;color:var(--accent-text);margin:30px 0 10px;padding:2px 0 2px 10px;border-left:3px solid var(--accent)}
h2 .meta{letter-spacing:0;font-weight:600}
.head{display:flex;justify-content:space-between;align-items:baseline;gap:16px;flex-wrap:wrap}
.mut{color:var(--sub)}
.meta{font-size:13px} .meta b{color:var(--text)}
/* 큰 숫자 셋 (f4) */
.cards{display:flex;gap:14px;margin-top:20px}
.card{flex:1;border-top:3px solid var(--accent);background:var(--card);padding:12px 16px}
.card .k{font-size:12.5px;color:var(--sub)} .card .v{font-size:30px;font-weight:700;color:var(--text);line-height:1.3}
.card .s{font-size:12.5px;color:var(--soft);min-height:1em}
/* 무대응·예측값·실제값 비교표 (f4) */
table{width:100%;border-collapse:collapse;margin-top:12px}
th{text-align:left;font-weight:500;color:var(--sub);font-size:12.5px;padding:0 8px 8px}
td{padding:11px 8px;font-size:14px;border-top:1px solid var(--line);white-space:nowrap}
th.act{color:var(--accent-text)} td.act{font-size:15px;font-weight:700;color:var(--text)}
td.err{font-size:13px;color:var(--sub)} td.vs{font-size:13.5px;color:var(--soft)}
.list td{padding:7px 8px;font-size:13px}
.list tbody tr:hover td{background:#FAFBFC}
.ok,td.act.ok{color:var(--ok)} .bad,td.act.bad{color:var(--bad)} td.act.mut{color:var(--sub)}
.note{margin-top:10px;font-size:13px}
.foot{margin-top:28px;font-size:12.5px}
/* 수출 지역 (색과 함께 미국, 유럽, 중동 글자를 쓴다) */
.region-us{color:var(--us)} .region-eu{color:var(--eu)} .region-me{color:var(--me)}
/* 버튼: 테두리 1px 40%, 모서리 2px. 켜진 것은 강조색 테두리와 강조색 25% 바탕, 주 버튼은 강조색 바탕에 검은 글자 */
.toolbar{max-width:1420px;margin:0 auto 12px;display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap}
.toolbar button{font:inherit;font-size:13px;color:var(--text);background:var(--sheet);
 border:1px solid rgba(26,31,39,.4);border-radius:2px;padding:7px 14px;cursor:pointer}
.toolbar button:hover,.toolbar button:focus-visible{border-color:var(--accent);background:rgba(255,179,0,.25);outline:none}
.toolbar button.primary{background:var(--accent);border-color:var(--accent);color:#111;font-weight:700}
/* 인쇄, PDF 저장: 흰 종이에 맞춘다 */
@media print{
 body{background:#fff;padding:0;min-height:0}
 .sheet{max-width:none;padding:0;box-shadow:none}
 .card{break-inside:avoid}
 h2{break-after:avoid}
 tr{break-inside:avoid}
 .toolbar{display:none}
}
`;

function td(text, cls = '') {
  return `<td${cls ? ` class="${cls}"` : ''}>${escapeHtml(text)}</td>`;
}

function valueTd(v, extra) {
  const cls = [extra, v.cls].filter(Boolean).join(' ');
  return td(v.text, cls);
}

/** 보고서 본문(`<div class="sheet">`). 페이지에 끼워 넣을 때 쓰고, 스타일은 REPORT_STYLE 이다 */
export function renderSheet(model, { generatedAt = null } = {}) {
  const levelName = model.level ? LEVEL_NAMES[model.level] : '-';
  const meta = [
    model.orderId ? `요청 <b>${escapeHtml(model.orderId)}</b>` : '',
    isNum(model.baseS) ? `기준 시각 <b>${escapeHtml(formatClock(model.baseS))}</b>` : '',
    `선택한 대응안 <b>${escapeHtml(levelName)}</b>`,
    model.recommendation && LEVEL_NAMES[model.recommendation.level]
      ? `추천 <b>${escapeHtml(LEVEL_NAMES[model.recommendation.level])}</b>` : '',
  ].filter(Boolean).join(' · ');

  const notes = [];
  if (model.failureReason || model.chosenStatus === 'FAILED') {
    notes.push(`<p class="note bad">선택한 대응안의 계산이 실패했습니다${model.failureReason ? ` (${escapeHtml(model.failureReason)})` : ''}.</p>`);
  } else if (model.level && !model.predicted) {
    notes.push('<p class="note mut">선택한 대응안의 예측값이 아직 없습니다.</p>');
  }
  if (!model.actual) notes.push(`<p class="note mut">${BEFORE_ACTUAL}</p>`);
  if (!model.none) notes.push('<p class="note mut">무대응의 예측값이 없습니다.</p>');

  const cards = headlineCards(model).map((c) => `<div class="card"><div class="k">${escapeHtml(c.label)}</div>`
    + `<div class="v">${escapeHtml(c.value)}</div><div class="s">${escapeHtml(c.sub)}</div></div>`).join('');

  const rows = comparisonRows(model).map((r) => `<tr>${td(r.label)}${valueTd(r.values[0], 'mut')}`
    + `${valueTd(r.values[1])}${valueTd(r.values[2], 'act')}${td(r.error, 'err')}${td(r.vsNone, 'vs')}</tr>`).join('');

  const assignRows = model.assignments.map((a) => `<tr>${td(a.seq ?? '-')}${td(a.vin ?? '-')}${td(a.slot)}</tr>`).join('');
  const moveRows = model.moves.map((m) => `<tr>${td(m.order)}${td(m.vin)}${td(m.from_slot)}${td(m.to_slot)}</tr>`).join('');
  const empty = (n) => `<tr><td class="mut" colspan="${n}">없음</td></tr>`;

  return `<div class="sheet">
<div class="head"><h1>결과 보고서</h1><div class="mut meta">${meta}</div></div>
${notes.join('\n')}
<h2>결과 요약</h2>
<div class="cards">${cards}</div>
<table class="cmp"><thead><tr><th>지표</th><th>무대응</th><th>예측값</th><th class="act">실제값</th><th>예측 오차</th><th>무대응 대비</th></tr></thead>
<tbody>${rows}</tbody></table>
<h2>생산계획 수정 <span class="mut meta">${model.assignments.length.toLocaleString('ko-KR')}대</span></h2>
<table class="list assignments"><thead><tr><th>순번</th><th>VIN</th><th>배정 칸</th></tr></thead>
<tbody>${assignRows || empty(3)}</tbody></table>
<h2>재배치 목록 <span class="mut meta">${model.moves.length.toLocaleString('ko-KR')}대</span></h2>
<table class="list moves"><thead><tr><th>순서</th><th>VIN</th><th>지금 칸</th><th>옮길 칸</th></tr></thead>
<tbody>${moveRows || empty(4)}</tbody></table>
<p class="foot mut">CSV: comparison.csv, assignments.csv, moves.csv${generatedAt ? ` · 만든 시각 ${escapeHtml(generatedAt)}` : ''}</p>
</div>`;
}

/** 내려받기용 HTML 한 장. 스타일을 안에 담고 밖의 파일이나 스크립트는 쓰지 않는다 */
export function renderHtml(model, options = {}) {
  return `<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escapeHtml(reportTitle(model))}</title>
<style>${REPORT_STYLE}</style></head><body>
${renderSheet(model, options)}
</body></html>
`;
}

export function reportTitle(model) {
  return `결과 보고서${model.orderId ? ` · ${model.orderId}` : ''}`;
}

// ---------------------------------------------------------------- 한 번에

/**
 * @param {object} orderResult 결과 조회 응답 (M5)
 * @param {object|null} [actual] 실제값 (level, summary). 주지 않으면 orderResult.actual 을 쓰고, null 이면 기록 전이다
 * @param {{generatedAt?: string}} options generatedAt 은 꼬리말에 적을 만든 시각 (같은 입력에 같은 결과를 내려고 밖에서 받는다)
 * @returns {{model: object, html: string, files: Record<string, string>}}
 */
export function buildReport(orderResult, actual = undefined, options = {}) {
  const model = reportModel(orderResult, actual);
  return {
    model,
    html: renderHtml(model, options),
    files: {
      'comparison.csv': comparisonCsv(model),
      'assignments.csv': assignmentsCsv(model),
      'moves.csv': movesCsv(model),
    },
  };
}
