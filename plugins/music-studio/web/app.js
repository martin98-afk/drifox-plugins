/* ═══════════════════════════════════════════════════════════════
   启动入口
   顺序：初始化 DOM → 连宿主桥 → 拉初始数据 → 恢复状态 → 渲染市场
   ═══════════════════════════════════════════════════════════════ */

(async function boot() {
  UI.init();

  // 1. 连宿主桥
  let boot;
  try {
    await Bridge.init();
    boot = await Bridge.callSync('bootstrap');
  } catch (e) {
    console.error('[boot] 宿主桥连接失败', e);
    document.getElementById('viewMarket').innerHTML = `
      <div class="state-box">
        ${UI.ICONS.error}
        <h4>无法连接宿主</h4>
        <p>${UI.esc(e.message || '请重新打开播放器')}</p>
      </div>`;
    return;
  }

  // 2. 写入初始状态
  Store.setQuiet({
    providers: boot.providers || [],
    provider: boot.default_provider || 'netease',
    playlists: boot.playlists || [],
    config: boot.config || { precheck: false, search_limit: 30, volume: 70 },
  });
  (boot.favorites || []).forEach((k) => Store.get().favorites.add(k));

  // 3. 接上宿主音频事件，再恢复播放状态（不自动播）
  await Player.attach();
  await Player.restore(boot.state || {});

  // 4. 音源选择器
  renderProviderDropdown();

  // 5. 应用默认视图
  UI.switchView('market');
  await Market.load();

  // 构建标记写进 DOM，用户与排障时能直接确认宿主加载的是哪一版
  if (boot.build) {
    document.body.setAttribute('data-build', boot.build);
    console.log('[boot] build', boot.build);
  }

  // 6. 绑定歌词滚动锁
  UI.bindLyricScrollLock();

  // 7. 监听状态变化做局部刷新
  Store.subscribe((state, changed) => {
    if (changed.includes('provider')) {
      // 详情页内容属于旧音源，留着会「标题 A 源、播放 B 源」，
      // 直接退回来源视图，让用户在新音源下重新选。
      if (state.view === 'detail' && Market.backFromDetail) {
        Market.backFromDetail();
      }
      Market.invalidate();
      Market.load();
      renderProviderDropdown();
    }
  });

  console.log('[boot] 播放器就绪');
})();

// ── 音源选择器 ──────────────────────────────────────────────
function renderProviderDropdown() {
  const s = Store.get();
  const dropdown = document.getElementById('providerDropdown');
  const nameEl = document.getElementById('providerName');
  const dotEl = document.getElementById('providerDot');

  const current = s.providers.find((p) => p.id === s.provider);
  nameEl.textContent = current ? shortName(current.name) : '音源';
  dotEl.classList.toggle('offline', current ? !current.stream : true);

  dropdown.innerHTML = s.providers.map((p) => `
    <div class="dropdown-item ${p.id === s.provider ? 'selected' : ''}" data-provider="${UI.esc(p.id)}">
      <span>${UI.esc(p.name)}</span>
      <span class="meta">${p.stream ? '可播放' : '仅浏览'}</span>
    </div>`).join('') + `
    <div class="dropdown-note">${UI.esc(current ? current.note : '')}</div>`;

  UI.$$('.dropdown-item', dropdown).forEach((item) => {
    item.addEventListener('click', () => {
      const id = item.dataset.provider;
      if (id === Store.get().provider) {
        dropdown.classList.remove('open');
        return;
      }
      Store.set({ provider: id });
      dropdown.classList.remove('open');
      UI.toast(`已切换到 ${(Store.get().providers.find((p) => p.id === id) || {}).name || id}`);
    });
  });
}

function shortName(name) {
  if (!name) return '音源';
  // 「网易云音乐」→「网易云」，「Internet Archive」→「Archive」
  if (name.startsWith('网易云')) return '网易云';
  if (name.startsWith('QQ')) return 'QQ 音乐';
  if (name.startsWith('Internet')) return 'Archive';
  return name;
}
