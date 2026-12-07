/* ═══════════════════════════════════════════════════════════════
   宿主桥接层
   把 QWebChannel 的「request id + resultReady 回调」包装成 Promise。
   ═══════════════════════════════════════════════════════════════ */

const Bridge = (() => {
  let bridge = null;          // QWebChannel 注入的 music 对象
  const pending = new Map();  // requestId -> {resolve, reject, timer}
  let ready = null;           // Promise，桥就绪后 resolve

  // 宿主调用：把异步结果按 id 分发。
  //
  // ⚠️ 两条到达路径，参数类型不同，必须都兼容：
  //   1. QWebChannel 直接投递 resultReady → payload 是 **JSON 字符串**
  //   2. card.py 的 _on_bridge_result 转投 → payload 是 **已解析对象**
  // 早期只按对象读 payload.ok，路径 1 读到 undefined 就误判为失败，
  // 表现为所有异步请求都返回「请求失败」。
  window.__musicResolve = (requestId, payload) => {
    const entry = pending.get(requestId);
    if (!entry) return;
    pending.delete(requestId);
    clearTimeout(entry.timer);

    let data = payload;
    if (typeof data === 'string') {
      try {
        data = JSON.parse(data);
      } catch (e) {
        entry.reject(new Error('宿主返回格式错误'));
        return;
      }
    }
    if (data && data.ok) {
      entry.resolve(data.data);
    } else {
      entry.reject(new Error((data && data.error) || '请求失败'));
    }
  };

  // 宿主调用：主题注入
  window.__applyHostTheme = (theme) => {
    if (theme) Theme.apply(theme);
  };

  function init() {
    if (ready) return ready;
    ready = new Promise((resolve, reject) => {
      if (typeof QWebChannel === 'undefined' || !window.qt || !window.qt.webChannelTransport) {
        reject(new Error('宿主桥不可用'));
        return;
      }
      new QWebChannel(window.qt.webChannelTransport, (channel) => {
        bridge = channel.objects.music;
        if (!bridge) {
          reject(new Error('music 对象未注册'));
          return;
        }
        bridge.resultReady.connect(window.__musicResolve);
        resolve(bridge);
      });
    });
    return ready;
  }

  /**
   * Qt 5.15 的 QWebChannel 会把带返回值（result=...）的方法统一包装成 Promise，
   * 直接 `b[method](...)` 拿到的是 Promise 而不是字符串。必须 await 解包，
   * 否则 requestId 是 `[object Promise]`，与宿主回传的 "r1" 永远匹配不上。
   * await 是微任务，在同一 tick 内完成，早于任何跨进程回传，所以不会漏结果。
   */
  async function unwrap(value) {
    if (value && typeof value.then === 'function') return await value;
    return value;
  }

  /**
   * 调用宿主异步方法。
   * @param {string} method 桥上的方法名
   * @param {...any} args 参数
   * @returns {Promise<any>}
   */
  async function call(method, ...args) {
    const b = await init();
    if (typeof b[method] !== 'function') {
      throw new Error(`宿主方法不存在: ${method}`);
    }
    let requestId;
    try {
      // 桥方法签名形如 (args..., result=str) -> requestId
      requestId = await unwrap(b[method](...args));
    } catch (e) {
      throw e instanceof Error ? e : new Error(String(e));
    }
    if (!requestId || typeof requestId !== 'string') {
      throw new Error(`${method} 未返回请求 id`);
    }
    return new Promise((resolve, reject) => {
      // 30s 超时，避免 Promise 永久挂起
      const timer = setTimeout(() => {
        if (pending.has(requestId)) {
          pending.delete(requestId);
          reject(new Error('请求超时'));
        }
      }, 30000);
      pending.set(requestId, { resolve, reject, timer });
    });
  }

  /** 同步方法（bootstrap / 本地歌单等直接返回 JSON 字符串） */
  async function callSync(method, ...args) {
    const b = await init();
    if (typeof b[method] !== 'function') {
      throw new Error(`宿主方法不存在: ${method}`);
    }
    const raw = await unwrap(b[method](...args));
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw;
    if (parsed && parsed.ok === false) {
      throw new Error(parsed.error || '调用失败');
    }
    return parsed && 'data' in parsed ? parsed.data : parsed;
  }

  return { init, call, callSync, get bridge() { return bridge; } };
})();
