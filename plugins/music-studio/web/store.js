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
    view: 'market',       // market | search | lyrics | library | detail
    detailFrom: 'market', // 从哪个视图进的详情，返回时用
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

/* ═══════════════════════════════════════════════════════════════
   请求缓存
   同一个专辑/歌单/播客详情、同一组搜索结果，短时间内重复点开
   不该再打一次网络。只缓存成功结果，失败不缓存，下次点击能重试。
   ═══════════════════════════════════════════════════════════════ */
const ResponseCache = (() => {
  const store = new Map();
  const inflight = new Map();
  const MAX_ENTRIES = 200;

  function get(key) {
    const hit = store.get(key);
    if (!hit) return undefined;
    if (Date.now() > hit.expire) {
      store.delete(key);
      return undefined;
    }
    return hit.value;
  }

  function put(key, value, ttl) {
    if (store.size >= MAX_ENTRIES) {
      // 简单淘汰：删最早插入的一条（Map 保持插入顺序）
      const oldest = store.keys().next().value;
      if (oldest !== undefined) store.delete(oldest);
    }
    // 存一份快照：调用方（预检、播放队列）会就地改曲目对象，
    // 直接存引用会让缓存内容被污染，第二次命中拿到的是被改过的数据。
    let snapshot = value;
    try {
      snapshot = JSON.parse(JSON.stringify(value));
    } catch (e) {
      snapshot = value;
    }
    store.set(key, { value: snapshot, expire: Date.now() + ttl });
  }

  function clear() {
    store.clear();
    inflight.clear();
  }

  return { get, put, clear, inflight };
})();

/** 带缓存取数据。producer 返回 Promise<{status, data, message}>。 */
async function loadCached(key, ttl, producer) {
  const hit = ResponseCache.get(key);
  if (hit !== undefined) return hit;

  // 同一份数据并发请求只发一次：快速连点同一张专辑不会打两遍接口
  const running = ResponseCache.inflight.get(key);
  if (running) return running;

  const task = (async () => {
    try {
      const value = await producer();
      if (value && value.status !== 'error') ResponseCache.put(key, value, ttl);
      return value;
    } finally {
      ResponseCache.inflight.delete(key);
    }
  })();
  ResponseCache.inflight.set(key, task);
  return task;
}
