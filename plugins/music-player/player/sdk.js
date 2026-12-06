/* DriFox 工作区的宿主接口。 */
(() => {
  const listeners = new Set();
  const themeListeners = new Set();
  function applyTheme(appearance) {
    const dark = appearance === 'dark';
    const palette = dark
      ? ['#28333b','#323f49','#e5edf1','#aebfc8','#97aab4','#a5c3d1','#52616c']
      : ['#f3f5f7','#f8f9fb','#343c43','#667681','#88959e','#7e99a8','#dce2e7'];
    const root = document.documentElement;
    root.dataset.appearance = appearance;
    if (location.pathname.includes('/hanako-simple-player/')) ['bg','bg-card','text','text-muted','text-light','accent','border'].forEach((k,i) =>
      root.style.setProperty('--' + k, palette[i]));
    themeListeners.forEach(fn => fn({appearance}));
  }
  window.drifoxTheme = applyTheme;
  applyTheme(new URLSearchParams(location.search).get('hana-theme-appearance') || 'light');
  async function call(action, fields) {
    const res = await fetch('/host/call', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...fields})});
    const data = await res.json();
    if (!res.ok) throw Error(data.error || res.statusText);
    return data.result;
  }
  function subscribe(set, fn) { set.add(fn); return () => set.delete(fn); }
  if (window.drifoxSavedSettings) {
    const saved = window.drifoxSavedSettings;
    for (const [key,value] of Object.entries(saved)) localStorage.setItem(key,value);
    const put = Storage.prototype.setItem, remove = Storage.prototype.removeItem;
    let tail = Promise.resolve();
    function persist() {
      const value = {...saved};
      tail = tail.catch(() => {}).then(() => call('set',{key:'classic-browser-settings',value}));
    }
    Storage.prototype.setItem = function(key,value) {
      put.call(this,key,value);
      if (this === localStorage && !['hanako_audio_playlist','hana_audio_play_lock'].includes(key)) {
        saved[key] = String(value); persist();
      }
    };
    Storage.prototype.removeItem = function(key) {
      remove.call(this,key);
      if (this === localStorage && key in saved) {delete saved[key]; persist();}
    };
  }
  const events = new EventSource('/host/events');
  events.onmessage = event => listeners.forEach(fn => fn(JSON.parse(event.data)));
  const storage = {get:key=>call('get',{key}),set:(key,value)=>call('set',{key,value}),
    onChanged:fn=>subscribe(listeners,fn)};
  const external = args => call('external',{args});
  const sdk = {ready(){}, storage:{global:storage},
    theme:{getSnapshot:()=>({appearance:document.documentElement.dataset.appearance}),subscribe:fn=>subscribe(themeListeners,fn)},
    resources:{pick:args=>call('pick',{args}), open:args=>external(args.resource)},
    clipboard:{writeText:text=>call('copy',{args:{text}})}, external:{open:external},
    ui:{resize(){}}, surface:{getContext:()=>({slot:'window'})},
    envelope:{getSnapshot:()=>({width:innerWidth,height:innerHeight}),subscribe(fn){
      const resize = () => fn({width:innerWidth,height:innerHeight});
      addEventListener('resize',resize); return () => removeEventListener('resize',resize);
    }}};
  window.__hana = window.hana = sdk;
  window.dispatchEvent(new Event('hana-sdk-ready'));
})();
