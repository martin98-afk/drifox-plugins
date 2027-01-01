"use strict";
const $=id=>document.getElementById(id);
const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const shapes={
    file:"M5 2h10l4 4v16H5zM14 2v5h5M8 11h8M8 15h8",
    tree:"M4 3v15h5M4 8h5M10 5h10v6H10zM10 15h10v6H10z",
    settings:"M3 6h10m5 0h3M3 18h3m5 0h10M13 6a2.5 2.5 0 105 0 2.5 2.5 0 10-5 0M6 18a2.5 2.5 0 105 0 2.5 2.5 0 10-5 0",
    search:"M3 10a7 7 0 1014 0 7 7 0 10-14 0m12 5 6 6",
    filter:"M3 6h18M6 12h12m-9 6h6",right:"M9 5l7 7-7 7",back:"M15 5l-7 7 7 7",
    down:"M5 9l7 7 7-7",arrow:"M4 12h16m-7-7 7 7-7 7",
    chat:"M4 16a9 9 0 1112 4 11 11 0 01-8 0l-5 1z",plus:"M12 4v16M4 12h16",
    merge:"M6 4v13m2-10c2 6 5 8 9 8M4 4a2 2 0 104 0 2 2 0 10-4 0M4 19a2 2 0 104 0 2 2 0 10-4 0M17 15a2 2 0 104 0 2 2 0 10-4 0",
    pr:"M6 7v10M4 5a2 2 0 104 0 2 2 0 10-4 0M4 19a2 2 0 104 0 2 2 0 10-4 0M16 19a2 2 0 104 0 2 2 0 10-4 0M18 17V9q0-4-4-4h-2m2-2-2 2 2 2",
    commit:"M2 12h5m10 0h5M7 12a5 5 0 1010 0 5 5 0 10-10 0",
    circle:"M2.5 12a9.5 9.5 0 1019 0 9.5 9.5 0 10-19 0",more:"M5 12h.2M12 12h.2M19 12h.2",
    tag:"M3 12l9-9h7l2 2v7l-9 9q-2 2-4 0l-5-5q-2-2 0-4M15 8a1 1 0 102 0 1 1 0 10-2 0",
    smile:"M12 3a9 9 0 109 9M9 10h.2m5.6 0h.2M9 15q3 3 6 0m4-13v6m-3-3h6",
    send:"M12 20V4m-7 7 7-7 7 7",mic:"M9 6a3 3 0 016 0v6a3 3 0 01-6 0zM5 11a7 7 0 0014 0m-7 7v3",
    close:"M5 5l14 14m0-14L5 19",check:"M4 12l5 5L20 6",gitlab:"M2 14l3-11 3 8h8l3-8 3 11-10 8zM8 11l4 11 4-11",
    github:"M12 .7A11.5 11.5 0 008.4 23c.6.1.8-.2.8-.6v-2.2c-3.3.7-4-1.4-4-1.4-.5-1.3-1.3-1.7-1.3-1.7-1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1 1.8 2.7 1.3 3.4 1 .1-.7.4-1.3.7-1.6-2.6-.3-5.3-1.3-5.3-5.7 0-1.3.5-2.3 1.2-3.1-.1-.4-.5-1.6.1-3.1 0 0 1-.3 3.2 1.2a11 11 0 015.8 0C17 4.8 18 5.1 18 5.1c.6 1.5.2 2.7.1 3.1.8.8 1.2 1.8 1.2 3.1 0 4.4-2.7 5.4-5.3 5.7.4.4.8 1.1.8 2.2v3.2c0 .4.2.7.8.6A11.5 11.5 0 0012 .7Z"
};
const icon=(name,size=16,cls="")=>`<svg class="${cls}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="${name==="github"?"currentColor":"none"}" stroke="currentColor" stroke-width="${name==="github"?0:name==="more"?3.2:1.65}" stroke-linecap="round" stroke-linejoin="round"><path d="${shapes[name]}"/></svg>`;
const btn=(action,body,cls="",title="",extra="")=>`<button data-act="${action}" class="${cls}" title="${esc(title)}" ${title?'aria-label="'+esc(title)+'"':""} ${extra}>${body}</button>`;
const ico=(action,name,title,cls="")=>btn(action,icon(name),"ico "+cls,title);
const avatar=user=>`<span class="avatar">${esc(user?.name?.slice(0,1)||"你")}${user?.avatar?`<img alt="" referrerpolicy="no-referrer" src="${esc(user.avatar)}">`:""}</span>`;
const gap='<span class="grow"></span>';
const hint=text=>`<div class="hint">${esc(text)}</div>`;
const fmt=n=>n>=10000?Math.round(n/10000)+"万":n;
function since(value) {
    const n=(Date.now()-Date.parse(value))/1000;
    for(const [unit,t] of [["年",31536000],["个月",2592000],["周",604800],["天",86400],["小时",3600],["分钟",60]]){
        if(n>=t)return Math.floor(n/t)+" "+unit+"前";
    }
    return "刚刚";
}
let projectRef=null, github={}, loginAttempt=null;
let host, serial=0, toastTimer, account={}, groups={}, recent=[], pinned=[], current=null;
let requests=new Map(), prefs={}, listing=[], scope="", sequence=0, searching=0, sending=false, working=false;
const memory=new Map(), folded=new Set(), sections={pinned:"置顶",created:"我创建的",requested:"待我审查",team:"需要我的团队审查",project:"当前仓库",merged:"最近合并",recent:"最近查看",search:"搜索结果"};
const labels={APPROVED:"已批准",CHANGES_REQUESTED:"已要求修改",COMMENTED:"已评论",DISMISSED:"已忽略"};
function toast(text){
    clearTimeout(toastTimer);
    $("toast").textContent=text;
    $("toast").hidden=false;
    toastTimer=setTimeout(()=>$("toast").hidden=true,4200);
}
function rpc(name,data={},progress=null){
    return new Promise((resolve,reject)=>{
        const id=++serial;
        requests.set(id,{resolve,reject,progress});
        host.action(id,name,JSON.stringify(data));
    });
}
window.receiveReview=(id,type,value)=>{
    if(!id){
        if(type==="theme")document.documentElement.classList.toggle("dark",value);
        if(type==="reload")init();
        if(type==="cancelMic"){recording=false;composer()}
        return;
    }
    const job=requests.get(id);
    if(!job)return;
    if(type==="progress"){job.progress?.(value);return}
    requests.delete(id);
    if(type==="error")job.reject(new Error(value));else job.resolve(value);
};
function api(name,extra={},progress=null,c=current) {
    return rpc(name,{url:c.url,head:c.head,base:c.base,...extra},progress);
}
function popup(b,html){
    const m=$("menu");
    m.innerHTML=html;
    m.hidden=false;
    const rect=b.getBoundingClientRect();
    m.style.left=Math.max(6,Math.min(innerWidth-m.offsetWidth-7,rect.left))+"px";
    m.style.top=Math.max(6,Math.min(innerHeight-m.offsetHeight-7,rect.bottom+5))+"px";
    if(rect.top>innerHeight/2)m.style.top=Math.max(6,rect.top-m.offsetHeight-4)+"px";
}
function modal(title,html){
    $("modal").innerHTML=`<div class="row"><h2>${esc(title)}</h2>${gap}${ico("dismiss","close","关闭")}</div>`+html;
    $("layer").hidden=false;
    $("modal").querySelector("input,textarea")?.focus();
}
const footer=(cmd,label)=>`<div class="row">${gap}${btn("dismiss","取消")}${btn(cmd,label,"primary")}</div>`;
function dismiss(){
    if(loginAttempt){
        loginAttempt=null;
        rpc("cancelLogin").catch(e=>toast(e.message));
        $("modal").replaceChildren();
    }
    if(!$("layer").hidden&&$("confirmBatches"))rpc("stop").catch(e=>toast(e.message));
    $("layer").hidden=true;$("menu").hidden=true;
}
function settings(b){
    popup(b,["","github","gitlab"].map((item,i)=>btn("scope:"+item,(scope===item?icon("check"):"")+["全部平台","GitHub","GitLab"][i])).join("")+
        "<hr>"+btn("githubAccount",icon("github")+esc(account.github?.name||"连接 GitHub")+(github.method==="drifox"?gap+'<span class="sub">DriFox</span>':""))+
        btn("credentials:gitlab",icon("gitlab")+esc(account.gitlab?.name||"连接 GitLab"))+
        "<hr>"+btn("table","收件箱")+btn("display","显示选项")+btn("reload","刷新列表"));
}
async function githubAccount(){
    github=await rpc("githubAccount");
    const titles={oauth:"GitHub OAuth",drifox:"DriFox 登录",token:"个人访问令牌",cli:"GitHub CLI",guest:"访客模式"};
    const active=account.github?"@"+account.github.name+" · "+titles[github.method]:"当前以访客身份浏览";
    const note=github.login?"使用 DriFox 账号时，由主程序访问 GitHub，插件只接收审查数据。":
        github.supported?"也可以复用 DriFox「个人信息」里已登录的 GitHub 账号。":"当前 DriFox 未提供 GitHub 登录接口，请更新主程序并确认插件权限。";
    const choice=(key,label,available=true)=>btn("githubSource:"+key,esc(label)+gap+
        (github.source===key?icon("check"):""),"option","",available?"":"disabled");
    modal("GitHub 账号","<p>"+esc(active)+"</p>"+
        (github.login?choice("drifox","使用 DriFox 登录 · @"+github.login):"")+
        (github.saved?choice("oauth","GitHub OAuth · @"+github.saved):"")+
        (github.supported?btn("githubLogin",icon("github")+(github.saved?"重新授权 GitHub":"使用 GitHub 登录"),"option")+
        "<p>将在浏览器中请求仓库读写权限。独立授权只用于代码审查，不会开启云同步。</p>":"")+
        (github.saved?btn("githubLogout","退出此插件的 GitHub 登录","option"):"")+
        "<p>"+esc(note)+"</p><hr>"+
        choice("auto","自动选择")+
        choice("cli","使用 GitHub CLI",github.cli)+
        btn("credentials:github","管理个人访问令牌"+gap+icon("right"),"option")+
        choice("guest","仅浏览公开请求")+
        "<p>自动选择依次使用已保存的个人访问令牌、DriFox 登录、GitHub CLI。切换方式会保留各账号的本地草稿。</p>"+
        '<div class="row">'+gap+btn("reload","刷新列表")+"</div>");
}
async function useGithub(source,c){
    await rpc("githubSource",{source});
    await init();
    if(c)await select(c.url,c.tab);
}
async function signInGithub(c){
    const attempt={};
    loginAttempt=attempt;
    modal("使用 GitHub 登录",'<p id="deviceMessage">正在向 GitHub 申请一次性验证码…</p>'+
        '<div id="deviceControls" hidden><div class="row"><h2 id="deviceCode"></h2>'+gap+btn("copyDevice","复制验证码")+'</div>'+
        '<p>只在 github.com/login/device 输入此验证码。授权完成后，审查列表会自动刷新。</p></div>'+
        '<div class="row">'+btn("dismiss","取消")+gap+btn("devicePage","打开 GitHub","primary","","hidden")+'</div>');
    let login;
    try{
        login=await rpc("githubLogin",{},code=>{
            if(loginAttempt!==attempt)return;
            $("deviceMessage").textContent="请在浏览器中确认登录，等待 GitHub 授权…";
            $("deviceCode").textContent=code;
            $("deviceControls").hidden=false;
            $("modal").querySelector('[data-act="devicePage"]').hidden=false;
        });
    }catch(error){
        if(loginAttempt!==attempt)return;
        loginAttempt=null;
        modal("GitHub 登录未完成","<p>"+esc(error.message)+"</p>"+footer("githubLogin","重试"));
        return;
    }
    if(loginAttempt!==attempt)return;
    loginAttempt=null;
    $("modal").replaceChildren();
    dismiss();
    await useGithub("oauth",c);
    if(account.github?.name===login)toast("已登录 GitHub · @"+login);
}
function short(item){
    return Object.fromEntries(["url","title","updated","created","number","repo","author","provider","merged","state"].map(k=>[k,item[k]]));
}
function list(){
    listing=[];
    const data=groups.search?groups:{...groups,pinned,recent};
    let html="";
    $("inbox").classList.toggle("dense",!!prefs.compact);
    for(const key of (groups.search?["search"]:prefs.order||Object.keys(sections))){
        if(prefs.hidden?.includes(key))continue;
        const name=sections[key];
        if(!(key in data))continue;
        const entries=data[key].filter(x=>!scope||x.provider===scope);
        if(!entries.length&&(key==="recent"||key==="pinned"||key==="merged"))continue;
        const collapsed=folded.has(key)||!entries.length;
        html+=btn("group:"+key, name+(collapsed?icon("right",13):""),"group");
        if(!collapsed) for(const entry of entries){
            const id=listing.push(entry)-1;
            html+=btn("select:"+id,`<div class="row"><div class="entryTitle grow">${esc(entry.title)}</div>${entry.state==="closed"&&!entry.merged?icon("close",13,"red"):""}</div>
            <div class="meta">${avatar(entry.author)}<span class="cut">${esc(entry.author.name)} · ${since(entry.updated||entry.created)}</span></div>`,
            "entry"+(current?.url===entry.url?" active":""),entry.repo+" "+entry.number+" · "+entry.title);
        }
    }
    if(!listing.length)html+=hint(groups.search?"未找到匹配的请求":Object.keys(account).length?"暂无审查请求":"粘贴公开请求链接，或连接账号以查看审查列表。");
    if(groups.search&&groups.search.length>=30)html+=btn("moreSearch","显示更多","option");
    if(!groups.search&&!listing.length){
        if(!account.github&&github.supported&&scope!=="gitlab"){
            html+=btn("githubLogin",icon("github")+"使用 GitHub 登录","option")+
                hint("在浏览器中授权仓库读写，仅用于审查。");
        }
        if(!Object.keys(account).length)html+=btn("settings","连接账号","option");
    }
    $("inbox").innerHTML=html;
}
let searchPage=1,lastSearch="";
async function loadList(query="",more=false){
    const n=++searching;
    if(!more){lastSearch=query;searchPage=1;$("inbox").innerHTML=hint("正在加载审查…")}
    try {
        const res=await rpc("inbox",{query,provider:scope,page:more?searchPage+1:1});
        if(n!==searching)return;
        if(more){groups.search.push(...(res.groups.search||[]));searchPage++}
        else groups={...res.groups,...(query&&!res.groups.search?{search:[]}: {})};
        list();
        if(res.errors.length)$("inbox").insertAdjacentHTML("beforeend",hint(res.errors.join("\n"))+btn("refreshList","重试","option"));
    }catch(error){if(n===searching)$("inbox").innerHTML=hint(error.message)+btn("refreshList","重试","option")}
}
function remember(){
    rpc("save",{pinned,recent,prefs}).catch(e=>toast(e.message));
}
async function init(){
    if(working||sending){toast("请等待当前操作完成");return}
    const connection=++sequence;
    current=null;account={};pinned=[];recent=[];listing=[];searching++;groups={};memory.clear();dismiss();clearTimeout(debounce);
    $("drawer").hidden=true;$("inbox").innerHTML=hint("正在连接…");
    $("query").value="";$("composer").hidden=true;$("tools").innerHTML="";
    $("content").innerHTML=`<div class="center">${icon("pr",34,"sub")}<h2>选择审查请求</h2><p>从左侧选择请求，或粘贴 GitHub Pull Request 或 GitLab 合并请求链接。</p></div>`;
    try{
        const res=await rpc("connect");
        if(connection!==sequence)return;
        github=res.github;projectRef=res.project;account=res.accounts;recent=res.recent||[];pinned=res.pinned||[];prefs=res.prefs||{};
        if(res.errors.length)toast(res.errors.join("\n"));
        await loadList();
    }catch(error){if(connection===sequence)$("inbox").innerHTML=hint(error.message)+btn("reload","重试","option")}
}
function markdown(value){
    return esc(value).split("```").map((piece,index)=>{
        if(index%2)return "<pre>"+piece.replace(/^[a-z0-9_-]*\n/i,"")+"</pre>";
        return piece.replace(/^#{1,6} (.+)$/gm,"<b>$1</b>").replace(/\*\*(.+?)\*\*/g,"<b>$1</b>").replace(/`([^`\n]+)`/g,"<code>$1</code>");
    }).join("");
}
