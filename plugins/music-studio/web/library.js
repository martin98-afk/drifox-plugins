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

    // 默认选中第一个歌单
    if (!s.activePlaylistId && s.playlists.length) {
      Store.setQuiet({ activePlaylistId: s.playlists[0].id });
    }
    const activeId = Store.get().activePlaylistId;
    const active = s.playlists.find((p) => p.id === activeId) || s.playlists[0] || null;

    const sidebar = s.playlists.map((p) => `
      <div class="playlist-item ${active && p.id === active.id ? 'active' : ''}" data-pl-id="${esc(p.id)}">
        <span class="playlist-item-name">${esc(p.name)}</span>
        <span class="playlist-item-count">${p.track_count || 0}</span>
        ${p.builtin ? '' : `<button class="icon-btn small playlist-item-menu" data-pl-menu="${esc(p.id)}" title="更多">⋯</button>`}
      </div>`).join('');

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
          ${sidebar}
        </div>
        <div class="playlist-detail">${detail}</div>
      </div>`;

    bind();
  }

  function bind() {
    const host = $('#viewLibrary');
    const s = Store.get();

    // 封面懒加载
    $$('img[data-src]', host).forEach((img) => {
      img.onload = () => img.classList.add('loaded');
      img.onerror = () => { img.style.display = 'none'; };
      img.src = img.dataset.src;
      img.removeAttribute('data-src');
    });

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
    const name = prompt('新歌单名称', '我的歌单');
    if (!name) return;
    try {
      await Bridge.callSync('create_playlist', name);
      const list = await reloadPlaylists();
      const created = (list || []).find((p) => p.name === name);
      if (created) Store.set({ activePlaylistId: created.id });
      render();
      toast('歌单已创建');
    } catch (e) {
      toast(e.message || '创建失败', 'error');
    }
  }

  async function renamePlaylist(pl) {
    const name = prompt('重命名歌单', pl.name);
    if (!name || name === pl.name) return;
    try {
      await Bridge.callSync('rename_playlist', pl.id, name);
      await reloadPlaylists();
      render();
      toast('已重命名');
    } catch (e) {
      toast(e.message || '重命名失败', 'error');
    }
  }

  async function deletePlaylist(pl) {
    if (!confirm(`删除歌单「${pl.name}」？歌单内曲目不会被删除。`)) return;
    try {
      await Bridge.callSync('delete_playlist', pl.id);
      const list = await reloadPlaylists();
      Store.set({ activePlaylistId: (list && list[0] && list[0].id) || '' });
      render();
      toast('歌单已删除');
    } catch (e) {
      toast(e.message || '删除失败', 'error');
    }
  }

  async function removeFromPlaylist(playlistId, track) {
    try {
      await Bridge.callSync('remove_from_playlist', playlistId, JSON.stringify(track));
      await reloadPlaylists();
      render();
      toast('已移除');
    } catch (e) {
      toast(e.message || '移除失败', 'error');
    }
  }

  return { render, reloadPlaylists, createPlaylist };
})();
