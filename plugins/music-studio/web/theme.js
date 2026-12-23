/* ═══════════════════════════════════════════════════════════════
   主题与封面主色
   宿主注入基础色；封面主色由 JS 从图片采样后写入 CSS 变量，
   让整个界面随当前曲目氛围变化。
   ═══════════════════════════════════════════════════════════════ */

/* ═══════════════════════════════════════════════════════════════
   封面降采样
   各平台 CDN 都支持尺寸参数，原图常是 1024² 甚至更大（解码后 4MB+/张）。
   按显示场景取缩略图：行内 38px → 120，卡片 118~148px → 200，
   详情 132px → 300，歌词背景 → 120（模糊放大后与原图观感一致）。
     - 网易云：?param=NyN
     - QQ：只有 150/300/500 三档规格（T002R300x300M000）
     - B 站：@Nw_Nh.jpg（追加或替换已有 @ 后缀）
   ═══════════════════════════════════════════════════════════════ */
function coverUrl(url, size) {
  if (!url) return '';
  const px = Math.max(64, Math.min(600, Math.round(size || 200)));
  let u;
  try {
    u = new URL(url);
  } catch (e) {
    return url;
  }
  const host = (u.hostname || '').toLowerCase();
  try {
    if (host.endsWith('.music.126.net')) {
      const cur = u.searchParams.get('param') || '';
      const m = /^(\d+)y(\d+)$/.exec(cur);
      const target = m ? Math.min(Math.max(+m[1], +m[2]), px) : px;
      u.searchParams.set('param', `${target}y${target}`);
      return u.toString();
    }
    if (host === 'y.gtimg.cn' || host.endsWith('.qq.com')) {
      const slot = px <= 200 ? 150 : px <= 300 ? 300 : 500;
      return url.replace(/R\d+x\d+M000/, `R${slot}x${slot}M000`);
    }
    if (host.endsWith('hdslb.com')) {
      u.pathname = u.pathname.replace(/@[^/]*$/, '') + `@${px}w_${px}h.jpg`;
      return u.toString();
    }
  } catch (e) {
    // 解析失败就退回原图
  }
  return url;
}

