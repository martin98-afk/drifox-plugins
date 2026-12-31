'use strict';

/* 亿模亿样 — 右侧工作台页：题库 / 作品 / 榜单 + 提示词复用
   数据经 Python 侧 net.http 抓取（catalog / leaderboard），经 drifox.rpc 走桥。 */

const PAGE_SIZE = 60;
const DETAIL_PAGE = 40;
const PROMPT_FOLD = 150;
const BOARD_CATEGORIES = ['建模', '静态网页', '文学', '游戏'];

const state = {
  tab: 'questions',
  view: 'list',              // 题库页内：list | detail
  qQuery: '',
  category: '',
  domain: '',
  qSeq: 0,
  qList: null,
  qStatText: null,
  wQuery: '',
  wFilter: '',
  wPage: 1,
  worksReturn: null,        // 从榜单查看模型时，暂存原作品页的检索条件
  wSeq: 0,
  taskId: '',
  question: null,
  works: [],
  worksFiltered: [],
  worksQuery: '',
  worksShown: DETAIL_PAGE,
  worksList: null,
  worksMoreBox: null,
  worksCountEl: null,
  blindInfoEl: null,
  taskBoardRanks: null,     // 本题榜：{ "model|effort": rank }
  variant: '',
  promptOpen: false,
  boardCategory: '',
  boardDomain: '',
  boardBy: 'config',
  boardProvider: '',
  boardKey: '',
  boardPendingKey: '',
  board: null,
  boardQuery: '',
  boardList: null,
  boardStatText: null,
  worksMainList: null,
  worksStatText: null,
  worksPager: null,
  ready: false,
  uiRestored: false,        // 已消费 Python 侧存档的界面位置
  detailLoading: false,
  status: 'loading',
  error: '',
  rev: 0,
  favorites: [],
  onlyFav: false,
  qFavChip: null,
  favDetailBtn: null,
  stats: null,
  categories: [],
  domains: [],
  domainGroups: [],
  activity: null,           // { arena, featured } 盲评池与代表作
};

let app = null;
let refreshBtn = null;
let searchTimer = 0;
let detailRequest = 0;
let workRequest = 0;

// 记住发起操作的页面和抽屉。切页后仍可保存结果，但不再转发提示。
function actionFeedback() {
  const request = detailRequest;
  const drawer = openDrawer;
  return (message, options) => {
    if (request === detailRequest && drawer === openDrawer) kit.toast(message, options);
  };
}
let renderQueued = false;

/* ── 小工具 ─────────────────────────────────────────── */

