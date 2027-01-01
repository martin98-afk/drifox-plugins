let recording=false, debounce;
function saveDrafts(c){
    api("drafts",{drafts:c.drafts,review:c.review,viewed:Array.from(c.seen),read:Array.from(c.readIds)},null,c).catch(e=>toast(e.message));
}
async function select(url,tab="overview"){
    if(sending||working)return toast("请等待当前操作完成，或先停止私下审查。");
    if(recording)return toast("请先结束录音");
    const id=++sequence;
    if(current)current.privateText=$("private").value;
    current=null;dismiss();
    document.body.classList.add("open");
    $("drawer").hidden=true;$("composer").hidden=true;
    $("tools").innerHTML=btn("mobile",icon("back"),"ico","返回列表",'id="mobile"');
    $("content").innerHTML=hint("正在加载审查…");
    try{
        const data=await rpc("detail",{url});
        if(id!==sequence)return;
        const key=JSON.stringify([data.url,data.head,data.base]);
        const saved=memory.get(key);
        const c=current={...data,tab,filesTotal:data.files,files:[],filePage:0,moreFiles:true,
            limit:30,folded:new Set(),seen:new Set(data.viewed||[]),readIds:new Set(data.read||[]),long:new Set(),filterPath:"",
            activity:[],commentFilter:"",filter:"",find:"",drafts:data.drafts||[],review:data.review||"",comment:"",
            privateText:"",chat:[],pages:new Set()};
        if(saved){
            for(const field of ["comment","privateText","chat","attachment","hideActivity","hideDescription","seen","batch"]){
                c[field]=saved[field];
            }
            if(saved.local===data.local){
                for(const field of ["files","filePage","moreFiles","finalPage","limit","folded","long","filterPath","pages","editing"]){
                    c[field]=saved[field];
                }
                if(c.provider==="gitlab"){c.plus=saved.plus;c.minus=saved.minus}
            }
        }
        memory.delete(key);memory.set(key,c);
        if(memory.size>5)memory.delete(memory.keys().next().value);
        recent=[short(c),...recent.filter(x=>x.url!==c.url)].slice(0,12);remember();
        $("private").value=c.privateText;
        $("composer").hidden=false;
        list();render(false);composer();
        if(!c.files.length&&(tab==="diff"||c.provider==="gitlab"))loadFiles(c);
        loadActivity(c);
        if(c.provider==="github")api("checks").then(rows=>{c.checks=rows}).catch(()=>{c.checkError=true})
            .finally(()=>{if(c===current&&c.tab==="overview"&&document.activeElement!==$("comment")&&document.activeElement!==$("find"))render()});
    }catch(error){
        if(id!==sequence)return;
        $("content").innerHTML=`<div class="center"><h2>无法加载此代码审查</h2>${hint(error.message)}${btn("retry","重试","primary")}</div>`;
        $("content").querySelector("button").onclick=()=>select(url,tab);
    }
}
async function publish(action,values={}){
    const c=current;
    if(sending)return;
    if(!account[c.provider])return toast("请先从左上方设置连接账号。访客草稿和账号草稿分别保存。");
    sending=true;
    document.querySelectorAll("#modal button,#content .compose button,.note button").forEach(b=>b.disabled=true);
    try{
        const result=await api("publish",{action,...values});
        if(action==="review"){
            c.drafts.splice(0,result.sent);
            if(!result.partial||result.summarySent)c.review="";
            saveDrafts(c);
        }
        if(action==="apply")c.batch=[];
        if(action==="line")c.editing=null;
        if(action==="comment")c.comment="";
        dismiss();
        toast(result.warning||({review:"已提交审查",comment:"已发表评论",line:"已发表评论",reply:"已发布回复"}[action]||"已更新"));
        sending=false;
        if(["line","reply","resolve","comment","review","editComment","delete","emote"].includes(action)){
            c.count=Math.max(0,c.count+(action==="review"?result.sent:action==="delete"?-1:["resolve","editComment","emote"].includes(action)?0:1));
            render();loadActivity(c);
        }else select(c.url,c.tab);
    }catch(error){toast(error.message+" 请在重试前检查平台上的状态。")}
    finally{
        sending=false;
        document.querySelectorAll("#modal button,#content .compose button,.note button").forEach(b=>b.disabled=false);
    }
}
function composer(){
    const c=current;
    if(!c)return;
    $("attachment").innerHTML=c.attachment?btn("detach",`<span class="cut">${esc(c.attachment.title)}</span>`+icon("close",12),"tag"):"";
    $("ghost").hidden=!!$("private").value||working;
    $("privateActions").innerHTML=ico("plus","plus","附加上下文")+
        (c.chat.length?btn("chat","关联的聊天","small dim"):"")+gap+ico("privateSettings","settings","私下审查设置")+
        ico("mic","mic",recording?"停止并转写":"语音输入",recording?"record":"")+
        (working?btn("stop","■","round","停止审查"):btn("private",icon("send",18),"round","发送私下审查请求",$("private").value.trim()?"":"disabled"));
    placeChat();
}
function placeChat(){
    const box=$("composer");
    if(box.hidden)return;
    const reserve=Math.min(box.offsetHeight+24,Math.max(28,innerHeight-245));
    $("drawer").style.setProperty("--chat-bottom",reserve+"px");
    $("content").style.paddingBottom=Math.max(158,box.offsetHeight+46)+"px";
}
window.addEventListener("resize",placeChat);
function showChat(){
    const c=current;
    $("drawer").hidden=false;$("drawer").dataset.view="chat";
    placeChat();
    $("drawer").innerHTML=`<div class="row chatbar"><b>关联的聊天</b>${gap}${ico("closeDrawer","close","关闭")}</div>`+
        c.chat.map(x=>`<div class="note"><b>${esc(x.title)}</b><div class="text">${markdown(x.text)}</div></div>`).join("");
    $("drawer").scrollTop=$("drawer").scrollHeight;
}
async function privateReview(){
    const c=current;
    if(working||sending||!$("private").value.trim())return;
    if(c.loadingFiles)return toast("正在加载差异，请稍后重试");
    if(!c.files.length&&(!prefs.allFiles||c.attachment?.path))await loadFiles(c);
    if(c!==current||working)return;
    if(c.fileError&&!prefs.allFiles)return toast(c.fileError);
    const paths=c.files.filter(f=>f.patch&&(!c.attachment?.path||c.attachment.path===f.name)).map(f=>f.name);
    const all=!!prefs.allFiles&&!c.attachment?.path;
    if(!all&&!paths.length)return toast("所选范围尚未加载可用补丁，请先在差异页加载。");
    const prompt=$("private").value.trim();
    const history=c.chat.filter(x=>x.turn).slice(-2).map(x=>x.turn);
    c.chat.push({title:"你",text:prompt});
    const scopeText=all?"全部可用补丁":`${paths.length} / ${c.filesTotal} 个文件`;
    const note={title:"DriFox · "+scopeText,text:"正在准备私下审查…"};
    c.chat.push(note);
    const input={paths,all,prompt,history,instructions:prefs.instructions||"",attachment:c.attachment?.text||""};
    working=true;c.attachment=null;c.privateText="";$("private").value="";$("private").style.height="42px";composer();showChat();
    try{
        const result=await api("private",input,progress=>{
            if(typeof progress==="string")note.text=progress;
            else{
                note.title="DriFox · "+progress.model+" · "+scopeText;
                if(progress.count>1){
                    note.text="正在等待分批审查确认…";
                    modal("分批审查",`<p>本次差异预计调用 ${esc(progress.model)} 共 ${progress.count} 次，每批分别生成报告。确认后开始消耗模型用量。</p><div id="confirmBatches">${footer("approveBatches","开始审查")}</div>`);
                }
            }
            if(!$("drawer").hidden&&$("drawer").dataset.view==="chat")showChat();
        });
        note.text=result.text;
        if(!result.partial)note.turn={question:prompt,answer:result.text};
    }catch(e){note.text=e.message}
    finally{
        if($("confirmBatches"))$("layer").hidden=true;
        working=false;composer();
        if($("drawer").dataset.view==="chat"&&!$("drawer").hidden)showChat();
        else toast("私下审查已结束，请在关联的聊天中查看。");
    }
}
function attach(title,text,path){
    $("drawer").hidden=true;current.attachment={title,text,path};composer();$("private").focus();
}
function diffSettings(b){
    popup(b,[["split","并排差异"],["wrap","自动换行"],["word","突出显示行内变化"],["spaces","隐藏空白更改"],["imports","隐藏导入更改"],["unviewed","仅显示未查看"],["foldTests","默认折叠测试文件"]]
        .map(([key,title])=>btn("pref:"+key,(prefs[key]?icon("check"):"")+title)).join(""));
}
async function act(button,extend=false){
    const [cmd,arg]=button.dataset.act.split(":");
    const c=current,i=Number(arg),row=c?.activity[i];
    $("menu").hidden=true;
    if(cmd==="dismiss"){dismiss();return}
    if(cmd==="stop"){await rpc("stop");return}
    if(cmd==="approveBatches"){$("layer").hidden=true;await rpc("approveBatches");return}
    if(cmd==="mobile"){document.body.classList.remove("open");return}
    if(cmd==="display"){displayDialog();return}
    if(["compact","visibility","up","down"].includes(cmd)){displayOption(cmd,arg);return}
    if(cmd==="settings"){settings(button);return}
    if(cmd==="table"){inboxTable();return}
    if(cmd==="tableGroup"){inboxTable(arg);return}
    if(sending&&!["dismiss","closeDrawer"].includes(cmd))return toast("正在提交，请稍候。");
    if(cmd.startsWith("github")&&(working||sending||recording))return toast("请等待当前操作完成");
    if(cmd==="githubAccount"){await githubAccount();return}
    if(cmd==="githubSource"){await useGithub(arg,c);return}
    if(cmd==="githubLogin"){await signInGithub(c);return}
    if(cmd==="devicePage"){await rpc("devicePage");return}
    if(cmd==="copyDevice"){await rpc("copy",{text:$("deviceCode").textContent});toast("已复制验证码");return}
    if(cmd==="githubLogout"){
        modal("退出 GitHub 登录","<p>移除此插件在本机保存的 @"+esc(github.saved)+" 授权，保留审查草稿和 DriFox 个人账号。</p>"+footer("githubForget","退出登录"));
        return;
    }
    if(cmd==="githubForget"){
        await rpc("githubLogout");
        await useGithub(github.source==="oauth"?"guest":github.source,c);return;
    }
    if(cmd==="credentials"){
        if(working||sending)return toast("请等待当前操作完成");
        if(await rpc("credentials",{provider:arg})){await init();if(c)await select(c.url,c.tab)}
        return;
    }
    if(cmd==="reload"){await init();if(c)await select(c.url,c.tab);return}
    if(cmd==="scope"){
        scope=arg;$("query").placeholder=scope==="gitlab"?"搜索或粘贴合并请求链接":"搜索或粘贴 Pull Request 链接";
        $("query").value="";await loadList();return;
    }
    if(cmd==="group"){
        if(!groups[arg]?.length&&!["recent","pinned"].includes(arg)){toast("暂无审查请求");return}
        if(folded.has(arg))folded.delete(arg);else folded.add(arg);
        list();return;
    }
    if(cmd==="refreshList"||cmd==="moreSearch"){await loadList(lastSearch,cmd==="moreSearch");return}
    if(cmd==="select"){await select(listing[i].url);return}
    if(!c)return;
    switch(cmd){
    case "overview":case "diff":
        c.tab=cmd;render(false);if(cmd==="diff"&&!c.files.length)await loadFiles(c);break;
    case "options":menuOptions(button);break;
    case "open":await api("open");break;
    case "copyURL":await rpc("copy",{text:c.url});toast("已复制链接");break;
    case "pin":
        pinned=pinned.some(x=>x.url===c.url)?pinned.filter(x=>x.url!==c.url):[short(c),...pinned];remember();list();break;
    case "refresh":await select(c.url,c.tab);break;
    case "comments":comments();break;
    case "closeDrawer":$("drawer").hidden=true;break;
    case "markRead":for(const x of c.activity)c.readIds.add(x.kind+":"+x.id);saveDrafts(c);comments();break;
    case "commentFilter":c.commentFilter=arg;comments();break;
    case "status":status(button);break;
    case "startPrivate":$("private").focus();if(!$("private").value)$("private").value="私下审查此内容：查找缺陷和回归问题。";composer();break;
    case "confirm":confirmStatus(c,arg);break;
    case "run":await publish(arg,{mergeMethod:document.querySelector('input[name="mergeMethod"]:checked')?.value});break;
    case "labels":await labelDialog();break;
    case "unlabel":await publish("unlabel",{text:c.labels[i]});break;
    case "pickLabel":$("label").value=c.catalog[i];break;
    case "label":await publish("label",{text:$("label").value});break;
    case "reviewer":reviewers(c);break;
    case "unreviewer":await publish("unreviewer",{team:i>=c.reviewers.length,text:c.reviewers[i]?.name||c.teams[i-c.reviewers.length]});break;
    case "request":await publish("reviewer",{text:$("reviewer").value});break;
    case "checks":modal("检查",c.checks.map(x=>`<div class="line"><span class="grow">${esc(x.name)}</span><small>${esc(x.state)}</small></div>`).join("")||hint("未报告检查项"));break;
    case "reactions":reactions(button);break;
    case "emotes":reactions(button,i);break;
    case "react":{
        const index=button.dataset.act.split(":")[2];
        if(index==null)await publish("reaction",{text:arg});
        else{
            const note=c.activity[index];
            await publish("emote",{text:arg,kind:note.kind,id:note.id});
        }
        break;
    }
    case "fold":c[arg]=!c[arg];render();break;
    case "find":c.searchOpen=!c.searchOpen;c.find="";c.hideActivity=false;render();$("find")?.focus();break;
    case "filter":popup(button,[["","全部动态"],["comment","所有评论"],["commit","提交记录"],["event","事件"]].map(([key,title])=>btn("filterBy:"+key,title)).join(""));break;
    case "filterBy":c.filter=arg;render();if(arg==="commit"&&!c.commitRows)await loadCommits(c);break;
    case "activityMore":case "activityRetry":await loadActivity(c,cmd==="activityMore"?c.activityPage+1:1);break;
    case "commits":c.tab="overview";c.hideActivity=false;c.filter="commit";await loadCommits(c);break;
    case "comment":await publish("comment",{text:c.comment});break;
    case "source":await fullFile(c,c.files[i]);break;
    case "batch":case "applyOne":{
        const change=row.changes[+button.dataset.act.split(":")[2]];
        const items=c.batch||(c.batch=[]);
        const j=items.findIndex(v=>v.key===change.key);
        if(j<0)items.push({key:change.key,text:change.text});
        else if(cmd==="batch")items.splice(j,1);
        render();
        if(!$("drawer").hidden)comments();
        if(cmd==="applyOne")await preview(c);
        break;
    }
    case "preview":await preview(c);break;
    case "clear":c.batch=[];dismiss();render();if(!$("drawer").hidden)comments();break;
    case "changeSuggestion":c.batch[i].text=$("change-"+i).value;await preview(c);break;
    case "commitSuggestions":await publish("apply",{batch:c.batch,message:$("commitTitle").value});break;
    case "modify":case "erase":changeComment(row,cmd==="erase");break;
    case "editComment":case "delete":{
        const note=c.targetNote;
        await publish(cmd,{id:note.id,kind:note.kind,previous:note.text,text:$("edited")?.value||""});break;
    }
    case "reply":case "quote":startReply(row,cmd==="quote");break;
    case "replyTo":{
        const note=c.targetNote,text=$("reply").value;
        if(!note.thread&&note.kind!=="line")await publish("comment",{text});
        else await publish("reply",{id:c.provider==="github"?note.reply||note.id:note.thread,text});
        break;
    }
    case "resolve":await publish("resolve",{id:row.thread,resolved:!row.resolved});break;
    case "filesMore":c.limit+=30;await loadFiles(c);break;
    case "tree":fileTree(c);break;
    case "jump":await locate(c,c.paths?c.paths[i]:c.files[i].name);break;
    case "locate":await locate(c,row.path,row.line,row.old);break;
    case "expandList":c.limit+=30;render();break;
    case "collapse":c.folded=c.folded.size===c.files.length?new Set():new Set(c.files.map((_,n)=>n));render();break;
    case "file":if(c.folded.has(i))c.folded.delete(i);else c.folded.add(i);render();break;
    case "full":c.long.add(i);render();break;
    case "seen":{
        const name=c.files[i].name;
        if(c.seen.has(name))c.seen.delete(name);else {c.seen.add(name);c.folded.add(i)}
        saveDrafts(c);render();break;
    }
    case "diffOptions":diffSettings(button);break;
    case "pref":prefs[arg]=!prefs[arg];remember();render();break;
    case "line":beginNote(i,Number(button.dataset.act.split(":")[2]),null,extend);break;
    case "cancelInline":c.editing=null;render();break;
    case "suggest":c.editing.text+="\n```suggestion\n"+c.editing.value+"\n```";$("inline").value=c.editing.text;$("inline").focus();break;
    case "pending":saveNote();break;
    case "direct":await publish("line",c.editing);break;
    case "edit":{
        const draft=c.drafts[i];
        if(!c.files.some(f=>f.name===draft.path))await loadFiles(c,draft.page||1);
        if(c!==current)return;
        const file=c.files.findIndex(x=>x.name===draft.path);
        if(file<0){toast("请在差异页加载此文件后编辑");break}
        beginNote(file,draft.index,i);break;
    }
    case "remove":c.drafts.splice(i,1);saveDrafts(c);render();if(!$("layer").hidden)reviewDialog();break;
    case "review":reviewDialog();break;
    case "remote":await remoteDrafts(c);break;
    case "sendRemote":await publish("sendRemote",{expected:c.remote,text:$("remoteBody")?.value||"",decision:document.querySelector('input[name="remoteDecision"]:checked')?.value});break;
    case "confirmDrop":modal("放弃平台草稿",hint("将在平台永久删除刚才展示的待提交评论，本地草稿不受影响。")+footer("dropRemote","确认放弃"));break;
    case "dropRemote":await publish("dropRemote",{expected:c.remote});break;
    case "discard":modal("放弃审查",hint("本次审查中的所有待处理评论都将被永久删除")+footer("discardAll","放弃"));break;
    case "discardAll":c.drafts=[];c.review="";saveDrafts(c);dismiss();render();break;
    case "submit":await publish("review",{text:c.review,decision:document.querySelector('input[name="decision"]:checked').value,drafts:c.drafts});break;
    case "plus":popup(button,btn("attachPR","附加请求描述")+btn("comments","选择评论")+btn("diff","选择代码行"));break;
    case "attach":attach(row.author.name+" 的评论",row.text,row.path);break;
    case "attachLine":attach(c.editing.path+":"+c.editing.line,c.editing.value,c.editing.path);break;
    case "attachPR":attach(c.title,c.description);break;
    case "detach":c.attachment=null;composer();break;
    case "privateSettings":{
        const model=await rpc("reviewModel");
        if(c!==current)return;
        modal("私下审查",`<p>审查模型　<b>${esc(model)}</b></p>
            <p>默认跟随当前 DriFox 会话，可在插件设置中单独选择模型。所选补丁、引用和最近两轮审查对话会发给该模型，不会自动发布到仓库。</p>
            <label><input id="allFiles" type="checkbox" ${prefs.allFiles?"checked":""}>加载全部可用补丁（指定单个文件时优先使用该文件）</label>
            <textarea id="instructions" placeholder="我的自定义审查说明" rows="4">${esc(prefs.instructions)}</textarea>`+footer("instructions","保存"));break;
    }
    case "instructions":prefs.allFiles=$("allFiles").checked;prefs.instructions=$("instructions").value;remember();dismiss();break;
    case "chat":showChat();break;
    case "private":await privateReview();break;
    case "mic":{
        let result;
        try{result=await rpc("mic")}catch(e){recording=false;composer();throw e}
        recording=!!result.active;
        if(result.text)$("private").value+=result.text;
        if(recording)toast("正在录音，再次点击后由语音输入插件转写。");
        composer();break;
    }
    }
}
document.addEventListener("click",event=>{
    const button=event.target.closest("[data-act]");
    if(button)act(button,event.shiftKey).catch(e=>toast(e.message));
    else if(event.target===$("layer"))dismiss();
    else if(!$("menu").contains(event.target))$("menu").hidden=true;
});
function search(){
    clearTimeout(debounce);
    const value=$("query").value.trim();
    if(/^https?:\/\//i.test(value))return select(value);
    const ref=/^(?:([\w./-]+))?([#!])(\d+)$/.exec(value);
    if(ref){
        const provider=ref[2]==="#"?"github":"gitlab";
        const repo=ref[1]||(projectRef?.provider===provider&&projectRef.repo);
        if(!repo)return toast("请同时提供仓库名和编号");
        return select("https://"+provider+".com/"+repo+(provider==="github"?"/pull/":"/-/merge_requests/")+ref[3]);
    }
    return loadList(value);
}
document.addEventListener("input",event=>{
    const t=event.target,c=current;
    if(t.id==="query"){
        clearTimeout(debounce);
        const value=t.value.trim().toLowerCase();
        if(/^https:\/\/(github|gitlab)\.com\//.test(value)&&/\/(pull|merge_requests)\/\d+/.test(value)){
            debounce=setTimeout(search,450);
        }else{
            for(const b of document.querySelectorAll(".entry")){
                b.hidden=!!value&&!(b.title+" "+b.textContent).toLowerCase().includes(value);
            }
            if(!value&&groups.search)loadList();
        }
    }
    if(!c)return;
    if(t.id==="comment"){
        c.comment=t.value;t.style.height="auto";t.style.height=t.scrollHeight+"px";
        t.nextElementSibling.disabled=!t.value.trim();
    }
    if(t.id==="body"){c.review=t.value;saveDrafts(c)}
    if(t.id==="inline")c.editing.text=t.value;
    if(t.id==="find"){c.find=t.value.toLowerCase();$("events").innerHTML=events(c)}
    if(t.id==="paths"){c.filterPath=t.value;$("files").innerHTML=fileList(c)}
    if(t.id==="private"){
        c.privateText=t.value;t.style.height="auto";t.style.height=Math.max(t.scrollHeight,42)+"px";composer();
    }
});
document.addEventListener("keydown",event=>{
    if(event.isComposing)return;
    const t=event.target;
    if(event.key==="Escape"){
        if(!$("layer").hidden||!$("menu").hidden)dismiss();
        else if(!$("drawer").hidden)$("drawer").hidden=true;
        else if(t.id==="query"){t.value="";search()}
        else if(current?.editing){current.editing=null;render()}
    }
    if(event.key==="Tab"&&t.id==="private"&&!t.value){
        event.preventDefault();t.value="私下审查此内容：查找缺陷和回归问题。";composer();
    }
    if(event.key!=="Enter")return;
    if(t.id==="query")search();
    if(t.id==="private"&&!event.shiftKey){event.preventDefault();privateReview().catch(e=>toast(e.message))}
    if((event.metaKey||event.ctrlKey)&&t.id==="comment"){event.preventDefault();publish("comment",{text:current.comment})}
    if((event.metaKey||event.ctrlKey)&&t.id==="inline"){event.preventDefault();saveNote()}
});
$("settings").innerHTML=icon("settings");
$("searchBox").insertAdjacentHTML("afterbegin",icon("search"));
new QWebChannel(qt.webChannelTransport,channel=>{host=channel.objects.reviewHost;init()});