const Theme = (() => {
  let current = { dark: true };

  /** 解析 #rrggbb / rgb() 为 [r,g,b]。 */
  function parseColor(c) {
    if (!c) return null;
    const hex = /^#([0-9a-f]{6})$/i.exec(c.trim());
    if (hex) {
      const n = parseInt(hex[1], 16);
      return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    }
    const rgb = /rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i.exec(c);
    if (rgb) return [+rgb[1], +rgb[2], +rgb[3]];
    return null;
  }

  function toHex(rgb) {
    return '#' + rgb.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('');
  }

  /**
   * 从主色派生 hover 与渐变副色。
   * hover：整体提亮 12%；副色：色相偏 +40° 方向（往紫/青走），
   * 保持与主色同族但不撞色。
   */
  function deriveAccent(accent) {
    const rgb = parseColor(accent);
    if (!rgb) return { hover: accent, alt: accent };
    const [r, g, b] = rgb;
    const hover = toHex([r + (255 - r) * 0.18, g + (255 - g) * 0.18, b + (255 - b) * 0.18]);
    // 副色：把最强的通道压低、最弱的抬高，得到同明度的邻近色
    const max = Math.max(r, g, b);
    const min = Math.min(r, g, b);
    const alt = toHex([
      r + (max - r) * 0.35 + (b - r) * 0.25,
      g + (min - g) * 0.15,
      b + (max - b) * 0.35 + (r - b) * 0.25,
    ]);
    return { hover, alt };
  }

  function apply(theme) {
    current = theme || { dark: true };
    const root = document.documentElement;
    const dark = theme.dark !== false;

    // 宿主色 → CSS 变量
    if (theme.font_family) root.style.setProperty('--font', `"${theme.font_family}", -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif`);
    if (theme.font_size) root.style.setProperty('--font-size', `${theme.font_size}px`);
    if (theme.accent) {
      root.style.setProperty('--accent', theme.accent);
      // 从宿主 accent 派生 hover 与渐变副色，保证整站跟随宿主主题色
      const derived = deriveAccent(theme.accent);
      root.style.setProperty('--accent-hover', derived.hover);
      root.style.setProperty('--accent-alt', derived.alt);
    }

    if (dark) {
      root.style.setProperty('--bg', '#0e1116');
      root.style.setProperty('--bg-elevated', '#161b22');
      root.style.setProperty('--bg-card', '#1b212a');
      root.style.setProperty('--bg-hover', '#232b36');
      root.style.setProperty('--bg-active', '#2b3542');
      root.style.setProperty('--text', theme.text_primary || 'rgba(255,255,255,0.92)');
      root.style.setProperty('--text-2', theme.text_secondary || 'rgba(255,255,255,0.58)');
      root.style.setProperty('--text-3', 'rgba(255,255,255,0.62)');
      root.style.setProperty('--border', theme.border || 'rgba(255,255,255,0.09)');
      root.style.setProperty('--border-strong', 'rgba(255,255,255,0.16)');
      root.style.setProperty('--chrome-bg', 'rgba(14, 17, 22, 0.72)');
      root.style.setProperty('--toast-bg', 'rgba(28, 34, 44, 0.96)');
      root.style.setProperty('--tint-1', 'rgba(255, 255, 255, 0.04)');
      root.style.setProperty('--tint-2', 'rgba(255, 255, 255, 0.12)');
      root.style.setProperty('--tint-3', 'rgba(255, 255, 255, 0.14)');
      root.style.setProperty('--tint-4', 'rgba(255, 255, 255, 0.26)');
      root.style.setProperty('--cover-fallback', 'rgba(255, 255, 255, 0.22)');
      root.style.setProperty('--overlay-btn', 'rgba(0, 0, 0, 0.55)');
      root.style.setProperty('--shadow-1', 'rgba(0, 0, 0, 0.32)');
      root.style.setProperty('--shadow-2', 'rgba(0, 0, 0, 0.5)');
      root.style.setProperty('--shadow-3', 'rgba(0, 0, 0, 0.44)');
      root.style.setProperty('--shadow-4', 'rgba(0, 0, 0, 0.4)');
      document.body.classList.remove('light');
    } else {
      root.style.setProperty('--bg', '#f4f6f9');
      root.style.setProperty('--bg-elevated', '#ffffff');
      root.style.setProperty('--bg-card', '#ffffff');
      root.style.setProperty('--bg-hover', '#eef1f6');
      root.style.setProperty('--bg-active', '#e3e8f0');
      root.style.setProperty('--text', theme.text_primary || 'rgba(0,0,0,0.88)');
      root.style.setProperty('--text-2', theme.text_secondary || 'rgba(0,0,0,0.52)');
      root.style.setProperty('--text-3', 'rgba(0,0,0,0.60)');
      root.style.setProperty('--border', theme.border || 'rgba(0,0,0,0.08)');
      root.style.setProperty('--border-strong', 'rgba(0,0,0,0.14)');
      // 浅色主题：顶栏/播放器用半透明白，与浅色内容区连成一片
      root.style.setProperty('--chrome-bg', 'rgba(255, 255, 255, 0.82)');
      root.style.setProperty('--toast-bg', 'rgba(255, 255, 255, 0.98)');
      // 浅色下所有「白色叠加」都要翻成「黑色叠加」，否则完全不可见
      root.style.setProperty('--tint-1', 'rgba(0, 0, 0, 0.035)');
      root.style.setProperty('--tint-2', 'rgba(0, 0, 0, 0.08)');
      root.style.setProperty('--tint-3', 'rgba(0, 0, 0, 0.10)');
      root.style.setProperty('--tint-4', 'rgba(0, 0, 0, 0.18)');
      root.style.setProperty('--cover-fallback', 'rgba(0, 0, 0, 0.16)');
      root.style.setProperty('--overlay-btn', 'rgba(255, 255, 255, 0.82)');
      root.style.setProperty('--shadow-1', 'rgba(0, 0, 0, 0.10)');
      root.style.setProperty('--shadow-2', 'rgba(0, 0, 0, 0.16)');
      root.style.setProperty('--shadow-3', 'rgba(0, 0, 0, 0.14)');
      root.style.setProperty('--shadow-4', 'rgba(0, 0, 0, 0.12)');
      document.body.classList.add('light');
    }

    refreshIcons(document.body);
  }

  let iconRefreshTimer = null;
  const iconRefreshRoots = [];
  // 图标原始模板（未烤色）。不能存成 SVG 的 DOM 属性：Servo 下只要元素上某个
  // 属性的值含原始 `<`、`>`、`"`（模板 HTML 正是这种），整个 SVG 会完全不绘制。
  const iconTemplates = new WeakMap();

  /** 把 root 加入待烤队列，等按钮 color 过渡结束后统一烤色。 */
  function refreshIcons(root) {
    if (!root || !root.querySelectorAll) return;
    if (iconRefreshRoots.indexOf(root) < 0) iconRefreshRoots.push(root);
    if (iconRefreshTimer !== null) return;
    // .ctrl-btn 等写了 transition: all 220ms：主题/状态切换后 color 会从旧值
    // 平滑过渡到新值，此时立刻读 getComputedStyle 拿到的是中间色，烤死后卡住。
    // 实测过渡约 220ms 完成，留 280ms 余量。连续切换由同一个定时器合并。
    iconRefreshTimer = setTimeout(function () {
      iconRefreshTimer = null;
      const roots = iconRefreshRoots.splice(0, iconRefreshRoots.length);
      for (let i = 0; i < roots.length; i++) bakeIcons(roots[i]);
    }, 280);
  }

  /**
   * 把 SVG 里写着的 currentColor 烤成当前实际颜色，再 clone 替换节点。
   *
   * Servo 不会因为 CSS color / 变量变化重绘已经渲染好的 SVG（computed style 变了，
   * 画面停在首次栅格化的颜色），表现为浅色主题下按钮图标还是白色。宿主的
   * kit_js 同样用 clone + 显式属性绕开这一点。
   *
   * 只处理显式写了 currentColor 的 SVG（内联 ICONS 与控制条静态节点都是这种），
   * 已经烤成具体色值的节点没有匹配项，重复调用是幂等的。
   */
  function bakeIcons(root) {
    const nodes = root.querySelectorAll('svg');
    for (let i = 0; i < nodes.length; i++) {
      const svg = nodes[i];
      // 首次遇到 currentColor 时记下原始模板；已烤过的节点在 iconTemplates 里
      // 存着模板，状态色变化（active / liked）后可从模板重新生成，不会被旧色钉死。
      let tpl = iconTemplates.get(svg);
      if (!tpl) {
        if (!hasCurrentColor(svg)) continue;
        tpl = svg.outerHTML;
      }
      let color = '';
      try {
        color = getComputedStyle(svg).color || '';
      } catch (e) {
        color = '';
      }
      if (!color || color === 'currentcolor') continue;
      const holder = document.createElement('div');
      holder.innerHTML = bakeTemplate(tpl, color);
      const fresh = holder.firstElementChild;
      if (!fresh) continue;
      iconTemplates.set(fresh, tpl);
      if (svg.parentNode) svg.parentNode.replaceChild(fresh, svg);
    }
  }

  /** 把模板里的 currentColor 替换成具体色值。 */
  function bakeTemplate(tpl, color) {
    return String(tpl || '').replace(/currentColor/g, color);
  }

  function hasCurrentColor(svg) {
    if ((svg.getAttribute('fill') || '') === 'currentColor') return true;
    if ((svg.getAttribute('stroke') || '') === 'currentColor') return true;
    return !!svg.querySelector('[fill="currentColor"], [stroke="currentColor"]');
  }

  /**
   * 从封面图提取主色，写入 --cover-a / --cover-b。
   * 用 canvas 采样 + 加权平均，避免取到纯黑/纯白的边角像素。
   * 跨域图片会污染 canvas，所以只在同源或允许 CORS 时生效；
   * 失败静默回退到默认色。
   */
  function applyCoverColor(imgUrl) {
    if (!imgUrl) return;
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      try {
        const size = 24;
        const canvas = document.createElement('canvas');
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, size, size);
        const data = ctx.getImageData(0, 0, size, size).data;

        let r = 0, g = 0, b = 0, count = 0;
        for (let i = 0; i < data.length; i += 4) {
          const pr = data[i], pg = data[i + 1], pb = data[i + 2], pa = data[i + 3];
          if (pa < 128) continue;
          // 跳过极暗与极亮像素，它们不反映封面色调
          const lum = (pr * 0.299 + pg * 0.587 + pb * 0.114);
          if (lum < 22 || lum > 238) continue;
          r += pr; g += pg; b += pb; count++;
        }
        if (count < 8) return;
        r = Math.round(r / count);
        g = Math.round(g / count);
        b = Math.round(b / count);

        const dark = current.dark !== false;
        // 暗色主题下压暗并降饱和，避免刺眼
        const mix = (v, target, t) => Math.round(v + (target - v) * t);
        const a = dark ? mix(r, 18, 0.62) : mix(r, 240, 0.72);
        const ag = dark ? mix(g, 22, 0.62) : mix(g, 242, 0.72);
        const ab = dark ? mix(b, 30, 0.62) : mix(b, 248, 0.72);
        const b2 = dark ? mix(r, 10, 0.86) : mix(r, 250, 0.88);
        const b2g = dark ? mix(g, 12, 0.86) : mix(g, 250, 0.88);
        const b2b = dark ? mix(b, 18, 0.86) : mix(b, 252, 0.88);

        const root = document.documentElement;
        root.style.setProperty('--cover-a', `rgb(${a}, ${ag}, ${ab})`);
        root.style.setProperty('--cover-b', `rgb(${b2}, ${b2g}, ${b2b})`);
      } catch (e) {
        // canvas 被跨域污染，静默忽略
      }
    };
    img.onerror = () => {};
    // 取色只需要 24×24 的采样，用缩略图避免再解一张原图（原图解码 4MB+）
    img.src = coverUrl(imgUrl, 64);
  }

  return { apply, applyCoverColor, refreshIcons, bakeTemplate };
})();
