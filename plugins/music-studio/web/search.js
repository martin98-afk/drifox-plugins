/* ═══════════════════════════════════════════════════════════════
   搜索视图：按单曲/歌手/专辑/歌单/播客搜索，支持预检可播性
   ═══════════════════════════════════════════════════════════════ */

const Search = (() => {
  const { $, $$, esc, toast, ICONS } = UI;

  const KINDS = [
    { id: 'track', label: '单曲' },
    { id: 'artist', label: '歌手' },
    { id: 'album', label: '专辑' },
    { id: 'playlist', label: '歌单' },
    { id: 'podcast', label: '播客' },
  ];

  // 搜索结果缓存时长。短于详情：曲库变动比专辑曲目频繁。
  const TTL_SEARCH = 2 * 60 * 1000;

  let currentToken = 0;
  let precheckToken = 0;

  async function doSearch(keyword, opts) {
    const options = opts || {};
    const s = Store.get();
    const kw = (keyword || '').trim();

    if (!kw) {
      Store.set({
        searchKeyword: '', searchResults: [], searchError: '', searchStatus: '', searchLoading: false,
      });
      if (s.view !== 'search') UI.switchView('search');
      render();
      return;
    }

    // 历史在发起搜索时就记：只在成功且有结果时记，会让「搜不到东西的词」
    // 永远进不了历史，和用户直觉相反。输入防抖触发的自动搜索不记，
    // 否则打一个词会留下十几个半截前缀。
    if (options.record !== false) rememberKeyword(kw);

    const token = ++currentToken;
    Store.set({
      searchKeyword: kw,
      searchLoading: true,
      searchError: '',
      searchStatus: '',
      searchResults: [],
    });
    UI.switchView('search');
    render();

    try {
      const provider = s.provider;
      // 条数上限也算键的一部分：用户把「搜索结果条数」从 30 调到 100 后，
      // 不该还命中 30 条的旧缓存。
      const limit = (s.config && s.config.search_limit) || 30;
      const res = await loadCached(
        `search:${provider}:${s.searchKind}:${limit}:${kw}`,
        TTL_SEARCH,
        () => Bridge.call('search', provider, kw, s.searchKind)
      );
      if (token !== currentToken) return;

      if (!res || res.status === 'error') {
        Store.set({
          searchLoading: false,
          searchError: (res && res.message) || '搜索失败',
          searchStatus: '',
        });
        render();
        return;
      }
      if (res.status === 'empty') {
        Store.set({
          searchLoading: false,
          searchResults: [],
          searchStatus: res.message || '没有找到结果',
        });
        render();
        return;
      }
      const results = res.data || [];
      Store.set({ searchLoading: false, searchResults: results, searchStatus: '' });
      render();

      // 单曲结果做可播性预检
      if (s.searchKind === 'track' && Store.get().config.precheck && results.length) {
        precheck(results, token);
      }
    } catch (e) {
      if (token !== currentToken) return;
      Store.set({ searchLoading: false, searchError: e.message || '搜索失败' });
      render();
    }
  }

  /** 并发预检可播性，逐批更新行状态 */
  async function precheck(tracks, token) {
    const myToken = ++precheckToken;
    const payload = tracks.map((t) => ({ provider: t.provider, id: t.id }));
    try {
      const result = await Bridge.call('precheck_tracks', JSON.stringify(payload));
      if (token !== currentToken || myToken !== precheckToken) return;
      if (!result) return;

      // result: { "provider:id": {playable, reason} }
      const s = Store.get();
      const apply = (list) => {
        list.forEach((t) => {
          const key = `${t.provider}:${t.id}`;
          const info = result[key];
          if (info) {
            t.playable = info.playable;
            t.reason = info.reason || '';
          }
        });
      };
      apply(s.searchResults);
      apply(s.queue);
      s.charts.forEach((c) => apply(c.tracks || []));
      UI.refreshTrackStates();
      // 重建搜索列表以显示置灰与徽标
      if (s.view === 'search') render();
    } catch (e) {
      // 预检失败不影响搜索本身
      console.warn('[search] precheck failed', e);
    }
  }

  function render() {
    const host = $('#viewSearch');
    const s = Store.get();

    const tabs = KINDS.map(
      (k) => `<button class="search-tab ${s.searchKind === k.id ? 'active' : ''}" data-kind="${k.id}">${k.label}</button>`
    ).join('');

    let body = '';
    if (s.searchLoading) {
      body = `<div class="track-list">${UI.skeletonRows(8)}</div>`;
    } else if (s.searchError) {
      body = '';
    } else if (!s.searchKeyword) {
      body = '';
    } else if (!s.searchResults.length) {
      body = '';
    } else {
      body = renderResults(s);
    }

    host.innerHTML = `
      <div class="search-tabs">${tabs}</div>
      <div id="searchBody">${body}</div>`;

    // tab 切换
    $$('.search-tab', host).forEach((tab) => {
      tab.addEventListener('click', () => {
        const kind = tab.dataset.kind;
        Store.set({ searchKind: kind, searchResults: [], searchStatus: '', searchError: '' });
        if (Store.get().searchKeyword) doSearch(Store.get().searchKeyword);
        else render();
      });
    });

    const bodyHost = $('#searchBody');

    if (s.searchLoading) return;

    if (s.searchError) {
      bodyHost.appendChild(UI.stateBox(ICONS.error, '搜索失败', s.searchError, '重试', () => doSearch(s.searchKeyword)));
      return;
    }
    if (!s.searchKeyword) {
      renderSearchHome(bodyHost);
      return;
    }
    if (!s.searchResults.length) {
      bodyHost.appendChild(UI.stateBox(ICONS.empty, '没有找到结果', s.searchStatus || `换个关键词试试，或切换音源`, null, null));
      return;
    }

    // 绑定交互
    if (s.searchKind === 'track') {
      UI.bindTrackRows(bodyHost, s.searchResults, {});
    } else if (s.searchKind === 'podcast') {
      bindPodcastCards(bodyHost, s.searchResults);
    } else if (s.searchKind === 'playlist') {
      bindPlaylistCards(bodyHost, s.searchResults);
    } else if (s.searchKind === 'artist') {
      bindArtistCards(bodyHost, s.searchResults);
    } else if (s.searchKind === 'album') {
      bindAlbumCards(bodyHost, s.searchResults);
    }
  }

  const HISTORY_KEY = 'music-studio.search-history';
  const HOT_KEYWORDS = ['周杰伦', '晴天', '稻香', '夜曲', '五月天', '陈奕迅', '林俊杰', '邓紫棋', '薛之谦', '李荣浩'];

  /** 读本地搜索历史（localStorage，跨会话保留）。 */
  function loadHistory() {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      const list = raw ? JSON.parse(raw) : [];
      return Array.isArray(list) ? list.filter((x) => typeof x === 'string').slice(0, 12) : [];
    } catch (e) {
      return [];
    }
  }

  function saveHistory(list) {
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, 12)));
    } catch (e) {
      // localStorage 不可用时静默降级
    }
  }

  /** 记一条搜索历史（去重、置顶、限量）。 */
  function rememberKeyword(kw) {
    const word = String(kw || '').trim();
    if (!word) return;
    const list = loadHistory().filter((x) => x !== word);
    list.unshift(word);
    saveHistory(list);
    Store.setQuiet({ searchHistory: list.slice(0, 12) });
  }

  function clearHistory() {
    saveHistory([]);
    Store.setQuiet({ searchHistory: [] });
    render();
  }

  /** 搜索首页：最近搜索 + 热门关键词。 */
  function renderSearchHome(host) {
    const history = loadHistory();
    const chips = (words, cls) =>
      words.map((w) => `<button class="kw-chip ${cls || ''}" data-kw="${UI.esc(w)}">${UI.esc(w)}</button>`).join('');

    host.innerHTML = `
      ${history.length ? `
        <div class="kw-section">
          <div class="kw-head">
            <span>最近搜索</span>
            <button class="kw-clear" id="clearHistory">清空</button>
          </div>
          <div class="kw-list">${chips(history)}</div>
        </div>` : ''}
      <div class="kw-section">
        <div class="kw-head"><span>热门搜索</span></div>
        <div class="kw-list">${chips(HOT_KEYWORDS, 'hot')}</div>
      </div>
      <div class="state-box" style="padding:28px 24px">
        ${ICONS.search}
        <p>输入歌名、歌手或专辑，回车搜索</p>
      </div>`;

    UI.$$('.kw-chip', host).forEach((btn) => {
      btn.addEventListener('click', () => {
        const kw = btn.dataset.kw;
        const input = document.getElementById('searchInput');
        if (input) {
          input.value = kw;
          document.querySelector('.search-box').classList.add('has-value');
        }
        doSearch(kw);
      });
    });
    const clearBtn = document.getElementById('clearHistory');
    if (clearBtn) clearBtn.addEventListener('click', clearHistory);
  }

  function renderResults(s) {
    if (s.searchKind === 'track') {
      return `<div class="track-list">${s.searchResults.map((t, i) => UI.trackRowHTML(t, i, false, false)).join('')}</div>`;
    }
    if (s.searchKind === 'podcast') {
      return `<div class="grid-cards">${s.searchResults.map(podcastCardHTML).join('')}</div>`;
    }
    if (s.searchKind === 'playlist') {
      return `<div class="grid-cards">${s.searchResults.map(playlistCardHTML).join('')}</div>`;
    }
    if (s.searchKind === 'artist') {
      return `<div class="grid-cards">${s.searchResults.map(artistCardHTML).join('')}</div>`;
    }
    return `<div class="grid-cards">${s.searchResults.map(albumCardHTML).join('')}</div>`;
  }

  function podcastCardHTML(pod) {
    return `
      <div class="card" data-podcast-id="${esc(pod.id)}">
        <div class="cover">
          ${pod.cover ? `<img data-src="${esc(pod.cover)}" alt="">` : ''}
          <div class="cover-fallback">${ICONS.music}</div>
        </div>
        <div class="card-body">
          <div class="card-title">${esc(pod.name)}</div>
          <div class="card-sub">${esc(pod.author || '')}${pod.episode_count ? ' · ' + pod.episode_count + ' 集' : ''}</div>
        </div>
      </div>`;
  }

  function playlistCardHTML(pl) {
    return `
      <div class="card" data-playlist-id="${esc(pl.id)}">
        <div class="cover">
          ${pl.cover ? `<img data-src="${esc(pl.cover)}" alt="">` : ''}
          <div class="cover-fallback">${ICONS.library}</div>
        </div>
        <div class="card-body">
          <div class="card-title">${esc(pl.name)}</div>
          <div class="card-sub">${esc(pl.creator || '')}${pl.track_count ? ' · ' + pl.track_count + ' 首' : ''}</div>
        </div>
      </div>`;
  }

  function artistCardHTML(a) {
    return `
      <div class="card" data-artist-id="${esc(a.id)}">
        <div class="cover">
          ${a.cover ? `<img data-src="${esc(a.cover)}" alt="">` : ''}
          <div class="cover-fallback">${ICONS.music}</div>
        </div>
        <div class="card-body">
          <div class="card-title">${esc(a.name)}</div>
          <div class="card-sub">${a.album_size ? a.album_size + ' 张专辑' : '歌手'}</div>
        </div>
      </div>`;
  }

  function albumCardHTML(al) {
    return `
      <div class="card" data-album-id="${esc(al.id)}">
        <div class="cover">
          ${al.cover ? `<img data-src="${esc(al.cover)}" alt="">` : ''}
          <div class="cover-fallback">${ICONS.music}</div>
        </div>
        <div class="card-body">
          <div class="card-title">${esc(al.name)}</div>
          <div class="card-sub">${esc(al.artist || '')}</div>
        </div>
      </div>`;
  }

  function lazyImages(host) {
    $$('img[data-src]', host).forEach((img) => {
      img.onload = () => img.classList.add('loaded');
      img.onerror = () => { img.style.display = 'none'; };
      img.src = img.dataset.src;
      img.removeAttribute('data-src');
    });
  }

  function bindPodcastCards(host, items) {
    lazyImages(host);
    $$('[data-podcast-id]', host).forEach((card) => {
      card.addEventListener('click', () => {
        const pod = items.find((p) => String(p.id) === card.dataset.podcastId);
        if (pod) Market.openPodcastDetail(pod);
      });
    });
  }

  function bindPlaylistCards(host, items) {
    lazyImages(host);
    $$('[data-playlist-id]', host).forEach((card) => {
      card.addEventListener('click', () => {
        const pl = items.find((p) => String(p.id) === card.dataset.playlistId);
        if (pl) Market.openPlaylistDetail(pl);
      });
    });
  }

  function bindArtistCards(host, items) {
    lazyImages(host);
    $$('[data-artist-id]', host).forEach((card) => {
      card.addEventListener('click', () => {
        const artist = items.find((a) => String(a.id) === card.dataset.artistId);
        if (!artist) return;
        // 点歌手 → 用歌手名再搜单曲
        Store.set({ searchKind: 'track' });
        $('#searchInput').value = artist.name;
        $('.search-box').classList.add('has-value');
        doSearch(artist.name);
      });
    });
  }

  function bindAlbumCards(host, items) {
    lazyImages(host);
    $$('[data-album-id]', host).forEach((card) => {
      card.addEventListener('click', () => {
        const album = items.find((a) => String(a.id) === card.dataset.albumId);
        if (!album) return;
        // 专辑是独立内容单元，打开详情后可一次加入整张专辑。
        if (typeof Market !== 'undefined' && Market.openAlbumDetail) {
          Market.openAlbumDetail(album);
        }
      });
    });
  }

  return { doSearch, render, rememberKeyword, history: loadHistory, clearHistory };
})();
