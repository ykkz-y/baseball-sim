'use strict';
// プロ野球シミュレーターの画面。#/ で始まるハッシュで画面を切り替える。

const $ = (s) => document.querySelector(s);
const main = $('#main');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function api(ep, params, body) {
  const url = `/api/${ep}` + (params ? '?' + new URLSearchParams(params) : '');
  const r = await fetch(url, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  const j = await r.json();
  if (j.error) throw new Error(j.error);
  return j;
}
const post = (ep, body = {}) => api(ep, null, body);
function toast(text) {
  $('#toast')?.remove();
  const d = document.createElement('div');
  d.id = 'toast'; d.setAttribute('role', 'alert'); d.textContent = text;
  document.body.append(d);
  setTimeout(() => d.remove(), 5000);
}

// ---- 表示の部品 ----
let st = {};            // 球団の一覧と今日の日付
const teamOf = (id) => st.teams.find((t) => t.id === id);
const chip = (id) => { const t = teamOf(id); return `<span class="chip" style="--c:${t.color}">${esc(t.short)}</span>`; };
const teamLink = (id) => `<a href="#/team/${id}">${chip(id)}${esc(teamOf(id).name)}</a>`;
const pl = (id, name) => `<a href="#/player/${id}">${esc(name)}</a>`;
const r3 = (v) => (v == null ? '-' : v.toFixed(3).replace(/^0/, ''));
const f2 = (v) => (v == null ? '-' : v.toFixed(2));
const ip = (o) => `${Math.floor(o / 3)}${o % 3 ? `.${o % 3}` : ''}`;
const md = (d) => `${+d.slice(5, 7)}/${+d.slice(8)}`;
const POS = { 1: '投手', 2: '捕手', 3: '一塁手', 4: '二塁手', 5: '三塁手', 6: '遊撃手', 7: '左翼手', 8: '中堅手', 9: '右翼手' };
const PS = { 1: '投', 2: '捕', 3: '一', 4: '二', 5: '三', 6: '遊', 7: '左', 8: '中', 9: '右' };
const HAND = { R: '右', L: '左', S: '両' };
const ROLE = { SP: '先発', RP: '救援' };

// 表。cols は [見出し, 値の関数, {l: 左寄せ, h: HTML の関数, s: 並べ替えの初期の向き(1 昇順 / -1 降順)}]
let tables = [];
function table(cols, rows, opt = {}) {
  const id = tables.length;
  tables.push({ cols, rows, opt, by: opt.by ?? null, dir: opt.by != null ? (cols[opt.by][2]?.s ?? -1) : 0 });
  return `<div class="scroll" data-table="${id}">${drawTable(id)}</div>`;
}
function drawTable(id) {
  const { cols, rows, opt, by, dir } = tables[id];
  let rs = rows;
  if (by != null) {
    const val = cols[by][1];
    rs = [...rows].sort((a, b) => {
      const x = val(a), y = val(b);
      if (x == null || y == null) return (x == null) - (y == null);
      return (typeof x === 'string' ? x.localeCompare(y, 'ja') : x - y) * dir;
    });
  }
  const cls = (o) => (o?.l ? ' class="l"' : '');
  const head = cols.map(([name, , o], i) => {
    const sort = by === i ? ` aria-sort="${dir > 0 ? 'ascending' : 'descending'}"` : '';
    return `<th scope="col"${cls(o)}${sort}>${opt.sort ? `<button data-col="${i}">${name}</button>` : name}</th>`;
  }).join('');
  const body = rs.slice(0, opt.limit || 999).map((r, n) => `<tr${opt.hl?.(r) ? ' class="hl"' : ''}>${cols.map(([, val, o]) => `<td${cls(o)}>${o?.h ? o.h(r, n) : esc(val(r) ?? '-')}</td>`).join('')}</tr>`).join('');
  return `<table><thead><tr>${head}</tr></thead><tbody>${body || `<tr><td class="l muted" colspan="${cols.length}">まだ記録がありません</td></tr>`}</tbody></table>`;
}
main.addEventListener('click', (e) => {
  const b = e.target.closest('th button');
  if (!b) return;
  const box = b.closest('[data-table]'), t = tables[box.dataset.table], i = +b.dataset.col;
  t.dir = t.by === i ? -t.dir : (t.cols[i][2]?.s ?? -1);
  t.by = i;
  box.innerHTML = drawTable(box.dataset.table);
  box.querySelector(`[data-col="${i}"]`).focus();
});

const num = (name, key, o) => [name, (r) => r[key], o];
const rate = (name, key, fmt, s = -1) => [name, (r) => r[key], { h: (r) => fmt(r[key]), s }];
const BAT = [num('試合', 'g'), num('打席', 'pa'), num('打数', 'ab'), num('得点', 'r'), num('安打', 'h'), num('二塁打', 'd'), num('三塁打', 't'),
  num('本塁打', 'hr'), num('打点', 'rbi'), num('盗塁', 'sb'), num('盗塁死', 'cs'), num('犠打', 'sh'), num('犠飛', 'sf'), num('四球', 'bb'), num('死球', 'hbp'),
  num('三振', 'so'), num('併殺', 'gdp'), num('失策', 'e'), rate('打率', 'avg', r3), rate('出塁率', 'obp', r3), rate('長打率', 'slg', r3), rate('OPS', 'ops', r3)];
const PIT = [num('登板', 'g'), num('先発', 'gs'), num('完投', 'cg'), num('完封', 'sho'), num('勝', 'w'), num('敗', 'l'), num('S', 'sv'), num('H', 'hld'),
  rate('投球回', 'outs', ip), num('打者', 'bf'), num('被安打', 'h'), num('被本', 'hr'), num('四球', 'bb'), num('死球', 'hbp'), num('奪三振', 'so'), num('失点', 'r'), num('自責', 'er'),
  rate('防御率', 'era', f2, 1), rate('WHIP', 'whip', f2, 1), rate('奪三振率', 'k9', f2), rate('与四球率', 'bb9', f2, 1)];
const pick = (cols, names) => names.split(' ').map((n) => cols.find((c) => c[0] === n));

function gameCard(g, withDate) {
  const done = g.status === '終了';
  const row = (id, a, b) => `<div class="t${done && a < b ? ' lose' : ''}">${chip(id)}${esc(teamOf(id).name)}<b>${done ? a : ''}</b></div>`;
  const dec = [['勝', g.wname], ['敗', g.lname], ['S', g.sname]].filter((x) => x[1]).map((x) => `${x[0]} ${esc(x[1])}`).join('　');
  const note = done ? dec || '引き分け' : g.status === '中止' ? '雨天中止' : '試合前';
  const sub = [withDate ? md(g.date) : '', g.inter ? '交流戦' : '', g.orig_date ? `${md(g.orig_date)}の振替` : ''].filter(Boolean).join('・');
  const inner = `${row(g.away, g.aws, g.hs)}${row(g.home, g.hs, g.aws)}<div class="d">${sub ? sub + '　' : ''}${note}</div>`;
  return done ? `<a class="gcard" href="#/game/${g.id}">${inner}</a>` : `<div class="gcard">${inner}</div>`;
}
const cards = (gs, d) => (gs.length ? `<div class="games">${gs.map((g) => gameCard(g, d)).join('')}</div>` : '<p class="muted">試合はありません</p>');
function newsList(rows, withDate = true) {
  if (!rows.length) return '<p class="muted">ニュースはありません</p>';
  const link = (n) => (n.kind === '中止' ? esc(n.text) : `<a href="${n.game_id && n.kind !== '故障' ? `#/game/${n.game_id}` : n.player_id ? `#/player/${n.player_id}` : n.team_id ? `#/team/${n.team_id}` : `#/day/${n.date}`}">${esc(n.text)}</a>`);
  return `<ul class="news">${rows.map((n) => `<li>${withDate ? `<span class="dt">${md(n.date)}</span>` : ''}<span class="k">${esc(n.kind)}</span><span>${link(n)}</span></li>`).join('')}</ul>`;
}
const wlt = (v) => `${v[0]}-${v[1]}-${v[2]}`;
const standCols = (full) => [
  ['', (r) => r.rank], ['球団', (r) => teamOf(r.id).name, { l: 1, h: (r) => teamLink(r.id) + (r.champion ? ' <b class="small">優勝</b>' : '') }],
  num('試合', 'g'), num('勝', 'w'), num('敗', 'l'), num('分', 't'), rate('勝率', 'pct', r3),
  ['差', (r) => r.gb, { h: (r) => (r.gb == null ? '-' : r.gb.toFixed(1)) }],
  ...(full ? [num('残り', 'left'), num('得点', 'rs'), num('失点', 'ra'), num('本塁打', 'hr'), num('盗塁', 'sb'), rate('打率', 'avg', r3), rate('防御率', 'era', f2),
    ['交流戦', (r) => wlt(r.inter)]] : [])];
const ranked = (l) => l.rows.map((r, i) => ({ ...r, rank: i + 1 }));

// ---- 画面 ----
async function pageHome() {
  const d = await api('home');
  const LABEL = { avg: '打率', hr: '本塁打', rbi: '打点', era: '防御率', w: '勝利', so: '奪三振' };
  const top = (t) => `<div><h2>${esc(t.name)} 個人成績</h2><div class="tops">${t.lists.map((l) => `<div><h3>${LABEL[l.key]}</h3><ol>${l.rows.map((r) => `<li>${chip(r.tid)}${pl(r.id, r.name)}<b>${esc(r.text)}</b></li>`).join('')}</ol></div>`).join('')}</div></div>`;
  return `<div class="cols">${d.standings.map((l) => `<div><h2>${esc(l.name)}</h2>${table(standCols(), ranked(l), { hl: (r) => r.champion })}</div>`).join('')}</div>
    <h2>${d.date ? `<a href="#/day/${d.date}">${md(d.date)}の試合</a>` : '試合'}</h2>${d.date ? cards(d.games) : '<p>開幕前です。右上のボタンで時間を進めてください。</p>'}
    ${d.date ? `<div class="cols">${d.tops.map(top).join('')}</div>` : ''}
    <h2><a href="#/news">ニュース</a></h2>${newsList(d.news)}`;
}
async function pageStandings() {
  const d = await api('standings');
  return `<h1>${st.year}年 順位表</h1>` + d.leagues.map((l) => {
    const vs = l.rows.map((o, i) => [esc(teamOf(o.id).short), (r) => (r.id === o.id ? '―' : wlt(r.vs[i]))]);
    return `<h2>${esc(l.name)}</h2>${table(standCols(true), ranked(l), { hl: (r) => r.champion })}
      <h3>対戦成績(勝-敗-分)</h3>${table([['球団', (r) => r.id, { l: 1, h: (r) => teamLink(r.id) }], ...vs], l.rows)}`;
  }).join('');
}
async function pageCalendar(month) {
  const d = await api('calendar', month ? { month } : {});
  const by = {};
  d.games.forEach((g) => (by[g.date] ??= []).push(g));
  const [y, m] = d.month.split('-').map(Number);
  const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7, days = new Date(y, m, 0).getDate();
  const cell = (n) => {
    if (n < 1 || n > days) return '<td></td>';
    const date = `${d.month}-${String(n).padStart(2, '0')}`, gs = by[date] || [];
    const line = (g) => { const s = `${esc(teamOf(g.away).short)} ${g.status === '終了' ? `${g.aws}-${g.hs}` : g.status === '中止' ? '中止' : '-'} ${esc(teamOf(g.home).short)}`; return g.status === '終了' ? `<a class="g" href="#/game/${g.id}">${s}</a>` : `<span class="g muted">${s}</span>`; };
    return `<td>${gs.length ? `<a class="dn" href="#/day/${date}">${n}</a>` : `<span class="dn muted">${n}</span>`}${gs.map(line).join('')}</td>`;
  };
  let rows = '';
  for (let i = 1 - lead; i <= days; i += 7) rows += `<tr>${[0, 1, 2, 3, 4, 5, 6].map((k) => cell(i + k)).join('')}</tr>`;
  return `<h1>日程・結果</h1><div class="tabs">${d.months.map((x) => `<a href="#/calendar/${x}"${x === d.month ? ' aria-current="true"' : ''}>${+x.slice(5)}月</a>`).join('')}</div>
    <p class="small muted">左がビジター、右がホーム</p><div class="scroll"><table class="month"><thead><tr>${[...'月火水木金土日'].map((x) => `<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
}
async function pageDay(date) {
  const d = await api('day', { date });
  const nav = (x, t) => (x ? `<a href="#/day/${x}">${t}</a>` : '');
  return `<h1>${esc(d.label)}</h1><div class="tabs">${nav(d.prev, '← 前の試合日')}${nav(d.next, '次の試合日 →')}</div>${cards(d.games)}<h2>この日のニュース</h2>${newsList(d.news, false)}`;
}
async function pageGame(id) {
  const g = await api('game', { id });
  const vs = `${esc(teamOf(g.away).name)} 対 ${esc(teamOf(g.home).name)}`;
  const top = `<h1>${vs}</h1><p><a href="#/day/${g.date}">${esc(g.label)}</a>　${esc(g.park)}${g.inter ? '　交流戦' : ''}</p>`;
  if (!g.line) return top + `<p>${g.status === '中止' ? '雨天中止になりました。' : 'まだ行われていません。'}</p>`;
  const L = g.line, n = Math.max(9, L.a.length);
  const line = (tid, r, s, h, e) => `<tr><td class="l">${teamLink(tid)}</td>${[...Array(n)].map((_, i) => `<td class="c">${r[i] ?? (i < L.a.length ? 'x' : '')}</td>`).join('')}<td><b>${s}</b></td><td>${h}</td><td>${e}</td></tr>`;
  const DEC = { 勝: '勝利投手', 敗: '敗戦投手', S: 'セーブ' };
  const dec = Object.keys(DEC).map((k) => g.pit.find((p) => p.dec === k)).filter(Boolean)
    .map((p) => `${DEC[p.dec]} ${chip(p.team_id)}${pl(p.player_id, p.name)}(${p.rec[0]}勝${p.rec[1]}敗${p.rec[2]}S)`).join('　');
  const hr = g.homers.map((h) => `${chip(h.half ? g.home : g.away)}${pl(h.id, h.name)} ${h.no}号(${h.inn}回${h.half ? '裏' : '表'} ${['', 'ソロ', '2ラン', '3ラン', '満塁'][h.runs]}、${esc(h.pit)})`).join('<br>');
  const box = (tid) => {
    const bats = g.bat.filter((b) => b.team_id === tid), pits = g.pit.filter((p) => p.team_id === tid);
    const inns = [...Array(L.a.length)].map((_, i) => i + 1);
    const rows = bats.map((b) => `<tr><td class="c">${b.sub ? '' : b.ord}</td><td class="l">${b.sub ? '　' : ''}(${esc(b.pos)}) ${pl(b.player_id, b.name)}</td>
      ${['ab', 'r', 'h', 'rbi', 'so', 'bb', 'sb', 'e'].map((k) => `<td>${b[k]}</td>`).join('')}
      ${inns.map((i) => { const c = (g.cells[b.player_id] || []).filter((x) => x[0] === i); return `<td class="c${c.some((x) => x[2]) ? ' hit' : ''}">${c.map((x) => esc(x[1])).join('<br>')}</td>`; }).join('')}</tr>`).join('');
    return `<h2>${teamLink(tid)}</h2><div class="scroll"><table><thead><tr><th class="c">打順</th><th class="l">選手</th>${['打数', '得点', '安打', '打点', '三振', '四球', '盗塁', '失策'].map((x) => `<th>${x}</th>`).join('')}${inns.map((i) => `<th class="c">${i}回</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div><br>
      ${table([['投手', (r) => r.name, { l: 1, h: (r) => `${r.dec ? `<b>${esc(r.dec)}</b> ` : ''}${pl(r.player_id, r.name)}` }], num('球数', 'np'), ...pick(PIT, '投球回 打者 被安打 被本 四球 死球 奪三振 失点 自責')], pits)}`;
  };
  const RUN = ['', '一塁', '二塁', '一・二塁', '三塁', '一・三塁', '二・三塁', '満塁'];
  let plays = '', cur = '', pit = 0;
  for (const p of g.plays) {
    const key = `${p.inn}-${p.half}`;
    if (key !== cur) { cur = key; plays += `<div class="half">${p.inn}回${p.half ? '裏' : '表'} ${chip(p.half ? g.home : g.away)}の攻撃</div>`; pit = 0; }
    if (p.pit !== pit) { pit = p.pit; plays += `<div class="small muted">投手 ${pl(p.pit, p.pn)}</div>`; }
    plays += `<div class="play"><span class="muted">${['無死', '一死', '二死'][p.outs]}${RUN[p.bases]}</span><span>${pl(p.bat, p.bn)}</span><span>${esc(p.text)}${p.runs ? ` <span class="rs">${p.runs}点(${p.aws}-${p.hs})</span>` : ''}</span></div>`;
  }
  return `${top}<div class="scroll"><table><thead><tr><th class="l">球団</th>${[...Array(n)].map((_, i) => `<th class="c">${i + 1}</th>`).join('')}<th>計</th><th>安</th><th>失</th></tr></thead>
    <tbody>${line(g.away, L.a, g.aws, L.ah, L.ae)}${line(g.home, L.h, g.hs, L.hh, L.he)}</tbody></table></div>
    <p>${dec || '引き分け'}</p>${hr ? `<p>本塁打　${hr}</p>` : ''}${box(g.away)}${box(g.home)}
    <details><summary><h2 style="display:inline-block">試合の経過</h2></summary>${plays}</details>`;
}
async function pageLeaders(kind, lv) {
  const d = await api('leaders', { kind, lv: lv === '2' ? 2 : 1 });
  const pit = kind === 'pit', lg = sessionStorage.lg || 'E', all = sessionStorage.all === '1';
  const farm = lv === '2';
  let rows = d.rows.filter((r) => lg === 'A' || r.league === lg);
  if (!farm && !all) rows = rows.filter((r) => r.q);
  const cols = [['', () => null, { h: (r, n) => n + 1 }], ['選手', (r) => r.name, { l: 1, s: 1, h: (r) => chip(r.team_id) + pl(r.player_id, r.name) }],
    ['', (r) => (pit ? r.throws : r.pos), { l: 1, s: 1, h: (r) => (pit ? HAND[r.throws] + '投' : PS[r.pos]) }],
    ...(pit ? PIT.slice(0, farm ? 2 : 99).concat(farm ? pick(PIT, '勝 敗 投球回 被安打 被本 四球 奪三振 失点 自責 防御率 WHIP') : [num('HP', 'hp'), rate('勝率', 'wpct', r3)])
      : farm ? pick(BAT, '試合 打席 打数 得点 安打 二塁打 本塁打 打点 盗塁 四球 三振 打率 出塁率 長打率 OPS') : BAT)];
  const tab = (href, text, on) => `<a href="${href}"${on ? ' aria-current="true"' : ''}>${text}</a>`;
  const base = `#/leaders/${kind}`;
  return `<h1>${st.year}年 個人成績</h1><div class="tabs">${tab('#/leaders/bat' + (farm ? '/2' : ''), '打撃', !pit)}${tab('#/leaders/pit' + (farm ? '/2' : ''), '投手', pit)}　${tab(base, '一軍', !farm)}${tab(base + '/2', '二軍', farm)}
    　<select id="lg" aria-label="リーグ">${[...Object.entries(st.leagues), ['A', '両リーグ']].map(([k, v]) => `<option value="${k}"${k === lg ? ' selected' : ''}>${v}</option>`).join('')}</select>
    ${farm ? '' : `<label><input type="checkbox" id="all"${all ? ' checked' : ''}> 規定${pit ? '投球回' : '打席'}に届かない選手も含める</label>`}</div>
    <p class="small muted">見出しを押すと並べ替えます。上位100人まで</p>${table(cols, rows, { sort: 1, limit: 100, by: cols.findIndex((c) => c[0] === (pit ? '防御率' : '打率')) })}`;
}
async function pageTitles() {
  const d = await api('titles');
  return `<h1>${d.year}年 タイトル</h1>${d.over ? '' : '<p class="muted">シーズン途中の順位です。</p>'}<div class="cols">${d.leagues.map((l) => `<div><h2>${esc(l.name)}</h2>${table([['タイトル', (r) => r.title, { l: 1 }],
    ['選手', (r) => r.name, { l: 1, h: (r) => chip(r.tid) + pl(r.id, r.name) }], ['成績', (r) => r.text]], l.rows)}</div>`).join('')}</div>`;
}
async function pageTeams() {
  return `<h1>球団</h1>${Object.entries(st.leagues).map(([k, v]) => `<h2>${esc(v)}</h2><div class="teams">${st.teams.filter((t) => t.league === k).map((t) => `<a href="#/team/${t.id}">${chip(t.id)}${esc(t.name)}</a>`).join('')}</div>`).join('')}`;
}
async function pageTeam(id) {
  const d = await api('team', { id });
  const who = [['番', (r) => r.number, { s: 1 }], ['選手', (r) => r.name, { l: 1, s: 1, h: (r) => pl(r.id, r.name) + (r.inj_until ? ` <span class="bad small">${esc(r.inj_name)}</span>` : '') }],
    ['', (r) => r.role || r.pos, { l: 1, s: 1, h: (r) => (r.pos === 1 ? ROLE[r.role] : PS[r.pos]) }], ['投打', (r) => r.throws + r.bats, { l: 1, h: (r) => HAND[r.throws] + HAND[r.bats] }], num('年齢', 'age')];
  const wrap = (cols, k) => cols.map(([n, v, o]) => [n, (r) => v(r[k]), o && { ...o, h: o.h && ((r) => o.h(r[k])) }]);
  const sec = (title, first, pit) => {
    const k = first ? 's' : 'f';
    const cols = pit ? pick(PIT, first ? '登板 勝 敗 S H 投球回 奪三振 四球 防御率 WHIP' : '登板 勝 敗 投球回 奪三振 四球 防御率 WHIP') : pick(BAT, '試合 打席 安打 本塁打 打点 盗塁 打率 出塁率 OPS');
    return `<h3>${title}</h3>${table([...who, ...wrap(cols, k), ['評価', (r) => r.value, { h: (r) => Math.round(r.value) }]], d.players.filter((p) => !!p.first === first && (p.pos === 1) === pit), { sort: 1, by: who.length + cols.length })}`;
  };
  return `<h1>${chip(d.id)}${esc(d.name)}</h1><p>${esc(st.leagues[d.league])} ${d.rank}位　${d.w}勝${d.l}敗${d.t}分　本拠地 ${esc(d.park)}(${d.roof ? '屋根あり' : '屋外'}${d.pf_hr >= 0.1 ? '、本塁打が出やすい' : d.pf_hr <= -0.1 ? '、本塁打が出にくい' : ''})</p>
    <h2>一軍</h2>${sec('投手', true, true)}${sec('野手', true, false)}<h2>二軍</h2><p class="small muted">成績は二軍のもの</p>${sec('投手', false, true)}${sec('野手', false, false)}
    <h2>最近の試合</h2>${cards(d.done, 1)}<h2>これからの試合</h2>${cards(d.todo, 1)}<h2>球団のニュース</h2>${newsList(d.news)}`;
}
const ABIL = { con: 'ミート', pow: '長打', eye: '選球眼', spd: '走力', fld: '守備', arm: '肩', stu: '球威', ctl: '制球', brk: '変化球', sta: 'スタミナ' };
async function pagePlayer(id) {
  const p = await api('player', { id });
  const pit = p.pos === 1;
  const kv = [['所属', teamLink(p.tid)], ['登録', p.inj_until ? `<span class="bad">${esc(p.inj_name)}(復帰は${md(p.inj_until)}ごろ)</span>` : p.first ? '一軍' : '二軍'],
    ['守備', pit ? `投手(${ROLE[p.role]})` : p.apt.map(([k, v], i) => (i ? `${PS[k]}(${Math.round(v * 100)}%)` : POS[k])).join(' ')], ['投打', `${HAND[p.throws]}投${HAND[p.bats]}打`],
    ['年齢', `${p.age}歳(${p.birth.replaceAll('-', '/')}生)`], ['体格', `${p.height}cm ${p.weight}kg`], ['出身', esc(p.home)], ['経歴', p.origin === '外国人' ? `外国人(${p.entry_year}年入団)` : `${esc(p.origin)}から${p.entry_year}年入団`],
    ...(pit ? [['球種', '直球、' + esc(p.pitches)]] : [])];
  const cols = pit ? PIT : BAT;
  const farmCols = pit ? pick(PIT, '登板 先発 勝 敗 投球回 被安打 被本 四球 奪三振 失点 自責 防御率 WHIP') : pick(BAT, '試合 打席 打数 得点 安打 二塁打 本塁打 打点 盗塁 四球 三振 打率 出塁率 長打率 OPS');
  const lead = [['年', (r) => r.year, { l: 1 }], ['球団', (r) => r.team_id, { l: 1, h: (r) => chip(r.team_id) }]];
  const log = [['日付', (r) => r.date, { l: 1, h: (r) => `<a href="#/game/${r.game_id}">${md(r.date)}</a>` }],
    ['相手', (r) => r.home, { l: 1, h: (r) => { const o = r.team_id === r.home ? r.away : r.home, [a, b] = r.team_id === r.home ? [r.hs, r.aws] : [r.aws, r.hs]; return `${chip(o)}<span class="${a > b ? 'good' : a < b ? 'bad' : ''}">${a > b ? '○' : a < b ? '●' : '△'}</span>${a}-${b}`; } }],
    ...(pit ? [['結果', (r) => r.dec, { l: 1, h: (r) => (r.dec ? esc(r.dec) : r.gs ? '先発' : '') }], num('球数', 'np'), ...pick(PIT, '投球回 打者 被安打 被本 四球 死球 奪三振 失点 自責')]
      : [['打順', (r) => r.ord, { l: 1, h: (r) => (r.sub ? '途中' : `${r.ord}番`) + ` ${esc(r.pos)}` }], ...pick(BAT, '打席 打数 得点 安打 二塁打 三塁打 本塁打 打点 盗塁 四球 三振 失策')])];
  return `<h1><span class="muted">${p.number}</span> ${esc(p.name)}</h1><dl class="kv">${kv.map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join('')}</dl>
    <h2>能力</h2><div class="abil">${Object.entries(p.abil).map(([k, v]) => `<div>${ABIL[k]}<b>${Math.round(v)}</b><div class="m"><i style="width:${v}%"></i></div></div>`).join('')}</div>
    <h2>一軍成績</h2>${table([...lead, ...cols], p.years.filter((y) => y.lv === 1))}<h2>二軍成績</h2>${table([...lead, ...farmCols], p.years.filter((y) => y.lv === 2))}
    <h2>試合ごとの成績</h2>${table(log, p.log)}<h2>ニュース</h2>${newsList(p.news)}`;
}
async function pageNews(kind) {
  const k = kind ? decodeURIComponent(kind) : '';
  const d = await api('news', k ? { kind: k } : {});
  return `<h1>ニュース</h1><div class="tabs">${['', '優勝', 'タイトル', '記録', '試合', '故障', '公示', '中止'].map((x) => `<a href="#/news${x ? '/' + x : ''}"${x === k ? ' aria-current="true"' : ''}>${x || 'すべて'}</a>`).join('')}</div>${newsList(d.rows)}`;
}
async function pageSearch(q) {
  const text = decodeURIComponent(q);
  const d = await api('search', { q: text });
  return `<h1>「${esc(text)}」の検索結果</h1>${table([['選手', (r) => r.name, { l: 1, h: (r) => chip(r.tid) + pl(r.id, r.name) }], ['守備', (r) => POS[r.pos], { l: 1 }], num('年齢', 'age'), ['登録', (r) => (r.first ? '一軍' : '二軍'), { l: 1 }]], d.rows)}`;
}
async function pageSaves() {
  const d = await api('saves');
  const free = (base) => { let n = 1; while (d.files.some((f) => f.file === `${base}${n}.db`)) n++; return `${base}${n}`; };
  const rows = d.files.map((f) => `<tr${f.file === d.current ? ' class="hl"' : ''}><td class="l">${esc(f.file)}</td><td class="l">${f.broken ? '<span class="bad">読めません</span>' : esc(f.date?.replaceAll('-', '/'))}</td><td class="l">${f.modified}</td><td>${(f.size / 1e6).toFixed(1)}MB</td>
    <td>${f.file === d.current ? '開いています' : f.broken ? '' : `<button data-load="${esc(f.file)}">開く</button>`}</td></tr>`).join('');
  return `<h1>セーブ</h1>${d.files.length ? `<div class="scroll"><table><thead><tr><th class="l">名前</th><th class="l">世界の日付</th><th class="l">更新</th><th>大きさ</th><th></th></tr></thead><tbody>${rows}</tbody></table></div><p class="small muted">進めるたびに自動で保存します。</p>` : '<p>まだ世界がありません。下から新しい世界を作ってください。</p>'}
    ${d.current ? `<h2>いまの状態を別名で残す</h2><form class="form" data-post="copy"><label>名前 <input name="name" required value="${esc(d.current.replace(/\.db$/, ''))}_控え"></label><button class="go">残す</button></form>` : ''}
    <h2>新しい世界を作る</h2><form class="form" data-post="new"><label>名前 <input name="name" required value="${free('world')}"></label><label>シード <input name="seed" inputmode="numeric" placeholder="空ならランダム"></label><button class="go">作る</button></form>
    <p class="small muted">12球団と選手をすべて新しく作り、2027年の開幕前から始めます。同じシードなら同じ世界になります。</p>`;
}
async function pageSettings() {
  return `<h1>設定</h1><h2>球団名</h2><p class="muted">表示だけが変わります。過去のニュースの文面はそのままです。</p><form data-post="team_names">${Object.entries(st.leagues).map(([k, v]) => `<h3>${esc(v)}</h3><div class="teams">${st.teams.filter((t) => t.league === k).map((t) => `<label>${chip(t.id)}<input name="${t.id}" value="${esc(t.name)}" required maxlength="20" aria-label="${esc(t.name)}の新しい名前"></label>`).join('')}</div>`).join('')}<p><button class="go">変更する</button></p></form>`;
}
async function goHome() {
  st = await api('status');     // 先に読まないと、世界がないものとしてセーブ画面に戻される
  location.hash = '#/';
  await refresh();
}
main.addEventListener('submit', async (e) => {
  e.preventDefault();
  const f = e.target, v = Object.fromEntries(new FormData(f)), ep = f.dataset.post;
  const b = f.querySelector('button');
  b.disabled = true;
  try {
    await post(ep, ep === 'team_names' ? { names: v } : v);
    if (ep === 'new') await goHome(); else await refresh();
  } catch (err) { toast(err.message); b.disabled = false; }
});
main.addEventListener('click', async (e) => {
  const f = e.target.dataset.load;
  if (!f) return;
  try { await post('load', { file: f }); await goHome(); } catch (err) { toast(err.message); }
});
main.addEventListener('change', (e) => {
  if (e.target.id === 'lg') sessionStorage.lg = e.target.value;
  else if (e.target.id === 'all') sessionStorage.all = e.target.checked ? '1' : '';
  else return;
  route();
});

const routes = [[/^#\/$/, pageHome], [/^#\/standings$/, pageStandings], [/^#\/calendar(?:\/([\d-]+))?$/, pageCalendar], [/^#\/day\/([\d-]+)$/, pageDay],
  [/^#\/game\/(\d+)$/, pageGame], [/^#\/leaders\/(bat|pit)(?:\/(2))?$/, pageLeaders], [/^#\/titles$/, pageTitles], [/^#\/teams$/, pageTeams],
  [/^#\/team\/(\d+)$/, pageTeam], [/^#\/player\/(\d+)$/, pagePlayer], [/^#\/news(?:\/(.+))?$/, pageNews], [/^#\/search\/(.+)$/, pageSearch],
  [/^#\/saves$/, pageSaves], [/^#\/settings$/, pageSettings]];
const PARENT = { day: 'calendar', game: 'calendar', team: 'teams', player: 'teams' };
let seq = 0, shown = '';
async function route() {
  const me = ++seq;
  let h = location.hash || '#/';
  if (st.no_world && h !== '#/saves') { location.hash = '#/saves'; return; }
  const m = routes.map(([re, fn]) => [h.match(re), fn]).find((x) => x[0]);
  const key = h.split('/')[1] || '', nav = PARENT[key] || key;
  document.querySelectorAll('nav a').forEach((a) => a.toggleAttribute('aria-current', a.getAttribute('href').split('/')[1] === nav));
  tables = [];
  let html;
  try { html = m ? await m[1](...m[0].slice(1)) : '<p>ページが見つかりません。</p>'; } catch (e) { html = `<p class="bad">${esc(e.message)}</p>`; }
  if (me !== seq) return;       // 読んでいる間に別の画面へ移った
  main.innerHTML = html;
  if (shown !== h) scrollTo(0, 0);
  shown = h;
}

// ---- 時間を進める ----
const advButtons = document.querySelectorAll('.adv [data-until]');
let running = false;
async function refresh() {
  st = await api('status');
  $('#date').innerHTML = st.no_world ? '' : `${esc(st.label)}<small>${esc(st.next)}</small>`;
  advButtons.forEach((b) => (b.disabled = running || st.no_world || st.over));
  await route();
}
async function watch() {
  running = true;
  advButtons.forEach((b) => (b.disabled = true));
  let job;
  for (;;) {
    ({ job } = await api('job'));
    if (!job || job.finished) break;
    if (job.total > 1) {
      $('#progress').hidden = $('#stop').hidden = false;
      $('#progress div').style.width = `${Math.min(100, (job.done / job.total) * 100)}%`;
      $('#progress span').textContent = job.label;
    }
    await new Promise((r) => setTimeout(r, job.total > 1 ? 250 : 40));
  }
  running = false;
  $('#progress').hidden = $('#stop').hidden = true;
  if (job?.error) toast('計算中にエラーが起きました。前の日まで戻しています: ' + job.error);
  await refresh();
}
async function advance(until) {
  if (running || st.no_world || st.over) return;
  running = true;
  try { await post('advance', { until }); await watch(); } catch (e) { running = false; toast(e.message); await refresh(); }
}
advButtons.forEach((b) => b.addEventListener('click', () => advance(b.dataset.until)));
$('#stop').addEventListener('click', () => post('stop'));
document.addEventListener('keydown', (e) => {
  if (e.key.toLowerCase() === 'n' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.repeat && !e.target.closest('input, select')) advance('day');
});
$('#search-form').addEventListener('submit', (e) => { e.preventDefault(); const v = e.target.querySelector('input').value.trim(); if (v) location.hash = `#/search/${encodeURIComponent(v)}`; });
addEventListener('hashchange', route);
(async () => { await refresh(); if ((await api('job')).job?.finished === false) watch(); })();
