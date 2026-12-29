/* ═══════════════════════════════════════════════════════════════
   UI 渲染层
   所有 DOM 操作集中在这里。视图切换、列表渲染、歌词高亮、播放器状态。
   ═══════════════════════════════════════════════════════════════ */

const UI = (() => {
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  // 图标（内联 SVG，避免额外请求）
  const ICONS = {
    play: '<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><path d="M8.2 5.6 19 12 8.2 18.4Z"/></svg>',
    pause: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M9.3 5.8v12.4"/><path d="M14.7 5.8v12.4"/></svg>',
    prev: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6.9 6.2v11.6"/><path d="M19.2 6.8 10 12l9.2 5.2Z" fill="currentColor"/></svg>',
    // 返回用的左尖括号（prev 是播放器的「上一首」，形态完全不同，不能混用）
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14.4 5.8 8 12l6.4 6.2"/></svg>',
    next: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M17.1 6.2v11.6"/><path d="M4.8 6.8 14 12l-9.2 5.2Z" fill="currentColor"/></svg>',
    volume: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4.4 9.4h3.2l4.2-3.4v12l-4.2-3.4H4.4z"/><path d="M14.8 9.5a3.8 3.8 0 0 1 0 5"/><path d="M17.3 7.2a7.2 7.2 0 0 1 0 9.6"/></svg>',
    mute: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4.4 9.4h3.2l4.2-3.4v12l-4.2-3.4H4.4z"/><path d="M15 9.6 19.6 14.4"/><path d="M19.6 9.6 15 14.4"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="6.4"/><path d="M15.8 15.8 20 20"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6.6 6.6 17.4 17.4"/><path d="M17.4 6.6 6.6 17.4"/></svg>',
    heart: '<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><path d="M12 20.3 4.9 13.2a4.6 4.6 0 0 1 6.5-6.5l.6.6.6-.6a4.6 4.6 0 0 1 6.5 6.5z"/></svg>',
    heartOutline: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20.3 4.9 13.2a4.6 4.6 0 0 1 6.5-6.5l.6.6.6-.6a4.6 4.6 0 0 1 6.5 6.5z"/></svg>',
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5.4v13.2"/><path d="M5.4 12h13.2"/></svg>',
    queue: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4.6 7h9"/><path d="M4.6 12h9"/><path d="M4.6 17h9"/><path d="M17 8.4 21 12l-4 3.6z" fill="currentColor" stroke-linejoin="round"/></svg>',
    lyrics: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4.4 5.6h15.2v10.2h-8.4L6.6 19v-3.2H4.4z"/><path d="M8 9.2h8"/><path d="M8 12.2h5"/></svg>',
    modeSeq: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4.8 7h14.4"/><path d="M4.8 12h14.4"/><path d="M4.8 17h9"/><path d="M18.4 15.2 21 17l-2.6 1.8"/></svg>',
    modeLoop: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M7 8.6A5.5 5.5 0 0 1 12.5 5.2H17"/><path d="M14.9 3 17.1 5.2 14.9 7.4"/><path d="M17 15.4a5.5 5.5 0 0 1-5.5 3.4H7"/><path d="M9.1 21 6.9 18.8 9.1 16.6"/></svg>',
    modeSingle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M7 8.6A5.5 5.5 0 0 1 12.5 5.2H17"/><path d="M14.9 3 17.1 5.2 14.9 7.4"/><path d="M17 15.4a5.5 5.5 0 0 1-5.5 3.4H7"/><path d="M9.1 21 6.9 18.8 9.1 16.6"/><path d="M11.3 10.6 12.8 9.5v5"/><path d="M11.1 14.5h3"/></svg>',
    modeShuffle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6.8h3.3c1.3 0 2.5.7 3.2 1.8l3 4.8c.7 1.1 1.9 1.8 3.2 1.8H20"/><path d="M4 17.2h3.3c1.3 0 2.5-.7 3.2-1.8l.9-1.4"/><path d="M14.1 9.4l.9-1.4c.7-1.1 1.9-1.8 3.2-1.8H20"/><path d="M17.7 4.2 20 6.4l-2.3 2.2"/><path d="M17.7 15.4 20 17.6l-2.3 2.2"/></svg>',
    music: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 17.5V6.6l8.5-1.9v10.6"/><circle cx="6.4" cy="17.6" r="2.6"/><circle cx="14.9" cy="15.3" r="2.6"/></svg>',
    clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.4"/><path d="M12 7.4V12l3.2 2"/></svg>',
    empty: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2.6"/><path d="M8 10h8"/><path d="M8 14h5"/></svg>',
    error: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.4"/><path d="M12 7.4v6"/><path d="M12 16.6h.01" stroke-width="2.2"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5.6 7.4h12.8"/><path d="M9.6 7.4V5.6h4.8v1.8"/><path d="M7.2 7.4l.8 11h8l.8-11"/><path d="M10.4 10.6v4.8"/><path d="M13.6 10.6v4.8"/></svg>',
    edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 19h3.2L18.6 8.6a2.26 2.26 0 0 0-3.2-3.2L5 15.8z"/><path d="M14.4 6.6l3 3"/></svg>',
    download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v10"/><path d="M8 10.5 12 14.5l4-4"/><path d="M5 19h14"/></svg>',
    external: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6"/><path d="M20 4l-8.6 8.6"/><path d="M18 14v5.4H4.6V6H10"/></svg>',
    library: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4.6 5.6h2.6v12.8H4.6z"/><path d="M10 5.6h2.6v12.8H10z"/><path d="M15.4 6.2l2.6-.6 2.4 12.2-2.6.6z"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6.2 12h.01"/><path d="M12 12h.01"/><path d="M17.8 12h.01"/></svg>',
    recenter: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.4"/><circle cx="12" cy="12" r="3"/></svg>',
  };

  let els = {};
  let progressDragging = false;
  let volumeDragging = false;

  // ── 初始化 ──────────────────────────────────────────────
  function init() {
    els = {
      app: $('#app'),
      content: $('#content'),
      searchInput: $('#searchInput'),
      searchBox: $('.search-box'),
      searchClear: $('#searchClear'),
      searchDropdown: $('#searchDropdown'),
      providerBtn: $('#providerBtn'),
      providerName: $('#providerName'),
      providerDropdown: $('#providerDropdown'),
      btnQueue: $('#btnQueue'),
      btnLike: $('#btnLike'),
      btnLyrics: $('#btnLyrics'),

      btnMore: $('#btnMore'),

      // 播放器
      progressWrap: $('#progressWrap'),
      progressFill: $('#progressFill'),
      progressBuffer: $('#progressBuffer'),
      progressThumb: $('#progressThumb'),
      timeCurrent: $('#timeCurrent'),
      timeTotal: $('#timeTotal'),
      npCover: $('#npCover'),
      npCoverImg: $('#npCoverImg'),
      npTitle: $('#npTitle'),
      npArtist: $('#npArtist'),
      btnPlay: $('#btnPlay'),
      btnPrev: $('#btnPrev'),
      btnNext: $('#btnNext'),
      btnMode: $('#btnMode'),
      btnMute: $('#btnMute'),
      btnPopMute: $('#btnPopMute'),
      volumeWrap: $('#volumeWrap'),
      volumeFill: $('#volumeFill'),
      volumeThumb: $('#volumeThumb'),

      // 队列
      queuePanel: $('#queuePanel'),
      queueList: $('#queueList'),
      queueCount: $('#queueCount'),
      queueClear: $('#queueClear'),
      queueLocate: $('#queueLocate'),
      queueFeedback: $('#queueFeedback'),

      // 视图容器
      viewMarket: $('#viewMarket'),
      viewSearch: $('#viewSearch'),
      viewLyrics: $('#viewLyrics'),
      viewLibrary: $('#viewLibrary'),
      viewDetail: $('#viewDetail'),

      viewSwitch: $('#viewSwitch'),
      toastHost: $('#toastHost'),
      contextMenu: $('#contextMenu'),
      shortcutSheet: $('#shortcutSheet'),
      closeShortcuts: $('#closeShortcuts'),
      playerError: $('#playerError'),
    };
    bindEvents();
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) return;
      feedbackGeneration++;
      clearFeedback();
      hideContextMenu();
      if (cancelPlaylist) cancelPlaylist();
    });
    updateNowPlayingLike();
  }

  // ── 事件绑定 ────────────────────────────────────────────
  function bindEvents() {
    // 搜索
    let searchTimer = 0;
    els.searchInput.addEventListener('input', () => {
      const v = els.searchInput.value.trim();
      els.searchBox.classList.toggle('has-value', !!v);
      clearTimeout(searchTimer);
      if (!v) {
        Store.set({ searchKeyword: '', searchResults: [], searchError: '', searchStatus: '' });
        if (typeof Search !== 'undefined') Search.render();
        return;
      }
      searchTimer = setTimeout(() => {
        if (typeof Search !== 'undefined') Search.doSearch(v, { record: false });
      }, 420);
    });
    // 聚焦/输入时显示最近搜索下拉
    els.searchInput.addEventListener('focus', () => {
      if (!els.searchInput.value.trim()) renderSearchDropdown();
    });
    els.searchInput.addEventListener('input', () => {
      if (!els.searchInput.value.trim()) renderSearchDropdown();
      else els.searchDropdown.hidden = true;
    });
    // 点别处关闭
    document.addEventListener('click', (e) => {
      if (els.searchDropdown && !e.target.closest('.search-wrap')) {
        els.searchDropdown.hidden = true;
      }
    });
    els.searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        clearTimeout(searchTimer);
        if (typeof Search !== 'undefined') Search.doSearch(els.searchInput.value.trim());
      }
      if (e.key === 'Escape') {
        els.searchInput.value = '';
        els.searchBox.classList.remove('has-value');
        if (typeof Search !== 'undefined') Search.doSearch('');
      }
      // 阻止空格触发播放快捷键
      e.stopPropagation();
    });
    els.searchClear.addEventListener('click', () => {
      els.searchInput.value = '';
      els.searchBox.classList.remove('has-value');
      if (typeof Search !== 'undefined') Search.doSearch('');
      els.searchInput.focus();
    });

    // 音源选择
    els.providerBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      els.providerDropdown.classList.toggle('open');
    });
    document.addEventListener('click', () => {
      els.providerDropdown.classList.remove('open');
      hideContextMenu();
    });

    // 播放器控制
    els.btnPlay.addEventListener('click', () => Player.toggle());
    els.btnPrev.addEventListener('click', () => Player.prev());
    els.btnNext.addEventListener('click', () => Player.next(false));
    els.btnMode.addEventListener('click', () => Player.cycleMode());
    // 音量：宽屏 hover 展开滑杆；窄屏（无 hover）点击喇叭展开浮层。
    // 单击 = 静音切换，双击/窄屏点击 = 展开滑杆，避免两个动作抢同一个按钮。
    els.btnMute.addEventListener('click', (e) => {
      const narrow = window.innerWidth <= 479;
      if (narrow) {
        // 窄屏没有 hover，只能靠点击开合音量浮层。
        // 早期实现是「展开 → 再点一次收起并静音」：用户第二次点击看到
        // 浮层消失、图标却变成静音，读起来像「点没反应」。
        // 现在开关只管浮层，静音交给浮层里的独立按钮。
        e.stopPropagation();
        const wrap = els.volumeWrap;
        const open = !wrap.classList.contains('open');
        wrap.classList.toggle('open', open);
        return;
      }
      Player.toggleMute();
    });
    if (els.btnPopMute) {
      els.btnPopMute.addEventListener('click', (e) => {
        e.stopPropagation();
        Player.toggleMute();
      });
    }
    // 点别处收起音量浮层
    document.addEventListener('click', (e) => {
      if (els.volumeWrap && !els.volumeWrap.contains(e.target)) {
        els.volumeWrap.classList.remove('open');
      }
    });

    // 进度条拖拽
    els.progressWrap.addEventListener('mousedown', (e) => {
      progressDragging = true;
      seekFromEvent(e);
      e.preventDefault();
    });
    document.addEventListener('mousemove', (e) => {
      if (progressDragging) seekPreviewFromEvent(e);
      if (volumeDragging) volumeFromEvent(e);
    });
    document.addEventListener('mouseup', (e) => {
      if (progressDragging) {
        progressDragging = false;
        seekFromEvent(e);
      }
      if (volumeDragging) volumeDragging = false;
    });

    // 音量拖拽
    // 必须限定在滑块内：这条监听挂在 .volume-wrap 上，而喇叭按钮和浮层里的
    // 静音按钮都是它的子元素，mousedown 会冒泡上来。窄屏浮层未展开时
    // .slider 宽度是 0，volumeFromEvent 会除以 0 得出 Infinity，被 clamp 成
    // 1 —— 表现为「点一下喇叭，音量直接跳到 100%」；浮层展开后点静音按钮
    // 则按点击位置把音量改成 13% 之类的随机值。
    els.volumeWrap.addEventListener('mousedown', (e) => {
      if (!e.target.closest || !e.target.closest('.slider')) return;
      volumeDragging = true;
      volumeFromEvent(e);
      e.preventDefault();
      e.stopPropagation();
    });

    // 队列
    els.btnQueue.addEventListener('click', () => toggleQueue());
    els.queueLocate.addEventListener('click', () => {
      const row = els.queueList.querySelector('.track-row.playing');
      if (!row) return;
      const panel = els.queueList.parentElement;
      const offset = row.getBoundingClientRect().top - panel.getBoundingClientRect().top;
      panel.scrollTop += offset - (panel.clientHeight - row.offsetHeight) / 2;
    });
    els.queueClear.addEventListener('click', () => Player.clearQueue());

    // 播放栏喜爱按钮：切当前曲目的喜欢态
    if (els.btnLike) {
      els.btnLike.addEventListener('click', () => {
        const track = Store.get().currentTrack;
        if (track) toggleFavorite(track);
      });
    }

    // 视图切换
    els.btnLyrics.addEventListener('click', () => switchView(Store.get().view === 'lyrics' ? 'market' : 'lyrics'));

    // 溢出菜单：低干扰模式与快捷键说明。
    // 顶栏只保留品牌 / 搜索 / 音源 / 更多，避免一排同权重图标分不清主次。
    if (els.btnMore) {
      els.btnMore.addEventListener('click', (e) => {
        e.stopPropagation();
        const rect = els.btnMore.getBoundingClientRect();
        const low = Store.get().lowDistraction;
        showContextMenu(rect.left - 130, rect.bottom + 6, [
          {
            label: `${low ? '\u2713 ' : ''}低干扰模式`,
            action: () => {
              const next = !Store.get().lowDistraction;
              Store.set({ lowDistraction: next });
              document.body.classList.toggle('low-distraction', next);
              toast(next ? '已开启低干扰模式' : '已关闭低干扰模式');
            },
          },
          {
            label: '键盘快捷键',
            action: () => { if (els.shortcutSheet) els.shortcutSheet.hidden = false; },
          },
        ]);
      });
    }
    if (els.closeShortcuts) {
      els.closeShortcuts.addEventListener('click', () => {
        els.shortcutSheet.hidden = true;
      });
    }
    if (els.shortcutSheet) {
      els.shortcutSheet.addEventListener('click', (e) => {
        // 点遮罩关闭，点面板内部不关
        if (e.target === els.shortcutSheet) els.shortcutSheet.hidden = true;
      });
    }

    // 窄屏视图切换条
    if (els.viewSwitch) {
      $$('button', els.viewSwitch).forEach((btn) => {
        btn.addEventListener('click', () => switchView(btn.dataset.view));
      });
    }

    // 当前播放条点击 → 歌词视图
    $('.now-playing').addEventListener('click', () => switchView('lyrics'));

    // 键盘快捷键（避免与编码冲突：只在播放器内且非输入框时生效）
    document.addEventListener('keydown', (e) => {
      if (cancelPlaylist) return;
      const tag = (e.target.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || e.target.isContentEditable) return;
      // 只处理无修饰键，避免抢宿主快捷键
      if (e.ctrlKey || e.metaKey || e.altKey) return;

      switch (e.key) {
        case ' ':
          e.preventDefault();
          Player.toggle();
          break;
        case 'ArrowRight':
          e.preventDefault();
          if (e.shiftKey) Player.next(false);
          else Player.seek((Player.state.position || 0) + 5);
          break;
        case 'ArrowLeft':
          e.preventDefault();
          if (e.shiftKey) Player.prev();
          else Player.seek((Player.state.position || 0) - 5);
          break;
        case 'ArrowUp':
          e.preventDefault();
          Player.setVolume(Store.get().volume + 0.05);
          break;
        case 'ArrowDown':
          e.preventDefault();
          Player.setVolume(Store.get().volume - 0.05);
          break;
        case 'm':
        case 'M':
          Player.toggleMute();
          break;
        case 'l':
        case 'L':
          switchView(Store.get().view === 'lyrics' ? 'market' : 'lyrics');
          break;
        case 'q':
        case 'Q':
          toggleQueue();
          break;
        case 'f':
        case 'F': {
          const track = Store.get().currentTrack;
          if (track) toggleFavorite(track);
          break;
        }
        case 'Escape':
          // 详情页用 Esc 返回，和浏览器/编辑器的返回直觉一致
          if (Store.get().view === 'detail' && typeof Market !== 'undefined' && Market.backFromDetail) {
            Market.backFromDetail();
          }
          break;
        default:
          break;
      }
    });

    // 窗口尺寸变化 → 记录容器宽度（用于 JS 侧布局决策）
    window.addEventListener('resize', () => {
      document.documentElement.style.setProperty('--vw', `${window.innerWidth}px`);
      syncPlayerLayout();
      syncPlayerHeight();
      syncSearchPlaceholder();
    });
    syncPlayerLayout();
    document.documentElement.style.setProperty('--vw', `${window.innerWidth}px`);

    // 播放器高度随宽度变化（窄屏两行、宽屏一行），队列面板贴在它上沿，
    // 因此必须实测而不是写死常量。ResizeObserver 在 Chromium 87 可用。
    syncPlayerHeight();
    syncSearchPlaceholder();
    if (window.ResizeObserver) {
      const ro = new ResizeObserver(() => syncPlayerHeight());
      const playerEl = document.querySelector('.player');
      if (playerEl) ro.observe(playerEl);
    }

    // 页面不可见时停循环动画与骨架屏闪烁，避免 Servo 空转。
    // 宿主切页签 / 隐藏卡片时可能只发 visibilitychange 或只发 blur，两者都接。
    const syncHidden = () => {
      document.body.classList.toggle('page-hidden', document.hidden === true);
    };
    document.addEventListener('visibilitychange', syncHidden);
    window.addEventListener('blur', () => document.body.classList.add('page-hidden'));
    window.addEventListener('focus', syncHidden);
    syncHidden();
  }

  /** 展示/隐藏播放错误条。toast 会消失，这里保留可读状态与重试入口。 */
  function showPlayerError(message) {
    const el = els.playerError;
    if (!el) return;
    if (!message) {
      el.hidden = true;
      el.innerHTML = '';
      return;
    }
    el.hidden = false;
    el.innerHTML = `
      ${ICONS.error}
      <span>${esc(message)}</span>
      <button data-retry>重试</button>`;
    const retry = el.querySelector('[data-retry]');
    if (retry) {
      retry.addEventListener('click', () => {
        const s = Store.get();
        if (s.currentTrack) Player.playTrack(s.currentTrack, { forceReload: true });
      });
    }
  }

  /**
   * 播放器按钮归属。
   *
   * 传输键组固定为「模式 / 上一首 / 播放 / 下一首 / 队列」：
   * 宽屏一行居中，窄屏第二行居中，两种宽度下相对位置一致，
   * 用户不需要重新找按钮（早期窄屏把模式/队列搬到第一行，
   * 第二行只剩三个键，两侧看起来「按钮消失了」）。
   */
  function syncPlayerLayout() {
    const mode = document.getElementById('btnMode');
    const controls = document.querySelector('.controls');
    if (!mode || !controls) return;
    if (controls.firstElementChild !== mode) {
      controls.insertBefore(mode, controls.firstChild);
    }
  }

  /** 把播放器实际高度写入 --player-h，供队列面板/tooltip 定位。 */
  function syncPlayerHeight() {
    const playerEl = document.querySelector('.player');
    if (!playerEl) return;
    const h = Math.round(playerEl.getBoundingClientRect().height);
    if (h > 0) {
      document.documentElement.style.setProperty('--player-h', `${h}px`);
    }
  }

  /** 顶栏搜索下拉：最近搜索 + 热门，点即搜。 */
  function renderSearchDropdown() {
    const dd = els.searchDropdown;
    if (!dd) return;
    const history = (typeof Search !== 'undefined' && Search.history) ? Search.history() : [];
    const hot = ['周杰伦', '晴天', '稻香', '五月天', '陈奕迅', '邓紫棋'];

    const itemHTML = (word, isHot) =>
      `<div class="sd-item" data-kw="${esc(word)}">${ICONS.search}<span>${esc(word)}</span></div>`;

    let html = '';
    if (history.length) {
      html += `<div class="sd-section">最近搜索<button class="sd-clear" id="sdClear">清空</button></div>`;
      html += history.slice(0, 6).map((w) => itemHTML(w, false)).join('');
    }
    if (hot.length) {
      html += `<div class="sd-section">热门搜索</div>`;
      html += hot.map((w) => itemHTML(w, true)).join('');
    }
    if (!html) {
      dd.hidden = true;
      return;
    }
    dd.innerHTML = html;
    dd.hidden = false;

    $$('.sd-item', dd).forEach((el) => {
      el.addEventListener('click', () => {
        const kw = el.dataset.kw;
        els.searchInput.value = kw;
        els.searchBox.classList.add('has-value');
        dd.hidden = true;
        if (typeof Search !== 'undefined') Search.doSearch(kw);
      });
    });
    const clearBtn = $('#sdClear', dd);
    if (clearBtn) {
      clearBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (typeof Search !== 'undefined' && Search.clearHistory) Search.clearHistory();
        dd.hidden = true;
      });
    }
  }

  /** 窄屏搜索框放不下长占位文案，按宽度切换。 */
  function syncSearchPlaceholder() {
    const input = els.searchInput;
    if (!input) return;
    const narrow = window.innerWidth <= 479;
    input.placeholder = narrow ? '搜索音乐…' : '搜索歌曲、歌手、专辑…';
  }

  // ── 进度条 ──────────────────────────────────────────────
  function seekPreviewFromEvent(e) {
    const ratio = seekRatio(e);
    const dur = Player.state.duration || Store.get().duration || 0;
    if (!dur) return;
    const pos = ratio * dur;
    els.progressFill.style.width = `${ratio * 100}%`;
    els.progressThumb.style.left = `${ratio * 100}%`;
    els.timeCurrent.textContent = Player.fmtTime(pos);
  }

  /** 指针位置 → 0~1。用轨道自身矩形算，不写死内边距，改了布局也不会错位。 */
  function seekRatio(e) {
    const track = els.progressWrap.querySelector('.progress-track');
    const rect = (track || els.progressWrap).getBoundingClientRect();
    if (!rect.width) return 0;
    return Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
  }

  function seekFromEvent(e) {
    const ratio = seekRatio(e);
    const dur = Player.state.duration || Store.get().duration || 0;
    if (!dur) return;
    Player.seek(ratio * dur);
  }

  function updateProgress(pos, dur, buffered) {
    if (progressDragging) return;
    const ratio = dur > 0 ? Math.min(1, pos / dur) : 0;
    els.progressFill.style.width = `${ratio * 100}%`;
    els.progressThumb.style.left = `${ratio * 100}%`;
    els.timeCurrent.textContent = Player.fmtTime(pos);
    els.timeTotal.textContent = Player.fmtTime(dur);
    if (buffered && buffered.length && dur > 0) {
      const end = buffered.end(buffered.length - 1);
      els.progressBuffer.style.width = `${Math.min(100, (end / dur) * 100)}%`;
    }
  }

  // ── 音量 ────────────────────────────────────────────────
  function volumeFromEvent(e) {
    const rect = els.volumeWrap.querySelector('.slider').getBoundingClientRect();
    // width 为 0 时（浮层未展开 / 被 display:none 隐藏）不能算比例：
    // (x - left) / 0 = ±Infinity，再被 clamp 成 0 或 1，音量会被无声改写。
    if (!rect.width) return;
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    Player.setVolume(ratio);
  }

  function updateVolume(vol, muted) {
    const v = muted ? 0 : vol;
    els.volumeFill.style.width = `${v * 100}%`;
    els.volumeThumb.style.left = `${v * 100}%`;
    els.btnMute.innerHTML = muted || vol === 0 ? ICONS.mute : ICONS.volume;
    els.btnMute.classList.toggle('active', muted || vol === 0);
    if (els.btnPopMute) els.btnPopMute.classList.toggle('active', muted || vol === 0);
    // innerHTML 换节点后再切 active：新节点渲染时还没带 active，
    // CSS color 变化 Servo 不会重绘，这里补一次刷新。
    refreshIcon(els.btnMute);
    if (els.btnPopMute) refreshIcon(els.btnPopMute);
  }

  /** 状态类变化后重烤图标颜色：Servo 不会因 CSS color 变化重绘已渲染的 SVG。 */
  function refreshIcon(el) {
    if (el && typeof Theme !== 'undefined' && Theme.refreshIcons) Theme.refreshIcons(el);
  }

  // ── 播放状态 ────────────────────────────────────────────
  function setPlaying(playing) {
    els.btnPlay.innerHTML = playing ? ICONS.pause : ICONS.play;
    const s = Store.get();
    if (s.currentTrack) {
      els.npCover.classList.toggle('playing', playing);
    }
    // 更新列表里的播放态
    refreshTrackStates();
  }

  function updateMode(mode) {
    const map = {
      sequential: { icon: ICONS.modeSeq, title: '顺序播放' },
      loop: { icon: ICONS.modeLoop, title: '列表循环' },
      single: { icon: ICONS.modeSingle, title: '单曲循环' },
      shuffle: { icon: ICONS.modeShuffle, title: '随机播放' },
    };
    const m = map[mode] || map.sequential;
    els.btnMode.innerHTML = m.icon;
    els.btnMode.title = m.title;
    els.btnMode.setAttribute('aria-label', m.title);
  }

  // ── 当前播放 ────────────────────────────────────────────
  /** 刷新播放栏喜爱按钮：实心=已喜欢，空心=未喜欢；无当前曲目时禁用。 */
  function updateNowPlayingLike() {
    if (!els.btnLike) return;
    const s = Store.get();
    const track = s.currentTrack;
    const liked = !!track && s.favorites.has(Store.trackKey(track));
    els.btnLike.innerHTML = liked ? ICONS.heart : ICONS.heartOutline;
    els.btnLike.classList.toggle('liked', liked);
    els.btnLike.title = liked ? '取消喜欢' : '喜欢';
    els.btnLike.setAttribute('aria-label', els.btnLike.title);
    els.btnLike.disabled = !track;
    refreshIcon(els.btnLike);
  }

  function renderNowPlaying(track) {
    updateNowPlayingLike();
    if (!track) {
      els.npTitle.textContent = '未在播放';
      els.npArtist.textContent = '选择一首歌开始';
      els.npCoverImg.classList.remove('loaded');
      els.npCoverImg.removeAttribute('src');
      els.timeCurrent.textContent = '0:00';
      els.timeTotal.textContent = '0:00';
      els.progressFill.style.width = '0%';
      els.progressThumb.style.left = '0%';
      showPlayerError('');
      return;
    }
    els.npTitle.textContent = track.title || '未知曲目';
    const parts = [];
    if (track.artist_text) parts.push(track.artist_text);
    if (track.album && track.album.name) parts.push(track.album.name);
    const providerName = (Store.get().providers.find((p) => p.id === track.provider) || {}).name || track.provider;
    parts.push(providerName);
    els.npArtist.textContent = parts.join(' · ');

    if (track.cover) {
      els.npCoverImg.onload = () => els.npCoverImg.classList.add('loaded');
      els.npCoverImg.onerror = () => els.npCoverImg.classList.remove('loaded');
      // 播放条封面只有 42px，用 120 档缩略图
      els.npCoverImg.src = coverUrl(track.cover, 120);
    } else {
      els.npCoverImg.classList.remove('loaded');
      els.npCoverImg.removeAttribute('src');
    }
    els.timeTotal.textContent = Player.fmtTime((track.duration_ms || 0) / 1000);
    // 有错误就常驻展示，切歌后清掉
    showPlayerError(Store.get().streamError || '');
    refreshTrackStates();
  }

  // ── 歌词 ────────────────────────────────────────────────
  /** 歌词视图的封面背景层（缩小后拉伸模糊，颜色与原图一致，像素开销小得多）。 */
  function lyricsBackdropHTML(track) {
    const cover = track && track.cover ? coverUrl(track.cover, 120) : '';
    return `
      <div class="lyrics-bg">
        ${cover ? `<img class="lyrics-bg-img" data-src="${esc(cover)}" alt="">` : ''}
        <div class="lyrics-bg-veil"></div>
      </div>`;
  }

  /** 把歌词内容包进带背景的舞台。 */
  function wrapLyricsStage(innerHTML, track) {
    return `<div class="lyrics-stage">
      ${lyricsBackdropHTML(track)}
      ${innerHTML}
      <button class="lyric-recenter" id="lyricRecenter" title="回到当前行" hidden>
        ${ICONS.recenter}
      </button>
    </div>`;
  }

  /** 绑定「回到当前行」：用户手动滚动离开后出现，点击滚回高亮行。 */
  function bindLyricRecenter() {
    const btn = document.getElementById('lyricRecenter');
    const scroll = document.getElementById('lyricsScroll');
    if (!btn || !scroll) return;
    btn.addEventListener('click', () => {
      const idx = Store.get().activeLyricIndex;
      const lines = scroll.querySelectorAll('.lyric-line');
      if (idx < 0 || idx >= lines.length) return;
      const el = lines[idx];
      const target = el.offsetTop - scroll.clientHeight / 2 + el.clientHeight / 2;
      scroll.scrollTo({ top: Math.max(0, target), behavior: 'smooth' });
      btn.hidden = true;
    });
  }

  /**
   * 用户滚离当前行时显示「回到当前行」按钮。
   *
   * 判据用「高亮行是否还在视口内」而不是监听 wheel：
   * 程序化滚动、键盘翻页、触控板惯性都能覆盖，也不受合成事件限制。
   * 自动跟随滚动期间会被 highlightLyric 的 lock 抑制，不会误显示。
   */
  function watchLyricScroll() {
    const btn = document.getElementById('lyricRecenter');
    const scroll = document.getElementById('lyricsScroll');
    if (!btn || !scroll) return;

    const check = () => {
      const idx = Store.get().activeLyricIndex;
      const lines = scroll.querySelectorAll('.lyric-line');
      if (idx < 0 || idx >= lines.length) {
        btn.hidden = true;
        return;
      }
      const el = lines[idx];
      const viewTop = scroll.scrollTop;
      const viewBottom = viewTop + scroll.clientHeight;
      const elTop = el.offsetTop;
      const elBottom = elTop + el.clientHeight;
      // 高亮行完全在视口外才提示
      const offscreen = elBottom < viewTop + 40 || elTop > viewBottom - 40;
      btn.hidden = !offscreen;
    };

    scroll.addEventListener('scroll', check, { passive: true });
    // 歌词切换时也检查一次
    scroll._recenterCheck = check;
  }

  function renderLyrics() {
    const s = Store.get();
    const host = els.viewLyrics;
    const lines = s.lyrics;
    const track = s.currentTrack;

    if (!lines.length) {
      const kind = s.lyricKind;
      let icon = ICONS.lyrics;
      let title = '暂无歌词';
      let desc = s.lyricMessage || '这首歌没有提供歌词';
      if (kind === 'instrumental') {
        icon = ICONS.music;
        title = '纯音乐';
        desc = '请欣赏';
      } else if (kind === 'plain') {
        title = '纯文本歌词';
        desc = s.lyricMessage || '该曲目只有纯文本歌词，无法定位';
      } else if (kind === 'error') {
        icon = ICONS.error;
        title = '歌词加载失败';
        desc = '可以稍后重试，或换一首歌';
      }
      host.innerHTML = wrapLyricsStage(
        `<div class="lyrics-empty">
          ${icon}
          <h4 style="font-size:15px;color:var(--text-2);font-weight:500">${esc(title)}</h4>
          <p>${esc(desc)}</p>
        </div>`,
        track
      );
      loadLyricsBackdrop(host);
      return;
    }

    host.innerHTML = wrapLyricsStage(
      `<div class="lyrics-scroll" id="lyricsScroll">
        ${lines.map((ln, i) => `<div class="lyric-line" data-index="${i}" data-time="${ln.time_ms}">${esc(ln.text || '♪')}</div>`).join('')}
      </div>`,
      track
    );
    loadLyricsBackdrop(host);
    bindLyricRecenter();
    watchLyricScroll();

    // 点击歌词跳转
    $$('.lyric-line', host).forEach((el) => {
      el.addEventListener('click', () => {
        const t = parseFloat(el.dataset.time) / 1000;
        Player.seek(t);
        // 若未播放，顺带开始播放
        if (!Player.state.playing && Store.get().currentTrack) {
          Player.toggle();
        }
      });
    });

    // 恢复当前高亮
    const idx = Store.get().activeLyricIndex;
    if (idx >= 0) highlightLyric(idx, false);
  }

  /** 触发背景图加载（懒加载 + 淡入）。 */
  function loadLyricsBackdrop(host) {
    const img = host.querySelector('.lyrics-bg-img');
    if (!img) return;
    const src = img.dataset.src;
    if (!src) return;
    img.onload = () => img.classList.add('loaded');
    img.onerror = () => img.remove();
    img.src = src;
    img.removeAttribute('data-src');
  }

  let lyricScrollLock = 0;
  function highlightLyric(index, autoScroll) {
    const scroll = $('#lyricsScroll');
    if (!scroll) return;
    const lines = $$('.lyric-line', scroll);
    if (!lines.length) return;

    lines.forEach((el, i) => {
      el.classList.toggle('active', i === index);
      el.classList.toggle('past', i < index);
    });

    if (autoScroll && index >= 0 && index < lines.length) {
      const el = lines[index];
      // 用户手动滚动后 3 秒内不自动跟随
      const now = Date.now();
      if (now < lyricScrollLock) return;
      const target = el.offsetTop - scroll.clientHeight / 2 + el.clientHeight / 2;
      scroll.scrollTo({ top: Math.max(0, target), behavior: 'smooth' });
      // 自动跟随滚完后隐藏按钮
      if (scroll._recenterCheck) setTimeout(scroll._recenterCheck, 420);
    }
  }

  function bindLyricScrollLock() {
    const scroll = $('#lyricsScroll');
    if (!scroll) return;
    scroll.addEventListener('wheel', () => {
      lyricScrollLock = Date.now() + 3200;
    }, { passive: true });
    scroll.addEventListener('touchmove', () => {
      lyricScrollLock = Date.now() + 3200;
    }, { passive: true });
  }

  // ── 视图切换 ────────────────────────────────────────────
  function switchView(view) {
    feedbackGeneration++;
    clearFeedback();
    if (cancelPlaylist) cancelPlaylist();
    const s = Store.get();
    // 进详情时记住来源，返回能回到用户真正来的那个视图
    if (view === 'detail' && s.view !== 'detail') Store.setQuiet({ detailFrom: s.view });
    Store.set({ view });
    const map = {
      market: els.viewMarket,
      search: els.viewSearch,
      lyrics: els.viewLyrics,
      library: els.viewLibrary,
      detail: els.viewDetail,
    };
    const target = map[view];
    // 回收切走视图的 DOM：display:none 不会释放 <img> 解码后的像素，
    // 五个视图全留着会把几百张封面的解码结果钉在内存里。回切时按需重建。
    Object.keys(map).forEach((key) => {
      const el = map[key];
      if (!el || el === target) return;
      el.classList.remove('active');
      if (el.firstChild) {
        releaseLazyImages(el);
        el.innerHTML = '';
        el.dataset.evicted = '1';
      }
    });
    if (target) {
      target.classList.add('active');
      if (target.dataset.evicted === '1') {
        delete target.dataset.evicted;
        // 搜索 / 我的 / 歌词在下方各有渲染调用，市场页没有，这里补上
        if (view === 'market' && typeof Market !== 'undefined') Market.render();
      }
    }
    // 切视图回到顶部：否则从长列表切到歌词会停在半截
    if (els.content) els.content.scrollTop = 0;

    // 歌词视图要铺满：内容区的 padding / 限宽会把封面背景挤成一块圆角矩形
    document.body.classList.toggle('view-lyrics', view === 'lyrics');
    els.btnLyrics.classList.toggle('active', view === 'lyrics');
    refreshIcon(els.btnLyrics);

    if (els.viewSwitch) {
      // 详情页不属于任何 tab：保持来源 tab 高亮，避免整条空白
      const tabView = view === 'detail' ? Store.get().detailFrom : view;
      $$('button', els.viewSwitch).forEach((b) => b.classList.toggle('active', b.dataset.view === tabView));
    }

    if (view === 'lyrics') {
      renderLyrics();
      setTimeout(bindLyricScrollLock, 0);
      const idx = s.activeLyricIndex;
      if (idx >= 0) highlightLyric(idx, true);
    }
    if (view === 'library' && typeof Library !== 'undefined') Library.render();
    // 搜索视图：切进来必须重绘一次，否则空态（最近搜索/热门）不出现，页面一片空白
    if (view === 'search' && typeof Search !== 'undefined') Search.render();
  }

  // ── 懒加载 ──────────────────────────────────────────────
  // 以前拿到 img[data-src] 就立刻赋 src，等于一次性把整个列表的原图全解码。
  // 现在交给 IntersectionObserver 按可视区域加载，离屏元素不占像素内存。
  // 老内核没有 IO 时退回立即加载。
  let lazyObserver = null;
  function ensureLazyObserver() {
    if (lazyObserver) return lazyObserver;
    if (typeof IntersectionObserver === 'undefined') return null;
    lazyObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const img = entry.target;
        lazyObserver.unobserve(img);
        loadLazyImage(img);
      });
    }, { root: null, rootMargin: '300px 0px' });
    return lazyObserver;
  }

  function loadLazyImage(img) {
    const raw = img.dataset.src;
    if (!raw) return;
    img.removeAttribute('data-src');
    img.onload = () => img.classList.add('loaded');
    img.onerror = () => { img.style.display = 'none'; };
    // 尺寸按元素实际宽度选档：行内封面 38~44px 用 120，卡片 118~148px 用 200
    const width = img.getBoundingClientRect().width || parseInt(img.dataset.size, 10) || 200;
    const px = width <= 60 ? 120 : width <= 160 ? 200 : 300;
    img.src = coverUrl(raw, px);
  }

  /** 登记容器内所有待加载封面。 */
  function observeLazyImages(container) {
    if (!container) return;
    const list = $$('img[data-src]', container);
    if (!list.length) return;
    const observer = ensureLazyObserver();
    if (!observer) {
      list.forEach(loadLazyImage);
      return;
    }
    list.forEach((img) => observer.observe(img));
  }

  /** 容器 DOM 即将被替换前解除观察，避免 observer 持有已丢弃的节点。 */
  function releaseLazyImages(container) {
    if (!container || !lazyObserver) return;
    $$('img[data-src]', container).forEach((img) => lazyObserver.unobserve(img));
  }

  // ── 队列 ────────────────────────────────────────────────
  function toggleQueue() {
    feedbackGeneration++;
    clearFeedback();
    const open = !els.queuePanel.classList.contains('open');
    els.queuePanel.classList.toggle('open', open);
    els.btnQueue.classList.toggle('active', open);
    refreshIcon(els.btnQueue);
    Store.set({ queueOpen: open });
    if (open) renderQueue();
  }

  function renderQueue() {
    const s = Store.get();
    els.queueLocate.disabled = !s.queue[s.queueIndex];
    els.queueClear.disabled = !s.queue.length;
    els.queueCount.textContent = `${s.queue.length} 首`;
    if (!s.queue.length) {
      releaseLazyImages(els.queueList);
      els.queueList.innerHTML = `
        <div class="state-box" style="padding:28px 16px">
          ${ICONS.queue}
          <p>队列是空的，去搜索或市场里挑几首</p>
        </div>`;
      return;
    }
    releaseLazyImages(els.queueList);
    els.queueList.innerHTML = s.queue.map((t, i) => trackRowHTML(t, i, i === s.queueIndex, true)).join('');
    bindTrackRows(els.queueList, s.queue, { fromQueue: true });
  }

  /** 队列切歌只挪高亮类，不重建 100 行 DOM 与封面。 */
  function updateQueueActive() {
    if (!els.queueList) return;
    const s = Store.get();
    els.queueLocate.disabled = !s.queue[s.queueIndex];
    $$('.track-row', els.queueList).forEach((row) => {
      const idx = parseInt(row.dataset.index, 10);
      row.classList.toggle('playing', idx === s.queueIndex);
      row.setAttribute('aria-current', String(idx === s.queueIndex));
    });
  }

  // ── 曲目行 ──────────────────────────────────────────────
  function trackRowHTML(track, index, isCurrent, inQueue) {
    const s = Store.get();
    const liked = s.favorites.has(Store.trackKey(track));
    const unplayable = track.playable === false;
    const dur = track.duration_ms ? Player.fmtTime(track.duration_ms / 1000) : '--:--';
    const providerName = (s.providers.find((p) => p.id === track.provider) || {}).name || track.provider;
    const badge = unplayable
      ? `<span class="track-badge warn" title="${esc(track.reason || '不可播放')}">不可播</span>`
      : `<span class="track-badge">${esc(providerName)}</span>`;

    return `
      <div class="track-row ${isCurrent ? 'playing' : ''} ${unplayable ? 'unplayable' : ''}"
           ${inQueue ? 'aria-current="' + isCurrent + '"' : ''} data-index="${index}" data-key="${esc(Store.trackKey(track))}">
        <div class="track-index">
          <span class="track-index-num">${index + 1}</span>
          <span class="playing-bars"><span></span><span></span><span></span></span>
        </div>
        <div class="track-cover">
          ${track.cover ? `<img data-src="${esc(track.cover)}" alt="">` : ''}
        </div>
        <div class="track-info">
          <div class="track-title">${esc(track.title || '未知曲目')}</div>
          <div class="track-artist">${esc(track.artist_text || '未知艺术家')}${track.album && track.album.name ? ' · ' + esc(track.album.name) : ''}</div>
        </div>
        ${badge}
        <div class="track-duration">${dur}</div>
        <div class="track-actions">
          <button class="icon-btn small ${liked ? 'liked' : ''}" data-action="like" title="${liked ? '取消喜欢' : '喜欢'}" aria-label="${liked ? '取消喜欢' : '喜欢'}">${liked ? ICONS.heart : ICONS.heartOutline}</button>
          <button class="icon-btn small" data-action="add" title="加入歌单" aria-label="加入歌单">${ICONS.plus}</button>
          <button class="icon-btn small" data-action="more" title="更多操作" aria-label="更多操作">${ICONS.more}</button>
          ${inQueue ? `<button class="icon-btn small" data-action="remove" title="从队列移除" aria-label="从队列移除">${ICONS.close}</button>` : ''}
        </div>
      </div>`;
  }

  function bindTrackRows(container, tracks, opts) {
    const options = opts || {};
    // 懒加载封面：交给 IntersectionObserver，只加载可视区域内的
    observeLazyImages(container);

    $$('.track-row', container).forEach((row) => {
      const idx = parseInt(row.dataset.index, 10);
      const track = tracks[idx];
      if (!track) return;

      row.addEventListener('click', (e) => {
        if (e.target.closest('[data-action]')) return;
        if (track.playable === false) {
          toast(track.reason || '该曲目不可播放', 'error');
          return;
        }
        if (options.fromQueue) {
          Player.playAt(idx);
        } else {
          // 从列表点播：把整个列表设为队列，从该曲开始
          Player.setQueue(tracks, idx, true);
        }
      });

      row.addEventListener('contextmenu', (e) => {
        e.preventDefault();
        showTrackContext(e.clientX, e.clientY, track, options);
      });

      $$('[data-action]', row).forEach((btn) => {
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          const action = btn.dataset.action;
          if (action === 'like') {
            toggleFavorite(track);
          } else if (action === 'add') {
            showAddToPlaylistMenu(btn, track);
          } else if (action === 'remove') {
            Player.removeFromQueue(idx);
          } else if (action === 'more') {
            showTrackMoreMenu(btn, track, options);
          }
        });
      });
    });
  }

  /** 只更新曲目行的播放态与喜欢态，不重建 DOM */
  function refreshTrackStates() {
    const s = Store.get();
    const currentKey = s.currentTrack ? Store.trackKey(s.currentTrack) : '';
    $$('.track-row').forEach((row) => {
      const key = row.dataset.key;
      row.classList.toggle('playing', key === currentKey);
      const likeBtn = row.querySelector('[data-action="like"]');
      if (likeBtn) {
        const liked = s.favorites.has(key);
        likeBtn.classList.toggle('liked', liked);
        likeBtn.innerHTML = liked ? ICONS.heart : ICONS.heartOutline;
        refreshIcon(likeBtn);
        likeBtn.title = liked ? '取消喜欢' : '喜欢';
      }
    });
    updateNowPlayingLike();
  }

  // ── 喜欢 ────────────────────────────────────────────────
  async function toggleFavorite(track) {
    const feedback = feedbackScope();
    try {
      const result = await Bridge.callSync('toggle_favorite', JSON.stringify(track));
      const s = Store.get();
      const key = Store.trackKey(track);
      if (result.favorite) s.favorites.add(key);
      else s.favorites.delete(key);
      Store.emit(['favorites']);
      refreshTrackStates();
      feedback(result.favorite ? '已加入我喜欢' : '已取消喜欢');
      // 若当前在歌单视图且看的是「我喜欢的音乐」，刷新列表
      if (s.view === 'library' && s.activePlaylistId === '__favorites__' && typeof Library !== 'undefined') Library.render();
    } catch (e) {
      feedback(e.message || '操作失败', 'error');
    }
  }

  // ── 加入歌单菜单 ────────────────────────────────────────
  function showAddToPlaylistMenu(anchorEl, track) {
    const s = Store.get();
    const rect = anchorEl.getBoundingClientRect();
    const items = s.playlists
      .filter((p) => p.id !== '__favorites__')
      .map((p) => ({ label: p.name, action: () => addToPlaylist(p.id, track) }));
    items.push({ label: '＋ 新建歌单', action: () => createPlaylistAndAdd(track) });

    showContextMenu(rect.left - 80, rect.bottom + 4, items);
  }

  async function addToPlaylist(playlistId, track, feedback = feedbackScope()) {
    try {
      const result = await Bridge.callSync('add_to_playlist', playlistId, JSON.stringify(track));
      if (result.duplicate) feedback('已在该歌单中');
      else if (result.ok) feedback('已加入歌单');
      else feedback('加入失败', 'error');
      if (typeof Library !== 'undefined') await Library.reloadPlaylists();
      if (Store.get().view === 'library' && typeof Library !== 'undefined') Library.render();
    } catch (e) {
      feedback(e.message || '加入失败', 'error');
    }
  }

  async function createPlaylistAndAdd(track) {
    const feedback = feedbackScope();
    const name = await playlistDialog('新建歌单', '我的歌单');
    if (!name) return;
    try {
      const pl = await Bridge.callSync('create_playlist', name);
      if (typeof Library !== 'undefined') await Library.reloadPlaylists();
      if (track) await addToPlaylist(pl.id, track, feedback);
    } catch (e) {
      feedback(e.message || '创建失败', 'error');
    }
  }

  /** 「更多」菜单：把播放/喜欢/加歌单/加队列集中到一处，窄屏也能全操作。 */
  function showTrackMoreMenu(anchorEl, track, opts) {
    const s = Store.get();
    const liked = s.favorites.has(Store.trackKey(track));
    const rect = anchorEl.getBoundingClientRect();
    const items = [
      { label: '立即播放', action: () => Player.setQueue([track], 0, true) },
      { label: '排到下一首', action: () => Player.queueNext(track) },
      { label: '添加到队尾', action: () => Player.enqueue([track]) },
      { label: liked ? '取消喜欢' : '喜欢', action: () => toggleFavorite(track) },
      { label: '加入歌单…', action: () => showAddToPlaylistMenu(anchorEl, track) },
    ];
    // B 站视频可能有多个分 P，提供入口查看
    if (track.provider === 'bilibili') {
      items.push({ sep: true });
      items.push({ label: '查看分 P…', action: () => showPartsPicker(track) });
    }
    if (opts && opts.fromQueue) {
      items.push({ label: '从队列移除', danger: true, action: () => Player.removeFromQueue(parseInt(anchorEl.closest('.track-row').dataset.index, 10)) });
    }
    showContextMenu(rect.left - 120, rect.bottom + 4, items);
  }

  /** 分 P 选择器：列出视频的所有 P，点任一 P 从该 P 开始播放。 */
  async function showPartsPicker(track) {
    const sheet = document.getElementById('shortcutSheet');
    const panel = sheet ? sheet.querySelector('.shortcut-panel') : null;
    if (!sheet || !panel) return;

    panel.innerHTML = `
      <div class="shortcut-head">
        <span>选择分 P</span>
        <button class="icon-btn small" id="closeParts" title="关闭">${ICONS.close}</button>
      </div>
      <div class="shortcut-list" id="partsList">
        <div style="color:var(--text-3);font-size:12px">加载中…</div>
      </div>`;
    sheet.hidden = false;
    const close = () => { sheet.hidden = true; };
    const closeBtn = document.getElementById('closeParts');
    if (closeBtn) closeBtn.addEventListener('click', close);

    let res;
    try {
      res = await Bridge.call('get_video_parts', track.provider, track.id);
    } catch (e) {
      const list = document.getElementById('partsList');
      if (list) list.innerHTML = `<div style="color:var(--danger);font-size:12px">${esc(e.message)}</div>`;
      return;
    }

    const list = document.getElementById('partsList');
    if (!list) return;
    if (!res || res.status !== 'ok' || !res.data || !res.data.length) {
      list.innerHTML = `<div style="color:var(--text-3);font-size:12px">${esc((res && res.message) || '该视频没有分 P')}</div>`;
      return;
    }

    const parts = res.data;
    list.innerHTML = parts.map((p, i) => `
      <div class="part-item" data-idx="${i}">
        <span class="part-no">P${p.page || i + 1}</span>
        <span class="part-title">${esc(p.title)}</span>
        <span class="part-dur">${Player.fmtTime((p.duration_ms || 0) / 1000)}</span>
      </div>`).join('');

    $$('.part-item', list).forEach((el) => {
      el.addEventListener('click', () => {
        const part = parts[parseInt(el.dataset.idx, 10)];
        if (!part) return;
        close();
        // 用 bvid:cid 形式作为曲目 id，播放器会取对应分 P 的音频流
        const partTrack = Object.assign({}, track, {
          id: `${track.id}:${part.cid}`,
          title: part.title || track.title,
          duration_ms: part.duration_ms || track.duration_ms,
        });
        Player.setQueue([partTrack], 0, true);
        UI.toast(`播放 P${part.page || ''}：${part.title || ''}`);
      });
    });
  }

  // ── 右键菜单 ────────────────────────────────────────────
  function showTrackContext(x, y, track, opts) {
    const s = Store.get();
    const liked = s.favorites.has(Store.trackKey(track));
    const items = [
      { label: '立即播放', action: () => Player.setQueue([track], 0, true) },
      { label: '排到下一首', action: () => Player.queueNext(track) },
      { label: '添加到队尾', action: () => Player.enqueue([track]) },
      { label: liked ? '取消喜欢' : '喜欢', action: () => toggleFavorite(track) },
      { sep: true },
      { label: '加入歌单…', action: () => showAddToPlaylistMenu(els.contextMenu, track) },
    ];
    if (opts && opts.fromQueue) {
      items.push({ label: '从队列移除', action: () => Player.removeFromQueue(parseInt(els.contextMenu.dataset.index, 10)), danger: true });
    }
    if (track.cover) {
      items.push({ sep: true });
      items.push({ label: '查看封面', action: () => window.open(track.cover, '_blank') });
    }
    showContextMenu(x, y, items);
  }

  function showContextMenu(x, y, items) {
    const menu = els.contextMenu;
    menu.innerHTML = items.map((it, i) => {
      if (it.sep) return '<div class="context-sep"></div>';
      return `<div class="context-item ${it.danger ? 'danger' : ''}" data-idx="${i}">${esc(it.label)}</div>`;
    }).join('');
    menu.classList.add('open');
    // 边界修正
    const rect = menu.getBoundingClientRect();
    const maxX = window.innerWidth - rect.width - 8;
    const maxY = window.innerHeight - rect.height - 8;
    menu.style.left = `${Math.max(4, Math.min(x, maxX))}px`;
    menu.style.top = `${Math.max(4, Math.min(y, maxY))}px`;

    $$('.context-item', menu).forEach((el) => {
      el.addEventListener('click', (e) => {
        // 必须掐断冒泡：document 上有个「点任意处关菜单」的监听，
        // 菜单项打开二级菜单（如「加入歌单…」）后，事件继续冒泡到
        // document 会把刚打开的子菜单立刻关掉 —— 表现就是点了没反应。
        e.stopPropagation();
        const idx = parseInt(el.dataset.idx, 10);
        hideContextMenu();
        const item = items[idx];
        if (item && item.action) item.action();
      });
    });
  }

  function hideContextMenu() {
    els.contextMenu.classList.remove('open');
  }

  // ── Toast ───────────────────────────────────────────────
  let feedbackTimer = 0;
  let cancelPlaylist = null;

  let feedbackGeneration = 0;

  // 异步回调只更新原来那一页，避免操作结果落到新打开的队列或标签。
  function feedbackScope() {
    const generation = feedbackGeneration;
    return (message, type) => {
      if (generation === feedbackGeneration) toast(message, type);
    };
  }

  function clearFeedback() {
    clearTimeout(feedbackTimer);
    els.toastHost.textContent = '';
    els.queueFeedback.textContent = '';
  }

  function toast(msg, type) {
    if (document.hidden || cancelPlaylist) return;
    clearFeedback();
    const host = els.queuePanel.classList.contains('open') ? els.queueFeedback : els.toastHost;
    const label = document.createElement('div');
    label.className = type === 'error' ? 'toast error' : 'toast';
    label.textContent = String(msg || '');
    host.appendChild(label);
    feedbackTimer = setTimeout(clearFeedback, 2600);
  }

  // 表单使用插件自身的网页区域，取消或切页不执行任何写入。
  function playlistDialog(title, initial) {
    if (cancelPlaylist) cancelPlaylist();
    clearFeedback();
    hideContextMenu();
    const previous = document.activeElement;
    const deleting = initial === undefined;
    const layer = document.createElement('div');
    layer.className = 'playlist-layer';
    layer.innerHTML = `
      <form class="playlist-form" role="dialog" aria-modal="true" aria-labelledby="playlist-title">
        <h3 id="playlist-title"></h3>
        ${deleting ? '<p>只删除歌单，保留其中的曲目。</p>' : '<input aria-label="歌单名称" placeholder="歌单名称">'}
        <div><button type="button">取消</button>
          <button type="submit" class="${deleting ? 'danger' : 'save'}">${deleting ? '确认删除' : '保存'}</button>
        </div>
      </form>`;
    layer.querySelector('h3').textContent = title;
    const field = layer.querySelector('input');
    const cancel = layer.querySelector('button[type="button"]');
    const submit = layer.querySelector('button[type="submit"]');
    return new Promise((resolve) => {
      function finish(result) {
        if (!layer.parentNode) return;
        layer.remove();
        cancelPlaylist = null;
        if (!document.hidden && previous && previous.isConnected && previous.focus) previous.focus();
        resolve(result);
      }
      cancelPlaylist = () => finish(null);
      cancel.onclick = cancelPlaylist;
      layer.addEventListener('keydown', (event) => {
        if (event.isComposing) return;
        if (event.key === 'Escape') {
          event.preventDefault();
          cancelPlaylist();
        } else if (event.key === 'Tab') {
          const controls = [field, cancel, submit].filter((el) => el && !el.disabled);
          const next = controls.indexOf(document.activeElement) + (event.shiftKey ? -1 : 1);
          event.preventDefault();
          controls[(next + controls.length) % controls.length].focus();
        }
      });
      layer.querySelector('form').onsubmit = (event) => {
        event.preventDefault();
        if (!field || field.value.trim()) finish(field ? field.value.trim() : true);
      };
      els.app.appendChild(layer);
      if (field) {
        field.value = initial || '';
        field.oninput = () => { submit.disabled = !field.value.trim(); };
        field.oninput();
        field.focus();
        field.select();
      } else {
        cancel.focus();
      }
    });
  }

  // ── 工具 ────────────────────────────────────────────────
  function esc(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function skeletonRows(n) {
    return Array.from({ length: n }).map(() => `
      <div class="skeleton-row">
        <div class="skeleton skeleton-cover"></div>
        <div class="skeleton-lines">
          <div class="skeleton skeleton-line w60"></div>
          <div class="skeleton skeleton-line w35"></div>
        </div>
      </div>`).join('');
  }

  function stateBox(icon, title, desc, actionLabel, actionFn) {
    const box = document.createElement('div');
    box.className = 'state-box';
    box.innerHTML = `${icon}<h4>${esc(title)}</h4><p>${esc(desc || '')}</p>`;
    if (actionLabel && actionFn) {
      const btn = document.createElement('button');
      btn.className = 'btn';
      btn.textContent = actionLabel;
      btn.addEventListener('click', actionFn);
      box.appendChild(btn);
    }
    return box;
  }

  // ── 导出 ────────────────────────────────────────────────
  return {
    init, ICONS, $, $$, esc, toast, playlistDialog, feedbackScope, skeletonRows, stateBox,
    switchView, renderNowPlaying, renderQueue, updateQueueActive, renderLyrics,
    highlightLyric, updateProgress, updateVolume, setPlaying, updateMode,
    bindTrackRows, trackRowHTML, refreshTrackStates,
    observeLazyImages, releaseLazyImages, loadLazyImage, coverUrl,
    toggleFavorite, addToPlaylist, createPlaylistAndAdd,
    showAddToPlaylistMenu, showContextMenu, hideContextMenu, showTrackMoreMenu, showPartsPicker,
    bindLyricScrollLock, showPlayerError, renderSearchDropdown, syncPlayerLayout,
    get els() { return els; },
  };
})();
