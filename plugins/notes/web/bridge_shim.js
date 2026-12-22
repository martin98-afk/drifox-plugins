(function () {
  "use strict";
  /**
   * DriFox 适配层：给原版 CodeFox sidebar-note views/app.js 提供 window.pluginBridge。
   * - invoke(channel, payload) → QWebChannel 调 Python 桥；app.getAppearance 在 Python 侧直接返回。
   * - on(event, cb) → 接收 Python 推的 appearance:changed / workspace:changed 信号。
   */
  const listeners = new Map();
  let hostPromise = null;

  function emit(event, payload) {
    const list = listeners.get(event);
    if (!list) return;
    for (const fn of list) {
      try { fn(payload); } catch (error) { console.error("[pluginBridge]", error); }
    }
  }

  function parseMaybeJson(value) {
    if (typeof value !== "string") return value;
    try { return JSON.parse(value); } catch (_) { return value; }
  }

  function ensureHost() {
    if (hostPromise) return hostPromise;
    hostPromise = new Promise((resolve, reject) => {
      if (!window.qt || !window.qt.webChannelTransport) {
        reject(new Error("宿主桥不可用"));
        return;
      }
      if (typeof QWebChannel !== "function") {
        reject(new Error("QWebChannel 客户端未加载"));
        return;
      }
      try {
        new QWebChannel(window.qt.webChannelTransport, (channel) => {
          const host = channel.objects.noteHost;
          if (!host) { reject(new Error("宿主桥对象 noteHost 未注册")); return; }
          if (host.appearanceChanged && typeof host.appearanceChanged.connect === "function") {
            host.appearanceChanged.connect((raw) => emit("appearance:changed", parseMaybeJson(raw)));
          }
          if (host.workspaceChanged && typeof host.workspaceChanged.connect === "function") {
            host.workspaceChanged.connect((raw) => emit("workspace:changed", parseMaybeJson(raw)));
          }
          if (host.toast && typeof host.toast.connect === "function") {
            host.toast.connect((raw) => emit("toast", parseMaybeJson(raw)));
          }
          resolve(host);
        });
      } catch (error) {
        reject(error);
      }
    });
    return hostPromise;
  }

  window.pluginBridge = {
    invoke(channel, payload) {
      const body = JSON.stringify({
        channel: String(channel || ""),
        payload: payload && typeof payload === "object" ? payload : {},
      });
      return ensureHost()
        .then((host) => host.invoke(body))
        .then((raw) => {
          let data = raw;
          if (typeof raw === "string") {
            try { data = JSON.parse(raw); } catch (_) { throw new Error("宿主返回格式错误"); }
          }
          if (data && data.ok) return data.data;
          throw new Error((data && data.error) || "请求失败");
        });
    },
    on(event, callback) {
      if (!event || typeof callback !== "function") return;
      if (!listeners.has(event)) listeners.set(event, []);
      listeners.get(event).push(callback);
    },
    off(event, callback) {
      const list = listeners.get(event);
      if (!list) return;
      const index = list.indexOf(callback);
      if (index >= 0) list.splice(index, 1);
    },
  };

  // 供 Python 用 runJavaScript 主动推事件（备用通道，与 QWebChannel 信号二选一）
  window.__drifoxEmit = emit;
})();
