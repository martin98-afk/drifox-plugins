/* ═══════════════════════════════════════════════════════════════
   播放引擎
   音频由宿主 QMediaPlayer 输出（WebEngine 的 HTML5 Audio 在打包宿主里
   实测无声），前端只做控制与状态展示。

   状态来源：
   - 主动查询：Bridge.callSync('audio_status')
   - 被动推送：宿主 audioEvent 信号（position / state / finished / error）
   ═══════════════════════════════════════════════════════════════ */

const Player = (() => {
  // 本地镜像的播放状态（宿主是唯一真相，这里只是渲染用的缓存）
  const state = {
    position: 0,      // 秒
    duration: 0,      // 秒
    playing: false,
    volume: 0.7,      // 0~1（对外统一用 0~1，传给宿主时 ×100）
    muted: false,
    loadedUrl: '',
  };

  let lastSaveTs = 0;
  let loadToken = 0;
  let seekPending = null;
  // 连续播放失败计数：全队列都不可播时不能无限自动跳过，
  // 否则会疯狂请求接口、界面来回跳。连续 3 次就停下并提示。
  let consecutiveFailures = 0;
  const MAX_CONSECUTIVE_FAILURES = 3;
  // 重开插件后待恢复的播放位置（毫秒）。restore 时只记下不 seek：
  // 此时音频还没加载，setPosition 会被忽略；等真正 play 时再带上。
  let pendingResumeMs = 0;
  const streamCache = new Map();
  const STREAM_CACHE_TTL = 60 * 1000;

  // ── 工具 ────────────────────────────────────────────────
  function fmtTime(sec) {
    if (!isFinite(sec) || sec < 0) return '0:00';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m}:${s < 10 ? '0' : ''}${s}`;
  }

  function persistState(force) {
    const now = Date.now();
    if (!force && now - lastSaveTs < 2000) return;
    lastSaveTs = now;
    const s = Store.get();
    // 保存上限内保留当前项及其下一首，索引必须相对截取后的列表。
    const start = Math.max(0, Math.min(s.queueIndex - 100, s.queue.length - 200));
    const payload = {
      volume: s.volume,
      muted: s.muted,
      mode: s.mode,
      current_track: s.currentTrack,
      queue: s.queue.slice(start, start + 200),
      queue_index: s.queueIndex - start,
      position_ms: Math.round(state.position * 1000),
    };
    Bridge.callSync('save_state', JSON.stringify(payload)).catch(() => {});
  }

  // ── 宿主事件接入 ────────────────────────────────────────
  async function attach() {
    const b = await Bridge.init();
    if (!b.audioEvent) return;
    b.audioEvent.connect((raw) => {
      let ev;
      try {
        ev = typeof raw === 'string' ? JSON.parse(raw) : raw;
      } catch (e) {
        return;
      }
      handleEvent(ev);
    });
  }

  function handleEvent(ev) {
    if (!ev || !ev.type) return;
    if (ev.type === 'position') {
      state.position = (ev.position || 0) / 1000;
      state.duration = (ev.duration || 0) / 1000;
      updateActiveLyric(state.position);
      UI.updateProgress(state.position, state.duration, null);
      return;
    }
    if (ev.type === 'state') {
      const playing = ev.state === 'playing';
      state.playing = playing;
      Store.setQuiet({ playing });
      UI.setPlaying(playing);
      if (!playing) persistState(true);
      return;
    }
    if (ev.type === 'finished') {
      state.playing = false;
      UI.setPlaying(false);
      next(true);
      return;
    }
    if (ev.type === 'error') {
      const msg = ev.message || '播放失败';
      state.playing = false;
      Store.set({ playing: false, streamError: msg });
      UI.setPlaying(false);
      const s = Store.get();
      if (s.currentTrack) markUnplayable(s.currentTrack, msg);

      UI.showPlayerError(msg);
      consecutiveFailures += 1;
      if (consecutiveFailures >= MAX_CONSECUTIVE_FAILURES) {
        // 连续失败到上限：停下来，别继续消耗接口
        UI.toast(`连续 ${consecutiveFailures} 首无法播放，已暂停自动跳过`, 'error');
        return;
      }
      UI.toast(msg, 'error');
      // 自动跳过，避免卡住
      if (s.queue.length > 1) {
        setTimeout(() => {
          if (!Store.get().playing) next(true);
        }, 900);
      }
    }
  }

  // ── 歌词定位 ────────────────────────────────────────────
  let lastLyricIdx = -1;
  function updateActiveLyric(pos) {
    const s = Store.get();
    const lines = s.lyrics;
    if (!lines || !lines.length) {
      if (lastLyricIdx !== -1) {
        lastLyricIdx = -1;
        Store.setQuiet({ activeLyricIndex: -1 });
        UI.highlightLyric(-1, false);
      }
      return;
    }
    const ms = pos * 1000;
    let lo = 0, hi = lines.length - 1, found = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (lines[mid].time_ms <= ms) {
        found = mid;
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    if (found !== lastLyricIdx) {
      lastLyricIdx = found;
      Store.setQuiet({ activeLyricIndex: found });
      UI.highlightLyric(found, true);
    }
  }

  function resetLyricIndex() {
    lastLyricIdx = -1;
    Store.setQuiet({ activeLyricIndex: -1 });
  }

  // ── 播放控制 ────────────────────────────────────────────
  async function playTrack(track, opts) {
    const options = opts || {};
    if (!track) return;
    const s = Store.get();
    const key = Store.trackKey(track);
    const currentKey = s.currentTrack ? Store.trackKey(s.currentTrack) : '';

    // 同一首且已在播/暂停：只切播放状态
    if (!options.forceReload && currentKey === key && state.loadedUrl) {
      if (state.playing) {
        await Bridge.callSync('audio_pause');
      } else {
        await Bridge.callSync('audio_resume');
      }
      return;
    }

    // 重开后首次播放当前曲目：走完整加载以应用断点位置
    if (!options.forceReload && currentKey === key && pendingResumeMs > 0) {
      options.forceReload = true;
    }

    const token = ++loadToken;
    resetLyricIndex();
    state.position = 0;
    state.duration = (track.duration_ms || 0) / 1000;
    Store.set({
      currentTrack: track,
      streamError: '',
      lyrics: [],
      lyricKind: 'none',
      lyricMessage: '',
      position: 0,
      duration: state.duration,
    });
    UI.renderNowPlaying(track);
    UI.renderLyrics();
    Theme.applyCoverColor(track.cover);

    // 1. 取播放地址
    let stream;
    const streamKey = Store.trackKey(track);
    // 前端这层缓存也要短：宿主已经缓存过一遍，两层各 5 分钟会叠加成
    // 「换了节点也不生效」。这里只缓存 60 秒，用于上一首/下一首快速回跳。
    const cachedStream = streamCache.get(streamKey);
    if (cachedStream && Date.now() - cachedStream.timestamp < STREAM_CACHE_TTL) {
      stream = cachedStream.value;
    }
    try {
      if (!stream) {
        stream = await Bridge.call('resolve_stream', track.provider, track.id);
        if (stream && stream.status === 'ok' && stream.data && stream.data.url) {
          streamCache.set(streamKey, { timestamp: Date.now(), value: stream });
        }
      }
    } catch (e) {
      if (token !== loadToken) return;
      const msg = e.message || '取播放地址失败';
      Store.set({ streamError: msg });
      UI.toast(msg, 'error');
      UI.renderNowPlaying(track);
      return;
    }
    if (token !== loadToken) return;

    if (!stream || stream.status !== 'ok' || !stream.data || !stream.data.url) {
      const msg = (stream && stream.message) || '该曲目暂无可播放音源';
      Store.set({ streamError: msg });
      UI.renderNowPlaying(track);
      markUnplayable(track, msg);

      UI.showPlayerError(msg);
      consecutiveFailures += 1;
      if (consecutiveFailures >= MAX_CONSECUTIVE_FAILURES) {
        UI.toast(`连续 ${consecutiveFailures} 首无法播放，已停止自动跳过`, 'error');
        return;
      }
      UI.toast(msg, 'error');
      const s2 = Store.get();
      if (s2.queue.length > 1) {
        setTimeout(() => {
          if (!Store.get().playing) next(true);
        }, 900);
      }
      return;
    }

    const url = stream.data.url;
    state.loadedUrl = url;

    // 2. 交给宿主 QMediaPlayer 播放（带上断点位置）
    const startMs = pendingResumeMs > 0 ? pendingResumeMs : 0;
    pendingResumeMs = 0;
    try {
      await Bridge.callSync('audio_play_with_headers', url, JSON.stringify(stream.data.stream_headers || {}), startMs);
      await Bridge.callSync('audio_set_volume', Math.round(Store.get().volume * 100));
      await Bridge.callSync('audio_set_muted', Store.get().muted);
    } catch (e) {
      if (token !== loadToken) return;
      const msg = e.message || '播放失败';
      Store.set({ streamError: msg });
      UI.toast(msg, 'error');
      return;
    }

    // 播放成功：清零失败计数并清掉错误条
    consecutiveFailures = 0;
    UI.showPlayerError('');

    // 3. 并行取歌词（失败不影响播放）
    loadLyrics(track, token);
    persistState(true);
  }

  async function loadLyrics(track, token) {
    try {
      const result = await Bridge.call('get_lyrics', track.provider, track.id);
      if (token !== loadToken) return;
      if (result && result.status === 'ok' && result.data) {
        const d = result.data;
        Store.set({
          lyrics: d.lines || [],
          lyricKind: d.kind || 'none',
          lyricMessage: d.message || '',
        });
      } else {
        Store.set({ lyrics: [], lyricKind: 'none', lyricMessage: (result && result.message) || '暂无歌词' });
      }
      UI.renderLyrics();
      lastLyricIdx = -1;
    } catch (e) {
      if (token !== loadToken) return;
      Store.set({ lyrics: [], lyricKind: 'error', lyricMessage: '歌词加载失败' });
      UI.renderLyrics();
    }
  }

  function markUnplayable(track, reason) {
    const s = Store.get();
    const key = Store.trackKey(track);
    const mark = (list) => {
      list.forEach((t) => {
        if (Store.trackKey(t) === key) {
          t.playable = false;
          t.reason = reason;
        }
      });
    };
    mark(s.queue);
    mark(s.searchResults);
    s.charts.forEach((c) => mark(c.tracks || []));
    s.marketPlaylists.forEach((p) => mark(p.tracks || []));
    UI.refreshTrackStates();
  }

  async function toggle() {
    const s = Store.get();
    if (!s.currentTrack) {
      if (s.queue.length) {
        setQueue(s.queue, 0, true);
      }
      return;
    }
    // 重开插件后恢复的曲目只有 Store 里的记录，音源从未加载（loadedUrl 为空），
    // 宿主 QMediaPlayer 也还没创建。此时 audio_resume 在宿主侧是无操作，
    // 但桥接仍回 ok:True，表现为「点继续播放毫无反应」。
    // 交给 playTrack 走完整加载，断点位置由 pendingResumeMs 带进去。
    if (!state.loadedUrl) {
      await playTrack(s.currentTrack);
      return;
    }
    if (state.playing) {
      await Bridge.callSync('audio_pause');
    } else {
      await Bridge.callSync('audio_resume');
    }
  }

  async function pause() {
    if (state.playing) await Bridge.callSync('audio_pause');
  }

  function next(auto) {
    const s = Store.get();
    const q = s.queue;
    if (!q.length) return;
    let idx = s.queueIndex;

    if (s.mode === 'single' && auto) {
      seek(0);
      Bridge.callSync('audio_resume').catch(() => {});
      return;
    }
    if (s.mode === 'shuffle') {
      if (q.length === 1) idx = 0;
      else {
        let candidate = idx;
        while (candidate === idx) candidate = Math.floor(Math.random() * q.length);
        idx = candidate;
      }
    } else {
      idx = idx + 1;
      if (idx >= q.length) {
        if (s.mode === 'loop' || auto) idx = 0;
        else {
          Bridge.callSync('audio_pause').catch(() => {});
          return;
        }
      }
    }
    playAt(idx);
  }

  function prev() {
    const s = Store.get();
    const q = s.queue;
    if (!q.length) return;
    // 播放超过 3 秒时，上一首先回到开头
    if (state.position > 3) {
      seek(0);
      return;
    }
    let idx = s.queueIndex - 1;
    if (idx < 0) idx = s.mode === 'loop' ? q.length - 1 : 0;
    playAt(idx);
  }

  function playAt(idx) {
    const s = Store.get();
    if (idx < 0 || idx >= s.queue.length) return;
    // 用户主动切歌：重置失败计数，允许继续尝试
    consecutiveFailures = 0;
    Store.set({ queueIndex: idx });
    playTrack(s.queue[idx], { forceReload: true });
    UI.updateQueueActive();
  }

  /**
   * 设置播放队列。
   * @param {Array} tracks
   * @param {number} startIndex
   * @param {boolean} autoplay 默认 true
   */
  function setQueue(tracks, startIndex, autoplay) {
    const q = (tracks || []).slice();
    const idx = typeof startIndex === 'number' ? startIndex : 0;
    const shouldPlay = autoplay !== false;
    Store.set({ queue: q, queueIndex: idx });
    UI.renderQueue();
    if (!q.length || idx < 0 || idx >= q.length) return;
    if (shouldPlay) {
      playTrack(q[idx], { forceReload: true });
    } else {
      Store.set({ currentTrack: q[idx], position: 0, duration: (q[idx].duration_ms || 0) / 1000 });
      UI.renderNowPlaying(q[idx]);
      Theme.applyCoverColor(q[idx].cover);
    }
  }

  function enqueue(tracks, playNow) {
    const s = Store.get();
    const list = Array.isArray(tracks) ? tracks : [tracks];
    const existing = new Set(s.queue.map(Store.trackKey));
    const added = [];
    list.forEach((t) => {
      const k = Store.trackKey(t);
      if (!existing.has(k)) {
        existing.add(k);
        added.push(t);
      }
    });
    if (!added.length) {
      UI.toast('已在队列中');
      return;
    }
    Store.set({ queue: s.queue.concat(added) });
    persistState(true);
    UI.renderQueue();
    UI.toast(`已加入队列 ${added.length} 首`);
    if (playNow && s.queueIndex < 0) playAt(0);
  }

  function queueNext(track) {
    const s = Store.get();
    const key = Store.trackKey(track);
    const current = s.queue[s.queueIndex];
    if (current && Store.trackKey(current) === key) {
      UI.toast('已是当前曲目');
      return;
    }
    const queue = s.queue.slice();
    let queueIndex = current ? s.queueIndex : -1;
    const existing = queue.findIndex((item) => Store.trackKey(item) === key);
    if (existing >= 0) {
      track = queue.splice(existing, 1)[0];
      if (existing < queueIndex) queueIndex -= 1;
    }
    queue.splice(queueIndex + 1, 0, track);
    Store.set({ queue, queueIndex });
    persistState(true);
    UI.renderQueue();
    UI.toast(current ? '已排在当前曲目之后' : '已移到队首');
  }

  function removeFromQueue(index) {
    const s = Store.get();
    if (index < 0 || index >= s.queue.length) return;
    const queue = s.queue.slice();
    queue.splice(index, 1);
    if (index === s.queueIndex) {
      resetQueue(queue);
      return;
    }
    Store.set({ queue, queueIndex: s.queueIndex - (index < s.queueIndex ? 1 : 0) });
    persistState(true);
    UI.renderQueue();
  }

  function resetQueue(queue) {
    // 取消旧加载，避免移除后晚到的结果覆盖新队列。
    loadToken += 1;
    pendingResumeMs = 0;
    Bridge.callSync('audio_stop').catch(() => {});
    Object.assign(state, { loadedUrl: '', playing: false, position: 0, duration: 0 });
    Store.set({
      queue, queueIndex: -1, currentTrack: null, playing: false, position: 0, duration: 0,
      streamError: '', lyrics: [], lyricKind: 'none', lyricMessage: '',
    });
    persistState(true);
    UI.renderQueue();
    UI.renderNowPlaying(null);
    UI.updateProgress(0, 0, null);
    UI.renderLyrics();
    resetLyricIndex();
  }

  function clearQueue() {
    resetQueue([]);
  }

  function seek(sec) {
    const target = Math.max(0, sec);
    state.position = target;
    // 音源还没加载（重开插件后未播放过）时宿主侧 setPosition 是空操作，
    // 记进断点，等 playTrack 加载后由 pendingResumeMs 落到实际位置。
    if (!state.loadedUrl) {
      pendingResumeMs = Math.round(target * 1000);
    } else {
      Bridge.callSync('audio_seek', Math.round(target * 1000)).catch(() => {});
    }
    updateActiveLyric(target);
    UI.updateProgress(target, state.duration, null);
  }

  function setVolume(v) {
    const vol = Math.max(0, Math.min(1, v));
    const muted = vol === 0 ? Store.get().muted : false;
    Store.set({ volume: vol, muted });
    Bridge.callSync('audio_set_volume', Math.round(vol * 100)).catch(() => {});
    if (muted) Bridge.callSync('audio_set_muted', false).catch(() => {});
    UI.updateVolume(vol, muted);
    persistState();
  }

  function toggleMute() {
    const muted = !Store.get().muted;
    Store.set({ muted });
    Bridge.callSync('audio_set_muted', muted).catch(() => {});
    UI.updateVolume(Store.get().volume, muted);
    persistState();
  }

  function setMode(mode) {
    const modes = ['sequential', 'loop', 'single', 'shuffle'];
    if (!modes.includes(mode)) return;
    Store.set({ mode });
    UI.updateMode(mode);
    persistState(true);
  }

  function cycleMode() {
    const modes = ['sequential', 'loop', 'single', 'shuffle'];
    const s = Store.get();
    setMode(modes[(modes.indexOf(s.mode) + 1) % modes.length]);
  }

  /** 关闭时调用：停播并释放解码器 */
  function shutdown() {
    Bridge.callSync('audio_stop').catch(() => {});
    // 关闭后宿主播放器会被销毁，下次进来必须重新加载音源
    state.loadedUrl = '';
    persistState(true);
  }

  /** 从持久化状态恢复（不自动播放） */
  async function restore(persisted) {
    if (!persisted) return;
    if (typeof persisted.volume === 'number') {
      state.volume = Math.max(0, Math.min(1, persisted.volume));
      Store.setQuiet({ volume: state.volume });
    }
    if (typeof persisted.muted === 'boolean') {
      state.muted = persisted.muted;
      Store.setQuiet({ muted: state.muted });
    }
    if (persisted.mode) Store.setQuiet({ mode: persisted.mode });
    if (Array.isArray(persisted.queue) && persisted.queue.length) {
      Store.setQuiet({
        queue: persisted.queue,
        queueIndex: typeof persisted.queue_index === 'number' ? persisted.queue_index : 0,
      });
      UI.renderQueue();
    }
    if (persisted.current_track) {
      Store.setQuiet({ currentTrack: persisted.current_track });
      UI.renderNowPlaying(persisted.current_track);
      Theme.applyCoverColor(persisted.current_track.cover);
      if (persisted.position_ms) {
        state.position = persisted.position_ms / 1000;
        state.duration = (persisted.current_track.duration_ms || 0) / 1000;
        Store.setQuiet({ position: state.position, duration: state.duration });
        UI.updateProgress(state.position, state.duration, null);
        // 记下位置，等用户点播放时从断点续播
        pendingResumeMs = Math.max(0, Math.round(persisted.position_ms));
      }
    }
    // 音量同步给宿主
    try {
      await Bridge.callSync('audio_set_volume', Math.round(state.volume * 100));
      await Bridge.callSync('audio_set_muted', state.muted);
    } catch (e) {
      // 宿主未就绪，忽略
    }
    UI.updateVolume(state.volume, state.muted);
    UI.updateMode(Store.get().mode);
  }

  // 宿主侧关闭时调用
  window.__shutdownPlayer = shutdown;

  return {
    attach, playTrack, toggle, pause, next, prev, playAt, setQueue, enqueue, queueNext,
    removeFromQueue, clearQueue, seek, setVolume, toggleMute, setMode, cycleMode,
    shutdown, restore, fmtTime,
    get state() { return state; },
  };
})();