function fmt(n) {
  const s = String(Math.max(0, Math.trunc(Number(n) || 0)));
  return s.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

function variantLabel(id) {
  if (!id) return '';
  if (id === 'long') return '长提示词';
  if (id === 'short') return '短提示词';
  return String(id);
}

function formatWhen(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '';
  const p = (n) => (n < 10 ? '0' + n : '' + n);
  return p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}

function makeChip(label, active, onClick) {
  const b = el('button', 'chip', label);
  b.type = 'button';
  b.setAttribute('aria-pressed', String(!!active));
  b.addEventListener('click', onClick);
  return b;
}

function fitNode(tag, cls, text) {
  const node = el(tag, cls, text || '');
  node.setAttribute('data-fit', '');
  return node;
}

/* 下拉按钮 + 页面内菜单：不用原生 <select>（Servo 点击会弹独立窗口） */
function makeMenuPicker(text, openItems, title) {
  const btn = el('button', 'ym-picker', text + ' ▾');
  btn.type = 'button';
  btn.title = title || '';
  btn.setAttribute('aria-haspopup', 'menu');
  btn.addEventListener('click', () => {
    const rect = btn.getBoundingClientRect();
    kit.menu(rect.left, rect.bottom + 2, openItems());
  });
  return btn;
}

function domainMenuItems(value, onPick) {
  const counts = {};
  for (const d of state.domains || []) counts[d.name] = d.count;
  const items = [{ label: '全部领域', checked: value === '', action: () => onPick('') }];
  const seen = {};
  const push = (name) => {
    if (seen[name]) return;
    seen[name] = true;
    const text = counts[name] != null ? name + ' ' + counts[name] : name;
    items.push({ label: text, checked: value === name, action: () => onPick(name) });
  };
  for (const g of state.domainGroups || []) {
    const names = (g.domains || []).filter((n) => !seen[n]);
    if (!names.length) continue;
    items.push('-');
    for (const name of names) push(name);
  }
  const rest = (state.domains || []).map((d) => d.name).filter((n) => !seen[n]);
  if (rest.length) {
    items.push('-');
    for (const name of rest) push(name);
  }
  return items;
}

/* ── 启动 ───────────────────────────────────────────── */

function boot() {
  refreshBtn = kit.button('', {
    variant: 'ghost', icon: 'refresh', title: '刷新数据',
    onClick: () => onRefresh(),
  });
  setBusy(true);
  app = shell.mount({
    title: '亿模亿样',
    search: { placeholder: '搜索  /', label: '搜索', onInput: onSearchInput },
    actions: [refreshBtn],
    tabs: [
      { key: 'questions', label: '题库' },
      { key: 'works', label: '作品' },
      { key: 'board', label: '榜单' },
    ],
    tab: 'questions',
    onTab: (key) => switchTab(key),
  });
  app.body.classList.add('ym-body');
  // 工作台 tab 已显示「亿模亿样」：去掉页内大标题行，搜索与刷新并到标签页行右侧
  if (app.head) {
    if (app.search && app.search.parentNode) app.search.parentNode.removeChild(app.search);
    if (refreshBtn && refreshBtn.parentNode) refreshBtn.parentNode.removeChild(refreshBtn);
    app.head.remove();
  }
  if (app.nav) {
    app.nav.classList.add('ym-nav');
    const row = el('div', 'ym-tabs-row');
    row.append(app.nav, app.search, refreshBtn);
    app.node.insertBefore(row, app.body);
  }

  syncSearch();
  document.addEventListener('keydown', onNavigateKey);
  document.addEventListener('visibilitychange', () => setPanelVisible(!document.hidden));
  drifox.on('workbench', setPanelVisible);
  drifox.on('catalog', applyCatalogState);
  drifox.on('board', onBoardEvent);
  drifox.on('activity', applyActivity);
  drifox.on('reference-write', finishReferenceWrite);

  renderBootState('正在读取亿模亿样题库…');
  drifox.rpc('state').then(applyCatalogState).catch((e) => {
    state.status = 'error';
    state.error = (e && e.message) || '加载失败';
    setBusy(false);
    renderCatalogError();
  });
  loadActivity();
}

function setBusy(busy) {
  if (!refreshBtn) return;
  refreshBtn.classList.toggle('ym-spin', !!busy);
  refreshBtn.setAttribute('aria-busy', busy ? 'true' : 'false');
}

function onRefresh() {
  drifox.rpc('reload').then((payload) => {
    kit.toast('正在刷新…');
    applyCatalogState(payload);
    loadActivity();
  }).catch((e) => kit.toast((e && e.message) || '刷新失败', { tone: 'danger' }));
}

/* ── 界面位置存档：view 隐藏 8 秒销毁重建后恢复现场 ──── */

// 只保留数据，不保留隐藏页的 DOM。行高由 kit.list 提供；详情滚动的是外层题面。
const scrollMarks = new Map();
const DETAIL_HISTORY_LIMIT = 12;
let scrollTarget = null;
let scrollTimer = 0;
let suspended = false;
let resumeFrame = null;

function detailOptions() {
  return { worksQuery: state.worksQuery, worksShown: state.worksShown,
    variant: state.variant, promptOpen: state.promptOpen };
}

function listStart(target) {
  const { node, list } = target;
  if (node === list.node) return 0;
  return node.scrollTop + list.node.getBoundingClientRect().top - node.getBoundingClientRect().top;
}

function rememberScroll() {
  const t = scrollTarget;
  if (!t || suspended || !t.node.isConnected) return;
  // 隐藏信号可能晚于缩窗；这时用最后一次有效滚动和可见布局，不能采集折叠后的 0。
  if (t.node.clientHeight > 1 && t.node.clientWidth > 1) {
    t.lastTop = Math.max(0, t.node.scrollTop);
    t.start = listStart(t);
  }
  if (t.lastTop == null) return;
  const top = t.lastTop;
  const mark = { top, scope: t.scope };
  if (top > 0) {
    const offset = top - t.start;
    const item = t.list.items[Math.floor(offset / t.list.rowHeight)];
    if (item) {
      mark.id = t.list.keyOf(item);
      mark.delta = offset % t.list.rowHeight;
    }
  }
  if (t.detail) {
    if (t.key === 'detail:' + state.taskId) t.detail = detailOptions();
    mark.detail = t.detail;
    // 最近浏览的题面按题目隔离，限制每次同步的存档大小。
    scrollMarks.delete(t.key);
    if (scrollMarks.size >= DETAIL_HISTORY_LIMIT) {
      const details = Array.from(scrollMarks.keys()).filter(k => k.startsWith('detail:'));
      if (details.length >= DETAIL_HISTORY_LIMIT) scrollMarks.delete(details[0]);
    }
  }
  scrollMarks.set(t.key, mark);
}

function scrollPosition(t, rows) {
  const mark = scrollMarks.get(t.key);
  if (!mark || mark.scope !== t.scope) return 0;
  if (mark.id != null) {
    const index = rows.findIndex(item => t.list.keyOf(item) === mark.id);
    if (index >= 0) return listStart(t) + index * t.list.rowHeight + mark.delta;
  }
  return mark.top; // 原条目已移除时保留像素位置，浏览器按新长度限幅。
}

function onListScroll(e) {
  const node = e.currentTarget;
  if (!scrollTarget || node !== scrollTarget.node || suspended || node.clientHeight <= 1 || node.clientWidth <= 1) return;
  // 滚动热路径只采样一个值，计算锚点与跨桥写入留到停止或离页。
  scrollTarget.lastTop = Math.max(0, node.scrollTop);
  clearTimeout(scrollTimer);
  scrollTimer = setTimeout(saveUiState, 200);
}

function clearView() {
  rememberScroll();
  scrollTarget = null;
  // 旧控件的 parentNode 会引用整棵已卸载列表，跨页只需保留锚点和业务数据。
  state.qList = state.qStatText = state.qFavChip = state.clearFilters = null;
  state.worksList = state.worksMoreBox = state.worksCountEl = state.blindInfoEl = state.favDetailBtn = null;
  state.worksMainList = state.worksPager = state.worksStatText = state.worksReset = null;
  state.boardList = state.boardStatText = state.boardReset = null;
  return app.clear();
}

// 只在本轮数据落地时绑定，加载占位、过期回包不能把已有位置写成零。
function fillList(key, list, rows, filters, outer) {
  rememberScroll();
  const t = { key, list, node: outer || list.node, scope: JSON.stringify(filters),
    detail: outer ? detailOptions() : null };
  if (outer) {
    list.update(rows);
    outer.scrollTop = scrollPosition(t, rows);
  } else {
    list.update(rows, scrollPosition(t, rows));
  }
  scrollTarget = t;
  t.node.addEventListener('scroll', onListScroll, { passive: true });
  rememberScroll();
}

function setPanelVisible(visible) {
  if (!visible) {
    if (resumeFrame !== null) cancelAnimationFrame(resumeFrame);
    resumeFrame = null;
    if (!suspended && state.uiRestored) saveUiState();
    suspended = true;
  } else if (suspended && resumeFrame === null) {
    // WebView 在保留期内可能缩为 1×1，等宿主恢复布局后再写回。
    resumeFrame = requestAnimationFrame(() => {
      resumeFrame = null;
      const t = scrollTarget;
      if (t && t.node.isConnected) t.node.scrollTop = scrollPosition(t, t.list.items);
      suspended = false;
    });
  }
}

function snapshotUiState() {
  return {
    tab: state.tab,
    scroll: Object.fromEntries(scrollMarks),
    worksReturn: state.worksReturn,
    view: state.view,
    taskId: state.taskId,
    qQuery: state.qQuery,
    category: state.category,
    domain: state.domain,
    onlyFav: !!state.onlyFav,
    wQuery: state.wQuery,
    wFilter: state.wFilter,
    wPage: state.wPage,
    worksQuery: state.worksQuery,
    worksShown: state.worksShown,
    variant: state.variant,
    promptOpen: !!state.promptOpen,
    boardCategory: state.boardCategory,
    boardDomain: state.boardDomain,
    boardBy: state.boardBy,
    boardProvider: state.boardProvider,
    boardQuery: state.boardQuery,
  };
}

function saveUiState() {
  clearTimeout(scrollTimer);
  rememberScroll();
  state.uiRestored = true; // 用户已操作：稍后到达的旧存档不再覆盖
  drifox.rpc('ui_state', { state: snapshotUiState() }).catch(() => {});
}

function restoreUiState(ui) {
  if (!ui || typeof ui !== 'object' || !Object.keys(ui).length) return;
  if (ui.tab === 'questions' || ui.tab === 'works' || ui.tab === 'board') state.tab = ui.tab;
  for (const [key, mark] of Object.entries(ui.scroll || {})) {
    if (mark && Number.isFinite(mark.top) && mark.top >= 0) scrollMarks.set(key, mark);
  }
  if (state.tab === 'works' && ui.worksReturn) {
    state.worksReturn = { wQuery: String(ui.worksReturn.wQuery || ''),
      wFilter: String(ui.worksReturn.wFilter || ''), wPage: Math.max(1, Number(ui.worksReturn.wPage) || 1) };
  }
  state.qQuery = String(ui.qQuery || '');
  state.category = String(ui.category || '');
  state.domain = String(ui.domain || '');
  state.onlyFav = !!ui.onlyFav;
  state.wQuery = String(ui.wQuery || '');
  state.wFilter = String(ui.wFilter || '');
  state.wPage = Math.max(1, Math.trunc(Number(ui.wPage) || 1));
  state.boardCategory = String(ui.boardCategory || '');
  state.boardDomain = String(ui.boardDomain || '');
  state.boardBy = String(ui.boardBy || '') === 'model' ? 'model' : 'config';
  state.boardProvider = String(ui.boardProvider || '');
  state.boardQuery = String(ui.boardQuery || '');
  state.view = 'list';
  state.taskId = '';
  if (ui.view === 'detail' && ui.taskId) {
    state.view = 'detail';
    state.taskId = String(ui.taskId);
    state.worksQuery = String(ui.worksQuery || '');
    state.worksShown = Math.max(DETAIL_PAGE, Math.trunc(Number(ui.worksShown) || DETAIL_PAGE));
    state.variant = String(ui.variant || '');
    state.promptOpen = !!ui.promptOpen;
  }
  if (app && app.setTab) app.setTab(state.tab);
  syncSearch();
}

function syncSearch() {
  if (kit.clearToast) kit.clearToast();
  clearTimeout(searchTimer);
  searchTimer = 0;
  if (app && app.search) {
    const hint = state.tab === 'questions' ? (state.view === 'detail' ? '搜本题作品' : '搜索题目')
      : state.tab === 'works' ? '搜索作品' : '搜索榜单';
    if (app.search.input) {
      app.search.querySelector('.hint').textContent = hint + '  /';
      app.search.input.setAttribute('aria-label', hint);
    }
    const q = state.tab === 'questions'
      ? (state.view === 'detail' ? state.worksQuery : state.qQuery)
      : (state.tab === 'works' ? state.wQuery : state.boardQuery);
    app.search.set(q || '');
  }
}

function applyCatalogState(payload) {
  if (!payload) return;
  if (!state.uiRestored) {
    state.uiRestored = true;
    restoreUiState(payload.ui);
  }
  const status = payload.status || 'loading';
  state.status = status;
  state.error = payload.error || '';
  if (payload.stats) state.stats = payload.stats;
  if (payload.categories) state.categories = payload.categories;
  if (payload.domains) state.domains = payload.domains;
  if (payload.domainGroups) state.domainGroups = payload.domainGroups;
  if (Array.isArray(payload.favorites)) state.favorites = payload.favorites;
  if (payload.refreshing !== undefined) setBusy(!!payload.refreshing);

  if (status === 'loading') {
    if (state.ready) return; // 后台刷新中保留旧界面，只转刷新按钮
    renderBootState('正在读取亿模亿样题库…');
    return;
  }
  if (status === 'error') {
    if (state.ready) {
      kit.toast('刷新失败：' + (state.error || '未知错误'), { tone: 'danger' });
      return;
    }
    renderCatalogError();
    return;
  }
  const becameReady = !state.ready;
  state.ready = true;
  if (app && app.nav && state.stats) {
    app.nav.setCount('questions', state.stats.questions);
    app.nav.setCount('works', state.stats.works);
  }
  const rev = payload.rev === undefined ? state.rev : Number(payload.rev);
  if (!becameReady && rev === state.rev) return; // 数据没变：只更新了 busy 状态
  state.rev = rev;
  if (!becameReady) {
    // 后台刷新拿到新数据：题面详情重新拉一次，其余视图直接重画
    if (state.tab === 'questions' && state.view === 'detail' && state.taskId) {
      state.question = null;
      state.detailLoading = false;
      scheduleRender();
      return;
    }
  }
  scheduleRender();
}

/* ── 盲评池 / 代表作 / 本题榜（公开只读统计） ─────────── */

function loadActivity() {
  drifox.rpc('activity').then(applyActivity).catch(() => {});
}

function applyActivity(payload) {
  if (!payload || payload.pending || payload.ok === false) return;
  state.activity = { arena: payload.arena || {}, featured: payload.featured || {} };
  refreshDetailExtras();
}

function taskRanksMap(board) {
  const ranks = {};
  for (const row of (board && board.rows) || []) {
    if (row && row.key && row.rank != null) ranks[String(row.key).toLowerCase()] = row.rank;
  }
  return ranks;
}

function applyTaskBoard(board, task) {
  if (!board || board.pending || board.error) return;
  if (state.tab !== 'questions' || state.view !== 'detail' || state.taskId !== task) return;
  state.taskBoardRanks = taskRanksMap(board);
  refreshDetailExtras();
}

function loadTaskBoard(task) {
  state.taskBoardRanks = null;
  drifox.rpc('board', { task: task }).then((res) => {
    if (!res || res.pending) return; // 未缓存：抓完走 board 事件
    applyTaskBoard(res, task);
  }).catch(() => {});
}

function refreshDetailExtras() {
  if (state.tab !== 'questions' || state.view !== 'detail' || !state.question) return;
  renderDetailWorks();
}

function scheduleRender() {
  if (renderQueued) return;
  renderQueued = true;
  setTimeout(() => {
    renderQueued = false;
    renderCurrentTab();
  }, 0);
}

function renderCurrentTab() {
  if (!state.ready) return;
  if (state.tab === 'questions') {
    if (state.view === 'detail' && state.taskId) {
      if (state.question) renderDetail();
      else if (!state.detailLoading) {
        openQuestion(state.taskId, detailOptions());
      }
    } else {
      renderQuestions();
    }
  } else if (state.tab === 'works') {
    renderWorks();
  } else if (state.tab === 'board') {
    renderBoard();
  }
}

function switchTab(key) {
  if (state.tab === key) return;
  // 作品页从榜单临时进入时，离开即还原之前独立浏览的作品页。
  if (state.tab === 'works' && state.worksReturn) {
    Object.assign(state, state.worksReturn);
    state.worksReturn = null;
  }
  state.tab = key;
  if (app && app.setTab) app.setTab(key);
  // view/taskId 属于题库：切走保留题面与提示词状态，不保留数据行。
  state.question = null;
  state.works = [];
  detailRequest += 1;
  state.taskBoardRanks = null;
  state.detailLoading = false;
  syncSearch();
  if (state.ready) renderCurrentTab();
  saveUiState();
}

/* ── 搜索 ───────────────────────────────────────────── */

function onNavigateKey(e) {
  if (e.isComposing || e.defaultPrevented || openDrawer || openMenu) return;
  if (e.key === 'Enter' && e.target === app.search.input && searchTimer) {
    clearTimeout(searchTimer);
    applySearch(e.target.value.trim());
  } else if (e.key === 'Escape') {
    // 抽屉、菜单、非空搜索框已由 kit 优先消费 Esc。
    if (state.tab === 'questions' && state.view === 'detail') backToQuestions();
    else if (state.tab === 'works' && state.worksReturn) switchTab('board');
    else return;
    e.preventDefault();
  }
}

function onSearchInput(value) {
  const q = String(value || '').trim();
  clearTimeout(searchTimer);
  // 立即记住输入，切页时仅取消尚未发出的查询。
  if (state.tab === 'questions') {
    if (state.view === 'detail') {
      state.worksQuery = q;
      state.worksShown = DETAIL_PAGE;
    } else {
      state.qSeq += 1;
      state.qQuery = q;
    }
  } else if (state.tab === 'works') {
    state.wSeq += 1;
    state.wQuery = q;
    state.wPage = 1;
  } else if (state.tab === 'board') state.boardQuery = q;
  searchTimer = setTimeout(() => applySearch(q), 200);
}

function applySearch(q) {
  searchTimer = 0;
  if (!state.ready) return;
  if (state.tab === 'questions') {
    if (state.view === 'detail') {
      state.worksQuery = q;
      state.worksShown = DETAIL_PAGE;
      if (state.question) renderDetailWorks();
    } else if (state.qList) {
      state.qQuery = q;
      loadQuestionsInto(state.qList);
    }
  } else if (state.tab === 'works' && state.worksMainList) {
    state.wQuery = q;
    state.wPage = 1;
    loadWorks(state.worksMainList, state.worksStatText, state.worksPager);
  } else if (state.tab === 'board' && state.boardList) {
    state.boardQuery = q;
    renderBoardRows(state.boardList, state.boardStatText);
  }
  saveUiState();
}

/* ── 加载 / 错误占位 ─────────────────────────────────── */

function renderBootState(text) {
  const body = clearView();
  const view = el('div', 'ym-view scroll');
  view.appendChild(kit.loading(text));
  body.appendChild(view);
}

function renderCatalogError() {
  const body = clearView();
  const view = el('div', 'ym-view scroll');
  view.appendChild(el('div', 'error-box', state.error || '目录加载失败'));
  const row = el('div', 'action-row');
  row.appendChild(kit.button('重试', {
    variant: 'primary',
    onClick: () => {
      renderBootState('正在重新连接亿模亿样…');
      drifox.rpc('reload').then(applyCatalogState).catch((e) => {
        state.status = 'error';
        state.error = (e && e.message) || '加载失败';
        renderCatalogError();
      });
    },
  }));
  view.appendChild(row);
  body.appendChild(view);
}

function renderDetailLoading() {
  const body = clearView();
  const view = el('div', 'ym-view scroll');
  view.appendChild(kit.loading('正在读取题面…'));
  body.appendChild(view);
}

/* ── 题库 tab ───────────────────────────────────────── */

function bindRow(node, action) {
  node.tabIndex = 0;
  node.onclick = action;
  node.onkeydown = e => {
    if (e.target !== node || (e.key !== 'Enter' && e.key !== ' ')) return;
    e.preventDefault();
    action();
  };
}

function resetButton(action) {
  const button = el('button', 'q-reset', '清除筛选');
  button.type = 'button';
  button.onclick = action;
  return button;
}

function clearQuestionFilters() {
  state.qQuery = '';
  state.domain = '';
  state.category = '';
  state.onlyFav = false;
  syncSearch();
  renderQuestions();
  saveUiState();
}

function renderQuestions() {
  const body = clearView();
  const view = el('div', 'ym-view');
  body.appendChild(view);

  const head = el('div', 'q-head');
  const chips = el('div', 'chips');
  const total = state.stats ? state.stats.questions : 0;
  chips.appendChild(makeChip('全部 ' + total, state.category === '' && !state.onlyFav, () => {
    state.category = '';
    state.onlyFav = false;
    renderQuestions();
    saveUiState();
  }));
  const favChip = makeChip('★ 收藏 ' + ((state.favorites || []).length), state.onlyFav, () => {
    state.onlyFav = !state.onlyFav;
    renderQuestions();
    saveUiState();
  });
  state.qFavChip = favChip;
  chips.appendChild(favChip);
  for (const cat of state.categories || []) {
    chips.appendChild(makeChip(cat.name + ' ' + cat.count, state.category === cat.name, () => {
      state.category = cat.name;
      renderQuestions();
      saveUiState();
    }));
  }
  head.appendChild(chips);

  const stat = el('div', 'q-stat');
  const statText = el('span', '', '共 ' + fmt(total) + ' 道题 · ' + fmt(state.stats ? state.stats.works : 0) + ' 件作品');
  stat.appendChild(statText);
  state.clearFilters = resetButton(clearQuestionFilters);
  stat.appendChild(state.clearFilters);
  stat.appendChild(makeMenuPicker(
    '领域：' + (state.domain || '全部'),
    () => domainMenuItems(state.domain, (name) => {
      state.domain = name;
      renderQuestions();
      saveUiState();
    }),
    '按领域筛选'
  ));
  head.appendChild(stat);
  view.appendChild(head);

  const listHost = el('div', 'ym-list');
  view.appendChild(listHost);

  const list = kit.list(listHost, {
    rowHeight: 96,
    key: (item) => item.id,
    virtualThreshold: 120,
    empty: () => kit.empty({ icon: 'inbox', title: '没有匹配的题目', desc: '换个关键词或分类再试' }),
    render: renderQuestionRow,
  });
  state.qList = list;
  state.qStatText = statText;
  loadQuestionsInto(list);
}

function loadQuestionsInto(list) {
  if (state.clearFilters) {
    state.clearFilters.hidden = !(state.qQuery || state.domain || state.category || state.onlyFav);
  }
  const seq = ++state.qSeq;
  drifox.rpc('questions', {
    query: state.qQuery,
    category: state.category,
    domain: state.domain,
    favorites_only: !!state.onlyFav,
  }).then((res) => {
    if (seq !== state.qSeq || !list.node.isConnected) return;
    const hit = (res && res.total) || 0;
    const total = state.stats ? state.stats.questions : hit;
    const filtered = state.qQuery || state.category || state.domain;
    if (state.qStatText) {
      if (state.onlyFav) {
        state.qStatText.textContent = filtered
          ? '收藏中匹配 ' + fmt(hit) + ' 道（共收藏 ' + (state.favorites || []).length + ' 道）'
          : '收藏 ' + fmt(hit) + ' 道题';
      } else {
        state.qStatText.textContent = filtered
          ? '找到 ' + fmt(hit) + ' 道题（共 ' + fmt(total) + ' 道）'
          : '共 ' + fmt(total) + ' 道题 · ' + fmt(state.stats ? state.stats.works : 0) + ' 件作品';
      }
    }
    fillList('questions', list, (res && res.items) || [],
      [state.qQuery, state.category, state.domain, state.onlyFav]);
  }).catch((e) => {
    if (seq !== state.qSeq || !list.node.isConnected) return;
    kit.toast((e && e.message) || '题目加载失败', { tone: 'danger' });
  });
}

function renderQuestionRow(node, item) {
  node.textContent = '';
  node.classList.add('q-row');
  const top = el('div', 'q-top');
  top.appendChild(fitNode('span', 'q-title', item.title));
  top.appendChild(kit.badge(item.category || '未分类'));
  top.appendChild(el('span', 'q-count', (item.works || 0) + ' 件'));
  top.appendChild(favButton(item.id, false));
  const sum = fitNode('div', 'q-sum', item.summary || '');
  const meta = fitNode('div', 'q-meta', [
    item.date,
    ...((item.domains || []).slice(0, 2)),
    ...((item.tags || []).slice(0, 3)),
  ].filter(Boolean).join(' · '));
  node.append(top, sum, meta);
  bindRow(node, () => openQuestion(item.id));
}

/* ── 题面详情 ───────────────────────────────────────── */

function openQuestion(id, restore) {
  const request = ++detailRequest;
  const mark = scrollMarks.get('detail:' + id);
  if (!restore && mark) restore = mark.detail;
  state.tab = 'questions';
  state.view = 'detail';
  state.taskId = id;
  state.question = null;
  state.works = [];
  state.worksQuery = (restore && restore.worksQuery) || '';
  state.worksShown = (restore && restore.worksShown) || DETAIL_PAGE;
  state.variant = (restore && restore.variant) || '';
  state.promptOpen = !!(restore && restore.promptOpen);
  state.detailLoading = true;
  syncSearch();
  saveUiState();
  renderDetailLoading();
  loadTaskBoard(id);
  drifox.rpc('question', { task: id }).then((res) => {
    if (request !== detailRequest || state.view !== 'detail' || state.taskId !== id) return;
    state.detailLoading = false;
    state.question = res.question;
    state.works = res.works || [];
    renderDetail();
  }).catch((e) => {
    if (request !== detailRequest || state.view !== 'detail' || state.taskId !== id) return;
    state.detailLoading = false;
    scrollMarks.delete('detail:' + id);
    backToQuestions();
    kit.toast((e && e.message) || '题面加载失败', { tone: 'danger' });
  });
}

function backToQuestions() {
  detailRequest += 1;
  state.view = 'list';
  state.question = null;
  state.taskId = '';
  state.detailLoading = false;
  state.taskBoardRanks = null;
  state.blindInfoEl = null;
  state.works = [];
  state.worksQuery = '';
  state.qList = null;
  syncSearch();
  if (state.ready) renderQuestions();
  saveUiState();
}

function renderDetail() {
  const q = state.question;
  if (!q) return;
  const body = clearView();
  const view = el('div', 'ym-view scroll');

  // 操作条在滚动区域外，浏览作品时不用先滚回题目开头。
  const actions = el('div', 'detail-actions');
  actions.appendChild(kit.button('‹ 返回题库', {
    variant: 'ghost', size: 'sm', title: '返回题库（Esc）', onClick: backToQuestions,
  }));
  actions.appendChild(el('span', 'grow'));
  actions.appendChild(kit.button('官网查看 ↗', {
    variant: 'ghost', size: 'sm', onClick: () => openUrl(q.siteUrl),
  }));
  const canSubmit = q.acceptsUploads && !!q.submitUrl;
  actions.appendChild(kit.button(canSubmit ? '官网投稿 ↗' : '暂不接收投稿', {
    size: 'sm', disabled: !canSubmit,
    title: canSubmit ? '在官网选择本地作品、试加载并确认投稿（需有投稿资格）' : '这道题暂未开放投稿',
    onClick: () => { if (canSubmit) openUrl(q.submitUrl); },
  }));
  body.appendChild(actions);
  view.appendChild(el('h2', 'd-title', q.title));
  if (q.summary) view.appendChild(el('p', 'd-sum', q.summary));

  const meta = el('div', 'd-meta');
  meta.appendChild(kit.badge(q.category || '未分类'));
  const bits = [];
  if ((q.domains || []).length) bits.push(q.domains.join(' · '));
  if (q.date) bits.push(q.date);
  bits.push((q.works || 0) + ' 件作品');
  bits.forEach((bit, i) => {
    if (i > 0) meta.appendChild(el('span', 'dot', '·'));
    meta.appendChild(el('span', '', bit));
  });
  const favBtn = favButton(q.id, true);
  state.favDetailBtn = favBtn;
  meta.appendChild(favBtn);
  view.appendChild(meta);

  /* 提示词卡片 */
  const card = el('section', 'card pad prompt-card');
  const phead = el('div', 'prompt-head');
  phead.appendChild(el('span', 'section-label', '提示词'));
  const chips = el('div', 'chips');
  const variants = q.variants || [];
  const promptText = el('div', 'prompt-text');
  const moreWrap = el('div', 'prompt-more');
  const moreBtn = el('button', 'link-btn', '展开全文');
  moreBtn.type = 'button';
  moreWrap.appendChild(moreBtn);
  const foot = el('div', 'prompt-foot');

  const currentPrompt = () => {
    if (state.variant) {
      const found = variants.find((v) => v.id === state.variant);
      if (found) return found.prompt;
    }
    return q.prompt || '';
  };
  const paintPrompt = () => {
    const text = currentPrompt();
    const folded = !state.promptOpen && text.length > PROMPT_FOLD;
    promptText.textContent = folded ? text.slice(0, PROMPT_FOLD) + '…' : text;
    moreWrap.hidden = text.length <= PROMPT_FOLD;
    moreBtn.textContent = state.promptOpen ? '收起全文' : '展开全文';
    foot.textContent = text.length + ' 字 · 来源：亿模亿样 · ' + q.title;
    for (const b of chips.children) {
      b.setAttribute('aria-pressed', String((b.dataset.variant || '') === state.variant));
    }
  };
  if (variants.length) {
    const options = [{ id: '', label: '默认' }].concat(variants);
    for (const v of options) {
      const b = makeChip(v.label, state.variant === (v.id || ''), () => {
        state.variant = v.id || '';
        state.promptOpen = false;
        paintPrompt();
        saveUiState();
      });
      b.dataset.variant = v.id || '';
      chips.appendChild(b);
    }
    phead.appendChild(chips);
  }
  moreBtn.addEventListener('click', () => {
    state.promptOpen = !state.promptOpen;
    paintPrompt();
    saveUiState();
  });
  phead.appendChild(el('span', 'spacer'));
  addPromptWriteButtons(phead, q, () => state.variant);
  phead.appendChild(kit.button('复制', {
    size: 'sm',
    onClick: () => copyPrompt(q.id, state.variant),
  }));
  card.append(phead, promptText, moreWrap, foot);
  view.appendChild(card);
  paintPrompt();

  /* 参考资料 */
  if ((q.references || []).length) {
    const head = el('div', 'sec-head');
    head.appendChild(el('span', 'sec-title', '参考资料'));
    head.appendChild(el('span', 'sec-count', q.references.length + ' 张'));
    view.appendChild(head);
    const strip = el('div', 'ref-strip');
    for (const ref of q.references) {
      const item = el('div', 'ref-item');
      const img = el('img', 'ref-img');
      img.src = ref.src;
      img.alt = ref.caption || ref.name || '';
      item.appendChild(img);
      if (ref.caption) item.appendChild(fitNode('div', 'ref-cap', ref.caption));
      strip.appendChild(item);
    }
    view.appendChild(strip);
  }

  /* 作品列表 */
  const head = el('div', 'sec-head');
  head.appendChild(el('span', 'sec-title', '模型作品'));
  const countEl = el('span', 'sec-count', '');
  head.appendChild(countEl);
  const blindInfoEl = el('span', 'sec-count blind-info', '');
  state.blindInfoEl = blindInfoEl;
  head.appendChild(blindInfoEl);
  const filterLink = el('button', 'sec-link', '筛选本题作品');
  filterLink.addEventListener('click', () => {
    if (app && app.search) app.search.focus();
  });
  head.appendChild(filterLink);
  view.appendChild(head);

  const worksHost = el('div', '');
  view.appendChild(worksHost);
  state.worksList = kit.list(worksHost, {
    rowHeight: 84,
    key: (w) => w.id,
    virtualThreshold: 500,
    empty: () => kit.empty({ icon: 'inbox', title: '没有匹配的作品', desc: '换个模型名或关键词试试' }),
    render: (node, w) => renderWorkRow(node, w, false),
  });
  const moreBox = el('div', 'ym-more');
  view.appendChild(moreBox);
  state.worksMoreBox = moreBox;
  state.worksCountEl = countEl;
  state.worksFiltered = state.works || [];
  body.appendChild(view);
  renderDetailWorks();
}

function workRowMatches(w, query) {
  const hay = [w.modelName, w.model, w.vendor, w.title, w.summary, w.tool, w.effort]
    .join(' ').toLowerCase();
  return String(query).toLowerCase().split(/\s+/).every((p) => !p || hay.indexOf(p) >= 0);
}

function paintBlindInfo() {
  const info = state.blindInfoEl;
  if (!info) return;
  const arena = state.activity && state.activity.arena ? state.activity.arena[state.taskId] : null;
  info.textContent = arena && arena.works
    ? '盲评池 ' + fmt(arena.entries) + ' / ' + fmt(arena.works) + ' 件'
    : '';
}

function renderDetailWorks() {
  const all = state.works || [];
  const query = (state.worksQuery || '').trim();
  const filtered = query ? all.filter((w) => workRowMatches(w, query)) : all;
  state.worksFiltered = filtered;
  const shown = Math.min(filtered.length, state.worksShown || DETAIL_PAGE);
  if (state.worksCountEl) {
    state.worksCountEl.textContent = query
      ? '匹配 ' + filtered.length + ' / ' + all.length + ' 件'
      : all.length + ' 件';
  }
  paintBlindInfo();
  const box = state.worksMoreBox;
  if (!box) return;
  box.textContent = '';
  if (shown < filtered.length) {
    box.appendChild(kit.button('加载更多（还有 ' + (filtered.length - shown) + ' 件）', {
      size: 'sm', variant: 'ghost',
      onClick: () => {
        state.worksShown = (state.worksShown || DETAIL_PAGE) + DETAIL_PAGE;
        renderDetailWorks();
        saveUiState();
      },
    }));
  }
  // 详情的实际滚动容器还包含题面、提示词和参考资料，不是作品列表本身。
  const list = state.worksList;
  fillList('detail:' + state.taskId, list, filtered.slice(0, shown).map(w => ({ ...w })),
    [query], list.node.parentNode);
}

function renderWorkRow(node, w, withTask) {
  node.textContent = '';
  node.classList.add('work-row');
  if (withTask) node.classList.add('compact');
  let thumb;
  if (w.thumb) {
    thumb = el('img', 'thumb');
    thumb.src = w.thumb;
    thumb.alt = '';
  } else {
    thumb = el('div', 'thumb ph', '无截图');
  }
  const main = el('div', 'w-main');
  const line1 = el('div', 'w-line1');
  line1.appendChild(fitNode('span', 'w-model', w.modelName || w.model || '未知模型'));
  if (w.effort) line1.appendChild(kit.badge(w.effort));
  if (!withTask) {
    const rankKey = String(w.model || '').toLowerCase() + '|' + String(w.effort || '').toLowerCase();
    const rank = state.taskBoardRanks ? state.taskBoardRanks[rankKey] : null;
    if (rank != null) line1.appendChild(kit.badge('#' + rank));
    const feat = state.activity && state.activity.featured ? state.activity.featured[w.task] : null;
    if (feat) {
      const rep = feat.models && Object.values(feat.models).some((v) => String(v) === String(w.id));
      const cover = String(feat.cover || '') === String(w.id);
      if (rep) line1.appendChild(kit.badge('代表作', 'accent'));
      else if (cover) line1.appendChild(kit.badge('封面'));
    }
  }
  if (w.vendor) line1.appendChild(fitNode('span', 'w-vendor', w.vendor));
  main.appendChild(line1);
  main.appendChild(fitNode('div', 'w-title', w.title || ''));
  const subBits = [];
  if (withTask && w.taskTitle) subBits.push('《' + w.taskTitle + '》');
  if (w.tool) subBits.push(w.tool);
  const vlabel = variantLabel(w.variant);
  if (vlabel) subBits.push(vlabel);
  if (w.date) subBits.push(w.date);
  main.appendChild(fitNode('div', 'w-sub', subBits.join(' · ')));
  node.append(thumb, main, el('span', 'w-arrow', '›'));
  bindRow(node, () => openWork(w.task, w.id));
}

/* ── 作品 tab ───────────────────────────────────────── */

function renderWorks() {
  const body = clearView();
  const view = el('div', 'ym-view ym-works');
  body.appendChild(view);

  const head = el('div', 'q-head');
  const chips = el('div', 'chips');
  if (state.worksReturn) {
    chips.appendChild(kit.button('‹ 返回榜单', {
      variant: 'ghost', size: 'sm', title: '返回榜单（Esc）', onClick: () => switchTab('board'),
    }));
  }
  const filters = [['', '全部'], ['official', '官方'], ['unofficial', '非官方']];
  for (const pair of filters) {
    chips.appendChild(makeChip(pair[1], state.wFilter === pair[0], () => {
      state.wFilter = pair[0];
      state.wPage = 1;
      renderWorks();
      saveUiState();
    }));
  }
  head.appendChild(chips);
  const stat = el('div', 'q-stat');
  const statText = el('span', '', '');
  stat.appendChild(statText);
  state.worksReset = resetButton(() => {
    state.wQuery = state.wFilter = '';
    state.wPage = 1;
    syncSearch();
    renderWorks();
    saveUiState();
  });
  stat.appendChild(state.worksReset);
  head.appendChild(stat);
  view.appendChild(head);

  const listHost = el('div', 'ym-list');
  view.appendChild(listHost);
  const list = kit.list(listHost, {
    rowHeight: 72,
    key: (w) => w.task + ':' + w.id,
    virtualThreshold: 120,
    empty: () => kit.empty({ icon: 'inbox', title: '没有匹配的作品', desc: '换个关键词或筛选条件试试' }),
    render: (node, w) => renderWorkRow(node, w, true),
  });
  const pager = kit.pager({
    page: state.wPage,
    pages: 1,
    onChange: (p) => {
      if (searchTimer) return;
      state.wPage = p;
      loadWorks(list, statText, pager);
      saveUiState();
    },
  });
  view.appendChild(pager);
  state.worksMainList = list;
  state.worksStatText = statText;
  state.worksPager = pager;
  loadWorks(list, statText, pager);
}

function loadWorks(list, statText, pager) {
  state.worksReset.hidden = !(state.wQuery || state.wFilter);
  const seq = ++state.wSeq;
  const page = Math.max(1, state.wPage || 1);
  drifox.rpc('works', {
    query: state.wQuery,
    filter: state.wFilter,
    offset: (page - 1) * PAGE_SIZE,
    limit: PAGE_SIZE,
  }).then((res) => {
    if (seq !== state.wSeq || !list.node.isConnected) return;
    const total = (res && res.total) || 0;
    const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    if (page > pages && total > 0) {
      state.wPage = pages;
      saveUiState();
      loadWorks(list, statText, pager);
      return;
    }
    pager.set(page, pages);
    if (statText) {
      const all = state.stats ? state.stats.works : total;
      statText.textContent = (state.wQuery || state.wFilter)
        ? '匹配 ' + fmt(total) + ' 件（共 ' + fmt(all) + ' 件作品）'
        : '共 ' + fmt(all) + ' 件作品 · 新收录在前';
    }
    fillList(state.worksReturn ? 'model' : 'works', list, (res && res.items) || [],
      [state.wQuery, state.wFilter, page]);
  }).catch((e) => {
    if (seq !== state.wSeq || !list.node.isConnected) return;
    kit.toast((e && e.message) || '作品加载失败', { tone: 'danger' });
  });
}

function jumpToWorks(query) {
  state.worksReturn = { wQuery: state.wQuery, wFilter: state.wFilter, wPage: state.wPage };
  scrollMarks.delete('model');
  state.wQuery = query || '';
  state.wFilter = '';
  state.wPage = 1;
  switchTab('works');
}

/* ── 作品抽屉 ───────────────────────────────────────── */

function openWork(task, id) {
  const view = detailRequest;
  const request = ++workRequest;
  const current = () => view === detailRequest && request === workRequest && !document.hidden;
  drifox.rpc('work', { task: task, id: id }).then((w) => {
    if (current()) showWorkDrawer(w);
  }).catch((e) => {
    if (current()) kit.toast((e && e.message) || '作品加载失败', { tone: 'danger' });
  });
}

function showWorkDrawer(w) {
  let shotIndex = 0;
  const shots = w.shots || [];
  kit.drawer({
    title: w.title || w.modelName || '作品详情',
    render: (body) => {
      const wrap = el('div', 'drawer-wrap');
      if (shots.length) {
        const big = el('img', 'big-shot');
        big.src = shots[0].src;
        big.alt = w.title || w.modelName || '';
        wrap.appendChild(big);
        if (shots.length > 1) {
          const chips = el('div', 'chips shot-chips');
          shots.forEach((shot, idx) => {
            const b = makeChip(shot.label, idx === shotIndex, () => {
              shotIndex = idx;
              big.src = shots[idx].src;
              for (const c of chips.children) c.setAttribute('aria-pressed', String(c === b));
            });
            chips.appendChild(b);
          });
          wrap.appendChild(chips);
        }
      } else {
        wrap.appendChild(el('div', 'note', '这件作品没有截图，可直接打开在线预览查看效果。'));
      }

      const line = el('div', 'wl-line');
      line.appendChild(el('span', 'w-model', w.modelName || '未知模型'));
      if (w.effort) line.appendChild(kit.badge(w.effort));
      if (w.provider === 'official') line.appendChild(kit.badge('官方', 'accent'));
      if (w.provider === 'unofficial') line.appendChild(kit.badge('非官方'));
      line.appendChild(el('span', 'grow'));
      if (w.tool) line.appendChild(el('span', 'muted', w.tool));
      wrap.appendChild(line);

      const subBits = [];
      if (w.vendor) subBits.push('厂商 ' + w.vendor);
      if (w.author) subBits.push('作者 ' + w.author);
      if (w.date) subBits.push('收录 ' + w.date);
      if (w.status === 'verified') subBits.push('已核验');
      else if (w.status === 'questioned') subBits.push('存疑');
      else if (w.status === 'unverified') subBits.push('未验证');
      wrap.appendChild(el('div', 'wl-sub', subBits.join(' · ')));

      if (w.summary) wrap.appendChild(el('p', 'wl-sum', w.summary));
      if (w.note) wrap.appendChild(el('p', 'wl-sum', w.note));

      const actions = el('div', 'action-row');
      if (w.scene) {
        actions.appendChild(kit.button('在线预览 ↗', {
          variant: 'primary',
          onClick: () => openUrl(w.scene),
        }));
      }
      actions.appendChild(kit.button('官网查看 ↗', { onClick: () => openUrl(w.siteUrl) }));
      wrap.appendChild(actions);

      wrap.appendChild(el('div', 'divider'));

      const q = w.question || {};
      const phead = el('div', 'prompt-head');
      phead.appendChild(el('span', 'section-label', '本题提示词'));
      const vlabel = variantLabel(w.variant);
      if (vlabel) phead.appendChild(kit.badge(vlabel));
      phead.appendChild(el('span', 'spacer'));
      phead.appendChild(kit.button('复制', {
        size: 'sm',
        onClick: () => copyPrompt(q.id, w.variant || ''),
      }));
      addPromptWriteButtons(phead, q, () => w.variant);
      wrap.appendChild(phead);
      const version = (q.variants || []).find(v => v.id === w.variant);
      const prompt = (version && version.prompt) || q.prompt || '';
      wrap.appendChild(el('div', 'prompt-snippet',
        prompt ? (prompt.length > 110 ? prompt.slice(0, 110) + '…' : prompt) : '（无提示词）'));
      body.appendChild(wrap);
    },
  });
}

/* ── 榜单 tab ───────────────────────────────────────── */

const BOARD_BY_OPTIONS = [['config', '按配置'], ['model', '按模型']];
const BOARD_PROVIDER_OPTIONS = [['', '全部来源'], ['official', '官方'], ['unofficial', '非官方']];

function boardKeyOf(params) {
  const fields = ['task', 'category', 'domain', 'by', 'provider'];
  const parts = [];
  for (const k of fields) {
    if (params && params[k]) parts.push(k + '=' + params[k]);
  }
  return parts.join('&') || 'by=config';
}

function renderBoard() {
  const body = clearView();
  const view = el('div', 'ym-view');
  body.appendChild(view);

  const head = el('div', 'q-head');
  const chips = el('div', 'chips');
  chips.appendChild(makeChip('总榜', state.boardCategory === '', () => {
    state.boardCategory = '';
    renderBoard();
    saveUiState();
  }));
  for (const cat of BOARD_CATEGORIES) {
    chips.appendChild(makeChip(cat, state.boardCategory === cat, () => {
      state.boardCategory = cat;
      renderBoard();
      saveUiState();
    }));
  }
  head.appendChild(chips);

  const filters = el('div', 'q-filters');
  filters.appendChild(makeMenuPicker(
    '领域：' + (state.boardDomain || '全部'),
    () => domainMenuItems(state.boardDomain, (name) => {
      state.boardDomain = name;
      renderBoard();
      saveUiState();
    }),
    '按领域筛选榜单'
  ));
  const byChips = el('div', 'chips');
  for (const pair of BOARD_BY_OPTIONS) {
    byChips.appendChild(makeChip(pair[1], state.boardBy === pair[0], () => {
      state.boardBy = pair[0] === 'model' ? 'model' : 'config';
      renderBoard();
      saveUiState();
    }));
  }
  filters.appendChild(byChips);
  const srcChips = el('div', 'chips');
  for (const pair of BOARD_PROVIDER_OPTIONS) {
    srcChips.appendChild(makeChip(pair[1], state.boardProvider === pair[0], () => {
      state.boardProvider = pair[0];
      renderBoard();
      saveUiState();
    }));
  }
  filters.appendChild(srcChips);
  head.appendChild(filters);
  const stat = el('div', 'q-stat');
  const statText = el('span', '', '');
  stat.appendChild(statText);
  state.boardReset = resetButton(() => {
    state.boardCategory = state.boardDomain = state.boardProvider = state.boardQuery = '';
    state.boardBy = 'config';
    syncSearch();
    renderBoard();
    saveUiState();
  });
  stat.appendChild(state.boardReset);
  syncBoardReset();
  head.appendChild(stat);
  view.appendChild(head);

  const listHost = el('div', 'ym-list');
  view.appendChild(listHost);
  const list = kit.list(listHost, {
    rowHeight: 64,
    key: (row) => row.key || ('rank-' + row.rank),
    virtualThreshold: 120,
    empty: () => kit.empty({ icon: 'inbox', title: '榜单还没有数据', desc: '换个分类试试' }),
    render: renderBoardRow,
  });
  state.boardList = list;
  state.boardStatText = statText;
  loadBoard(list, statText);
}

function syncBoardReset() {
  state.boardReset.hidden = !(state.boardQuery || state.boardCategory || state.boardDomain ||
    state.boardBy !== 'config' || state.boardProvider);
}

function loadBoard(list, statText) {
  const params = {
    category: state.boardCategory,
    domain: state.boardDomain,
    by: state.boardBy,
    provider: state.boardProvider,
  };
  const key = boardKeyOf(params);
  state.boardPendingKey = key;
  drifox.rpc('board', params).then((res) => {
    if (state.tab !== 'board' || state.boardPendingKey !== key || !list.node.isConnected) return;
    if (res && res.pending) {
      // 榜单线程可能比这轮 pending 响应更快，事件已先到并渲染好
      if (state.board && state.boardKey === key) {
        if (state.board.error) {
          if (statText) statText.textContent = '榜单读取失败：' + state.board.error;
          list.update([]);
          return;
        }
        renderBoardRows(list, statText);
        return;
      }
      if (statText) statText.textContent = '正在读取榜单…';
      list.update([]);
      return;
    }
    state.boardKey = key;
    applyBoardPayload(res, list, statText);
  }).catch((e) => {
    if (state.tab !== 'board' || state.boardPendingKey !== key || !list.node.isConnected) return;
    kit.toast((e && e.message) || '榜单加载失败', { tone: 'danger' });
  });
}

function onBoardEvent(payload) {
  if (!payload) return;
  const params = payload.params || {};
  if (params.task) {
    if (state.tab === 'questions' && state.view === 'detail' && state.taskId === params.task) {
      applyTaskBoard(payload, params.task);
    }
    return;
  }
  if (state.tab !== 'board') return;
  if (!payload.key || payload.key !== state.boardPendingKey) return;
  const list = state.boardList;
  const statText = state.boardStatText;
  if (!list || !list.node.isConnected) return;
  state.boardKey = payload.key;
  applyBoardPayload(payload, list, statText);
}

function applyBoardPayload(board, list, statText) {
  if (!board) return;
  if (board.error) {
    state.board = { error: String(board.error) };
    if (statText) statText.textContent = '榜单读取失败：' + board.error;
    list.update([]);
    return;
  }
  state.board = board;
  renderBoardRows(list, statText);
}

function renderBoardRows(list, statText) {
  syncBoardReset();
  const board = state.board;
  if (!board || board.error || state.boardKey !== state.boardPendingKey) return;
  const query = (state.boardQuery || '').toLowerCase();
  const all = board.rows || [];
  const rows = query
    ? all.filter((r) => [r.modelName, r.vendor, r.effort].join(' ').toLowerCase().indexOf(query) >= 0)
    : all;
  if (statText) {
    const t = board.totals || {};
    const bits = [
      fmt(t.votes) + ' 次有效比较',
      fmt(t.voters) + ' 位投票者',
      fmt(t.tasks) + ' 道题',
    ];
    if (board.minimumGames) bits.push('满 ' + board.minimumGames + ' 场上榜');
    const when = formatWhen(board.updatedAt);
    if (when) bits.push(when + ' 更新');
    statText.textContent = (query ? '匹配 ' + rows.length + ' / ' + all.length + ' 条 · ' : '') + bits.join(' · ');
  }
  fillList('board', list, rows, [state.boardKey, query]);
}

function renderBoardRow(node, row) {
  node.textContent = '';
  node.classList.add('lb-row');
  const rank = (row.rank === null || row.rank === undefined) ? '' : String(row.rank);
  node.appendChild(el('span', 'lb-rank' + (Number(row.rank) <= 3 ? ' top' : ''), rank));
  const main = el('div', 'lb-main');
  const top = el('div', 'lb-top');
  top.appendChild(fitNode('span', 'w-model', row.modelName || ''));
  if (row.effort) top.appendChild(kit.badge(row.effort));
  main.appendChild(top);
  const win = row.winRate == null ? null : Math.round(Number(row.winRate) * 100);
  const bits = [];
  if (row.vendor) bits.push(row.vendor);
  if (win !== null) bits.push(win + '% 胜率');
  if (row.games) bits.push(row.games + ' 场');
  if (row.tasks) bits.push(row.tasks + ' 题');
  main.appendChild(el('div', 'lb-sub', bits.join(' · ')));
  node.appendChild(main);
  const score = el('div', 'lb-score');
  score.appendChild(el('b', '', row.score == null ? '—' : String(row.score)));
  score.appendChild(el('span', '', '分'));
  if (row.interval != null) score.appendChild(el('span', 'pm', '±' + row.interval));
  node.appendChild(score);
  bindRow(node, () => jumpToWorks(row.modelName || ''));
}

/* ── 收藏 ───────────────────────────────────────────── */

function isFav(id) {
  return (state.favorites || []).indexOf(id) >= 0;
}

function favButton(id, withText) {
  const on = isFav(id);
  const b = el('button', 'fav-btn' + (on ? ' on' : ''),
    withText ? (on ? '★ 已收藏' : '☆ 收藏') : (on ? '★' : '☆'));
  b.type = 'button';
  b.title = on ? '取消收藏' : '收藏';
  b.setAttribute('aria-pressed', on ? 'true' : 'false');
  b.addEventListener('click', (ev) => {
    if (ev && ev.stopPropagation) ev.stopPropagation();
    toggleFavorite(id);
  });
  return b;
}

function toggleFavorite(taskId) {
  const feedback = actionFeedback();
  drifox.rpc('toggle_favorite', { task: taskId }).then((res) => {
    state.favorites = (res && res.items) || [];
    feedback(res && res.favorited ? '已收藏' : '已取消收藏', { tone: 'ok' });
    syncFavUI();
  }).catch((e) => feedback((e && e.message) || '收藏失败', { tone: 'danger' }));
}

function syncFavUI() {
  if (state.qFavChip) state.qFavChip.textContent = '★ 收藏 ' + ((state.favorites || []).length);
  if (state.tab !== 'questions') return;
  if (state.view === 'detail' && state.question) {
    const on = isFav(state.question.id);
    const btn = state.favDetailBtn;
    if (btn) {
      btn.textContent = on ? '★ 已收藏' : '☆ 收藏';
      btn.title = on ? '取消收藏' : '收藏';
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    return;
  }
  if (!state.qList) return;
  if (state.onlyFav) {
    loadQuestionsInto(state.qList);
  } else if (state.qList.items && state.qList.items.length) {
    state.qList.update(state.qList.items.map((x) => Object.assign({}, x)));
  }
}

/* ── 提示词动作 / 外链 ──────────────────────────────── */

let referenceWrite = null;
let referenceWriteSequence = 0;

function addPromptWriteButtons(head, question, variant) {
  const withReferences = !!(question.references || []).length;
  head.appendChild(kit.button(withReferences ? '写入提示词和参考图' : '写入输入框', {
    variant: 'primary', size: 'sm',
    onClick: () => withReferences ? usePromptWithReferences(question.id, variant()) : usePrompt(question.id, variant()),
  }));
  if (withReferences) head.appendChild(kit.button('仅写提示词', {
    size: 'sm', onClick: () => usePrompt(question.id, variant()),
  }));
}

function finishReferenceWrite(result) {
  if (!referenceWrite || result.request !== referenceWrite.request) return;
  const { feedback } = referenceWrite;
  referenceWrite = null;
  if (result.ok) {
    const images = result.references ? '，草稿中有 ' + result.references + ' 张本题参考图' : '';
    feedback('已写入提示词' + images, { tone: 'ok' });
  } else {
    feedback(result.error || '写入失败', { tone: 'danger' });
  }
}

function usePromptWithReferences(task, variant) {
  const feedback = actionFeedback();
  if (referenceWrite) {
    feedback('正在准备参考图，请稍候');
    return;
  }
  const request = String(++referenceWriteSequence);
  referenceWrite = { request, feedback };
  feedback('正在准备参考图…');
  return drifox.rpc('use_prompt_with_references', { task, variant: variant || '', request }).then((res) => {
    if (!res.pending) finishReferenceWrite({ ...res, request });
  }).catch((e) => finishReferenceWrite({ request, error: e && e.message }));
}

function usePrompt(task, variant) {
  const feedback = actionFeedback();
  drifox.rpc('use_prompt', { task: task, variant: variant || '' }).then((res) => {
    const chars = res && res.chars ? '（' + res.chars + ' 字）' : '';
    feedback('已写入输入框' + chars, { tone: 'ok' });
  }).catch((e) => feedback((e && e.message) || '写入失败', { tone: 'danger' }));
}

function copyPrompt(task, variant) {
  const feedback = actionFeedback();
  drifox.rpc('copy_prompt', { task: task, variant: variant || '' }).then(() => {
    feedback('已复制提示词', { tone: 'ok' });
  }).catch((e) => feedback((e && e.message) || '复制失败', { tone: 'danger' }));
}

function openUrl(url) {
  const feedback = actionFeedback();
  if (!url) return;
  drifox.rpc('open_url', { url: String(url) }).catch((e) => {
    feedback((e && e.message) || '打开失败', { tone: 'danger' });
  });
}

boot();
