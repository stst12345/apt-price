// 🏠 아파트 실거래·전세가율 비교기 (apt.1yeol.com) — 프론트엔드 (의존성 0)
// 순수 계산 함수는 파일 상단에 모아 두고(QuickJS 단위 테스트), DOM 초기화는 하단에서 한다.
'use strict';

// ───────────────────────────── 순수 함수 ─────────────────────────────

function defaultRisk() {
  return (typeof window !== 'undefined' && window.APT_DATA && window.APT_DATA.risk)
    ? window.APT_DATA.risk
    : { safeMax: 60, dangerMin: 80, labels: { safe: '안전', caution: '주의', danger: '위험' }, desc: {} };
}

function kstDayKey(ms) {
  const n = Number(ms);
  if (!isFinite(n)) return '';
  return new Date(n + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

function formatNumber(n) {
  const v = Number(n);
  if (!isFinite(v)) return '–';
  const s = String(Math.round(Math.abs(v))).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return (v < 0 ? '-' : '') + s;
}

/** 만원 단위 정수 → '31억 5,000만원' / '5,200만원' */
function formatEok(manwon) {
  const m = Math.round(Number(manwon));
  if (!isFinite(m) || m <= 0) return '–';
  const eok = Math.floor(m / 10000);
  const rest = m % 10000;
  if (eok > 0 && rest > 0) return eok + '억 ' + formatNumber(rest) + '만원';
  if (eok > 0) return eok + '억원';
  return formatNumber(rest) + '만원';
}

/** 차트 축 라벨용 짧은 표기: 315000 → '31.5억' */
function formatEokShort(manwon) {
  const m = Number(manwon);
  if (!isFinite(m) || m <= 0) return '';
  if (m >= 10000) {
    const eok = Math.round((m / 10000) * 10) / 10;
    return (Number.isInteger(eok) ? String(eok) : eok.toFixed(1)) + '억';
  }
  return formatNumber(m) + '만';
}

/** 전세가율(%) = 전세가 / 매매가 * 100, 소수 1자리 */
function calcRatio(sale, jeonse) {
  const s = Number(sale);
  const j = Number(jeonse);
  if (!isFinite(s) || !isFinite(j) || s <= 0 || j < 0) return null;
  return Math.round((j / s) * 1000) / 10;
}

/** 안전(≤60%) · 주의(60% 초과~80% 미만) · 위험(≥80%) */
function riskLevel(ratio, thresholds) {
  if (ratio === null || ratio === undefined || !isFinite(Number(ratio))) return null;
  const t = thresholds || defaultRisk();
  const r = Number(ratio);
  if (r <= t.safeMax) return 'safe';
  if (r >= t.dangerMin) return 'danger';
  return 'caution';
}

function riskLabel(level, thresholds) {
  const t = thresholds || defaultRisk();
  return (t.labels && t.labels[level]) || { safe: '안전', caution: '주의', danger: '위험' }[level] || '';
}

/** 금액 입력 파서: '315000' · '315,000' · '31.5억' · '31억 5,000' · '3.4억' → 만원 정수 */
function parsePriceInput(raw) {
  if (typeof raw !== 'string' && typeof raw !== 'number') return null;
  let s = String(raw).trim();
  if (!s) return null;
  s = s.replace(/[, ]/g, '').replace(/만원|만/g, '').replace(/원/g, '');
  if (!/^[0-9]+(\.[0-9]+)?(억([0-9]+(\.[0-9]+)?)?)?$/.test(s)) return null;
  if (s.indexOf('억') >= 0) {
    const parts = s.split('억');
    const eok = parts[0] === '' ? 0 : Number(parts[0]);
    const rest = parts[1] ? Number(parts[1]) : 0;
    if (!isFinite(eok) || !isFinite(rest)) return null;
    const total = Math.round(eok * 10000 + rest);
    return total > 0 ? total : null;
  }
  const n = Number(s);
  if (!isFinite(n) || n <= 0) return null;
  return Math.round(n);
}

/** 계산기 입력 2개를 평가: { ok, error?, sale, jeonse, ratio, risk } */
function evaluateCalc(saleRaw, jeonseRaw, thresholds) {
  const sale = parsePriceInput(saleRaw);
  if (sale === null) return { ok: false, error: '매매가를 만원 단위 숫자(예: 315000) 또는 억 단위(예: 31.5억)로 입력하세요.' };
  const jeonse = parsePriceInput(jeonseRaw);
  if (jeonse === null) return { ok: false, error: '전세가를 만원 단위 숫자(예: 155000) 또는 억 단위(예: 15.5억)로 입력하세요.' };
  const ratio = calcRatio(sale, jeonse);
  return { ok: true, sale: sale, jeonse: jeonse, ratio: ratio, risk: riskLevel(ratio, thresholds) };
}

function normalizeQuery(q) {
  return String(q || '').trim().toLowerCase().replace(/\s+/g, '');
}

/** 단지 목록 필터: 시도 필터 + 다중 토큰 검색(단지명·별칭·동·시군구·시도) */
function filterComplexes(list, query, sido) {
  const items = Array.isArray(list) ? list : [];
  const tokens = normalizeQuery(query).split('').length ? String(query || '').trim().toLowerCase().split(/\s+/).filter(Boolean) : [];
  return items.filter(function (c) {
    if (sido && sido !== '전체' && c.sido !== sido) return false;
    if (!tokens.length) return true;
    const hay = normalizeQuery([
      c.name, c.dong, c.sigungu, c.sido, c.location,
      (c.aliases || []).join(' ')
    ].join(' '));
    return tokens.every(function (t) { return hay.indexOf(normalizeQuery(t)) >= 0; });
  });
}

/** 차트 좌표 계산: trend(월별) → 매매·전세 점 배열 (공유 y축 스케일, null은 빈 점으로) */
function buildChartPoints(trend, width, height, pad) {
  const w = Number(width) || 640;
  const h = Number(height) || 260;
  const p = pad || { left: 58, right: 14, top: 16, bottom: 30 };
  const rows = Array.isArray(trend) ? trend : [];
  if (!rows.length) return { sale: [], jeonse: [], min: 0, max: 0, plotW: 0, plotH: 0, pad: p };
  let min = Infinity;
  let max = -Infinity;
  rows.forEach(function (t) {
    ['sale', 'jeonse'].forEach(function (k) {
      if (t[k] === null || t[k] === undefined) return;
      const v = Number(t[k]);
      if (isFinite(v)) { if (v < min) min = v; if (v > max) max = v; }
    });
  });
  if (!isFinite(min) || !isFinite(max)) { min = 0; max = 1; }
  if (min === max) { const d = Math.max(1, max * 0.05); min -= d; max += d; }
  const span = max - min;
  const yMin = min - span * 0.06;
  const yMax = max + span * 0.06;
  const plotW = w - p.left - p.right;
  const plotH = h - p.top - p.bottom;
  const xAt = function (i) { return rows.length === 1 ? p.left + plotW / 2 : p.left + (plotW * i) / (rows.length - 1); };
  const yAt = function (v) { return p.top + plotH * (1 - (v - yMin) / (yMax - yMin)); };
  const build = function (key) {
    return rows.map(function (t, i) {
      const raw = t[key];
      const v = Number(raw);
      if (raw === null || raw === undefined || !isFinite(v)) return { x: Math.round(xAt(i) * 10) / 10, y: null, v: null };
      return { x: Math.round(xAt(i) * 10) / 10, y: Math.round(yAt(v) * 10) / 10, v: v };
    });
  };
  return { sale: build('sale'), jeonse: build('jeonse'), min: yMin, max: yMax, plotW: plotW, plotH: plotH, pad: p };
}

function computeVotePercents(votes) {
  const v = votes || {};
  const safe = Math.max(0, Number(v.safe) || 0);
  const caution = Math.max(0, Number(v.caution) || 0);
  const danger = Math.max(0, Number(v.danger) || 0);
  const total = safe + caution + danger;
  const pct = function (n) { return total ? Math.round((n / total) * 100) : 0; };
  return { safe: safe, caution: caution, danger: danger, total: total, safePct: pct(safe), cautionPct: pct(caution), dangerPct: pct(danger) };
}

/** 한줄평 입력 검증 (서버 검증과 같은 규칙) */
function validateReviewInput(input) {
  const raw = input || {};
  const body = String(raw.body === undefined || raw.body === null ? '' : raw.body).trim().replace(/\s+/g, ' ');
  const nicknameRaw = String(raw.nickname === undefined || raw.nickname === null ? '' : raw.nickname).trim();
  const password = String(raw.password === undefined || raw.password === null ? '' : raw.password).trim();
  if (body.length < 2 || body.length > 200) return { ok: false, error: 'body_length' };
  if (nicknameRaw.length > 12) return { ok: false, error: 'nickname_length' };
  if (!/^\d{4}$/.test(password)) return { ok: false, error: 'password_format' };
  return {
    ok: true,
    value: {
      body: body,
      nickname: nicknameRaw ? nicknameRaw : '익명',
      password: password
    }
  };
}

function escapeHtml(s) {
  return String(s === undefined || s === null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function hashPct(n) { return Math.max(0, Number(n) || 0); }

// ───────────────────────────── DOM 초기화 ─────────────────────────────

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
}

function boot() {
  const page = document.body && document.body.dataset ? document.body.dataset.page : '';
  if (page === 'complex') initComplexPage();
  else if (page === 'home') initHomePage();
}

function getData() {
  return (typeof window !== 'undefined' && window.APT_DATA) ? window.APT_DATA : { complexes: [], site: {}, risk: defaultRisk(), news: {} };
}

function apiFetch(path, options) {
  const opts = Object.assign({ headers: { 'Accept': 'application/json' } }, options || {});
  if (opts.body && typeof opts.body !== 'string') {
    opts.body = JSON.stringify(opts.body);
    opts.headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers);
  }
  return fetch(path, opts).then(function (res) {
    return res.json().catch(function () { return { ok: false, error: 'invalid_response' }; })
      .then(function (data) { data._status = res.status; return data; });
  });
}

/* ── 홈 ── */
function initHomePage() {
  const data = getData();
  const state = { sido: '전체', q: '' };

  const listEl = document.getElementById('complex-list');
  const countEl = document.getElementById('complex-count');
  const statusEl = document.getElementById('search-status');
  const inputEl = document.getElementById('search-input');
  const sidoRow = document.getElementById('sido-chips');

  // 시도 칩
  const sidos = ['전체'];
  (data.complexes || []).forEach(function (c) { if (sidos.indexOf(c.sido) < 0) sidos.push(c.sido); });
  if (sidoRow) {
    sidoRow.innerHTML = '';
    sidos.forEach(function (s) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'filter-chip' + (s === '전체' ? ' is-active' : '');
      b.textContent = s;
      b.setAttribute('data-sido', s);
      b.addEventListener('click', function () {
        state.sido = s;
        Array.prototype.forEach.call(sidoRow.children, function (el) {
          el.classList.toggle('is-active', el.getAttribute('data-sido') === s);
        });
        renderComplexList();
      });
      sidoRow.appendChild(b);
    });
  }

  function renderComplexList() {
    if (!listEl) return;
    const items = filterComplexes(data.complexes || [], state.q, state.sido);
    listEl.innerHTML = '';
    if (!items.length) {
      const p = document.createElement('p');
      p.className = 'empty-state';
      p.textContent = '조건에 맞는 단지가 없습니다. 동네 이름(예: 잠실동)이나 다른 단지명으로 검색해 보세요.';
      listEl.appendChild(p);
    } else {
      items.forEach(function (c) {
        const a = document.createElement('a');
        a.className = 'complex-card';
        a.href = '/c/' + encodeURIComponent(c.id);
        a.innerHTML =
          '<span class="complex-name">' + escapeHtml(c.name) + '</span>' +
          '<span class="complex-loc">' + escapeHtml(c.sido + ' ' + c.sigungu + ' ' + c.dong) + ' · ' + escapeHtml(String(c.built)) + '년 · ' + formatNumber(c.households) + '세대 · 전용 ' + escapeHtml(String(c.area)) + '㎡</span>' +
          '<span class="complex-foot"><span class="ratio">국토교통부 실거래가로 전세가율 보기 →</span></span>';
        listEl.appendChild(a);
      });
    }
    if (countEl) countEl.textContent = String(items.length);
    if (statusEl) {
      if (state.q || state.sido !== '전체') {
        const parts = [];
        if (state.q) parts.push('"' + state.q + '"');
        if (state.sido !== '전체') parts.push(state.sido);
        statusEl.hidden = false;
        statusEl.innerHTML = '';
        statusEl.appendChild(document.createTextNode(parts.join(' · ') + ' 검색 결과 ' + items.length + '개 · '));
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.textContent = '검색 초기화';
        btn.addEventListener('click', resetSearch);
        statusEl.appendChild(btn);
      } else {
        statusEl.hidden = true;
      }
    }
  }

  function resetSearch() {
    state.q = '';
    state.sido = '전체';
    if (inputEl) inputEl.value = '';
    if (sidoRow) {
      Array.prototype.forEach.call(sidoRow.children, function (el) {
        el.classList.toggle('is-active', el.getAttribute('data-sido') === '전체');
      });
    }
    if (typeof history !== 'undefined' && history.replaceState) {
      try { history.replaceState(null, '', '/'); } catch (e) { /* ignore */ }
    }
    renderComplexList();
  }

  // 검색 폼
  const form = document.getElementById('search-form');
  if (form) {
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      state.q = inputEl ? inputEl.value.trim() : '';
      renderComplexList();
      const target = document.getElementById('complexes');
      if (target && target.scrollIntoView) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }
  // 빠른 검색 칩
  Array.prototype.forEach.call(document.querySelectorAll('#quick-chips .chip'), function (chip) {
    chip.addEventListener('click', function () {
      const q = chip.getAttribute('data-q') || '';
      if (inputEl) inputEl.value = q;
      state.q = q;
      renderComplexList();
      const target = document.getElementById('complexes');
      if (target && target.scrollIntoView) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });

  // URL ?q= 초기 검색
  try {
    const params = new URLSearchParams(window.location.search);
    const q0 = params.get('q');
    if (q0) {
      state.q = q0;
      if (inputEl) inputEl.value = q0;
    }
  } catch (e) { /* ignore */ }

  renderComplexList();
  initCalculator();
  loadConfigBanner();
  loadPopular();
  loadNews((data.news && data.news.defaultQuery) || '아파트 전세가율 실거래가');
}

/* ── 전세가율 계산기 ── */
function initCalculator() {
  const form = document.getElementById('calc-form');
  if (!form) return;
  const saleEl = document.getElementById('calc-sale');
  const jeonseEl = document.getElementById('calc-jeonse');
  const emptyEl = document.getElementById('calc-empty');
  const outEl = document.getElementById('calc-output');

  function run(evaluate) {
    if (evaluate) {
      const res = evaluateCalc(saleEl ? saleEl.value : '', jeonseEl ? jeonseEl.value : '');
      showCalcResult(res);
    } else {
      clearCalcResult();
    }
  }

  function clearCalcResult() {
    if (emptyEl) emptyEl.hidden = false;
    if (outEl) outEl.hidden = true;
  }

  function showCalcResult(res) {
    const errEl = document.getElementById('calc-error');
    if (!res.ok) {
      if (emptyEl) emptyEl.hidden = false;
      if (outEl) outEl.hidden = true;
      if (errEl) { errEl.hidden = false; errEl.textContent = res.error; }
      if (emptyEl) emptyEl.textContent = res.error;
      return;
    }
    if (emptyEl) emptyEl.hidden = true;
    if (outEl) outEl.hidden = false;
    if (errEl) { errEl.hidden = true; errEl.textContent = ''; }
    const risk = defaultRisk();
    const level = res.risk || riskLevel(res.ratio);
    const badge = document.getElementById('calc-risk');
    document.getElementById('calc-ratio').textContent = String(res.ratio);
    if (badge) { badge.textContent = riskLabel(level); badge.className = 'risk-badge ' + level; }
    const marker = document.getElementById('calc-marker');
    if (marker) marker.style.left = Math.max(0, Math.min(100, res.ratio)) + '%';
    const descEl = document.getElementById('calc-desc');
    if (descEl) descEl.textContent = (risk.desc && risk.desc[level]) || '';
    const saleOut = document.getElementById('calc-sale-out');
    const jeonseOut = document.getElementById('calc-jeonse-out');
    const marginOut = document.getElementById('calc-margin');
    if (saleOut) saleOut.textContent = formatEok(res.sale);
    if (jeonseOut) jeonseOut.textContent = formatEok(res.jeonse);
    if (marginOut) {
      const margin = Math.round((risk.dangerMin - res.ratio) * 10) / 10;
      marginOut.textContent = margin >= 0 ? margin + '%p 남음' : Math.abs(margin) + '%p 초과 (위험)';
    }
  }

  form.addEventListener('submit', function (ev) { ev.preventDefault(); run(true); });
  [saleEl, jeonseEl].forEach(function (el) {
    if (el) el.addEventListener('input', function () { if (el.value.trim() === '') clearCalcResult(); });
  });
  const resetBtn = document.getElementById('calc-reset');
  if (resetBtn) resetBtn.addEventListener('click', function () {
    if (saleEl) saleEl.value = '';
    if (jeonseEl) jeonseEl.value = '';
    if (emptyEl) emptyEl.textContent = '매매가와 전세가를 입력하면 여기에 결과가 표시됩니다.';
    clearCalcResult();
  });
  Array.prototype.forEach.call(document.querySelectorAll('.calc-examples .chip'), function (chip) {
    chip.addEventListener('click', function () {
      if (saleEl) saleEl.value = chip.getAttribute('data-sale') || '';
      if (jeonseEl) jeonseEl.value = chip.getAttribute('data-jeonse') || '';
      run(true);
      const out = document.getElementById('calc-result');
      if (out && out.scrollIntoView) out.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
  });
}

/* ── 공통: 데이터 모드 배너 ── */
function loadConfigBanner() {
  return apiFetch('/api/config').then(function (cfg) {
    if (!cfg || !cfg.ok) return;
    applyConfigBanner(cfg);
  }).catch(function () { /* 정적 폴백: 배너 그대로 */ });
}

function applyConfigBanner(cfg) {
  const badge = document.getElementById('data-mode-badge');
  const text = document.getElementById('data-notice-text');
  const notice = document.getElementById('data-notice');
  const data = getData();
  const live = Boolean(cfg && (cfg.dataMode === 'live' || cfg.rtmsActive));
  if (live) {
    if (badge) { badge.textContent = (data.site && data.site.dataLiveLabel) || '국토교통부 실거래가'; badge.classList.add('is-live'); }
    if (text) text.textContent = (data.site && data.site.dataLiveNotice) || '국토교통부 실거래가 API에서 불러온 최신 실거래입니다.';
    if (notice) notice.classList.add('is-live');
  } else {
    if (badge) { badge.textContent = (data.site && data.site.dataModeLabel) || '샘플(예시) 데이터'; }
    if (text) text.textContent = (cfg && cfg.dataNotice) || (data.site && data.site.dataNotice) || '';
    if (notice) notice.classList.remove('is-live');
  }
}

/* ── 홈: 인기 보드 ── */
function loadPopular() {
  const listEl = document.getElementById('popular-list');
  const dongEl = document.getElementById('popular-dongs');
  const dayEl = document.getElementById('popular-day');
  if (!listEl || !dongEl) return;
  apiFetch('/api/popular').then(function (res) {
    if (!res || !res.ok) throw new Error('popular');
    const todayItems = (res.today && res.today.items) || [];
    const weekItems = (res.week && res.week.items) || [];
    const useWeek = todayItems.length === 0 && weekItems.length > 0;
    const items = useWeek ? weekItems : todayItems;
    const dongs = useWeek ? ((res.week && res.week.dongs) || []) : ((res.today && res.today.dongs) || []);
    renderPopularList(listEl, items, 'complex');
    renderPopularList(dongEl, dongs, 'dong');
    if (dayEl) {
      dayEl.textContent = useWeek
        ? '오늘 기록은 아직 없어 최근 7일 인기 순으로 보여줍니다 · 기준 ' + (res.day || '')
        : '한국 시간 오늘(' + (res.day || '') + ') 기준 조회 수';
    }
  }).catch(function () {
    renderPopularEmpty(listEl, '인기 보드를 지금 불러올 수 없습니다. 잠시 후 다시 열어 주세요.');
    renderPopularEmpty(dongEl, '인기 보드를 지금 불러올 수 없습니다.');
  });
}

function renderPopularEmpty(el, message) {
  el.innerHTML = '';
  const li = document.createElement('li');
  li.className = 'rank-empty';
  li.textContent = message;
  el.appendChild(li);
}

function renderPopularList(el, items, kind) {
  el.innerHTML = '';
  if (!items || !items.length) {
    const li = document.createElement('li');
    li.className = 'rank-empty';
    li.textContent = kind === 'dong' ? '아직 조회 기록이 없습니다.' : '아직 조회 기록이 없습니다. 단지를 열어 보면 여기에 표시됩니다.';
    el.appendChild(li);
    return;
  }
  items.forEach(function (it) {
    const li = document.createElement('li');
    if (kind === 'complex') {
      const a = document.createElement('a');
      a.className = 'rank-name';
      a.href = '/c/' + encodeURIComponent(it.complex_id || it.id || '');
      a.textContent = it.name || it.complex_id || '';
      li.appendChild(a);
      const sub = document.createElement('span');
      sub.className = 'rank-sub';
      sub.textContent = it.dong || '';
      li.appendChild(sub);
    } else {
      const span = document.createElement('span');
      span.className = 'rank-name';
      span.textContent = (it.dong || '') + (it.sigungu ? ' · ' + it.sigungu : '');
      li.appendChild(span);
    }
    const cnt = document.createElement('span');
    cnt.className = 'rank-count';
    cnt.textContent = formatNumber(it.views) + '회';
    li.appendChild(cnt);
    el.appendChild(li);
  });
}

/* ── 공통: 뉴스·블로그 ── */
function loadNews(query) {
  const wrap = document.getElementById('news-list');
  if (!wrap) return;
  const q = String(query || '').trim().slice(0, 60);
  apiFetch('/api/news?q=' + encodeURIComponent(q)).then(function (res) {
    if (!res || !res.ok) throw new Error('news');
    renderNews(wrap, res.items || [], res.notice);
  }).catch(function () {
    wrap.innerHTML = '';
    const p = document.createElement('p');
    p.className = 'empty-state';
    p.textContent = '뉴스를 지금 불러올 수 없습니다. 잠시 후 다시 열어 주세요.';
    wrap.appendChild(p);
  });
}

function renderNews(wrap, items, notice) {
  wrap.innerHTML = '';
  const noticeEl = document.getElementById('news-notice');
  if (noticeEl && notice) noticeEl.textContent = notice;
  if (!items.length) {
    const p = document.createElement('p');
    p.className = 'empty-state';
    p.textContent = '표시할 뉴스·블로그 결과가 없습니다.';
    wrap.appendChild(p);
    return;
  }
  items.forEach(function (it) {
    const a = document.createElement('a');
    a.className = 'news-card';
    a.href = it.link || '#';
    a.target = '_blank';
    a.rel = 'noopener noreferrer nofollow';
    const kind = document.createElement('span');
    kind.className = 'news-kind';
    kind.textContent = it.kind === 'blog' ? '블로그' : '뉴스';
    a.appendChild(kind);
    const title = document.createElement('span');
    title.className = 'news-title';
    title.textContent = it.title || '';
    a.appendChild(title);
    const desc = document.createElement('p');
    desc.className = 'news-desc';
    desc.textContent = it.description || '';
    a.appendChild(desc);
    const meta = document.createElement('span');
    meta.className = 'news-meta';
    meta.textContent = [it.source, it.date].filter(Boolean).join(' · ');
    a.appendChild(meta);
    wrap.appendChild(a);
  });
}

/* ── 단지 상세 페이지 ── */
function initComplexPage() {
  const data = getData();
  const id = document.body.dataset.complexId || '';
  const c = (data.complexes || []).filter(function (x) { return x.id === id; })[0];
  if (!c) {
    const nameEl = document.getElementById('complex-name');
    if (nameEl) nameEl.textContent = '단지를 찾을 수 없습니다';
    return;
  }

  apiFetch('/api/complex/' + encodeURIComponent(id)).then(function (res) {
    if (res && res.ok && res.price) {
      applyComplexDetail(res);
      if (res.votes) renderVotes(res.votes, loadMyVote(id));
    } else {
      applyComplexDetail(sampleResponseFrom(c));
    }
  }).catch(function () {
    // API 불능 시 샘플(예시) 기준값으로 폴백 (화면에 샘플 배지 표시)
    applyComplexDetail(sampleResponseFrom(c));
  });

  loadVotesAndReviews(id);
  loadNews(c.name + ' ' + c.dong + ' 아파트');
  recordView(id);
  bindVoteButtons(id);
  bindReviewForm(id);
}

/** APT_DATA의 샘플 단지로 API 실패 시 폴백 응답을 만든다 */
function sampleResponseFrom(c) {
  const ratio = calcRatio(c.sale, c.jeonse);
  const risk = riskLevel(ratio);
  const trend = Array.isArray(c.trend) ? c.trend : [];
  const change = function (key) {
    if (trend.length < 2) return 0;
    const a = Number(trend[0][key]);
    const b = Number(trend[trend.length - 1][key]);
    return a > 0 ? Math.round((b / a - 1) * 1000) / 10 : 0;
  };
  const site = getData().site || {};
  return {
    ok: true,
    dataMode: 'sample',
    price: {
      sale: c.sale, jeonse: c.jeonse, ratio: ratio, risk: risk, riskLabel: riskLabel(risk),
      saleChange12m: change('sale'), jeonseChange12m: change('jeonse'),
      asOf: (trend.length ? trend[trend.length - 1].ym : '') || '', basis: '',
    },
    trend: trend,
    deals: c.deals || { sale: [], jeonse: [] },
    notice: site.dataNotice || '',
  };
}

function applyComplexDetail(res) {
  if (!res || !res.ok || !res.price) return;
  const p = res.price;
  const mode = res.dataMode === 'live' ? 'live' : 'sample';
  const site = getData().site || {};
  const risk = defaultRisk();
  const setText = function (id, text) { const el = document.getElementById(id); if (el) el.textContent = text; };
  setText('stat-sale', formatEok(p.sale));
  setText('stat-jeonse', formatEok(p.jeonse));
  setText('stat-ratio', p.ratio + '%');
  const level = riskLevel(p.ratio);
  const riskEl = document.getElementById('stat-risk');
  if (riskEl) { riskEl.textContent = riskLabel(level); riskEl.className = 'risk-badge ' + level; }
  const marker = document.getElementById('complex-marker');
  if (marker) marker.style.left = Math.max(0, Math.min(100, Number(p.ratio))) + '%';
  const desc = document.getElementById('risk-desc');
  if (desc) { desc.textContent = (risk.desc && risk.desc[level]) || ''; desc.className = 'risk-desc ' + level; }
  const fmtChange = function (v) { const n = Number(v) || 0; return (n > 0 ? '+' : '') + n + '%'; };
  setText('stat-change', fmtChange(p.saleChange12m));
  setText('stat-change-sub', '전세 ' + fmtChange(p.jeonseChange12m));
  const basisNote = mode === 'live' ? (p.basis ? ' · ' + p.basis : '') : '';
  const basisText = '기준월 ' + (p.asOf || '–') + basisNote;
  setText('stat-sale-delta', basisText);
  setText('stat-jeonse-delta', basisText);
  const trend = Array.isArray(res.trend) ? res.trend : [];
  setText('trend-title', '최근 ' + Math.max(1, trend.length) + '개월 매매·전세 추이');
  setText('trend-sub', (mode === 'live' ? '국토교통부 실거래가' : (site.dataModeLabel || '샘플(예시) 데이터')) + ' 기준 · ' + basisText);
  drawTrendChart(trend);
  renderTrendTable(trend);
  const deals = res.deals || {};
  renderDealRows('deals-sale-tbody', deals.sale || [], 'sale');
  renderDealRows('deals-jeonse-tbody', deals.jeonse || [], 'jeonse');
  ['deals-sale-tag', 'deals-jeonse-tag'].forEach(function (id) {
    const el = document.getElementById(id);
    if (el) { el.textContent = mode === 'live' ? '국토교통부 실거래가' : '샘플'; el.className = mode === 'live' ? 'tag tag-live' : 'tag tag-sample'; }
  });
  applyConfigBanner({ dataMode: mode, dataNotice: res.notice });
}

function renderTrendTable(trend) {
  const tbody = document.getElementById('trend-tbody');
  if (!tbody) return;
  tbody.innerHTML = '';
  if (!trend || !trend.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 4;
    td.textContent = '표시할 추이 데이터가 없습니다.';
    tr.appendChild(td);
    tbody.appendChild(tr);
    return;
  }
  trend.forEach(function (t) {
    const tr = document.createElement('tr');
    const hasBoth = t.sale !== null && t.sale !== undefined && t.jeonse !== null && t.jeonse !== undefined;
    const ratio = hasBoth ? calcRatio(t.sale, t.jeonse) : null;
    [
      String(t.ym || ''),
      (t.sale === null || t.sale === undefined) ? '–' : formatEok(t.sale),
      (t.jeonse === null || t.jeonse === undefined) ? '–' : formatEok(t.jeonse),
      ratio === null ? '–' : ratio + '%'
    ].forEach(function (val) { const td = document.createElement('td'); td.textContent = val; tr.appendChild(td); });
    tbody.appendChild(tr);
  });
}

function renderDealRows(tbodyId, deals) {
  const tbody = document.getElementById(tbodyId);
  if (!tbody) return;
  tbody.innerHTML = '';
  if (!deals || !deals.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 4;
    td.textContent = '최근 거래 내역이 없습니다.';
    tr.appendChild(td);
    tbody.appendChild(tr);
    return;
  }
  deals.forEach(function (d) {
    const tr = document.createElement('tr');
    [
      String(d.date || ''),
      formatEok(d.price),
      (d.area !== undefined ? d.area : '–') + '㎡',
      (d.floor !== undefined ? d.floor : '–') + '층'
    ].forEach(function (val) { const td = document.createElement('td'); td.textContent = val; tr.appendChild(td); });
    tbody.appendChild(tr);
  });
}

/* ── 추이 차트 (SVG, 외부 라이브러리 0 · null 구간은 선을 끊는다) ── */
function drawTrendChart(trend) {
  const svg = document.getElementById('trend-chart');
  if (!svg) return;
  const rows = Array.isArray(trend) ? trend : [];
  if (!rows.length) { svg.innerHTML = ''; return; }
  const W = 640, H = 260;
  const pts = buildChartPoints(rows, W, H);
  const p = pts.pad;
  let html = '';
  // 가로 그리드 4선
  for (let g = 0; g <= 4; g++) {
    const y = p.top + (pts.plotH * g) / 4;
    const val = pts.max - ((pts.max - pts.min) * g) / 4;
    html += '<line x1="' + p.left + '" y1="' + y.toFixed(1) + '" x2="' + (W - p.right) + '" y2="' + y.toFixed(1) + '" stroke="#e2e8f0" stroke-width="1"/>';
    html += '<text x="' + (p.left - 8) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end" font-size="11" fill="#64748b">' + escapeHtml(formatEokShort(val)) + '</text>';
  }
  // x축 라벨 (8개월 초과면 격월)
  const step = rows.length > 8 ? 2 : 1;
  rows.forEach(function (t, i) {
    if (i % step === 0 || i === rows.length - 1) {
      const x = pts.sale[i].x;
      const label = String(t.ym || '').slice(2).replace('-', '.');
      html += '<text x="' + x + '" y="' + (H - 8) + '" text-anchor="middle" font-size="11" fill="#64748b">' + escapeHtml(label) + '</text>';
    }
  });
  const pathOf = function (arr) {
    let d = '';
    let pen = false;
    arr.forEach(function (pt) {
      if (pt.y === null) { pen = false; return; }
      d += (pen ? 'L' : 'M') + pt.x + ' ' + pt.y + ' ';
      pen = true;
    });
    return d.trim();
  };
  const salePath = pathOf(pts.sale);
  const jeonsePath = pathOf(pts.jeonse);
  if (salePath) html += '<path d="' + salePath + '" fill="none" stroke="#1d4ed8" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>';
  if (jeonsePath) html += '<path d="' + jeonsePath + '" fill="none" stroke="#0d9488" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>';
  pts.sale.forEach(function (pt) {
    if (pt.y === null) return;
    html += '<circle cx="' + pt.x + '" cy="' + pt.y + '" r="2.6" fill="#1d4ed8"><title>매매 ' + escapeHtml(formatEok(pt.v)) + '</title></circle>';
  });
  pts.jeonse.forEach(function (pt) {
    if (pt.y === null) return;
    html += '<circle cx="' + pt.x + '" cy="' + pt.y + '" r="2.6" fill="#0d9488"><title>전세 ' + escapeHtml(formatEok(pt.v)) + '</title></circle>';
  });
  svg.innerHTML = html;
}

/* ── 조회 기록 ── */
function recordView(id) {
  try {
    const key = 'apt_viewed_' + id;
    if (sessionStorage.getItem(key)) return;
    sessionStorage.setItem(key, '1');
  } catch (e) { /* ignore */ }
  apiFetch('/api/view', { method: 'POST', body: { complex_id: id } }).catch(function () {});
}

/* ── 투표 ── */
function getVoterId() {
  try {
    let v = localStorage.getItem('apt_voter_id');
    if (!v || !/^[a-z0-9-]{8,64}$/i.test(v)) {
      v = (typeof crypto !== 'undefined' && crypto.randomUUID)
        ? crypto.randomUUID()
        : 'v-' + Math.random().toString(36).slice(2) + Date.now().toString(36);
      localStorage.setItem('apt_voter_id', v);
    }
    return v;
  } catch (e) {
    return '';
  }
}

function loadMyVote(id) {
  try { return localStorage.getItem('apt_vote_' + id) || ''; } catch (e) { return ''; }
}

function saveMyVote(id, choice) {
  try { localStorage.setItem('apt_vote_' + id, choice); } catch (e) { /* ignore */ }
}

function renderVotes(votes, myVote) {
  const v = computeVotePercents(votes);
  ['safe', 'caution', 'danger'].forEach(function (k) {
    const el = document.getElementById('vote-' + k);
    if (el) el.textContent = String(v[k]);
  });
  Array.prototype.forEach.call(document.querySelectorAll('.vote-btn'), function (btn) {
    btn.classList.toggle('is-selected', btn.getAttribute('data-choice') === myVote);
  });
  const summary = document.getElementById('vote-summary');
  if (summary) {
    summary.textContent = v.total
      ? '총 ' + v.total + '표 · 안전 ' + v.safePct + '% · 주의 ' + v.cautionPct + '% · 위험 ' + v.dangerPct + '%'
      : '아직 투표가 없습니다.';
  }
}

function bindVoteButtons(id) {
  Array.prototype.forEach.call(document.querySelectorAll('.vote-btn'), function (btn) {
    btn.addEventListener('click', function () {
      const choice = btn.getAttribute('data-choice');
      const msg = document.getElementById('vote-msg');
      if (msg) { msg.className = 'form-msg'; msg.textContent = '투표하는 중…'; }
      apiFetch('/api/vote', { method: 'POST', body: { complex_id: id, choice: choice, voter: getVoterId() } })
        .then(function (res) {
          if (res && res.ok && res.votes) {
            saveMyVote(id, choice);
            renderVotes(res.votes, choice);
            if (msg) msg.textContent = '투표했습니다: ' + riskLabel(choice);
          } else if (res && res.error === 'rate_limited') {
            if (msg) { msg.className = 'form-msg is-error'; msg.textContent = '잠시 후 다시 시도해 주세요. (요청이 너무 많습니다)'; }
          } else {
            if (msg) { msg.className = 'form-msg is-error'; msg.textContent = '투표를 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.'; }
          }
        }).catch(function () {
          if (msg) { msg.className = 'form-msg is-error'; msg.textContent = '투표를 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.'; }
        });
    });
  });
}

/* ── 한줄평 ── */
function loadVotesAndReviews(id) {
  apiFetch('/api/reviews?complex_id=' + encodeURIComponent(id)).then(function (res) {
    if (!res || !res.ok) throw new Error('reviews');
    renderVotes(res.votes || { safe: 0, caution: 0, danger: 0, total: 0 }, loadMyVote(id));
    renderReviews(res.items || []);
  }).catch(function () {
    const list = document.getElementById('review-list');
    if (list) {
      list.innerHTML = '';
      const li = document.createElement('li');
      li.className = 'review-empty';
      li.textContent = '한줄평을 지금 불러올 수 없습니다. 잠시 후 다시 열어 주세요.';
      list.appendChild(li);
    }
  });
}

function renderReviews(items) {
  const list = document.getElementById('review-list');
  const countEl = document.getElementById('review-count');
  if (countEl) countEl.textContent = '(' + items.length + ')';
  if (!list) return;
  list.innerHTML = '';
  if (!items.length) {
    const li = document.createElement('li');
    li.className = 'review-empty';
    li.textContent = '아직 한줄평이 없습니다. 첫 한줄평을 남겨 보세요.';
    list.appendChild(li);
    return;
  }
  items.forEach(function (it) { list.appendChild(reviewItemEl(it)); });
}

function reviewItemEl(it) {
  const li = document.createElement('li');
  li.className = 'review-item';
  li.setAttribute('data-id', String(it.id));
  const head = document.createElement('div');
  head.className = 'review-head';
  const nick = document.createElement('span');
  nick.className = 'review-nick';
  nick.textContent = it.nickname || '익명';
  head.appendChild(nick);
  const date = document.createElement('span');
  date.textContent = String(it.created_at || '').slice(0, 10);
  head.appendChild(date);
  const del = document.createElement('button');
  del.type = 'button';
  del.className = 'review-delete';
  del.textContent = '삭제';
  del.addEventListener('click', function () { deleteReview(it.id); });
  head.appendChild(del);
  li.appendChild(head);
  const body = document.createElement('p');
  body.className = 'review-body';
  body.textContent = it.body || '';
  li.appendChild(body);
  return li;
}

function bindReviewForm(id) {
  const form = document.getElementById('review-form');
  if (!form) return;
  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    const msg = document.getElementById('review-msg');
    const bodyEl = document.getElementById('review-body');
    const nickEl = document.getElementById('review-nickname');
    const pwEl = document.getElementById('review-password');
    const hpEl = document.getElementById('review-website');
    const check = validateReviewInput({
      body: bodyEl ? bodyEl.value : '',
      nickname: nickEl ? nickEl.value : '',
      password: pwEl ? pwEl.value : ''
    });
    if (!check.ok) {
      const messages = {
        body_length: '한줄평은 2~200자로 입력해 주세요.',
        nickname_length: '닉네임은 12자 이하로 입력해 주세요.',
        password_format: '삭제용 비밀번호는 숫자 4자리입니다.'
      };
      if (msg) { msg.className = 'form-msg is-error'; msg.textContent = messages[check.error] || '입력값을 확인해 주세요.'; }
      return;
    }
    if (msg) { msg.className = 'form-msg'; msg.textContent = '등록하는 중…'; }
    apiFetch('/api/reviews', {
      method: 'POST',
      body: {
        complex_id: id,
        body: check.value.body,
        nickname: check.value.nickname,
        password: check.value.password,
        website: hpEl ? hpEl.value : ''
      }
    }).then(function (res) {
      if (res && res.ok && res.item) {
        if (bodyEl) bodyEl.value = '';
        if (pwEl) pwEl.value = '';
        if (msg) { msg.className = 'form-msg'; msg.textContent = '한줄평을 등록했습니다.'; }
        const list = document.getElementById('review-list');
        if (list) {
          const empty = list.querySelector('.review-empty');
          if (empty) empty.remove();
          list.insertBefore(reviewItemEl(res.item), list.firstChild);
          const countEl = document.getElementById('review-count');
          if (countEl) countEl.textContent = '(' + list.querySelectorAll('.review-item').length + ')';
        }
      } else {
        const errors = {
          rate_limited: '잠시 후 다시 시도해 주세요. (요청이 너무 많습니다)',
          bad_word: '사용할 수 없는 표현이 포함되어 있습니다.',
          spam: '광고·링크가 포함된 글은 등록할 수 없습니다.',
          invalid_payload: '입력값을 확인해 주세요.'
        };
        const code = res && res.error;
        if (msg) { msg.className = 'form-msg is-error'; msg.textContent = errors[code] || '등록하지 못했습니다. 잠시 후 다시 시도해 주세요.'; }
      }
    }).catch(function () {
      if (msg) { msg.className = 'form-msg is-error'; msg.textContent = '등록하지 못했습니다. 잠시 후 다시 시도해 주세요.'; }
    });
  });
}

function deleteReview(reviewId) {
  const id = document.body.dataset.complexId || '';
  let pw = '';
  try { pw = window.prompt('삭제용 4자리 비밀번호를 입력하세요') || ''; } catch (e) { pw = ''; }
  if (!/^\d{4}$/.test(pw)) return;
  const msg = document.getElementById('review-msg');
  apiFetch('/api/reviews/delete', { method: 'POST', body: { complex_id: id, id: reviewId, password: pw } })
    .then(function (res) {
      if (res && res.ok) {
        const el = document.querySelector('.review-item[data-id="' + reviewId + '"]');
        if (el) el.remove();
        const list = document.getElementById('review-list');
        if (list && !list.querySelector('.review-item')) {
          const li = document.createElement('li');
          li.className = 'review-empty';
          li.textContent = '아직 한줄평이 없습니다. 첫 한줄평을 남겨 보세요.';
          list.appendChild(li);
        }
        if (msg) { msg.className = 'form-msg'; msg.textContent = '삭제했습니다.'; }
      } else if (res && res.error === 'wrong_password') {
        if (msg) { msg.className = 'form-msg is-error'; msg.textContent = '비밀번호가 일치하지 않습니다.'; }
      } else {
        if (msg) { msg.className = 'form-msg is-error'; msg.textContent = '삭제하지 못했습니다. 잠시 후 다시 시도해 주세요.'; }
      }
    }).catch(function () {
      if (msg) { msg.className = 'form-msg is-error'; msg.textContent = '삭제하지 못했습니다. 잠시 후 다시 시도해 주세요.'; }
    });
}
