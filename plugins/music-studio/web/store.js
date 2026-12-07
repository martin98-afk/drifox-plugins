/* ═══════════════════════════════════════════════════════════════
   全局状态
   单一 store + 订阅。所有视图从 store 读，改动走 action。
   ═══════════════════════════════════════════════════════════════ */

const Store = (() => {
  const state = {
    // 播放
    queue: [],            // Track[]
    queueIndex: -1,
    playing: false,
    mode: 'sequential',   // sequential | loop | single | shuffle
    volume: 0.7,
    muted: false,
    position: 0,          // 秒
    duration: 0,          // 秒
    buffered: 0,
    currentTrack: null,
    currentStreamUrl: '',
    streamError: '',

    // 歌词
    lyrics: [],           // [{time_ms, text}]
    lyricKind: 'none',
    lyricMessage: '',
    activeLyricIndex: -1,

    // 数据
    provider: 'netease',
    providers: [],
    favorites: new Set(), // "provider:id"
    playlists: [],        // 本地歌单（含虚拟「我喜欢的音乐」）
    activePlaylistId: '',

    // 市场
    charts: [],
    marketPlaylists: [],
    podcasts: [],
    marketLoading: false,
    marketError: '',
    marketNotice: '',

    // 搜索
    searchKeyword: '',
    searchKind: 'track',
    searchHistory: [],   // 最近搜索关键词，最多 12 条
    searchResults: [],
    searchLoading: false,
    searchError: '',
    searchStatus: '',

    // UI
    view: 'market',       // market | search | lyrics | library
    queueOpen: false,
    lowDistraction: false,
    config: { precheck: false, search_limit: 30, volume: 70 },
  };

  const listeners = new Set();

  function get() {
    return state;
  }

  function subscribe(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  function emit(changed) {
    listeners.forEach((fn) => {
      try {
        fn(state, changed);
      } catch (e) {
        console.error('[store] listener error', e);
      }
    });
  }

  /** 批量更新并只发一次通知 */
  function set(patch) {
    Object.assign(state, patch);
    emit(Object.keys(patch));
  }

  function setQuiet(patch) {
    Object.assign(state, patch);
  }

  // ── 曲目 key 工具 ──────────────────────────────────────
  function trackKey(track) {
    if (!track) return '';
    return `${track.provider || ''}:${track.id || ''}`;
  }

  function isFavorite(track) {
    return state.favorites.has(trackKey(track));
  }

  return { get, set, setQuiet, subscribe, emit, trackKey, isFavorite };
})();
