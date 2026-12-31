'use strict';
// プロ野球シミュレーターの画面。#/ で始まるハッシュで画面を切り替える。

const $ = (s) => document.querySelector(s);
const main = $('#main');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const local = typeof backend === 'undefined' ? null : backend;     // ブラウザ版なら browser.js の部品
async function api(ep, params, body) {
  if (local) return local.call(ep, params, body);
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
const teamChip = (id) => { const t = teamOf(id); return `<a class="chip" style="--c:${t.color}" href="#/team/${id}" title="${esc(t.name)}">${esc(t.short)}</a>`; };     // 押すと球団のページへ
const teamLink = (id) => `<a href="#/team/${id}">${chip(id)}${esc(teamOf(id).name)}</a>`;
const pl = (id, name) => `<a href="#/player/${id}">${esc(name)}</a>`;
const mgr = (id, name) => `<a href="#/manager/${id}">${esc(name)}</a>`;
const r3 = (v) => (v == null ? '-' : v.toFixed(3).replace(/^0/, ''));
const f0 = (v) => (v == null ? '-' : String(Math.round(v)));
const f1 = (v) => (v == null ? '-' : v.toFixed(1));
const f2 = (v) => (v == null ? '-' : v.toFixed(2));
const ip = (o) => `${Math.floor(o / 3)}${o % 3 ? `.${o % 3}` : ''}`;
const md = (d) => `${+d.slice(5, 7)}/${+d.slice(8)}`;
const POS = { 1: '投手', 2: '捕手', 3: '一塁手', 4: '二塁手', 5: '三塁手', 6: '遊撃手', 7: '左翼手', 8: '中堅手', 9: '右翼手' };
const PS = { 1: '投', 2: '捕', 3: '一', 4: '二', 5: '三', 6: '遊', 7: '左', 8: '中', 9: '右' };
const yen = (v) => (v >= 10000 ? `${Math.floor(v / 10000)}億` : '') + (v % 10000 ? `${(v % 10000).toLocaleString()}万` : '') + '円';
const gone = (p) => (p.status === 'abroad' ? '海外の球団' : `${p.left_year}年に退く`);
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
const BAT1 = [...BAT, rate('OPS+', 'opsp', f0), rate('WAR', 'war', f1)];      // 一軍だけの指標を足したもの
const PIT = [num('登板', 'g'), num('先発', 'gs'), num('完投', 'cg'), num('完封', 'sho'), num('勝', 'w'), num('敗', 'l'), num('S', 'sv'), num('H', 'hld'),
  rate('投球回', 'outs', ip), num('打者', 'bf'), num('被安打', 'h'), num('被本', 'hr'), num('四球', 'bb'), num('死球', 'hbp'), num('奪三振', 'so'), num('失点', 'r'), num('自責', 'er'),
  rate('防御率', 'era', f2, 1), rate('WHIP', 'whip', f2, 1), rate('奪三振率', 'k9', f2), rate('与四球率', 'bb9', f2, 1)];
const PIT1 = [...PIT, rate('FIP', 'fip', f2, 1), rate('ERA+', 'erap', f0), rate('WAR', 'war', f1)];
const sabrNote = (pit) => `<details class="small muted"><summary>${pit ? 'FIP・ERA+・WAR' : 'OPS+・WAR'} の見方</summary><p>${pit ? 'ERA+ は防御率を、その年のリーグの平均と球場の差をならして表したもので、100が平均、大きいほど良い投手です。FIP は奪三振・四死球・被本塁打だけから見積もった防御率で、守備や運に左右されにくい数字です。' : 'OPS+ は OPS を、その年のリーグの平均と球場の差をならして表したもので、100が平均、大きいほど良い打者です。'}WAR は控えの選手と比べて増やした勝ち数の見積もりで、違う年代や、打者と投手の間でも比べられます。${pit ? '投手の WAR は FIP をもとにしています。' : '打球ごとの守備の記録はないため、守備は守った位置と失策だけで見積もっています。'}</p></details>`;
const pick = (cols, names) => names.split(' ').map((n) => cols.find((c) => c[0] === n));

function gameCard(g, withDate) {
  const done = g.status === '終了';
  const row = (id, a, b) => `<div class="t${done && a < b ? ' lose' : ''}">${chip(id)}${esc(teamOf(id).name)}<b>${done ? a : ''}</b></div>`;
  const dec = [['勝', g.wname], ['敗', g.lname], ['S', g.sname]].filter((x) => x[1]).map((x) => `${x[0]} ${esc(x[1])}`).join('　');
  const note = done ? dec || '引き分け' : g.status === '中止' ? '雨天中止' : '試合前';
  const sub = [withDate ? md(g.date) : '', KIND[g.kind], g.inter ? '交流戦' : '', g.orig_date ? `${md(g.orig_date)}の振替` : ''].filter(Boolean).join('・');
  const inner = `${row(g.away, g.aws, g.hs)}${row(g.home, g.hs, g.aws)}<div class="d">${sub ? sub + '　' : ''}${note}</div>`;
  return done ? `<a class="gcard" href="#/game/${g.id}">${inner}</a>` : `<div class="gcard">${inner}</div>`;
}
const KIND = { C1: 'CSファースト', C2: 'CSファイナル', JS: '日本シリーズ' };
const cards = (gs, d) => (gs.length ? `<div class="games">${gs.map((g) => gameCard(g, d)).join('')}</div>` : '<p class="muted">試合はありません</p>');
function newsList(rows, withDate = true) {
  if (!rows.length) return '<p class="muted">ニュースはありません</p>';
  // 文中の選手名と球団名だけをリンクにする
  const link = (n) => {
    const to = new Map(st.teams.map((t) => [t.name, `#/team/${t.id}`]));
    (n.others || []).forEach(([name, id]) => to.set(name, `#/player/${id}`));
    if (n.pname) to.set(n.pname, `#/player/${n.player_id}`);
    (n.managers || []).forEach(([name, id]) => to.set(name, `#/manager/${id}`));
    const names = [...to.keys()].sort((a, b) => b.length - a.length).map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    return n.text.split(new RegExp(`(${names.join('|')})`)).map((x) => (to.has(x) ? `<a href="${to.get(x)}">${esc(x)}</a>` : esc(x))).join('');
  };
  const when = (n, text) => (n.game_id ? `<a href="#/game/${n.game_id}" title="この試合へ">${text}</a>` : `<a class="day" href="#/day/${n.date}" title="この日へ">${text}</a>`);     // 試合のニュースは試合へ、そのほかは日付のページへ
  return `<ul class="news">${rows.map((n) => `<li>${withDate ? `<span class="dt${withDate === 'y' ? ' y' : ''}">${when(n, (withDate === 'y' ? n.date.slice(0, 4) + '/' : '') + md(n.date))}</span>` : ''}<span class="k">${!withDate && n.game_id ? when(n, esc(n.kind)) : esc(n.kind)}</span><span>${link(n)}</span></li>`).join('')}</ul>`;
}
// 年の切り替え。href は年を受け取ってハッシュを返す
const yearPick = (years, year, name, all) => `<select data-go="${name}" aria-label="年">${all ? `<option value="all"${year === 'all' ? ' selected' : ''}>通算</option>` : ''}${[...years].reverse().map((y) => `<option${y === year ? ' selected' : ''}>${y}</option>`).join('')}</select>`;
// 同じ年のほかの画面への入り口。年度の途中では、まだ無いものを出さない
const YEAR_PAGES = [['yearbook/', '年鑑', 1], ['standings/', '順位表'], ['calendar/', '日程・結果'], ['leaders/bat/1/', '個人成績'], ['titles/', 'タイトル'], ['draft/', 'ドラフト', 1], ['moves/', '移籍', 1]];
const yearNav = (year, here) => { const over = st.phase === 'off' && !/-0[23]-/.test(st.date); return `<p class="small">${year}年の ${YEAR_PAGES.filter(([to, , after]) => to !== here && (!after || year < st.year || over)).map(([to, text]) => `<a href="#/${to}${year}">${text}</a>`).join('　')}</p>`; };      // 2月と3月は、新しい年度の開幕前
const yearCol = (to) => ['年', (r) => r.year, { l: 1, h: (r) => (r.year ? `<a href="#/${to}/${r.year}">${r.year}</a>` : '通算') }];
const tabLink = (href, text, on) => `<a href="${href}"${on ? ' aria-current="true"' : ''}>${text}</a>`;
// 注目に入れる・外すボタン。kind は player か team
const star = (kind, id) => { const on = st.watch[kind].includes(id); return `<button class="star" data-watch="${kind} ${id}" aria-pressed="${on}">${on ? '★ 注目中' : '☆ 注目に入れる'}</button>`; };
const runText = (n) => (Math.abs(n) > 1 ? `${Math.abs(n)}連${n > 0 ? '勝' : '敗'}` : '-');
function seriesBox(list) {
  return list.map((s) => `<div class="series"><h3>${s.lname ? esc(s.lname) + ' ' : ''}${s.name}</h3><div class="vs">${teamLink(s.high)}<b>${s.hw} - ${s.lw}${s.ties ? ` (${s.ties}分)` : ''}</b>${teamLink(s.low)}${s.winner ? `　→ <b>${esc(teamOf(s.winner).name)}</b>${s.kind === 'JS' ? 'が日本一' : 'の勝ち抜け'}` : ''}${s.kind === 'C2' ? '<span class="small muted">(優勝球団の1勝を含む)</span>' : ''}</div>${cards(s.games, 1)}</div>`).join('');
}
const wlt = (v) => `${v[0]}-${v[1]}-${v[2]}`;
const standCols = (full) => [
  ['', (r) => r.rank], ['球団', (r) => teamOf(r.id).name, { l: 1, h: (r) => teamLink(r.id) + (r.champion ? ' <b class="small">優勝</b>' : '') }],
  num('試合', 'g'), num('勝', 'w'), num('敗', 'l'), num('分', 't'), rate('勝率', 'pct', r3),
  ['差', (r) => r.gb, { h: (r) => (r.gb == null ? '-' : r.gb.toFixed(1)) }],
  ...(full === 'past' ? [num('得点', 'rs'), num('失点', 'ra')] : full ? [num('残り', 'left'), ['連勝・連敗', (r) => r.run, { h: (r) => runText(r.run) }], num('得点', 'rs'), num('失点', 'ra'), num('本塁打', 'hr'), num('盗塁', 'sb'), rate('打率', 'avg', r3), rate('防御率', 'era', f2),
    ['交流戦', (r) => wlt(r.inter)]] : [])];
const ranked = (l) => l.rows.map((r, i) => ({ ...r, rank: i + 1 }));

// 試合の結果(ある球団から見て)
function resultOf(g, tid) {
  const home = tid === g.home, [a, b] = home ? [g.hs, g.aws] : [g.aws, g.hs];
  return `${teamChip(home ? g.away : g.home)}<span class="${a > b ? 'good' : a < b ? 'bad' : ''}">${a > b ? '○' : a < b ? '●' : '△'}</span>${a}-${b}`;
}
function watchBox(w) {
  if (!w.players.length && !w.teams.length) return '';
  const bat = w.players.filter((p) => p.pos !== 1), pit = w.players.filter((p) => p.pos === 1);
  const state = (p) => (p.status !== 'active' ? gone(p) : p.inj_until ? `<span class="bad">${esc(p.inj_name)}</span>` : p.first ? '一軍' : '二軍');
  const last = (p) => { const g = p.last; return g ? `<a href="#/game/${g.game_id}">${md(g.date)}</a> ${p.pos === 1 ? `${ip(g.outs)}回 ${g.r}失点 ${g.so}奪三振${g.dec ? ` ${esc(g.dec)}` : ''}` : `${g.ab}打数${g.h}安打${g.hr ? ` ${g.hr}本塁打` : ''}${g.rbi ? ` ${g.rbi}打点` : ''}`}` : '-'; };
  const ps = (rows, cols) => (rows.length ? table([['選手', (p) => p.name, { l: 1, h: (p) => teamChip(p.tid) + pl(p.id, p.name) }], ['', (p) => p.status, { l: 1, h: state }], ...cols.map(([n, v, o]) => [n, (p) => (p.s ? v(p.s) : null), { h: (p) => (p.s ? (o?.h ? o.h(p.s) : v(p.s)) : '-') }]), ['最近の試合', (p) => p.last?.date, { l: 1, h: last }]], rows) : '');
  const ts = w.teams.length ? table([['球団', (r) => r.id, { l: 1, h: (r) => teamLink(r.id) }], ['順位', (r) => `${r.rank}位`], num('勝', 'w'), num('敗', 'l'), num('分', 't'), ['', (r) => r.run, { h: (r) => runText(r.run) }], ['最近の試合', (r) => r.last?.date, { l: 1, h: (r) => (r.last ? `<a href="#/game/${r.last.id}">${md(r.last.date)}</a> ${resultOf(r.last, r.id)}` : '-') }]], w.teams) : '';
  return `<h2>注目</h2><div class="watch">${ts}${ps(bat, pick(BAT, '試合 安打 本塁打 打点 盗塁 打率 OPS'))}${ps(pit, pick(PIT, '登板 勝 敗 S H 投球回 奪三振 防御率'))}</div>${w.news.length ? `<details><summary>注目のニュース</summary>${newsList(w.news)}</details>` : ''}`;
}

// ---- 画面 ----
async function pageHome() {
  const d = await api('home');
  const LABEL = { avg: '打率', hr: '本塁打', rbi: '打点', era: '防御率', w: '勝利', so: '奪三振' };
  const top = (t) => `<div><h2>${esc(t.name)} 個人成績</h2><div class="tops">${t.lists.map((l) => `<div><h3>${LABEL[l.key]}</h3><ol>${l.rows.map((r) => `<li>${teamChip(r.tid)}${pl(r.id, r.name)}<b>${esc(r.text)}</b></li>`).join('')}</ol></div>`).join('')}</div></div>`;
  return `<div class="cols">${d.standings.map((l) => `<div><h2>${esc(l.name)}</h2>${table(standCols(), ranked(l), { hl: (r) => r.champion })}</div>`).join('')}</div>
    ${d.series.length ? `<h2>${st.year}年 ポストシーズン</h2>${seriesBox(d.series)}` : ''}
    ${watchBox(d.watch)}
    <h2>${d.date ? `<a href="#/day/${d.date}">${md(d.date)}の試合</a>` : '試合'}</h2>${d.date ? cards(d.games) : '<p>開幕前です。右上のボタンで時間を進めてください。</p>'}
    ${d.tops.some((t) => t.lists.some((l) => l.rows.length)) ? `<div class="cols">${d.tops.map(top).join('')}</div>` : ''}
    <h2><a href="#/news">ニュース</a></h2>${newsList(d.news)}`;
}
// 順位争い。色は球団ごとに決まっていて、順位が変わっても変わらない
function raceChart(race, league) {
  const { dates, line } = race;
  if (dates.length < 5) return '';
  const ts = st.teams.filter((t) => t.league === league);
  return chart({ title: '貯金(勝ち-負け)の推移', x: dates, label: md, height: 280, base: 0, table: 1, fmt: (v) => (v > 0 ? '+' : '') + v,
    tick: (i) => (i && dates[i].slice(5, 7) !== dates[i - 1].slice(5, 7) ? `${+dates[i].slice(5, 7)}月` : ''),
    series: ts.map((t, i) => ({ name: t.name, short: t.short, slot: i + 1, v: line[t.id] })) });
}
async function pageStandings(year) {
  const d = await api('standings', year ? { year } : {});
  return `<h1>${d.year}年 順位表</h1><div class="tabs">${yearPick(d.years, d.year, 'standings/')}</div>${yearNav(d.year, 'standings/')}` + (d.series.length ? `<h2>ポストシーズン</h2>${seriesBox(d.series)}` : '') + d.leagues.map((l) => {
    if (!l.rows.length) return '';
    const vs = d.live && l.rows.map((o, i) => [esc(teamOf(o.id).short), (r) => (r.id === o.id ? '―' : wlt(r.vs[i]))]);
    return `<h2>${esc(l.name)}</h2>${table(standCols(d.live || 'past'), ranked(l), { hl: (r) => r.champion })}
      ${raceChart(d.race, l.league)}
      ${vs ? `<h3>対戦成績(勝-敗-分)</h3>${table([['球団', (r) => r.id, { l: 1, h: (r) => teamLink(r.id) }], ...vs], l.rows)}` : ''}`;
  }).join('');
}
async function pageCalendar(month) {
  if (month && month.length === 4) month = +month === st.year && st.phase !== 'off' ? '' : month + '-10';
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
  return `<h1>日程・結果</h1><div class="tabs">${yearPick(d.years, d.year, 'calendar/')}${d.months.map((x) => `<a href="#/calendar/${x}"${x === d.month ? ' aria-current="true"' : ''}>${+x.slice(5)}月</a>`).join('')}</div>${yearNav(d.year, 'calendar/')}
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
  const top = `<h1>${vs}</h1><p><a href="#/day/${g.date}">${esc(g.label)}</a>　${esc(g.park)}${g.inter ? '　交流戦' : ''}${g.series ? `　<a href="#/standings/${g.year}">${g.series}</a>` : ''}</p>`;
  if (!g.line) return top + `<p>${g.status === '中止' ? '雨天中止になりました。' : 'まだ行われていません。'}</p>`;
  const led = g.managers.some(Boolean) ? `<p class="small">監督　${g.managers.map((m, i) => (m ? `${teamChip(i ? g.home : g.away)}${mgr(m.id, m.name)}` : '')).filter(Boolean).join('　')}</p>` : '';
  const L = g.line, n = Math.max(9, L.a.length);
  const line = (tid, r, s, h, e) => `<tr><td class="l">${teamLink(tid)}</td>${[...Array(n)].map((_, i) => `<td class="c">${r[i] ?? (i < L.a.length ? 'x' : '')}</td>`).join('')}<td><b>${s}</b></td><td>${h}</td><td>${e}</td></tr>`;
  const DEC = { 勝: '勝利投手', 敗: '敗戦投手', S: 'セーブ' };
  const dec = Object.keys(DEC).map((k) => g.pit.find((p) => p.dec === k)).filter(Boolean)
    .map((p) => `${DEC[p.dec]} ${teamChip(p.team_id)}${pl(p.player_id, p.name)}(${p.rec[0]}勝${p.rec[1]}敗${p.rec[2]}S)`).join('　');
  const hr = g.homers.map((h) => `${teamChip(h.half ? g.home : g.away)}${pl(h.id, h.name)} ${h.no}号(${h.inn}回${h.half ? '裏' : '表'} ${['', 'ソロ', '2ラン', '3ラン', '満塁'][h.runs]}、${esc(h.pit)})`).join('<br>');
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
    if (key !== cur) { cur = key; plays += `<div class="half">${p.inn}回${p.half ? '裏' : '表'} ${teamChip(p.half ? g.home : g.away)}の攻撃</div>`; pit = 0; }
    if (p.pit !== pit) { pit = p.pit; plays += `<div class="small muted">投手 ${pl(p.pit, p.pn)}</div>`; }
    plays += `<div class="play"><span class="muted">${['無死', '一死', '二死'][p.outs]}${RUN[p.bases]}</span><span>${pl(p.bat, p.bn)}</span><span>${esc(p.text)}${p.runs ? ` <span class="rs">${p.runs}点(${p.aws}-${p.hs})</span>` : ''}</span></div>`;
  }
  return `${top}${led}<div class="scroll"><table><thead><tr><th class="l">球団</th>${[...Array(n)].map((_, i) => `<th class="c">${i + 1}</th>`).join('')}<th>計</th><th>安</th><th>失</th></tr></thead>
    <tbody>${line(g.away, L.a, g.aws, L.ah, L.ae)}${line(g.home, L.h, g.hs, L.hh, L.he)}</tbody></table></div>
    <p>${dec || '引き分け'}</p>${hr ? `<p>本塁打　${hr}</p>` : ''}${box(g.away)}${box(g.home)}
    <details><summary><h2 style="display:inline-block">試合の経過</h2></summary>${plays}</details>`;
}
async function pageLeaders(kind, lv, year) {
  const farm = lv === '2', pit = kind === 'pit';
  const d = await api('leaders', { kind, lv: farm ? 2 : 1, year: year || '' });
  const sum = d.year === 'all', lg = sessionStorage.lg || 'E', all = sessionStorage.all === '1';
  const filter = !farm && !sum && !all;
  let rows = d.rows.filter((r) => sum || lg === 'A' || r.league === lg);
  if (filter) rows = rows.filter((r) => r.q);
  const cols = [['', () => null, { h: (r, n) => n + 1 }], ['選手', (r) => r.name, { l: 1, s: 1, h: (r) => teamChip(r.team_id) + pl(r.player_id, r.name) }],
    ['', (r) => (pit ? r.throws : r.pos), { l: 1, s: 1, h: (r) => (pit ? HAND[r.throws] + '投' : PS[r.pos]) }],
    ...(sum ? [['年', (r) => r.y0, { h: (r) => `${r.y0}〜${r.status === 'active' ? '' : r.y1}` }]] : []),
    ...(pit ? (farm ? pick(PIT, '登板 先発 勝 敗 投球回 被安打 被本 四球 奪三振 失点 自責 防御率 WHIP') : [...PIT1, ...(sum ? [] : [num('HP', 'hp')]), rate('勝率', 'wpct', r3)])
      : farm ? pick(BAT, '試合 打席 打数 得点 安打 二塁打 本塁打 打点 盗塁 四球 三振 打率 出塁率 長打率 OPS') : BAT1)];
  const y = year ? '/' + year : '', to = (k, l) => `#/leaders/${k}/${l}${l === 2 && year === 'all' ? '' : y}`, L = farm ? 2 : 1;
  const by = sum ? (pit ? '勝' : '安打') : pit ? '防御率' : '打率';
  return `<h1>${sum ? '通算' : d.year + '年'} 個人成績</h1><div class="tabs">${yearPick(d.years, d.year, `leaders/${kind}/${L}/`, !farm)}${tabLink(to('bat', L), '打撃', !pit)}${tabLink(to('pit', L), '投手', pit)}　${tabLink(to(kind, 1), '一軍', !farm)}${tabLink(to(kind, 2), '二軍', farm)}
    ${sum ? '' : `　<select id="lg" aria-label="リーグ">${[...Object.entries(st.leagues), ['A', '両リーグ']].map(([k, v]) => `<option value="${k}"${k === lg ? ' selected' : ''}>${v}</option>`).join('')}</select>`}
    ${farm || sum ? '' : `<label><input type="checkbox" id="all"${all ? ' checked' : ''}> 規定${pit ? '投球回' : '打席'}に届かない選手も含める</label>`}</div>${sum ? '' : yearNav(d.year, 'leaders/bat/1/')}
    <p class="small muted">見出しを押すと並べ替えます。上位100人まで</p>${farm ? '' : sabrNote(pit)}${table(cols, rows, { sort: 1, limit: 100, by: cols.findIndex((c) => c[0] === by) })}`;
}
async function pageTitles(year) {
  const d = await api('titles', year ? { year } : {});
  const t = (rows, name) => table([[name, (r) => r.title, { l: 1 }], ['選手', (r) => r.name, { l: 1, h: (r) => teamChip(r.tid) + pl(r.id, r.name) }], ['成績', (r) => r.text]], rows);
  return `<h1>${d.year}年 タイトル・表彰</h1><div class="tabs">${yearPick(d.years, d.year, 'titles/')}</div>${yearNav(d.year, 'titles/')}${d.live ? '<p class="muted">シーズン途中の首位です。</p>' : ''}
    <div class="cols">${d.leagues.map((l) => `<div><h2>${esc(l.name)}</h2>${t(l.titles, 'タイトル')}${l.awards.length ? `<br>${t(l.awards, '表彰')}` : ''}${l.manager ? `<p>最優秀監督　${teamChip(l.manager.tid)}${mgr(l.manager.id, l.manager.name)}</p>` : ''}</div>`).join('')}</div>`;
}
// 時代ごとの平均。始まりのニュースがあった年から次の時代の前の年まで
function ageTable(ages, eras) {
  if (ages.length < 2) return '';
  const mean = (a, k) => { const v = eras.filter((r) => r.year >= a.start && (!a.end || r.year <= a.end)).map((r) => r[k]); return v.length ? v.reduce((x, y) => x + y, 0) / v.length : null; };
  return `<h2>時代の移り変わり</h2>${table([['期間', (a) => a.start, { l: 1, h: (a) => (a.end ? `${a.start}〜${a.end}年` : `${a.start}年〜`) }], ['', (a) => a.name, { l: 1 }], ...[['打率', 'avg', r3], ['1球団の本塁打', 'hr', f0], ['1球団の三振', 'so', f0], ['1試合の得点', 'r', f2], ['防御率', 'era', f2]].map(([n, k, f]) => [n, (a) => mean(a, k), { h: (a) => f(mean(a, k)) }])], ages)}`;
}
function eraCharts(rows) {
  if (rows.length < 3) return '';
  const one = (title, key, fmt) => chart({ title, x: rows.map((r) => r.year), fmt, height: 170, table: 1, series: [{ name: '', slot: 1, v: rows.map((r) => r[key]) }] });
  return `<h2>球界全体の移り変わり</h2><div class="cols">${one('打率', 'avg', r3)}${one('防御率', 'era', f2)}${one('1試合の得点(1球団)', 'r', f2)}${one('1球団の年間本塁打', 'hr', f0)}${one('1球団の年間三振', 'so', f0)}</div>`;
}
async function pageYearbook(year) {
  const d = await api('yearbook', year ? { year } : {});
  if (!d.year) return '<h1>年鑑</h1><p>最初のシーズンが終わると、ここに1年のまとめができます。</p>';
  const i = d.years.indexOf(d.year), nav = (y, t) => (y ? `<a href="#/yearbook/${y}">${t}</a>` : '');
  const who = (r) => `${teamChip(r.tid ?? r.team_id)}${pl(r.id ?? r.player_id, r.name)}`;
  const lead = d.lead.map((r) => `<div class="card${r.what === '日本一' ? ' top' : ''}"><h3>${esc(r.what)}</h3><div class="big">${teamLink(r.tid)}</div><p>${esc(r.text)}</p><p class="small muted">${esc(r.note)}${r.loser ? `(対 ${esc(teamOf(r.loser).name)})` : ''}${r.date ? `　${md(r.date)}に決定` : ''}</p></div>`).join('');
  const prize = table([['', (r) => (r.league ? st.leagues[r.league] : '') + ' ' + r.kind, { l: 1 }], ['選手', (r) => r.name, { l: 1, h: who }], ['成績', (r) => r.note, { l: 1 }]], d.prizes);
  const war = table([['', () => null, { h: (r, n) => n + 1 }], ['選手', (r) => r.name, { l: 1, h: (r) => `${who(r)} <span class="muted small">${PS[r.pos]}</span>` }], ['WAR', (r) => f1(r.war)], ['成績', (r) => r.text, { l: 1 }]], d.war);
  const lgs = Object.keys(st.leagues), kinds = [...new Set(d.titles.map((r) => r.kind))];
  const titles = table([['タイトル', (k) => k, { l: 1 }], ...lgs.map((lg) => [esc(st.leagues[lg]), (k) => k, { l: 1, h: (k) => d.titles.filter((r) => r.kind === k && r.league === lg).map((r) => `${who(r)} <span class="small muted">${esc(r.note)}</span>`).join('<br>') || '-' }])], kinds);
  const play = (c) => (c.key ? `${c.key.inn}回${c.key.half ? '裏' : '表'}、${pl(c.key.id, c.key.name)}の${esc(c.key.text)}で${c.key.runs}点を挙げて勝ち越し` : '');
  const games = d.classics.map((c) => `<div class="classic"><div>${gameCard(c.game, 1)}</div><div><p class="tags">${c.tags.map((t) => `<span>${esc(t)}</span>`).join('')}</p><p class="small">${play(c)}</p></div></div>`).join('');
  const streak = table([['', (r) => r.name, { l: 1 }], ['', (r) => r.rows[0].n, { h: (r) => `<b>${r.unit === '回' ? ip(r.rows[0].n) : r.rows[0].n}</b>${r.unit}` }], ['', (r) => r.rows, { l: 1, h: (r) => r.rows.slice(0, 3).map((x) => `${r.group === 'team' ? teamLink(x.id) : who(x)} <span class="small muted">${md(x.start)}〜${md(x.end)}</span>`).join('<br>') + (r.rows.length > 3 ? `<br><span class="small muted">ほか${r.rows.length - 3}</span>` : '') }]], d.streaks);
  const diff = (k, f) => { const n = d.before && d.era[k] - d.before[k]; return n == null ? '' : `(前年比 ${n >= 0 ? '+' : '-'}${f(Math.abs(n))})`; };
  const age = d.age ? `<p><b>${esc(d.age.name)}</b>${d.age.start === d.year ? 'の始まり' : `の${d.year - d.age.start + 1}年目`}</p>` : '';
  const era = d.era ? `<p>1球団の平均は、打率 ${r3(d.era.avg)}${diff('avg', r3)}、本塁打 ${f0(d.era.hr)}本${diff('hr', f0)}、1試合の得点 ${f2(d.era.r)}${diff('r', f2)}、防御率 ${f2(d.era.era)}${diff('era', f2)}。</p>` : '';
  const left = d.leavers.length ? `<p class="small muted">この年に退いた${d.left}人のうち、通算の WAR が多かった選手です。戦力外からの引退も含みます。</p>${table([['選手', (r) => r.name, { l: 1, h: (r) => `${who(r)} <span class="muted small">${PS[r.pos]}</span>` }], num('年齢', 'age'), ['通算WAR', (r) => f1(r.war)], ['一軍の通算成績', (r) => r.text, { l: 1 }]], d.leavers)}` : '<p class="muted">まだ発表されていません</p>';
  const moves = d.moves.length ? table([['', (r) => r.kind, { l: 1 }], ['選手', (r) => r.name, { l: 1, h: (r) => `${pl(r.player_id, r.name)} <span class="muted small">${r.pos === 1 ? ROLE[r.role] : PS[r.pos]}</span>` }], ['移籍', (r) => r.src, { l: 1, h: (r) => `${r.src ? teamChip(r.src) : ''}→ ${r.dst ? teamChip(r.dst) : '海外'}` }]], d.moves) : '<p class="muted">FA と海外への移籍はありません</p>';
  const draft = d.draft.length ? table([['球団', (r) => r.team_id, { l: 1, h: (r) => teamLink(r.team_id) }], ['1位指名', (r) => r.name, { l: 1, h: (r) => `${pl(r.player_id, r.name)} <span class="muted small">${r.pos === 1 ? ROLE[r.role] : PS[r.pos]}・${esc(r.origin)}</span>` }], ['', (r) => (r.bids > 1 ? `${r.bids}球団競合` : ''), { l: 1 }]], d.draft) : '<p class="muted">まだ行われていません</p>';
  return `<h1>${d.year}年 年鑑</h1><div class="tabs">${yearPick(d.years, d.year, 'yearbook/')}${nav(d.years[i - 1], '← 前の年')}${nav(d.years[i + 1], '次の年 →')}</div>${yearNav(d.year, 'yearbook/')}
    ${d.off ? '<p class="small muted">オフの出来事は、時間を進めると加わります。</p>' : ''}<div class="cards">${lead}</div>${age}${era}
    <h2>優勝争い</h2><div class="cols">${d.standings.map((l) => `<div><h3>${esc(l.name)}</h3>${table(standCols(), ranked(l), { hl: (r) => r.champion })}${raceChart(d.race, l.league)}</div>`).join('')}</div>
    <h2>名勝負</h2><div class="cols">${games}</div>
    <div class="cols"><div><h2>表彰</h2>${prize}${d.best.length ? `<p>最優秀監督　${d.best.map((m) => `${esc(st.leagues[m.league])} ${teamChip(m.tid)}${mgr(m.id, m.name)}`).join('　')}</p>` : ''}</div><div><h2>WAR の上位</h2>${war}</div></div>
    <h2>タイトル</h2>${titles}
    <div class="cols"><div><h2>連続記録</h2><p class="small muted">この年でいちばん長かったもの</p>${streak}</div><div><h2>記録</h2><div class="tall">${newsList(d.records)}</div></div></div>
    <h2>去った選手</h2>${left}
    ${d.managers.length ? `<h2>監督の交代</h2>${table([['球団', (r) => r.tid, { l: 1, h: (r) => teamLink(r.tid) }], ['この年', (r) => r.old.name, { l: 1, h: (r) => mgr(r.old.id, r.old.name) }], ['次の年', (r) => r.new.name, { l: 1, h: (r) => mgr(r.new.id, r.new.name) }]], d.managers)}` : ''}
    <div class="cols"><div><h2>移籍</h2>${moves}<p class="small"><a href="#/moves/${d.year}">${d.trades ? `トレード${d.trades}件を含む、` : ''}すべての移籍</a></p></div><div><h2>ドラフト</h2>${draft}<p class="small"><a href="#/draft/${d.year}">すべての指名</a></p></div></div>
    ${d.hall.length ? `<h2>殿堂入り</h2><p>${d.hall.map((r) => `${who(r)}(得票率${r.pct.toFixed(1)}%)`).join('、')}</p>` : ''}`;
}
async function pageHistory() {
  const d = await api('history');
  const lg = Object.entries(st.leagues);
  return `<h1>歴史</h1><h2>球団の通算</h2>${table([['球団', (r) => r.id, { l: 1, s: 1, h: (r) => teamLink(r.id) }], num('リーグ優勝', 'first'), num('日本一', 'win'), num('日本シリーズ出場', 'js'), num('Aクラス', 'a'), num('勝', 'w'), num('敗', 'l'), rate('勝率', 'pct', r3)], d.teams, { sort: 1, by: 1 })}
    ${ageTable(d.ages, d.eras)}${eraCharts(d.eras)}
    <h2>年ごとの優勝</h2>${table([yearCol('yearbook'),
      ...lg.map(([k, v]) => [esc(v), (r) => r[k]?.team_id, { l: 1, h: (r) => (r[k] ? `${teamLink(r[k].team_id)} <span class="muted small">${r[k].w}-${r[k].l}-${r[k].t}</span>` : '') }]),
      ['日本一', (r) => r.js, { l: 1, h: (r) => (r.js ? `${teamLink(r.js.winner)} <span class="muted small">${r.js.score} ${teamChip(r.js.loser)}</span>` : '') }],
      ...lg.map(([k, v]) => [`${esc(v)} MVP`, (r) => r.mvp[k], { l: 1, h: (r) => { const m = r.mvp[k]; return m ? `${teamChip(m.tid)}${pl(m.id, m.name)}` : ''; } }])], d.rows)}`;
}
const recordTabs = (now) => `<div class="tabs">${[['bat', '打撃', ''], ['pit', '投手', '/pit'], ['s-bat', '連続(打者)', '/streak/bat'], ['s-pit', '連続(投手)', '/streak/pit'], ['s-team', '連勝・連敗', '/streak/team']].map(([k, t, h]) => tabLink('#/records' + h, t, k === now)).join('')}</div>`;
async function pageStreaks(kind) {
  const d = await api('streaks', { kind });
  const who = ['', (r) => r.name, { l: 1, h: (r) => (kind === 'team' ? teamLink(r.id) : teamChip(r.tid) + pl(r.id, r.name)) }], no = ['', () => null, { h: (r, n) => n + 1 }];
  const NOTE = { bat: '四死球と犠打だけの試合では、安打と本塁打の記録は途切れません。', pit: '失点した登板で途切れます。イニングは、無失点だった登板の投球回だけを足したものです。', team: '引き分けでは途切れません。' };
  return `<h1>連続記録</h1>${recordTabs('s-' + kind)}<p class="small muted">公式戦だけを数え、シーズンはまたぎません。${NOTE[kind]}</p>${d.rows.map((k) => {
    const n = [k.name, (r) => r.n, { h: (r) => `<b>${k.unit === '回' ? ip(r.n) : r.n}</b>${k.unit}` }];
    const best = `<h3>歴代</h3>${table([no, who, n, ['期間', (r) => r.start, { l: 1, h: (r) => `<a href="#/day/${r.end}">${r.start.slice(0, 4)}年 ${md(r.start)}〜${md(r.end)}</a>` }]], k.best)}`;
    const live = `<h3>継続中</h3>${k.live.length ? table([who, n, ['いつから', (r) => r.start, { h: (r) => md(r.start) }]], k.live) : '<p class="muted">目立つ記録は続いていません</p>'}`;
    return `<h2>${k.name}</h2>${d.live ? `<div class="cols"><div>${best}</div><div>${live}</div></div>` : best}`;
  }).join('')}`;
}
async function pageRecords(kind) {
  const d = await api('records');
  const F = { avg: r3, ops: r3, era: f2, fip: f2, opsp: f0, erap: f0, war: f1 }, pit = kind === 'pit';
  const list = d.rows.filter((r) => (r.kind === 'pit') === pit);
  const no = ['', () => null, { h: (r, n) => n + 1 }], who = ['選手', (r) => r.name, { l: 1, h: (r) => teamChip(r.tid) + pl(r.id, r.name) }];
  return `<h1>歴代記録</h1>${recordTabs(pit ? 'pit' : 'bat')}<p class="small muted">黄色は現役。通算の打率・OPS・OPS+は3000打席、防御率・ERA+・FIPは1000投球回以上の選手だけです。</p>${sabrNote(pit)}${list.map((r) => {
    const v = [r.name, (x) => x.v, { h: (x) => `<b>${(F[r.key] || String)(x.v)}</b>` }];
    return `<h2>${r.name}</h2><div class="cols"><div><h3>通算</h3>${table([no, who, v, ['年', (x) => x.y0, { h: (x) => `${x.y0}〜${x.active ? '' : x.y1}` }]], r.career, { hl: (x) => x.active })}</div><div><h3>シーズン</h3>${table([no, who, v, yearCol('standings')], r.season)}</div></div>`;
  }).join('')}`;
}
async function pageDraft(year) {
  const d = await api('draft', year ? { year } : {});
  if (!d.rows.length) return `<h1>${d.year ? d.year + '年 ' : ''}ドラフト</h1><p>まだ行われていません。日本シリーズの後の木曜日にあります。</p>`;
  const who = (r) => `${pl(r.player_id, r.name)} <span class="muted small">${r.pos === 1 ? ROLE[r.role] : PS[r.pos]}・${esc(r.origin)}</span>`;
  const ids = d.rows.filter((r) => r.round === 1).map((r) => r.team_id).sort((a, b) => a - b), max = Math.max(...d.rows.map((r) => r.round));
  const best = d.rows.filter((r) => r.g).sort((a, b) => b.g - a.g).slice(0, 15);
  return `<h1>${d.year}年 ドラフト会議</h1><div class="tabs">${yearPick(d.years, d.year, 'draft/')}</div>${yearNav(d.year, 'draft/')}
    ${table([['球団', (r) => r, { l: 1, h: (r) => teamChip(r) }], ...[...Array(max)].map((_, i) => [`${i + 1}位`, (t) => t, { l: 1, h: (t) => { const r = d.rows.find((x) => x.team_id === t && x.round === i + 1); return r ? who(r) + (r.bids > 1 ? `<br><b class="small">${r.bids}球団競合</b>` : '') : ''; } }])], ids)}
    ${best.length ? `<h2>その後</h2>${table([['選手', (r) => r.name, { l: 1, h: (r) => teamChip(r.team_id) + who(r) }], ['順位', (r) => r.round + '位'], ['', (r) => (r.status === 'active' ? '現役' : ''), { l: 1 }], ['一軍の通算成績', (r) => r.text, { l: 1 }]], best)}` : ''}`;
}
async function pageMoves(year) {
  const d = await api('moves', year ? { year } : {});
  const who = (r) => `${pl(r.player_id ?? r.id, r.name)} <span class="muted small">${r.pos === 1 ? ROLE[r.role] : PS[r.pos]}</span>`;
  const day = ['日付', (r) => r.date, { l: 1, h: (r) => `<a href="#/day/${r.date}">${md(r.date)}</a>` }];
  const cols = [day, ['選手', (r) => r.name, { l: 1, h: who }], ['元の球団', (r) => r.src, { l: 1, h: (r) => teamLink(r.src) }], ['新しい球団', (r) => r.dst, { l: 1, h: (r) => (r.dst ? teamLink(r.dst) : '海外') }]];
  const of = (...kinds) => d.rows.filter((r) => kinds.includes(r.kind));
  const sec = (title, rows, extra = []) => (rows.length ? `<h2>${title}</h2>${table([...cols, ...extra], rows)}` : '');
  const note = ['', (r) => r.note, { l: 1 }], kind = ['', (r) => r.kind, { l: 1 }];
  const tr = of('トレード'), pairs = tr.filter((_, i) => i % 2 === 0).map((r, i) => [r, tr[2 * i + 1]]);
  const list = d.year ? `<div class="tabs">${yearPick(d.years, d.year, 'moves/')}</div>${yearNav(d.year, 'moves/')}
    ${sec('FA と人的補償', of('FA', '人的補償'), [kind, note])}
    ${pairs.length ? `<h2>トレード</h2>${table([['日付', (r) => r[0].date, { l: 1, h: (r) => day[2].h(r[0]) }], ['', (r) => r[0].name, { l: 1, h: (r) => teamChip(r[0].src) + who(r[0]) }], ['', () => '⇔'], ['', (r) => r[1].name, { l: 1, h: (r) => teamChip(r[1].src) + who(r[1]) }]], pairs)}` : ''}
    ${sec('海外', of('海外', '海外から復帰'), [note])}${sec('退団した選手の獲得', of('獲得'))}` : '<p>まだ移籍はありません。</p>';
  const now = (title, rows, last) => (rows.length ? `<h2>${title}</h2>${table([['選手', (r) => r.name, { l: 1, h: (r) => teamChip(r.tid) + who(r) }], num('年齢', 'age'), last], rows)}` : '');
  return `<h1>${d.year ? `${d.year}年の移籍` : '移籍'}</h1>${list}
    ${now('いま海外にいる選手', d.abroad, ['海外へ', (r) => r.left_year + '年'])}${now('いまの推定年俸の上位', d.top, ['推定年俸', (r) => yen(r.salary)])}`;
}
const span = (a, b) => (a === b ? `${a}` : `${a}〜${b}`);
const MGR = [num('勝', 'w'), num('敗', 'l'), num('分', 't'), rate('勝率', 'pct', r3), num('優勝', 'first'), num('日本一', 'js')];
const MGR_STATE = { free: '', retired: '勇退・引退' };
function hallOfManagers(rows) {
  const who = ['監督', (r) => r.name, { l: 1, h: (r) => mgr(r.id, r.name) }], pct = ['得票率', (r) => r.vote.toFixed(1) + '%'];
  const year = ['年', (r) => r.year, { l: 1 }], won = rows.filter((r) => r.elected);
  return `<h2>監督の殿堂</h2><p class="muted">現場を退いた監督を、選手とは別に毎年1月の投票で選びます。勝ち数、優勝、日本一などが評価されます。</p>${won.length ? table([year, who, pct, ...MGR], won) : '<p>殿堂入りした監督はまだいません。</p>'}${rows.length > won.length ? `<details><summary>これまでの投票</summary>${table([year, who, pct, ...MGR], rows, { hl: (r) => r.elected })}</details>` : ''}`;
}
async function pageManagers() {
  const d = await api('managers');
  const who = ['監督', (r) => r.name, { l: 1, s: 1, h: (r) => mgr(r.id, r.name) + (r.hall ? ' <b class="small">殿堂</b>' : '') }];
  return `<h1>監督</h1>${table([['球団', (r) => r.tid, { l: 1, h: (r) => teamLink(r.tid) }], who, num('年齢', 'age'), ['就任', (r) => r.since, { h: (r) => `${r.since}年` }], ['契約', (r) => r.until, { h: (r) => `${r.until}年まで` }], ['癖', (r) => r.traits.length, { l: 1, h: (r) => esc(r.traits.join('、') || '癖の少ない采配') }], ...MGR], d.now)}
    ${d.best.length ? `<h2>通算の勝ち数</h2><p class="small muted">見出しを押すと並べ替えます。上位50人まで。黄色はいま指揮を執っている監督</p>${table([['', () => null, { h: (r, n) => n + 1 }], who, ['率いた球団', (r) => r.teams.length, { l: 1, h: (r) => r.teams.map(teamChip).join('') }], ...MGR], d.best, { sort: 1, by: 3, hl: (r) => r.status === 'active' })}` : ''}`;
}
// 癖の目盛り。中央がふつうで、点の寄った側を好む
const leanBox = (rows) => `<div class="lean">${rows.map((s) => `<div><div class="ends"><span class="${s.v <= -0.6 ? 'on' : ''}">${esc(s.minus)}</span><span>${esc(s.name)}</span><span class="${s.v >= 0.6 ? 'on' : ''}">${esc(s.plus)}</span></div><div class="m"><i style="left:${50 + s.v * 24}%"></i></div></div>`).join('')}</div>`;
const mgrYears = (m) => table([yearCol('standings'), ['球団', (r) => r.team_id, { l: 1, h: (r) => (r.team_id ? teamLink(r.team_id) : '') }], ['順位', (r) => r.rank, { h: (r) => (r.rank ? `${r.rank}位` : r.year ? '途中' : '') }], num('勝', 'w'), num('敗', 'l'), num('分', 't'), ['勝率', (r) => (r.w + r.l ? r.w / (r.w + r.l) : null), { h: (r) => r3(r.w + r.l ? r.w / (r.w + r.l) : null) }],
  ['', (r) => r.js, { l: 1, h: (r) => (r.year ? [r.js ? '日本一' : r.rank === 1 ? '優勝' : '', r.award ? '最優秀監督' : ''].filter(Boolean).join('、') : `優勝${r.first}回、日本一${r.js}回`) }]], [...m.years, ...(m.years.length > 1 ? [m] : [])], { hl: (r) => r.rank === 1 });
async function pageManager(id) {
  const m = await api('manager', { id });
  const kv = [['いま', m.tid && m.status === 'active' ? `${teamLink(m.tid)} 監督(${m.since}年から、契約は${m.until}年まで)` : MGR_STATE[m.status] || '声がかかるのを待っている'], ['年齢', `${m.age}歳(${m.birth.replaceAll('-', '/')}生)`],
    ['経歴', m.pid ? `元選手(<a href="#/player/${m.pid}">現役時代の成績</a>)` : 'コーチ出身'], ['通算', `${m.w}勝${m.l}敗${m.t}分、優勝${m.first}回、日本一${m.js}回`],
    ...(m.hall.some((h) => h.elected) ? [['殿堂', `<a href="#/hall">${m.hall.find((h) => h.elected).year}年に殿堂入り</a>`]] : [])];
  return `<h1>${esc(m.name)} <span class="muted">監督</span></h1><dl class="kv">${kv.map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join('')}</dl>
    <h2>采配の癖</h2><p>${esc(m.traits.join('、') || '癖の少ない采配をする')}</p>${leanBox(m.style)}<p class="small muted">強さではなく好みです。どちらに寄っていても、勝ち数はほとんど変わりません。</p>
    <h2>監督としての成績</h2>${m.years.length ? mgrYears(m) : '<p>まだ指揮を執っていません。</p>'}<h2>ニュース</h2>${newsList(m.news, 'y')}`;
}
async function pageHall(year) {
  const d = await api('hall', year ? { year } : {});
  const who = ['選手', (r) => r.name, { l: 1, h: (r) => `${teamChip(r.team_id)}${pl(r.player_id, r.name)} <span class="muted small">${POS[r.pos]}</span>` }];
  const pct = ['得票率', (r) => r.pct.toFixed(1) + '%'], text = ['一軍の通算成績', (r) => r.text, { l: 1 }], left = ['引退', (r) => r.left_year + '年'];
  return `<h1>殿堂</h1><p class="muted">引退から5年たった選手を、毎年1月の投票で選びます。得票率75%以上で殿堂入りです。</p>
    ${d.members.length ? table([yearCol('hall'), who, pct, left, text], d.members) : '<p>殿堂入りした選手はまだいません。</p>'}
    ${d.year ? `<h2>${d.year}年の投票</h2><div class="tabs">${yearPick(d.years, d.year, 'hall/')}</div>${table([who, pct, left, text], d.ballot, { hl: (r) => r.elected })}` : ''}
    ${hallOfManagers(d.managers)}
    ${d.numbers.length ? `<h2>永久欠番</h2>${table([['球団', (r) => r.tid, { l: 1, h: (r) => teamLink(r.tid) }], num('番号', 'number'), ['選手', (r) => r.name, { l: 1, h: (r) => pl(r.id, r.name) }]], d.numbers)}` : ''}`;
}
async function pageTeams() {
  return `<h1>球団</h1>${Object.entries(st.leagues).map(([k, v]) => `<h2>${esc(v)}</h2><div class="teams">${st.teams.filter((t) => t.league === k).map((t) => `<a href="#/team/${t.id}">${chip(t.id)}${esc(t.name)}</a>`).join('')}</div>`).join('')}`;
}
function rankChart(past) {
  const rs = [...past].reverse();
  return rs.length < 3 ? '' : chart({ title: 'リーグ順位', x: rs.map((r) => r.year), fmt: (v) => v + '位', flip: 1, range: [1, 6], step: 1, height: 170, series: [{ name: '', slot: 1, v: rs.map((r) => r.rank) }] });
}
async function pageTeam(id) {
  const d = await api('team', { id });
  const who = [['番', (r) => r.number, { s: 1 }], ['選手', (r) => r.name, { l: 1, s: 1, h: (r) => pl(r.id, r.name) + (r.inj_until ? ` <span class="bad small">${esc(r.inj_name)}</span>` : '') }],
    ['', (r) => r.role || r.pos, { l: 1, s: 1, h: (r) => (r.pos === 1 ? ROLE[r.role] : PS[r.pos]) }], ['投打', (r) => r.throws + r.bats, { l: 1, h: (r) => HAND[r.throws] + HAND[r.bats] }], num('年齢', 'age')];
  const wrap = (cols, k) => cols.map(([n, v, o]) => [n, (r) => v(r[k]), o && { ...o, h: o.h && ((r) => o.h(r[k])) }]);
  const sec = (title, first, pit) => {
    const k = first ? 's' : 'f';
    const cols = pit ? pick(PIT, first ? '登板 勝 敗 S H 投球回 奪三振 四球 防御率 WHIP' : '登板 勝 敗 投球回 奪三振 四球 防御率 WHIP') : pick(BAT, '試合 打席 安打 本塁打 打点 盗塁 打率 出塁率 OPS');
    return `<h3>${title}</h3>${table([...who, ...wrap(cols, k), ['評価', (r) => r.value, { h: (r) => Math.round(r.value) }], ['推定年俸', (r) => r.salary, { h: (r) => yen(r.salary) }]], d.players.filter((p) => !!p.first === first && (p.pos === 1) === pit), { sort: 1, by: who.length + cols.length })}`;
  };
  return `<h1>${chip(d.id)}${esc(d.name)} ${star('team', d.id)}</h1><p>${esc(st.leagues[d.league])} ${d.rank}位　${d.w}勝${d.l}敗${d.t}分　本拠地 ${esc(d.park)}(${d.roof ? '屋根あり' : '屋外'}${d.pf_hr >= 0.1 ? '、本塁打が出やすい' : d.pf_hr <= -0.1 ? '、本塁打が出にくい' : ''})</p>
    <p>監督 ${mgr(d.manager.id, d.manager.name)}(${d.manager.age}歳、${d.manager.since}年から)　${esc(d.manager.traits.join('、') || '癖の少ない采配をする')}</p>
    <p>年俸の総額 ${yen(d.pay)}(12球団中${d.pay_rank}位)　資金力 ${d.rich > 0.8 ? 'とても豊か' : d.rich > 0.3 ? '豊か' : d.rich > -0.3 ? 'ふつう' : d.rich > -0.8 ? '乏しい' : 'とても乏しい'}${d.retired.length ? `　永久欠番 ${d.retired.map((r) => `${r.number}(${pl(r.id, r.name)})`).join('、')}` : ''}</p>
    <h2>一軍</h2>${sec('投手', true, true)}${sec('野手', true, false)}<h2>二軍</h2><p class="small muted">成績は二軍のもの</p>${sec('投手', false, true)}${sec('野手', false, false)}
    ${d.past.length ? `<h2>年ごとの成績</h2>${rankChart(d.past)}${table([yearCol('standings'), ['順位', (r) => r.rank + '位'], num('勝', 'w'), num('敗', 'l'), num('分', 't'), ['勝率', (r) => r3(r.w / (r.w + r.l))], num('得点', 'rs'), num('失点', 'ra'), ['', (r) => (r.js ? '日本一' : ''), { l: 1 }]], d.past, { hl: (r) => r.rank === 1 })}` : ''}
    ${d.managers.length ? `<h2>歴代の監督</h2>${table([['年', (r) => r.y0, { l: 1, h: (r) => span(r.y0, r.y1) }], ['監督', (r) => r.name, { l: 1, h: (r) => mgr(r.id, r.name) }], ...MGR], d.managers)}` : ''}
    <h2>最近の試合</h2>${cards(d.done, 1)}<h2>これからの試合</h2>${cards(d.todo, 1)}<h2>球団のニュース</h2>${newsList(d.news)}`;
}
const ABIL = { con: 'ミート', pow: '長打', eye: '選球眼', spd: '走力', fld: '守備', arm: '肩', stu: '球威', ctl: '制球', brk: '変化球', sta: 'スタミナ' };
const faNote = (p) => (p.fa_next && p.fa_next > st.year ? `(次の FA 権は${p.fa_next}年)` : p.served[0] >= p.fa_years ? '(FA 権あり)' : `(FA 権は${p.fa_years}年)`);
const moveCols = [yearCol('moves'), ['', (r) => r.kind, { l: 1 }],
  ['移籍', (r) => r.src, { l: 1, h: (r) => `${teamChip(r.src)}→ ${r.dst ? teamChip(r.dst) : '海外'}` }], ['', (r) => r.note, { l: 1 }]];
// 選手の年ごとの成績。項目は [見出し, 列, 表し方(なければ整数の棒), 出番が少ない年も出すか]
const GRAPH = { bat: [['本塁打', 'hr'], ['安打', 'h'], ['打点', 'rbi'], ['盗塁', 'sb'], ['打率', 'avg', r3], ['OPS', 'ops', r3], ['OPS+', 'opsp', f0], ['WAR', 'war', f1, 1]],
  pit: [['勝', 'w'], ['奪三振', 'so'], ['セーブ', 'sv'], ['ホールド', 'hld'], ['防御率', 'era', f2], ['投球回', 'outs'], ['FIP', 'fip', f2], ['ERA+', 'erap', f0], ['WAR', 'war', f1, 1]] };
function careerChart(p) {
  const kind = p.pos === 1 ? 'pit' : 'bat', by = new Map();
  p.years.filter((y) => y.lv === 1).forEach((y) => by.set(y.year, [...(by.get(y.year) || []), y]));
  if (by.size < 2) return '';
  const main0 = p.role === 'RP' ? (p.total[0].sv >= p.total[0].hld ? 'sv' : 'hld') : kind === 'pit' ? 'w' : 'hr';
  const key = GRAPH[kind].find((g) => g[1] === sessionStorage[`graph-${kind}`])?.[1] || main0;
  const [name, , fmt, any] = GRAPH[kind].find((g) => g[1] === key);
  const all = [...by.keys()], x = Array.from({ length: Math.max(...all) - Math.min(...all) + 1 }, (_, i) => Math.min(...all) + i);
  const sum = (ys, k) => ys.reduce((s, y) => s + y[k], 0);
  const value = (year) => {     // 途中で移籍した年は、球団ごとの成績を合わせる
    const ys = by.get(year);
    if (!ys) return null;
    if (!fmt) return sum(ys, key);
    if (key === 'war') return ys.some((y) => y.war != null) ? sum(ys, 'war') : null;
    if (kind === 'pit' ? sum(ys, 'outs') < 90 : sum(ys, 'pa') < 100) return null;
    if (key === 'fip') return ys.reduce((s, y) => s + y.fip * y.outs, 0) / sum(ys, 'outs');
    if (key === 'erap') return sum(ys, 'er') ? (100 * sum(ys, 'xer')) / sum(ys, 'er') : null;
    if (key === 'opsp') return ys.reduce((s, y) => s + y.opsp * y.pa, 0) / sum(ys, 'pa');
    if (key === 'era') return (sum(ys, 'er') * 27) / sum(ys, 'outs');
    const avg = sum(ys, 'h') / sum(ys, 'ab');
    if (key === 'avg') return avg;
    const on = sum(ys, 'h') + sum(ys, 'bb') + sum(ys, 'hbp');
    return on / (sum(ys, 'ab') + sum(ys, 'bb') + sum(ys, 'hbp') + sum(ys, 'sf')) + (sum(ys, 'h') + sum(ys, 'd') + 2 * sum(ys, 't') + 3 * sum(ys, 'hr')) / sum(ys, 'ab');
  };
  const v = x.map(value);
  const tabs = `<div class="tabs">${GRAPH[kind].map(([n, k]) => `<button data-graph="${kind} ${k}" aria-pressed="${k === key}">${n}</button>`).join('')}</div>`;
  return tabs + (v.some((a) => a != null) ? chart({ title: `年ごとの${name}${fmt && !any ? `(${kind === 'pit' ? '30回' : '100打席'}以上の年)` : ''}`, x, fmt: fmt || (key === 'outs' ? ip : String), bar: !fmt, base: { opsp: 100, erap: 100, war: 0 }[key], step: key === 'outs' ? Math.max(...v) > 360 ? 150 : 90 : !fmt && Math.max(...v) < 5 ? 1 : 0, height: 190, series: [{ name: '', slot: 1, v }] }) : '<p class="muted">十分な出番のある年がありません</p>');
}
async function pagePlayer(id) {
  const p = await api('player', { id });
  const pit = p.pos === 1;
  const kv = [['所属', teamLink(p.tid)], ['登録', p.status !== 'active' ? gone(p) : p.inj_until ? `<span class="bad">${esc(p.inj_name)}(復帰は${md(p.inj_until)}ごろ)</span>` : p.first ? '一軍' : '二軍'],
    ['守備', pit ? `投手(${ROLE[p.role]})` : p.apt.map(([k, v], i) => (i ? `${PS[k]}(${Math.round(v * 100)}%)` : POS[k])).join(' ')], ['投打', `${HAND[p.throws]}投${HAND[p.bats]}打`],
    ['年齢', `${p.status === 'retired' ? '引退時' : ''}${p.age}歳(${p.birth.replaceAll('-', '/')}生)`], ['体格', `${p.height}cm ${p.weight}kg`], ['出身', esc(p.home)], ['経歴', p.origin === '外国人' ? `外国人(${p.entry_year}年入団)` : `${esc(p.origin)}から${p.entry_year}年入団${p.draft ? `(<a href="#/draft/${p.draft.year}">${p.draft.year}年ドラフト${p.draft.round}位</a>)` : ''}`],
    ...(pit ? [['球種', '直球、' + esc(p.pitches)]] : []), ...(p.status === 'active' ? [['推定年俸', yen(p.salary)]] : []),
    ['一軍登録', `${p.served[0]}年${p.served[1]}日${p.status === 'active' && p.fa_years ? faNote(p) : ''}`],
    ...(p.hall.some((h) => h.elected) ? [['殿堂', `<a href="#/hall">${p.hall.find((h) => h.elected).year}年に殿堂入り</a>`]] : [])];
  const cols = pit ? PIT1 : BAT1;
  const farmCols = pit ? pick(PIT, '登板 先発 勝 敗 投球回 被安打 被本 四球 奪三振 失点 自責 防御率 WHIP') : pick(BAT, '試合 打席 打数 得点 安打 二塁打 本塁打 打点 盗塁 四球 三振 打率 出塁率 長打率 OPS');
  const lead = [yearCol('standings'), ['球団', (r) => r.team_id, { l: 1, h: (r) => (r.team_id ? teamChip(r.team_id) : '') }]];
  const years = (lv) => { const ys = p.years.filter((y) => y.lv === lv); return ys.length > 1 ? [...ys, p.total[lv - 1]] : ys; };
  const sumRow = { hl: (r) => !r.year };
  const log = [['日付', (r) => r.date, { l: 1, h: (r) => `<a href="#/game/${r.game_id}">${md(r.date)}</a>${KIND[r.kind] ? ` <span class="small muted">${KIND[r.kind]}</span>` : ''}` }],
    ['相手', (r) => r.home, { l: 1, h: (r) => resultOf(r, r.team_id) }],
    ...(pit ? [['結果', (r) => r.dec, { l: 1, h: (r) => (r.dec ? esc(r.dec) : r.gs ? '先発' : '') }], num('球数', 'np'), ...pick(PIT, '投球回 打者 被安打 被本 四球 死球 奪三振 失点 自責')]
      : [['打順', (r) => r.ord, { l: 1, h: (r) => (r.sub ? '途中' : `${r.ord}番`) + ` ${esc(r.pos)}` }], ...pick(BAT, '打席 打数 得点 安打 二塁打 三塁打 本塁打 打点 盗塁 四球 三振 失策')])];
  return `<h1><span class="muted">${p.number}</span> ${esc(p.name)} ${star('player', p.id)}</h1><dl class="kv">${kv.map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join('')}</dl>
    <h2>能力</h2><div class="abil">${Object.entries(p.abil).map(([k, v]) => `<div>${ABIL[k]}<b>${Math.round(v)}</b><div class="m"><i style="width:${v}%"></i></div></div>`).join('')}</div>
    <h2>一軍成績</h2>${p.years.some((y) => y.lv === 1) ? `<p><a href="#/splits/${p.id}">条件別の成績(左右・走者・月・相手)</a></p>` : ''}${careerChart(p)}${sabrNote(pit)}${table([...lead, ...cols], years(1), sumRow)}<h2>二軍成績</h2>${table([...lead, ...farmCols], years(2), sumRow)}
    ${p.awards.length ? `<h2>タイトル・表彰</h2>${table([yearCol('titles'), ['賞', (r) => r.kind, { l: 1 }], ['成績', (r) => r.note, { l: 1 }]], p.awards)}` : ''}
    ${p.moves.length ? `<h2>移籍</h2>${table(moveCols, p.moves)}` : ''}
    ${p.manager ? `<h2>監督として</h2><p>${mgr(p.manager.id, p.name)}　${esc(p.manager.traits.join('、') || '癖の少ない采配をする')}</p>${p.manager.years.length ? mgrYears(p.manager) : ''}` : ''}
    ${p.hall.length ? `<h2>殿堂の投票</h2>${table([yearCol('hall'), ['得票率', (r) => r.pct.toFixed(1) + '%'], ['', (r) => (r.elected ? '殿堂入り' : ''), { l: 1 }]], p.hall, { hl: (r) => r.elected })}` : ''}
    <h2>ニュース</h2>${newsList(p.news, 'y')}<h2>試合ごとの成績${p.log.length ? `(${p.log[0].date.slice(0, 4)}年)` : ''}</h2>${table(log, p.log)}`;
}
async function pageSplits(id, year) {
  const d = await api('splits', { id, year: year || '' }), pit = d.pos === 1;
  const head = `<h1>${pl(d.id, d.name)} 条件別成績</h1>`;
  if (!d.year) return head + '<p>一軍の成績がまだありません。</p>';
  const lab = ['', (r) => r.label, { l: 1 }], who = (t) => [t, (r) => r.name, { l: 1, h: (r) => teamChip(r.tid) + pl(r.id, r.name) }];
  const pa = pick(BAT, '打席 打数 安打 二塁打 三塁打 本塁打 四球 三振 打率 出塁率 長打率 OPS').map(([n, ...x]) => [pit ? { 打席: '打者', 安打: '被安打', 二塁打: '被二塁打', 三塁打: '被三塁打', 本塁打: '被本塁打', 三振: '奪三振', 打率: '被打率', 出塁率: '被出塁率', 長打率: '被長打率', OPS: '被OPS' }[n] || n : n, ...x]);
  const by = pit ? pick(PIT, '登板 勝 敗 S H 投球回 被安打 被本 四球 奪三振 自責 防御率 WHIP') : pick(BAT, '試合 打席 打数 安打 二塁打 本塁打 打点 盗塁 四球 三振 打率 出塁率 長打率 OPS');
  const sec = (title, rows, first, cols) => (rows.length ? `<h2>${title}</h2>${table([first, ...cols], rows)}` : '');
  return `${head}<div class="tabs">${yearPick(d.years, d.year, `splits/${d.id}/`, true)}</div><p class="small muted">一軍の公式戦だけです。得点圏は、二塁か三塁に走者がいる場面です。</p>
    ${sec('左右別', d.hand, lab, pa)}${sec('走者別', d.runner, lab, pa)}${sec('月別', d.month, lab, by)}${sec('本拠地と敵地', d.place, lab, by)}
    ${sec('対戦球団別', d.team, ['球団', (r) => r.tid, { l: 1, h: (r) => teamLink(r.tid) }], by)}${sec(pit ? 'よく対戦した打者' : 'よく対戦した投手', d.pairs, who(pit ? '打者' : '投手'), pa)}`;
}
async function pageNews(kind) {
  const k = kind ? decodeURIComponent(kind) : '';
  const d = await api('news', k ? { kind: k } : {});
  return `<h1>ニュース</h1><div class="tabs">${['', '優勝', 'CS', '日本一', 'タイトル', '表彰', '記録', '試合', 'ドラフト', 'FA', 'トレード', '移籍', '海外', '契約', '殿堂', '監督', '時代', '入団', '引退', '戦力外', '退団', '故障', '公示', '中止'].map((x) => `<a href="#/news${x ? '/' + x : ''}"${x === k ? ' aria-current="true"' : ''}>${x || 'すべて'}</a>`).join('')}</div>${newsList(d.rows, 'y')}`;
}
async function pageSearch(q) {
  const text = decodeURIComponent(q);
  const d = await api('search', { q: text });
  return `<h1>「${esc(text)}」の検索結果</h1>${table([['選手', (r) => r.name, { l: 1, h: (r) => teamChip(r.tid) + pl(r.id, r.name) }], ['守備', (r) => POS[r.pos], { l: 1 }], num('年齢', 'age'), ['登録', (r) => (r.status !== 'active' ? gone(r) : r.first ? '一軍' : '二軍'), { l: 1 }]], d.rows)}${d.managers.length ? `<h2>監督</h2>${table([['監督', (r) => r.name, { l: 1, h: (r) => (r.status === 'active' ? teamChip(r.tid) : '') + mgr(r.id, r.name) }], ...MGR], d.managers)}` : ''}`;
}
async function pageSaves() {
  const d = await api('saves');
  const free = (base) => { let n = 1; while (d.files.some((f) => f.file === `${base}${n}.db`)) n++; return `${base}${n}`; };
  const rows = d.files.map((f) => `<tr${f.file === d.current ? ' class="hl"' : ''}><td class="l">${esc(f.file)}</td><td class="l">${f.broken ? '<span class="bad">読めません</span>' : esc(f.date?.replaceAll('-', '/'))}</td><td class="l">${f.modified}</td><td>${(f.size / 1e6).toFixed(1)}MB</td>
    <td>${f.file === d.current ? '開いています' : f.broken ? '' : `<button data-load="${esc(f.file)}">開く</button>`}${local ? ` <button data-export="${esc(f.file)}">書き出す</button> <button data-remove="${esc(f.file)}">消す</button>` : ''}</td></tr>`).join('');
  return `<h1>セーブ</h1>${d.files.length ? `<div class="scroll"><table><thead><tr><th class="l">名前</th><th class="l">世界の日付</th><th class="l">更新</th><th>大きさ</th><th></th></tr></thead><tbody>${rows}</tbody></table></div><p class="small muted">進めるたびに自動で保存します。${local ? '保存先はこのブラウザの中だけです。閲覧データを消すと世界も消えるので、残したいものは「書き出す」でファイルにしてください。' : ''}</p>` : '<p>まだ世界がありません。下から新しい世界を作ってください。</p>'}
    ${d.current ? `<h2>いまの状態を別名で残す</h2><form class="form" data-post="copy"><label>名前 <input name="name" required value="${esc(d.current.replace(/\.db$/, ''))}_控え"></label><button class="go">残す</button></form>` : ''}
    ${local ? '<h2>ファイルから読み込む</h2><form class="form" data-post="import"><label>書き出したファイル <input type="file" name="file" accept=".db" required></label><button class="go">読み込む</button></form>' : ''}
    <h2>新しい世界を作る</h2><form class="form" data-post="new"><label>名前 <input name="name" required value="${free('world')}"></label><label>シード <input name="seed" inputmode="numeric" placeholder="空ならランダム"></label><label>前史 <input name="before" type="number" min="0" max="50" value="10" style="width:64px"> 年</label><button class="go">作る</button></form>
    <p class="small muted">2027年の開幕前から始めます。前史は、それより前に自動で進めておく年数です(1年あたり${local ? '10秒前後' : '数秒'})。0 にすると、過去の記録のないまっさらな世界になります。</p>
    ${local ? '<p class="small muted">架空の球団と選手による非公式のソフトです。実在の団体や人物とは関係ありません。<a href="https://github.com/ykkz-y/baseball-sim">説明とソースコード</a></p>' : ''}`;
}
async function pageSettings() {
  return `<h1>設定</h1><h2>球団名</h2><p class="muted">表示だけが変わります。過去のニュースの文面はそのままです。</p><form data-post="team_names">${Object.entries(st.leagues).map(([k, v]) => `<h3>${esc(v)}</h3><div class="teams">${st.teams.filter((t) => t.league === k).map((t) => `<label>${chip(t.id)}<input name="${t.id}" value="${esc(t.name)}" required maxlength="20" aria-label="${esc(t.name)}の新しい名前"></label>`).join('')}</div>`).join('')}<p><button class="go">変更する</button></p></form>`;
}
async function goHome() {
  st = await api('status');     // 先に読まないと、世界がないものとしてセーブ画面に戻される
  location.hash = '#/';
  await refresh();
  if ((await api('job')).job?.finished === false) watch();
}
main.addEventListener('submit', async (e) => {
  e.preventDefault();
  const f = e.target, v = Object.fromEntries(new FormData(f)), ep = f.dataset.post;
  const b = f.querySelector('button');
  b.disabled = true;
  try {
    if (ep === 'import') await local.upload(v.file); else await post(ep, ep === 'team_names' ? { names: v } : v);
    if (ep === 'new' || ep === 'import') local?.keep();
    if (ep === 'new') await goHome(); else await refresh();
  } catch (err) { toast(err.message); b.disabled = false; }
});
main.addEventListener('click', async (e) => {
  const { load, export: out, remove } = e.target.dataset;
  try {
    if (load) { await post('load', { file: load }); await goHome(); }
    if (out) await local.download(out);
    if (remove && confirm(`${remove} を消します。元には戻せません。`)) { await local.remove(remove); await refresh(); }
  } catch (err) { toast(err.message); }
});
main.addEventListener('click', async (e) => {
  const w = e.target.dataset.watch?.split(' ');
  if (!w) return;
  try {
    await post('watch', { kind: w[0], id: +w[1], on: e.target.getAttribute('aria-pressed') !== 'true' });
    st = await api('status');
    e.target.outerHTML = star(w[0], +w[1]);
    main.querySelector('.star').focus();
  } catch (err) { toast(err.message); }
});
main.addEventListener('click', (e) => {
  const g = e.target.dataset.graph?.split(' ');
  if (!g) return;
  sessionStorage[`graph-${g[0]}`] = g[1];
  route().then(() => main.querySelector(`[data-graph="${g[0]} ${g[1]}"]`)?.focus({ preventScroll: true }));
});
main.addEventListener('change', (e) => {
  if (e.target.id === 'lg') sessionStorage.lg = e.target.value;
  else if (e.target.id === 'all') sessionStorage.all = e.target.checked ? '1' : '';
  else if (e.target.dataset.go) { location.hash = `#/${e.target.dataset.go}${e.target.value}`; return; } else return;
  route();
});

const routes = [[/^#\/$/, pageHome], [/^#\/standings(?:\/(\d+))?$/, pageStandings], [/^#\/calendar(?:\/([\d-]+))?$/, pageCalendar], [/^#\/day\/([\d-]+)$/, pageDay],
  [/^#\/game\/(\d+)$/, pageGame], [/^#\/leaders\/(bat|pit)(?:\/([12]))?(?:\/(\d+|all))?$/, pageLeaders], [/^#\/titles(?:\/(\d+))?$/, pageTitles],
  [/^#\/history$/, pageHistory], [/^#\/yearbook(?:\/(\d+))?$/, pageYearbook], [/^#\/records(?:\/(pit))?$/, pageRecords], [/^#\/records\/streak\/(bat|pit|team)$/, pageStreaks], [/^#\/splits\/(\d+)(?:\/(\d+|all))?$/, pageSplits], [/^#\/draft(?:\/(\d+))?$/, pageDraft], [/^#\/teams$/, pageTeams], [/^#\/managers$/, pageManagers], [/^#\/manager\/(\d+)$/, pageManager], [/^#\/moves(?:\/(\d+))?$/, pageMoves], [/^#\/hall(?:\/(\d+))?$/, pageHall],
  [/^#\/team\/(\d+)$/, pageTeam], [/^#\/player\/(\d+)$/, pagePlayer], [/^#\/news(?:\/(.+))?$/, pageNews], [/^#\/search\/(.+)$/, pageSearch],
  [/^#\/saves$/, pageSaves], [/^#\/settings$/, pageSettings]];
const PARENT = { day: 'calendar', game: 'calendar', team: 'teams', player: 'teams', splits: 'teams', manager: 'managers' };
let seq = 0, shown = '';
async function route() {
  const me = ++seq;
  let h = location.hash || '#/';
  if (st.no_world && h !== '#/saves') { location.hash = '#/saves'; return; }
  const m = routes.map(([re, fn]) => [h.match(re), fn]).find((x) => x[0]);
  const key = h.split('/')[1] || '', nav = PARENT[key] || key;
  document.querySelectorAll('nav a').forEach((a) => a.toggleAttribute('aria-current', a.getAttribute('href').split('/')[1] === nav));
  tables = [];
  charts = [];
  let html;
  try { html = m ? await m[1](...m[0].slice(1)) : '<p>ページが見つかりません。</p>'; } catch (e) { html = `<p class="bad">${esc(e.message)}</p>`; }
  if (me !== seq) return;       // 読んでいる間に別の画面へ移った
  main.innerHTML = html;
  drawCharts();
  if (shown !== h) scrollTo(0, 0);
  shown = h;
}

// ---- 時間を進める ----
const advButtons = document.querySelectorAll('.adv [data-until]');
let running = false;
async function refresh() {
  st = await api('status');
  $('#date').innerHTML = st.no_world ? '' : `${esc(st.label)}<small>${esc(st.next)}</small>`;
  advButtons.forEach((b) => (b.disabled = running || !!st.no_world));
  if (!st.no_world) $('[data-until=phase]').textContent = st.until;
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
  if (running || st.no_world) return;
  running = true;
  try { await post('advance', until === 'year' ? { until, years: +$('#years').value } : { until }); await watch(); } catch (e) { running = false; toast(e.message); await refresh(); }
}
advButtons.forEach((b) => b.addEventListener('click', () => advance(b.dataset.until)));
$('#stop').addEventListener('click', () => post('stop'));
document.addEventListener('keydown', (e) => {
  if (e.key.toLowerCase() === 'n' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.repeat && !e.target.closest('input, select')) advance('day');
});
$('#search-form').addEventListener('submit', (e) => { e.preventDefault(); const v = e.target.querySelector('input').value.trim(); if (v) location.hash = `#/search/${encodeURIComponent(v)}`; });
addEventListener('hashchange', route);
(async () => { await refresh(); if ((await api('job')).job?.finished === false) watch(); })();
