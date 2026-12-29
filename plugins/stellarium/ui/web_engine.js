// 仅接入原站当前页面。命令和回执由宿主主动轮询，不向远程网页暴露 Qt 对象。
(navigation => {
  'use strict'
  if (location.origin !== 'https://stellarium.com' || !location.pathname.startsWith('/sky/')) return
  if (window.driFoxSky) return
  const rad = Math.PI / 180
  const deg = 1 / rad
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms))
  const round = x => Math.round(x * 10000) / 10000
  const angle = x => round((x * deg % 360 + 360) % 360)
  const clean = x => String(x || '').replace(/^NAME /, '').trim()
  const key = x => clean(x).replace(/[\s’'‐-]/g, '').toLowerCase()
  const fail = message => { throw new Error(message) }
  const modules = {
    星座线: ['constellations', 'lines_visible'], 星座名: ['constellations', 'labels_visible'],
    星座绘图: ['constellations', 'images_visible'], 大气: ['atmosphere', 'visible'],
    地景: ['landscapes', 'visible'], 赤道网格: ['grid_equatorial', 'visible'],
    地平网格: ['grid_azimuthal', 'visible'], 夜视: ['core', 'night_view']
  }
  let st, store, core, home, active, reply
  function ready() {
    if (home) return true
    const props = document.getElementById('app')?.__vue_app__?.config.globalProperties
    st = props?.$stel
    store = props?.$store
    core = st?.core
    const canvas = document.getElementById('stel-canvas')
    if (!canvas || !store || !core || !Number.isFinite(core.utc) || !st.ctx || st.ctx.isContextLost()) return false
    // 原站只处理 mousewheel 和 DOMMouseScroll，Servo 发标准 wheel。缩放锚点使用画布坐标。
    canvas.addEventListener('wheel', event => {
      if (!event.deltaY || event.defaultPrevented || event.ctrlKey || event.metaKey) return
      const box = canvas.getBoundingClientRect()
      const pixels = event.deltaY * (event.deltaMode === 1 ? 24 : event.deltaMode === 2 ? box.height : 1)
      const steps = Math.max(-6, Math.min(6, -pixels / (40 * devicePixelRatio)))
      if (typeof st._swe_on_zoom !== 'function') return
      event.preventDefault()
      st._swe_on_zoom(1.05 ** (steps * 2), event.clientX - box.left, event.clientY - box.top)
    }, {passive: false})
    // SVG 遮罩在当前 Servo 中会显示成方块。保留原始 SVG、按钮和事件。
    const style = document.createElement('style')
    style.textContent = `
      .sw-icon {mask:none!important;-webkit-mask:none!important;background:var(--sw-icon) center/contain no-repeat!important}
      #sw-loader[hidden]{display:none!important}
      /* 原版 380px 的信息卡在分栏窗口内会遮住画布中央选中的天体。 */
      @media (max-width:900px) {
        .gui-container .object-card {width:40vw!important; padding:12px; font-size:12px}
        .object-card .object-title {font-size:17px}
        .object-card .object-info {grid-template-columns:78px minmax(0,1fr); gap:5px 8px; margin-top:12px}
        .object-card .object-aliases {font-size:12px; gap:2px 8px}
        .object-card .info-value {overflow-wrap:anywhere}
      }
      @media (max-width:610px), (max-height:590px) {
        .gui-container .object-card {width:calc(100vw - 24px)!important; max-height:30vh; overflow-y:auto!important}
        .object-card > .object-summary {flex:0 0 auto}
        .object-card > div:last-child[style*="absolute"] {position:static!important;align-self:flex-end}
      }`
    document.head.append(style)
    // 固定首次地点，避免代理出口的 IP 定位覆盖手选城市。仍可从原版地点面板启用自动定位。
    store.commit('setCurrentLocation', {short_name:'南京', country:'中国', lng:118.77778,
      lat:32.06167, alt:22, accuracy:1, tz:'Asia/Shanghai'})
    home = {}
    return true
  }
  function body(obj) {
    if (!obj?.v) return {}
    const info = obj.getInfo(st.observer) || {}
    const names = obj.displayNames() || []
    const out = {name:names[0] || obj.jsonData?.slug || '', designations:names.slice(0, 12).join(' · '),
      'object-type':obj.typeName(), iauConstellation:info.constellation, vmag:info.vmag}
    if (info.azalt) {
      out.altitude = round(info.azalt[1] * deg)
      out.azimuth = angle(info.azalt[0])
      out['above-horizon'] = info.azalt[1] > 0
    }
    if (info.radec_j2000) {
      out.raJ2000 = angle(info.radec_j2000[0])
      out.decJ2000 = round(info.radec_j2000[1] * deg)
    }
    return out
  }
  function snapshot() {
    const loc = store.state.currentLocation
    const layers = {}
    for (const [label,[mod,field]] of Object.entries(modules)) layers[label] = !!st[mod]?.[field]
    return {backend:'web', location:{name:loc.short_name, region:loc.country, latitude:round(core.latitude * deg),
      longitude:round(core.longitude * deg), altitude:core.elevation, timezone:loc.tz},
      time:{utc:new Date((core.utc - 40587)*86400000).toISOString(), jday:core.utc+2400000.5,
        timerate:core.time_speed/86400}, fov:round(core.fov * deg),
      direction:{azimuth:angle(core.yaw),altitude:round(core.pitch*deg)}, object:body(core.selection), layers}
  }
  async function poll(query, fn, valid) {
    try {
      const end = Date.now()+11000
      while (!query.poll()) {
        if (!valid() || Date.now()>end) fail('星表查询超时，请稍后重试。')
        await delay(65)
      }
      return fn(query.results(),query)
    } finally { query.delete() }
  }
  async function object(name, valid, list=false) {
    const hit = await poll(st.search(name+' max_results:18'), (rows,q) => {
      if (list) return rows.map(row=>({name:clean(row.names?.[0] || row.slug), names:row.names?.slice(0,6)}))
      const i = rows.findIndex(row=>key(row.slug)===key(name) || row.names?.some(n=>key(n)===key(name)))
      if (i<0) fail('未找到精确匹配的天体 '+name+'，请先搜索名称或编号。')
      return {obj:q.resultObj(i),row:rows[i]}
    },valid)
    if (list) return hit
    if (!hit.obj) {
      const data = hit.row.model_data || {}
      for (let i=0; i<35 && valid(); i++) {
        const obj = st.resolveObjBySlug(hit.row.slug, data.ra, data.de)
        if (obj) return {obj}
        await delay(140)
      }
      fail('目标数据还未载入，请稍后重试。')
    }
    // resultObj 在 WASM 里额外 retain 一次，调用方用完后释放这次引用。
    return {obj:hit.obj,release:()=>hit.obj.destroy()}
  }
  async function cities(place, valid) {
    const list = await poll(st.cities.searchName(place.name,30),rows=>rows,valid)
    return list.map(row=>({id:[row.name,row.region||row.country].filter(Boolean).join(', '),
      name:row.name, country:row.country, code:row.country_code, region:row.region, lat:row.lat, lng:row.lon,
      alt:row.elevation||0, tz:row.timezone}))
  }
  async function locationFor(args,valid) {
    if (args.coordinates) {
      const [lat,lng] = args.coordinates
      const match = await poll(st.cities.searchNearest(lng,lat,100), rows=>rows[0],valid)
      return {short_name:lat+'°, '+lng+'°', country:match?.country||'', lat,lng,alt:0,tz:match?.timezone,accuracy:1}
    }
    if (!args.city) return
    const p = args.city
    const rows = await cities(p, valid)
    let matches = rows.filter(r=>p.id ? key(p.id)===key(r.id) : key(p.name)===key(r.name))
    if (p.code) matches = matches.filter(r=>p.code===r.code && (!p.region || r.region?.includes(p.region)))
    if (matches.length!==1 && !(p.code && matches.length)) {
      fail('请使用完整地点或坐标。候选地点有 '+(rows.slice(0,4).map(r=>r.id).join(' / ')||'0 个'))
    }
    const row=matches[0]
    return {short_name:p.label||row.name,country:row.country,lat:row.lat,lng:row.lng,alt:row.alt,tz:row.tz,accuracy:1}
  }
  function layers(values) {
    for (const [name,val] of Object.entries(values||{})) {
      const [mod,field]=modules[name]
      if (st[mod][field]!==val) st[mod][field]=val
    }
  }
  function turn(az,alt) {
    core.lock=0
    core.selection=0
    core.yaw=az*rad
    core.pitch=alt*rad
  }
  async function change(args,valid) {
    const loc=await locationFor(args, valid)
    const hit=args.target && await object(args.target,valid)
    try {
      if (!valid()) fail('操作已取消。')
      if (loc) {
        store.commit('setCurrentLocation',loc)
        await Promise.resolve()
      }
      if (args.running!==undefined) core.time_speed=args.running?1:0
      if (args.mjd!==undefined) st.setTime(args.mjd==='now'?Date.now()/86400000+40587:args.mjd)
      layers(args.layers)
      if (args.heading) turn(...args.heading)
      if (hit) {
        core.selection=hit.obj
        st.pointAndLock(hit.obj,0.42)
      }
      if (args.fov!==undefined) st.zoomTo(args.fov*rad,0.4)
      await delay(hit||args.fov!==undefined?650:150)
      return snapshot()
    } finally { if (hit) hit.release?.() }
  }
  async function execute(op, args, valid) {
    if (!home.state) home={state:snapshot(),location:{...store.state.currentLocation}}
    switch(op) {
      case 'status': return snapshot()
      case 'view': return change(args,valid)
      case 'objects': return {候选:await object(args.keyword,valid,true)}
      case 'cities': return {候选:await cities(args.city,valid)}
      case 'info': {
        const hit=await object(args.keyword,valid)
        try { const {location,time}=snapshot(); return {object:body(hit.obj),location,time} }
        finally { hit.release?.() }
      }
      case 'tour': {
        const rows=await Promise.all(args.names.map(async ([target,name])=>{
          const hit=await object(name,valid)
          try { const {altitude,azimuth}=body(hit.obj); return {target,altitude,azimuth} }
          finally { hit.release?.() }
        }).map(p=>p.catch(()=>null)))
        if (rows.every(x=>!x)) fail('星表还在载入，稍后请重试。')
        return {targets:rows.filter(x=>x?.altitude>0).sort((a,b)=>b.altitude-a.altitude),
          unavailable:args.names.filter((_,i)=>!rows[i]).map(([k])=>k),说明:'仅按模拟高度角筛选，未考虑日光、天气和光污染。'}
      }
      case 'restore': {
        const s=home.state
        store.commit('setCurrentLocation',{...home.location})
        await Promise.resolve()
        st.setTime(s.time.jday-2400000.5)
        core.time_speed=s.time.timerate*86400
        turn(s.direction.azimuth,s.direction.altitude)
        core.fov=s.fov*rad
        layers(s.layers)
        await delay(180)
        return snapshot()
      }
      default: fail('不支持的星图操作。')
    }
  }
  window.driFoxSky={
    navigation,
    ready() {
      if (!ready()) return false
      if (!store.state.initComplete) return false
      if (!home.state) home={state:snapshot(),location:{...store.state.currentLocation}}
      return true
    },
    request(id, op, args) {
      if (active!==id) {
        active=id
        reply=null
        const valid=()=>active===id
        execute(op,args,valid).then(data=>{if(valid()) reply={data}}).catch(error=>{
          if(valid()) reply={error:String(error?.message||'星图操作失败。').slice(0,350)}
        })
      }
      return JSON.stringify(reply)
    },
    cancel(id) { if (active===id) {active=null; reply=null} }
  }
})
