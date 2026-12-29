/* ═══════════════════════════════════════════════════════════════
   我的音乐视图：本地歌单 + 我喜欢的音乐
   ═══════════════════════════════════════════════════════════════ */

const Library = (() => {
  const { $, $$, esc, toast, ICONS } = UI;

  async function reloadPlaylists() {
    try {
      const list = await Bridge.callSync('get_playlists_local');
      Store.set({ playlists: list || [] });
      return list;
    } catch (e) {
      console.warn('[library] reload playlists failed', e);
      return [];
    }
  }

  function render() {
    const s = Store.get();
    const host = $('#viewLibrary');
    if (!accountLoaded) {
      accountLoaded = true;
      loadAccount().then(() => render()).catch(() => {});
    }

    // 默认选中第一个歌单
    if (!s.activePlaylistId && s.playlists.length) {
      Store.setQuiet({ activePlaylistId: s.playlists[0].id });
    }
    const activeId = Store.get().activePlaylistId;
    const active = s.playlists.find((p) => p.id === activeId) || s.playlists[0] || null;

    const sidebarItems = s.playlists.map((p) => `
      <div class="playlist-item ${active && p.id === active.id ? 'active' : ''}" data-pl-id="${esc(p.id)}">
        <span class="playlist-item-name">${esc(p.name)}</span>
        <span class="playlist-item-count">${p.track_count || 0}</span>
        ${p.builtin ? '' : `<button class="icon-btn small playlist-item-menu" data-pl-menu="${esc(p.id)}" title="更多">⋯</button>`}
      </div>`).join('');
    const sidebar = `<div class="pl-scroll">${sidebarItems}</div>`;

    let detail = '';
    if (!active) {
      detail = `<div class="state-box">${ICONS.library}<h4>还没有歌单</h4><p>点右上角新建一个</p></div>`;
    } else {
      const tracks = active.tracks || [];
      detail = `
        <div class="playlist-hero">
          <div class="playlist-hero-cover">
            ${active.cover ? `<img data-src="${esc(active.cover)}" alt="">` : ''}
            <div class="cover-fallback">${active.builtin ? ICONS.heart : ICONS.library}</div>
          </div>
          <div class="playlist-hero-info">
            <h2>${esc(active.name)}</h2>
            <p>${tracks.length} 首${active.builtin ? ' · 你点过喜欢的歌都会在这里' : ''}</p>
            <div class="hero-actions">
              ${tracks.length ? `<button class="btn-primary" id="playAllLib">${ICONS.play}<span>播放全部</span></button>` : ''}
              ${active.builtin ? '' : `<button class="btn-ghost" id="plMoreBtn" title="歌单操作">${ICONS.more}</button>`}
            </div>
          </div>
        </div>
        <div class="track-list" id="libTrackList">
          ${tracks.length
            ? tracks.map((t, i) => UI.trackRowHTML(t, i, false, false)).join('')
            : `<div class="state-box">${ICONS.music}<h4>${active.builtin ? '还没有喜欢的歌' : '歌单是空的'}</h4><p>${active.builtin ? '在列表里点小心心收藏' : '从搜索结果或队列里加入'}</p></div>`}
        </div>`;
    }

    host.innerHTML = `
      <div class="playlist-layout">
        <div class="playlist-sidebar">
          <div class="playlist-sidebar-head">
            <h3>我的音乐</h3>
            <button class="icon-btn small" id="newPlaylistBtn" title="新建歌单">${ICONS.plus}</button>
          </div>
          ${accountHTML()}
          <div class="pl-group-title">本地歌单</div>
          ${sidebar}
        </div>
        <div class="playlist-detail">${detail}</div>
      </div>`;

    bind();
  }

  // ── 网易云账号 ────────────────────────────────────────
  let account = { logged_in: false, nickname: '', uid: '' };
  let accountPlaylists = [];
  let loginPending = false;
  let accountLoading = false;
  let accountLoaded = false;
  let plExpanded = false;
  let plFilter = '';

  async function loadAccount() {
    try {
      const res = await Bridge.callSync('netease_status');
      account = res || account;
    } catch (e) {
      account = { logged_in: false, nickname: '', uid: '' };
    }
    if (account.logged_in) {
      await loadAccountPlaylists();
    }
  }

  async function loadAccountPlaylists() {
    const owner = account;
    accountLoading = true;
    try {
      const res = await Bridge.call('netease_account_playlists');
      if (owner !== account) return;
      if (res && res.status === 'ok') accountPlaylists = res.data || [];
      else accountPlaylists = [];
    } catch (e) {
      if (owner === account) accountPlaylists = [];
    } finally {
      if (owner === account) accountLoading = false;
    }
  }

  function accountHTML() {
    if (!account.logged_in) {
      return `<div class="account-login">
        <button class="account-entry" id="neteaseLoginBtn" title="在播放器内打开网易云登录页" ${loginPending ? 'disabled' : ''}>
          ${ICONS.music}<span>${loginPending ? '正在等待登录结果…' : '登录网易云'}</span>
        </button>
      </div>`;
    }
    const total = accountPlaylists.length;
    const kw = (plFilter || '').trim().toLowerCase();
    const matched = kw
      ? accountPlaylists.filter((p) => String(p.name || '').toLowerCase().includes(kw))
      : accountPlaylists;
    const rows = matched.map((p) => `
      <div class="account-pl" data-acc-pl="${esc(p.id)}" title="${esc(p.name)}">
        <span class="account-pl-name">${esc(p.name)}</span>
        <span class="account-pl-count">${p.track_count || 0}</span>
      </div>`).join('');

    // 默认折叠：87 个歌单展开会把整个侧栏吃掉，本地歌单被挤到看不见。
    // 折叠后只留标题行，需要时再展开并按名字过滤。
    return `<div class="account-box">
      <div class="account-head">
        <span class="account-name" title="${esc(account.nickname || account.uid)}">${esc(account.nickname || '已登录')}</span>
        <button class="account-logout" id="neteaseLogoutBtn" title="退出登录">退出</button>
      </div>
      <button class="account-liked" id="neteaseLikedBtn">${ICONS.heart}<span>我喜欢的音乐</span></button>
      <button class="pl-group-toggle" id="cloudPlToggle" aria-expanded="${plExpanded ? 'true' : 'false'}">
        <span class="pl-caret ${plExpanded ? 'open' : ''}">›</span>
        <span>云音乐歌单</span>
        <span class="pl-group-count">${accountLoading ? '读取中' : total}</span>
      </button>
      ${plExpanded ? `
        ${total > 8 ? `<input class="pl-filter" id="plFilter" type="text" placeholder="筛选歌单…" value="${esc(plFilter)}">` : ''}
        <div class="account-pl-list">
          ${rows || '<div class="account-section">没有匹配的歌单</div>'}
        </div>` : ''}
    </div>`;
  }

  /**
   * 网页登录：在当前播放器内嵌入网易云登录页，
   * 用户在里面登录，成功后宿主自动读 Cookie 并落盘。
   * 扫码接口在部分账号上返回 8821「需要行为验证码验证」，
   * 网页登录走完整浏览器环境，能过掉这类风控。
   */
  async function startWebLogin() {
    if (loginPending) return;
    loginPending = true;
    render();
    try {
      const res = await Bridge.call('netease_login_window');
      account = { logged_in: true, uid: res.uid, nickname: res.nickname };
      UI.toast(`已登录：${res.nickname || res.uid || '网易云'}`);
      const loading = loadAccountPlaylists();
      render();
      await loading;
    } catch (e) {
      if (e.message !== '已取消') UI.toast(e.message || '登录失败', 'error');
    } finally {
      loginPending = false;
      render();
    }
  }

  /** 打开账号里的某个云歌单。 */
  async function openAccountPlaylist(pl) {
    UI.switchView('detail');
    const host = $('#viewDetail');
    Store.setQuiet({ detailFrom: 'library' });
    host.innerHTML = `<div class="detail-top"><button class="detail-back" id="backAccPl">${ICONS.back}<span>返回</span></button></div>
      <div class="section-head"><div class="section-title">${esc(pl.name)}</div></div>
      <div class="track-list">${UI.skeletonRows(6)}</div>`;
    $('#backAccPl').addEventListener('click', () => { UI.switchView('library'); render(); });
    try {
      const res = await Bridge.call('get_playlist_tracks', 'netease', pl.id);
      if (!res || res.status !== 'ok' || !res.data) {
        host.innerHTML = '';
        host.appendChild(UI.stateBox(ICONS.error, '歌单加载失败', (res && res.message) || '未知错误', '返回', () => { UI.switchView('library'); render(); }));
        return;
      }
      const tracks = res.data.tracks || [];
      host.innerHTML = `<div class="detail-top"><button class="detail-back" id="backAccPl2">${ICONS.back}<span>返回</span></button></div>
        <div class="section-head"><div class="section-title">${esc(res.data.name || pl.name)}</div><div class="section-sub">${tracks.length} 首</div></div>
        <div class="detail-actions" id="accPlActions"></div>
        <div class="track-list">${tracks.length ? tracks.map((t, i) => UI.trackRowHTML(t, i, false, false)).join('') : '<div class="state-box"><p>歌单为空</p></div>'}</div>`;
      $('#backAccPl2').addEventListener('click', () => { UI.switchView('library'); render(); });
      UI.bindTrackRows(host.querySelector('.track-list'), tracks, {});
    } catch (e) {
      host.innerHTML = '';
      host.appendChild(UI.stateBox(ICONS.error, '歌单加载失败', e.message, '返回', () => { UI.switchView('library'); render(); }));
    }
  }

  /** 我的喜欢：直接从账号拉，播放全部即可。 */
  async function openAccountLiked() {
    UI.switchView('detail');
    Store.setQuiet({ detailFrom: 'library' });
    const host = $('#viewDetail');
    host.innerHTML = `<div class="detail-top"><button class="detail-back" id="backLiked">${ICONS.back}<span>返回</span></button></div>
      <div class="section-head"><div class="section-title">我喜欢的音乐</div></div>
      <div class="track-list">${UI.skeletonRows(8)}</div>`;
    $('#backLiked').addEventListener('click', () => { UI.switchView('library'); render(); });
    try {
      const res = await Bridge.call('netease_account_liked');
      if (!res || res.status !== 'ok' || !res.data) {
        host.innerHTML = '';
        host.appendChild(UI.stateBox(ICONS.empty, '读取失败', (res && res.message) || '未知错误', '返回', () => { UI.switchView('library'); render(); }));
        return;
      }
      const tracks = res.data || [];
      host.innerHTML = `<div class="detail-top"><button class="detail-back" id="backLiked2">${ICONS.back}<span>返回</span></button></div>
        <div class="section-head"><div class="section-title">我喜欢的音乐</div><div class="section-sub">${tracks.length} 首 · 来自网易云账号</div></div>
        <div class="detail-actions"><button class="btn-primary" id="playLiked">${ICONS.play}<span>播放全部</span></button>
        <button class="btn-ghost" id="saveLiked">${ICONS.plus}<span>存为本地歌单</span></button></div>
        <div class="track-list">${tracks.length ? tracks.map((t, i) => UI.trackRowHTML(t, i, false, false)).join('') : '<div class="state-box"><p>还没有喜欢的音乐</p></div>'}</div>`;
      $('#backLiked2').addEventListener('click', () => { UI.switchView('library'); render(); });
      $('#playLiked').addEventListener('click', () => {
        if (!tracks.length) return;
        Player.setQueue(tracks, 0, true);
        toast('开始播放我喜欢的音乐');
      });
      $('#saveLiked').addEventListener('click', async () => {
        const r = await Bridge.callSync('save_as_playlist', '我喜欢的音乐（网易云）', JSON.stringify(tracks), 'netease:liked');
        if (r && r.ok) {
          await reloadPlaylists();
          toast(`已存为本地歌单「${r.name}」`);
        } else {
          toast((r && r.error) || '保存失败', 'error');
        }
      });
      UI.bindTrackRows(host.querySelector('.track-list'), tracks, {});
    } catch (e) {
      host.innerHTML = '';
      host.appendChild(UI.stateBox(ICONS.error, '读取失败', e.message, '返回', () => { UI.switchView('library'); render(); }));
    }
  }

  function bind() {
    const host = $('#viewLibrary');
    const s = Store.get();

    // 封面懒加载：交给 UI 的 IntersectionObserver（可视区外不解码）
    UI.observeLazyImages(host);

    // 歌单切换
    $$('[data-pl-id]', host).forEach((item) => {
      item.addEventListener('click', (e) => {
        if (e.target.closest('[data-pl-menu]')) return;
        Store.set({ activePlaylistId: item.dataset.plId });
        render();
      });
    });

    // 歌单菜单
    $$('[data-pl-menu]', host).forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const id = btn.dataset.plMenu;
        const pl = s.playlists.find((p) => p.id === id);
        if (!pl) return;
        const rect = btn.getBoundingClientRect();
        UI.showContextMenu(rect.left - 120, rect.bottom + 4, [
          { label: '重命名', action: () => renamePlaylist(pl) },
          { sep: true },
          { label: '删除歌单', danger: true, action: () => deletePlaylist(pl) },
        ]);
      });
    });

    // 新建
    const newBtn = $('#newPlaylistBtn');
    if (newBtn) newBtn.addEventListener('click', createPlaylist);

    // 网易云账号
    const loginBtn = $('#neteaseLoginBtn');
    if (loginBtn) loginBtn.addEventListener('click', startWebLogin);
    const logoutBtn = $('#neteaseLogoutBtn');
    if (logoutBtn) {
      logoutBtn.addEventListener('click', async () => {
        await Bridge.callSync('netease_logout');
        account = { logged_in: false, nickname: '', uid: '' };
        accountPlaylists = [];
        accountLoading = false;
        toast('已退出网易云');
        render();
      });
    }
    const likedBtn = $('#neteaseLikedBtn');
    if (likedBtn) likedBtn.addEventListener('click', openAccountLiked);
    const cloudToggle = $('#cloudPlToggle');
    if (cloudToggle) {
      cloudToggle.addEventListener('click', () => {
        plExpanded = !plExpanded;
        render();
      });
    }
    const filterInput = $('#plFilter');
    if (filterInput) {
      filterInput.addEventListener('input', () => {
        plFilter = filterInput.value;
        // 只重画列表，避免输入时丢焦点
        const box = document.querySelector('.account-pl-list');
        if (!box) return;
        const kw = plFilter.trim().toLowerCase();
        const matched = kw
          ? accountPlaylists.filter((p) => String(p.name || '').toLowerCase().includes(kw))
          : accountPlaylists;
        box.innerHTML = matched.length
          ? matched.map((p) => `<div class="account-pl" data-acc-pl="${esc(p.id)}" title="${esc(p.name)}">
              <span class="account-pl-name">${esc(p.name)}</span>
              <span class="account-pl-count">${p.track_count || 0}</span>
            </div>`).join('')
          : '<div class="account-section">没有匹配的歌单</div>';
        $$('[data-acc-pl]', box).forEach((el) => {
          el.addEventListener('click', () => {
            const pl = accountPlaylists.find((p) => String(p.id) === el.dataset.accPl);
            if (pl) openAccountPlaylist(pl);
          });
        });
      });
    }
    $$('[data-acc-pl]', host).forEach((el) => {
      el.addEventListener('click', () => {
        const pl = accountPlaylists.find((p) => String(p.id) === el.dataset.accPl);
        if (pl) openAccountPlaylist(pl);
      });
    });

    // 播放全部
    const playAll = $('#playAllLib');
    if (playAll) {
      playAll.addEventListener('click', () => {
        const active = s.playlists.find((p) => p.id === s.activePlaylistId);
        if (!active || !active.tracks || !active.tracks.length) return;
        Player.setQueue(active.tracks, 0, true);
        toast(`开始播放「${active.name}」`);
      });
    }

    // 歌单操作收进「更多」菜单
    const moreBtn = $('#plMoreBtn');
    if (moreBtn) {
      moreBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const active = s.playlists.find((p) => p.id === s.activePlaylistId);
        if (!active) return;
        const rect = moreBtn.getBoundingClientRect();
        UI.showContextMenu(rect.left - 120, rect.bottom + 4, [
          { label: '重命名歌单', action: () => renamePlaylist(active) },
          { sep: true },
          { label: '删除歌单', danger: true, action: () => deletePlaylist(active) },
        ]);
      });
    }

    // 曲目行：本地歌单里的曲目支持移除
    const list = $('#libTrackList');
    if (list) {
      const active = s.playlists.find((p) => p.id === s.activePlaylistId);
      const tracks = (active && active.tracks) || [];
      UI.bindTrackRows(list, tracks, {});
      // 追加「移除」按钮
      $$('.track-row', list).forEach((row) => {
        const idx = parseInt(row.dataset.index, 10);
        const actions = row.querySelector('.track-actions');
        if (!actions || !active) return;
        const btn = document.createElement('button');
        btn.className = 'icon-btn small';
        btn.title = '从歌单移除';
        btn.innerHTML = ICONS.close;
        btn.addEventListener('click', async (e) => {
          e.stopPropagation();
          await removeFromPlaylist(active.id, tracks[idx]);
        });
        actions.appendChild(btn);
      });
    }
  }

  async function createPlaylist() {
    const feedback = UI.feedbackScope();
    const name = await UI.playlistDialog('新建歌单', '我的歌单');
    if (!name) return;
    try {
      await Bridge.callSync('create_playlist', name);
      const list = await reloadPlaylists();
      const created = (list || []).find((p) => p.name === name);
      if (created) Store.set({ activePlaylistId: created.id });
      render();
      feedback('歌单已创建');
    } catch (e) {
      feedback(e.message || '创建失败', 'error');
    }
  }

  async function renamePlaylist(pl) {
    const feedback = UI.feedbackScope();
    const name = await UI.playlistDialog('重命名歌单', pl.name);
    if (!name || name === pl.name) return;
    try {
      await Bridge.callSync('rename_playlist', pl.id, name);
      await reloadPlaylists();
      render();
      feedback('已重命名');
    } catch (e) {
      feedback(e.message || '重命名失败', 'error');
    }
  }

  async function deletePlaylist(pl) {
    const feedback = UI.feedbackScope();
    if (!await UI.playlistDialog(`删除歌单「${pl.name}」？`)) return;
    try {
      await Bridge.callSync('delete_playlist', pl.id);
      const list = await reloadPlaylists();
      Store.set({ activePlaylistId: (list && list[0] && list[0].id) || '' });
      render();
      feedback('歌单已删除');
    } catch (e) {
      feedback(e.message || '删除失败', 'error');
    }
  }

  async function removeFromPlaylist(playlistId, track) {
    const feedback = UI.feedbackScope();
    try {
      await Bridge.callSync('remove_from_playlist', playlistId, JSON.stringify(track));
      await reloadPlaylists();
      render();
      feedback('已移除');
    } catch (e) {
      feedback(e.message || '移除失败', 'error');
    }
  }

  return { render, reloadPlaylists, createPlaylist, loadAccount };
})();
