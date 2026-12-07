/* ═══════════════════════════════════════════════════════════════
   音乐市场视图：热门榜单 / 推荐歌单 / 热门播客
   ═══════════════════════════════════════════════════════════════ */

const Market = (() => {
  const { $, $$, esc, toast, ICONS } = UI;

  let loadedKey = '';   // "provider" — 避免重复拉取

  async function load(force) {
    const s = Store.get();
    const provider = s.provider;
    if (!force && loadedKey === provider && (s.charts.length || s.marketPlaylists.length || s.podcasts.length)) {
      return;
    }
    loadedKey = provider;
    Store.set({ marketLoading: true, marketError: '', charts: [], marketPlaylists: [], podcasts: [] });
    render();

    // 首屏只等待榜单与歌单。播客需要多个关键词请求，延后加载不阻塞播放器可用。
    let pending = 2;
    let anyOk = false;
    let anyEmpty = false;
    let firstError = '';
    let firstEmptyMsg = '';

    const finish = () => {
      pending -= 1;
      if (pending > 0) return;
      // 判定顺序很重要：只要有任一接口成功，就不算失败。
      // 全部 empty（如 Meting 不提供榜单/歌单/播客）是「该音源没有市场数据」，
      // 属于正常状态，不能报「加载失败」——否则切到 Meting 就一片红。
      let error = '';
      if (!anyOk && !anyEmpty) {
        error = firstError || '市场数据加载失败';
      }
      Store.set({
        marketLoading: false,
        marketError: error,
        marketNotice: anyEmpty && !anyOk ? firstEmptyMsg : '',
      });
      render();
    };

    const handle = (kind, res) => {
      if (res && res.status === 'ok') {
        anyOk = true;
        const data = res.data || [];
        if (kind === 'charts') Store.setQuiet({ charts: data });
        if (kind === 'playlists') Store.setQuiet({ marketPlaylists: data });
        if (kind === 'podcasts') Store.setQuiet({ podcasts: data });
        if (Store.get().marketLoading) Store.setQuiet({ marketLoading: false });
        render();
      } else if (res && res.status === 'empty') {
        anyEmpty = true;
        if (!firstEmptyMsg) firstEmptyMsg = res.message || '该音源没有市场数据';
      } else if (res && res.status === 'error') {
        if (!firstError) firstError = res.message || '';
      }
      finish();
    };

    Bridge.call('get_charts', provider)
      .catch((e) => ({ status: 'error', message: e.message }))
      .then((r) => handle('charts', r));

    Bridge.call('get_playlists', provider, '')
      .catch((e) => ({ status: 'error', message: e.message }))
      .then((r) => handle('playlists', r));

    // 播客是次要内容，延后请求并复用当前页面，避免打开插件时卡在骨架屏。
    setTimeout(() => {
      if (Store.get().provider !== provider) return;
      Bridge.call('get_podcasts', provider)
        .catch((e) => ({ status: 'error', message: e.message }))
        .then((r) => {
          if (Store.get().provider !== provider) return;
          if (r && r.status === 'ok') Store.setQuiet({ podcasts: r.data || [] });
          render();
        });
    }, 900);
  }

  function render() {
    const host = $('#viewMarket');
    const s = Store.get();

    if (s.marketLoading) {
      host.innerHTML = `
        <div class="section-head"><div class="section-title">热门榜单</div></div>
        <div class="rail">${Array.from({ length: 3 }).map(() => `
          <div class="rail-item card card-sm">
            <div class="skeleton" style="width:100%;padding-bottom:100%"></div>
            <div class="card-body">
              <div class="skeleton skeleton-line w60"></div>
              <div class="skeleton skeleton-line w35"></div>
            </div>
          </div>`).join('')}</div>
        <div class="section-head"><div class="section-title">推荐歌单</div></div>
        <div class="grid-cards">${Array.from({ length: 6 }).map(() => `
          <div class="card">
            <div class="skeleton" style="width:100%;padding-bottom:100%"></div>
            <div class="card-body">
              <div class="skeleton skeleton-line w60"></div>
              <div class="skeleton skeleton-line w35"></div>
            </div>
          </div>`).join('')}</div>`;
      return;
    }

    if (s.marketError) {
      host.innerHTML = '';
      host.appendChild(UI.stateBox(ICONS.error, '市场加载失败', s.marketError, '重试', () => load(true)));
      return;
    }

    const parts = [];
    parts.push(`<section class="market-hero">
      <div class="market-hero-copy">
        <span class="eyebrow">MUSIC SPACE</span>
        <h1>今天想听什么？</h1>
        <p>搜索歌曲、专辑或歌单，播放会自动加入队列。</p>
        <div class="hero-actions">
          <button class="btn-primary" id="heroSearchBtn">开始搜索</button>
          <button class="btn-ghost hero-ghost" id="heroLibraryBtn">打开我的音乐</button>
        </div>
      </div>
      <div class="market-hero-orbit" aria-hidden="true"><span></span><span></span><span></span></div>
    </section>`);

    // 榜单
    if (s.charts.length) {
      parts.push(`<div class="section-head">
        <div class="section-title">热门榜单</div>
        <div class="section-sub">${esc(providerName(s.provider))}</div>
      </div>`);
      parts.push(`<div class="rail">${s.charts.map((c, i) => chartCardHTML(c, i)).join('')}</div>`);
    }

    // 从榜单曲目提取专辑，给发现页一个稳定的专辑入口。
    const albums = [];
    const albumKeys = new Set();
    (s.charts || []).forEach((chart) => (chart.tracks || []).forEach((track) => {
      const album = track.album;
      if (!album || !album.name) return;
      const key = `${track.provider}:${album.id || album.name}`;
      if (albumKeys.has(key)) return;
      albumKeys.add(key);
      albums.push({
        id: album.id || album.name, provider: track.provider, name: album.name, cover: album.cover || track.cover,
        artist: track.artist_text || '', tracks: [track],
      });
    }));
    if (albums.length) {
      parts.push(`<div class="section-head"><div class="section-title">专辑精选</div><div class="section-sub">从当前榜单整理</div></div>`);
      parts.push(`<div class="album-rail">${albums.slice(0, 8).map(albumCardHTML).join('')}</div>`);
    }

    // 推荐歌单
    if (s.marketPlaylists.length) {
      parts.push(`<div class="section-head">
        <div class="section-title">推荐歌单</div>
        <div class="section-sub">${s.marketPlaylists.length} 个</div>
      </div>`);
      parts.push(`<div class="grid-cards">${s.marketPlaylists.map((p, i) => playlistCardHTML(p, i)).join('')}</div>`);
    }

    // 播客
    if (s.podcasts.length) {
      parts.push(`<div class="section-head" style="margin-top:22px">
        <div class="section-title">热门播客</div>
        <div class="section-sub">${s.podcasts.length} 个节目</div>
      </div>`);
      parts.push(`<div class="grid-cards">${s.podcasts.map((p, i) => podcastCardHTML(p, i)).join('')}</div>`);
    }

    if (!parts.length) {
      host.innerHTML = '';
      const notice = s.marketNotice || `${providerName(s.provider)} 没有返回内容`;
      host.appendChild(
        UI.stateBox(ICONS.empty, '该音源没有市场数据', notice, '换个音源', () => {
          const preferred = (s.providers || []).find((p) => p.id === 'netease') || (s.providers || [])[0];
          if (preferred && preferred.id !== s.provider) {
            Store.set({ provider: preferred.id });
          }
        })
      );
      return;
    }

    host.innerHTML = parts.join('');
    const heroSearch = $('#heroSearchBtn');
    if (heroSearch) heroSearch.addEventListener('click', () => {
      UI.switchView('search');
      const input = $('#searchInput');
      if (input) input.focus();
    });
    const heroLibrary = $('#heroLibraryBtn');
    if (heroLibrary) heroLibrary.addEventListener('click', () => UI.switchView('library'));
    bindCards();
  }

  function providerName(id) {
    const p = Store.get().providers.find((x) => x.id === id);
    return p ? p.name : id;
  }

  function chartCardHTML(chart, index) {
    // 榜单封面用榜单第一首歌的专辑封面：网易云榜单海报自带巨大标题文字，
    // 与卡片标题重复且视觉廉价；用曲目封面更统一、更像现代播放器。
    const first = (chart.tracks || [])[0];
    const cover = (first && first.cover) || chart.cover || '';
    return `
      <div class="rail-item card card-sm" data-type="chart" data-index="${index}">
        <div class="cover">
          ${cover ? `<img data-src="${esc(cover)}" alt="">` : ''}
          <div class="cover-fallback">${ICONS.music}</div>
          <button class="cover-play" data-play-chart="${index}" title="播放榜单">${ICONS.play}</button>
        </div>
        <div class="card-body">
          <div class="card-title">${esc(chart.name)}</div>
          <div class="card-sub">${esc(chart.update_frequency || '')} · ${(chart.tracks || []).length} 首</div>
        </div>
      </div>`;
  }

  function playlistCardHTML(pl, index) {
    return `
      <div class="card" data-type="playlist" data-index="${index}">
        <div class="cover">
          ${pl.cover ? `<img data-src="${esc(pl.cover)}" alt="">` : ''}
          <div class="cover-fallback">${ICONS.library}</div>
          <button class="cover-play" data-play-playlist="${index}" title="播放歌单">${ICONS.play}</button>
        </div>
        <div class="card-body">
          <div class="card-title">${esc(pl.name)}</div>
          <div class="card-sub">${esc(pl.creator || '')}${pl.track_count ? ' · ' + pl.track_count + ' 首' : ''}</div>
        </div>
      </div>`;
  }

  function podcastCardHTML(pod, index) {
    return `
      <div class="card" data-type="podcast" data-index="${index}">
        <div class="cover">
          ${pod.cover ? `<img data-src="${esc(pod.cover)}" alt="">` : ''}
          <div class="cover-fallback">${ICONS.music}</div>
          <button class="cover-play" data-open-podcast="${index}" title="查看节目">${ICONS.play}</button>
        </div>
        <div class="card-body">
          <div class="card-title">${esc(pod.name)}</div>
          <div class="card-sub">${esc(pod.author || '')}${pod.episode_count ? ' · ' + pod.episode_count + ' 集' : ''}</div>
        </div>
      </div>`;
  }

  function bindCards() {
    const host = $('#viewMarket');
    const s = Store.get();

    // 封面懒加载
    $$('img[data-src]', host).forEach((img) => {
      img.onload = () => img.classList.add('loaded');
      img.onerror = () => { img.style.display = 'none'; };
      img.src = img.dataset.src;
      img.removeAttribute('data-src');
    });

    // 榜单卡片：点击展开曲目
    $$('[data-type="chart"]', host).forEach((card) => {
      const idx = parseInt(card.dataset.index, 10);
      const chart = s.charts[idx];
      if (!chart) return;
      card.addEventListener('click', (e) => {
        if (e.target.closest('[data-play-chart]')) return;
        openChartDetail(chart);
      });
      const playBtn = card.querySelector('[data-play-chart]');
      if (playBtn) {
        playBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (!chart.tracks || !chart.tracks.length) {
            toast('该榜单暂无曲目');
            return;
          }
          Player.setQueue(chart.tracks, 0, true);
          toast(`开始播放「${chart.name}」`);
        });
      }
    });

    // 歌单卡片
    $$('[data-type="playlist"]', host).forEach((card) => {
      const idx = parseInt(card.dataset.index, 10);
      const pl = s.marketPlaylists[idx];
      if (!pl) return;
      card.addEventListener('click', (e) => {
        if (e.target.closest('[data-play-playlist]')) return;
        openPlaylistDetail(pl);
      });
      const playBtn = card.querySelector('[data-play-playlist]');
      if (playBtn) {
        playBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          await playRemotePlaylist(pl);
        });
      }
    });

    // 专辑卡片
    $$('[data-type="album"]', host).forEach((card) => {
      const album = {
        id: card.dataset.albumId, provider: card.dataset.provider, name: card.dataset.albumName,
        cover: card.dataset.cover, artist: card.dataset.artist,
      };
      card.addEventListener('click', () => openAlbumDetail(album));
    });

    // 播客卡片
    $$('[data-type="podcast"]', host).forEach((card) => {
      const idx = parseInt(card.dataset.index, 10);
      const pod = s.podcasts[idx];
      if (!pod) return;
      card.addEventListener('click', () => openPodcastDetail(pod));
    });
  }

  function albumCardHTML(album) {
    return `<div class="album-card" data-type="album" data-album-id="${esc(album.id)}" data-provider="${esc(album.provider)}" data-album-name="${esc(album.name)}" data-cover="${esc(album.cover || '')}" data-artist="${esc(album.artist || '')}">
      <div class="album-cover">${album.cover ? `<img data-src="${esc(album.cover)}" alt="">` : ''}<div class="cover-fallback">${ICONS.music}</div><span class="album-open">打开专辑</span></div>
      <div class="album-meta"><strong>${esc(album.name)}</strong><span>${esc(album.artist || '多位艺术家')}</span></div>
    </div>`;
  }

  // ── 榜单详情 ────────────────────────────────────────────
  function openChartDetail(chart) {
    const host = $('#viewMarket');
    const tracks = chart.tracks || [];
    host.innerHTML = `
      <div class="section-head">
        <button class="icon-btn" id="backFromChart" title="返回">${ICONS.prev}</button>
        <div class="section-title">${esc(chart.name)}</div>
        <div class="section-sub">${esc(chart.update_frequency || '')}</div>
        <button class="section-more" id="playAllChart">播放全部</button>
      </div>
      <div class="track-list">
        ${tracks.length ? tracks.map((t, i) => UI.trackRowHTML(t, i, false, false)).join('') : '<div class="state-box"><p>该榜单暂无曲目</p></div>'}
      </div>`;
    $('#backFromChart').addEventListener('click', () => render());
    $('#playAllChart').addEventListener('click', () => {
      if (!tracks.length) return;
      Player.setQueue(tracks, 0, true);
      toast(`开始播放「${chart.name}」`);
    });
    UI.bindTrackRows(host.querySelector('.track-list'), tracks, {});
  }

  // ── 歌单详情（平台歌单） ─────────────────────────────────
  async function openPlaylistDetail(pl) {
    const host = $('#viewMarket');
    host.innerHTML = `
      <div class="section-head">
        <button class="icon-btn" id="backFromPl" title="返回">${ICONS.prev}</button>
        <div class="section-title">${esc(pl.name)}</div>
      </div>
      <div class="track-list">${UI.skeletonRows(6)}</div>`;
    $('#backFromPl').addEventListener('click', () => render());

    try {
      const res = await Bridge.call('get_playlist_tracks', pl.provider, pl.id);
      if (!res || res.status !== 'ok' || !res.data) {
        host.innerHTML = '';
        host.appendChild(UI.stateBox(ICONS.error, '歌单加载失败', (res && res.message) || '未知错误', '重试', () => openPlaylistDetail(pl)));
        return;
      }
      const tracks = res.data.tracks || [];
      host.innerHTML = `
        <div class="section-head">
          <button class="icon-btn" id="backFromPl2" title="返回">${ICONS.prev}</button>
          <div class="section-title">${esc(res.data.name || pl.name)}</div>
          <div class="section-sub">${tracks.length} 首</div>
          <button class="section-more" id="playAllPl">播放全部</button>
        </div>
        <div class="track-list">
          ${tracks.length ? tracks.map((t, i) => UI.trackRowHTML(t, i, false, false)).join('') : '<div class="state-box"><p>歌单为空</p></div>'}
        </div>`;
      $('#backFromPl2').addEventListener('click', () => render());
      $('#playAllPl').addEventListener('click', () => {
        if (!tracks.length) return;
        Player.setQueue(tracks, 0, true);
        toast('开始播放');
      });
      UI.bindTrackRows(host.querySelector('.track-list'), tracks, {});
    } catch (e) {
      host.innerHTML = '';
      host.appendChild(UI.stateBox(ICONS.error, '歌单加载失败', e.message, '重试', () => openPlaylistDetail(pl)));
    }
  }

  async function openAlbumDetail(album) {
    const host = $('#viewMarket');
    host.innerHTML = `<div class="section-head"><button class="icon-btn" id="backFromAlbum" title="返回">${ICONS.prev}</button><div class="section-title">${esc(album.name)}</div></div><div class="track-list">${UI.skeletonRows(6)}</div>`;
    $('#backFromAlbum').addEventListener('click', () => render());
    try {
      const res = await Bridge.call('get_album_tracks', album.provider, album.id);
      if (!res || res.status !== 'ok' || !res.data) {
        host.innerHTML = '';
        host.appendChild(UI.stateBox(ICONS.error, '专辑加载失败', (res && res.message) || '该音源暂不支持专辑详情', '返回', () => render()));
        return;
      }
      const tracks = res.data.tracks || [];
      host.innerHTML = `<div class="album-detail-head"><button class="icon-btn" id="backFromAlbum2" title="返回">${ICONS.prev}</button><div class="album-detail-cover">${res.data.cover ? `<img src="${esc(res.data.cover)}" alt="">` : ICONS.music}</div><div class="album-detail-copy"><span class="eyebrow">ALBUM</span><h1>${esc(res.data.name || album.name)}</h1><p>${esc(res.data.artist || album.artist || '专辑')} · ${tracks.length} 首</p><button class="btn-primary" id="playAlbum">${ICONS.play} 播放整张</button></div></div><div class="track-list">${tracks.length ? tracks.map((t, i) => UI.trackRowHTML(t, i, false, false)).join('') : '<div class="state-box"><p>专辑为空</p></div>'}</div>`;
      $('#backFromAlbum2').addEventListener('click', () => render());
      $('#playAlbum').addEventListener('click', () => { if (tracks.length) { Player.setQueue(tracks, 0, true); toast(`开始播放「${res.data.name || album.name}」`); } });
      UI.bindTrackRows(host.querySelector('.track-list'), tracks, {});
    } catch (e) {
      host.innerHTML = '';
      host.appendChild(UI.stateBox(ICONS.error, '专辑加载失败', e.message, '返回', () => render()));
    }
  }

  async function playRemotePlaylist(pl) {
    try {
      const res = await Bridge.call('get_playlist_tracks', pl.provider, pl.id);
      if (!res || res.status !== 'ok' || !res.data || !res.data.tracks || !res.data.tracks.length) {
        toast((res && res.message) || '歌单无曲目', 'error');
        return;
      }
      Player.setQueue(res.data.tracks, 0, true);
      toast(`开始播放「${res.data.name || pl.name}」`);
    } catch (e) {
      toast(e.message || '加载失败', 'error');
    }
  }

  // ── 播客详情 ────────────────────────────────────────────
  async function openPodcastDetail(pod) {
    const host = $('#viewMarket');
    host.innerHTML = `
      <div class="section-head">
        <button class="icon-btn" id="backFromPod" title="返回">${ICONS.prev}</button>
        <div class="section-title">${esc(pod.name)}</div>
      </div>
      <div class="track-list">${UI.skeletonRows(6)}</div>`;
    $('#backFromPod').addEventListener('click', () => render());

    try {
      const res = await Bridge.call('get_podcast_episodes', pod.provider, pod.id);
      if (!res || res.status !== 'ok' || !res.data) {
        host.innerHTML = '';
        host.appendChild(UI.stateBox(ICONS.empty, '播客节目不可用', (res && res.message) || '该平台暂不支持播客单集', '返回', () => render()));
        return;
      }
      const tracks = res.data || [];
      host.innerHTML = `
        <div class="section-head">
          <button class="icon-btn" id="backFromPod2" title="返回">${ICONS.prev}</button>
          <div class="section-title">${esc(pod.name)}</div>
          <div class="section-sub">${tracks.length} 集</div>
          ${tracks.length ? '<button class="section-more" id="playAllPod">播放全部</button>' : ''}
        </div>
        <div class="track-list">
          ${tracks.length ? tracks.map((t, i) => UI.trackRowHTML(t, i, false, false)).join('') : '<div class="state-box"><p>暂无节目</p></div>'}
        </div>`;
      $('#backFromPod2').addEventListener('click', () => render());
      const playAll = $('#playAllPod');
      if (playAll) {
        playAll.addEventListener('click', () => {
          Player.setQueue(tracks, 0, true);
          toast('开始播放');
        });
      }
      UI.bindTrackRows(host.querySelector('.track-list'), tracks, {});
    } catch (e) {
      host.innerHTML = '';
      host.appendChild(UI.stateBox(ICONS.error, '节目加载失败', e.message, '返回', () => render()));
    }
  }

  // 搜索页也复用市场页的详情面板，统一入口避免卡片点击后无动作。
  return { load, render, openAlbumDetail, openPlaylistDetail, openPodcastDetail, invalidate() { loadedKey = ''; } };
})();
