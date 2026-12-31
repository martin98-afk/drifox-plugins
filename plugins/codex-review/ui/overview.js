function state(c){
    if(c.merged)return icon("merge",16,"violet")+"已合并";
    if(c.state==="closed")return icon("close",16,"red")+"已关闭";
    return c.draft?icon("pr",16,"sub")+"草稿":icon("pr",16,"green")+"未关闭";
}
function header(){
    const c=current;
    const tally=c.plus!=null?`<span class="count"><span class="green">+${fmt(c.plus)}</span> <span class="red">−${fmt(c.minus)}</span></span>`:"";
    const submit=c.drafts.length || (!c.merged&&c.state!=="closed"&&c.tab==="diff");
    $("tools").innerHTML=btn("mobile",icon("back"),"ico","返回列表",'id="mobile"')+
        `<div class="pill">${btn("overview","概览",c.tab==="overview"?"active":"")}${btn("diff","差异 "+tally,c.tab==="diff"?"active":"")}</div>`+
        gap+(c.batch?.length?btn("preview","应用建议 · "+c.batch.length,"light"):"")+btn("comments",icon("chat")+esc(c.count),"pill","评论")+
        btn("options",icon("more",17),"pill dot","更多操作")+
        (submit?btn("review","提交审查"+(c.drafts.length?" · "+c.drafts.length:""),"primary"):btn("status",state(c),"pill","更改请求状态"));
}
function requestsBox(c){
    const checks=c.checks.filter(row=>row.state!=="skipped");
    const fail=checks.filter(check=>["failure","failed","timed_out","error"].includes(check.state));
    const label=c.checkError?"检查结果不完整":!checks.length?"未报告检查项":fail.length?`${fail.length} 项失败的检查`:
        checks.every(x=>["success","neutral","passed"].includes(x.state))?"检查已通过":`${checks.length} 项检查`;
    const reviewers=[...c.reviewers.map(x=>x.name),...c.teams];
    return `<div class="box">
        ${btn("status",state(c),"line")}
        ${btn("open",icon(c.provider,14)+esc(c.number),"line ref","在 "+c.provider+" 中打开")}
        ${btn("reviewer",icon("plus")+`<span class="grow cut">${esc(reviewers.join("、")||"请求审查")}</span>`,"line","请求审查")}
        ${btn("checks",icon(fail.length?"close":"circle",16,fail.length?"red":"")+label,"line dim")}
        ${btn("labels",icon("tag",16,"sub")+`<span class="grow cut">${esc(c.labels.join("、")||"无标签")}</span>`+icon("plus",16,"sub"),"line dim")}
    </div>`;
}
function discussion(row,id){
    const reply=row.kind==="line"||row.thread;
    const owner=account[current.provider]?.id&&account[current.provider].id===row.author.id;
    const editable=["line","comment"].includes(row.kind);
    const where=row.path&&row.line?btn("locate:"+id,esc(row.path)+":"+row.line,"link small sub","跳转到差异"):row.path?`<div class="small sub">${esc(row.path)}:${row.line||row.original||""}${row.line?"":" · 已过时"}</div>`:"";
    return `<div class="note"><div class="meta">${avatar(row.author)}${esc(row.author.name)} · ${since(row.time)}</div>
        ${where}<div class="text">${markdown(row.text)}</div>${suggestionsFor(row,id)}<div class="row">
        ${reply?btn("reply:"+id,"回复","dim"):""}${editable?btn("quote:"+id,"引用","dim")+ico("emotes:"+id,"smile","添加表情回应"):""}
        ${owner&&editable?btn("modify:"+id,"编辑","dim")+btn("erase:"+id,"删除","dim"):""}${row.resolvable?btn("resolve:"+id,row.resolved?"重新打开":"解决讨论","dim"):""}
        ${gap}${btn("attach:"+id,"添加到聊天","dim")}</div></div>`;
}
function events(c){
    const name=user=>user?.name===account[c.provider]?.name?"你":user?.name||"有人";
    const request=c.provider==="github"?"Pull Request":"合并请求";
    const rows=c.activity.map((x,id)=>({...x,idIndex:id}));
    if(c.find&&c.description.toLowerCase().includes(c.find))rows.push({kind:"event",time:c.created,symbol:"pr",text:"描述 · "+c.description});
    rows.push({kind:"event",time:c.created,symbol:"pr",text:name(c.author)+" 发起了此 "+request});
    if(c.merged)rows.push({kind:"event",time:c.merged,symbol:"merge",text:name(c.mergedBy)+" 合并了此 "+request});
    if(!c.commitRows&&c.timeline)rows.push(...c.timeline);
    else if(!c.commitRows&&c.commits)rows.push({kind:"commit",time:c.created,text:`${c.commits} 次提交`});
    if(c.commitRows)rows.push(...c.commitRows);
    rows.sort((a,b)=>Date.parse(b.time)-Date.parse(a.time));
    return rows.filter(x=>!c.filter||x.kind===c.filter||(c.filter==="comment"&&["review","line"].includes(x.kind)))
        .filter(x=>!c.find||[x.text,x.author?.name,x.path].join(" ").toLowerCase().includes(c.find))
        .map(row=>{
            const symbol=row.symbol||(row.kind==="commit"?"commit":"chat");
            let body=esc(row.text);
            if(row.kind==="review")body=esc(row.author.name)+" "+esc(labels[row.decision]||row.decision)+(row.text?"<br>"+body:"");
            if(row.kind==="commit"&&!row.sha)body=btn("commits",body,"link");
            const comment=["comment","line"].includes(row.kind);
            return `<div class="timeline"><span class="symbol">${icon(symbol,16,symbol==="merge"?"violet":"dim")}</span><div class="grow">${comment?discussion(row,row.idIndex):
                body+'<span class="dim"> · '+since(row.time)+'</span>'}</div></div>`;
        }).join("")||hint("暂无动态");
}
function fold(key,title){return btn("fold:"+key,icon(current[key]?"right":"down",12)+"<b>"+title+"</b>","fold")}
function overview(c){
    const author=c.author;
    const repo=c.repo.split("/").pop();
    return `<article class="overview"><h1>${esc(c.title)}</h1>
        <div class="meta wrap">${avatar(author)}<span>${esc(author.name)}</span>·<span>${esc(c.source)}</span>${icon("arrow",15,"sub")}<span>${esc(c.target)}</span>（${esc(repo)}） · ${since(c.created)}</div>
        ${requestsBox(c)}
        <div class="section">${fold("hideDescription","描述")}
        ${c.hideDescription?"":`<div class="description ${c.description?"":"sub"}">${markdown(c.description||"未提供描述")}</div>${btn("reactions",icon("smile"),"emoji","添加表情回应")}`}</div>
        <div class="section"><div class="foot">${fold("hideActivity","活动")}${gap}${ico("find","search","在描述和动态中搜索")}${ico("filter","filter","筛选活动")}</div>
        ${c.hideActivity?"":`
        ${c.searchOpen?`<div class="search">${icon("search")}<input id="find" placeholder="在描述和动态中搜索" value="${esc(c.find)}"></div>`:""}
        <div class="compose">${avatar(account[c.provider])}<textarea rows="1" id="comment" placeholder="留下评论" aria-label="留下公开评论">${esc(c.comment)}</textarea>
        ${btn("comment",icon("send"),"round","发表评论",c.comment.trim()?"":"disabled")}</div>
        <div id="events">${events(c)}</div>
        ${c.activityError?hint(c.activityError)+btn("activityRetry","重试"):""}
        ${c.moreActivity?btn("activityMore","加载更多活动"):""}${c.moreCommits?btn("commits","加载更多提交"):""}`}
        </div></article>`;
}
function render(keep=true){
    if(!current)return;
    const y=keep?$("content").scrollTop:0;
    header();
    const diff=current.tab==="diff";
    $("content").classList.toggle("wide",diff);
    $("content").innerHTML=diff?diffView(current):overview(current);
    $("content").scrollTop=y;
}
function comments(){
    const c=current;
    const rows=c.activity.map((x,i)=>({...x,i})).filter(x=>x.kind!=="event"&&x.text)
        .filter(x=>!c.commentFilter||(c.commentFilter==="code"&&x.path)||(c.commentFilter==="resolved"&&x.resolved)||(c.commentFilter==="open"&&x.resolved===false)||(c.commentFilter==="stale"&&x.path&&!x.line)||(c.commentFilter==="unread"&&!c.readIds.has(x.kind+":"+x.id)));
    $("drawer").hidden=false;$("drawer").dataset.view="comments";
    $("drawer").innerHTML=`<div class="row"><b>评论 · ${rows.length}</b>${gap}${btn("markRead","全部标为已读","dim small")}${ico("closeDrawer","close","关闭评论面板")}</div>
        <div class="toolbar">${[["","全部"],["code","代码"],["open","未解决"],["resolved","已解决"],["stale","已过时"],["unread","未读"]].map(([key,label])=>btn("commentFilter:"+key,label,c.commentFilter===key?"selected":"")).join("")}</div>`+
        rows.map(x=>discussion(x,x.i)).join("")+(c.activityError?hint(c.activityError)+btn("activityRetry","重试","option"):rows.length?"":hint("暂无评论"))+(c.moreActivity?btn("activityMore","加载更多"):"");
}
async function loadActivity(c,page=1){
    try{
        const result=await api("activity",{page},null,c);
        if(c!==current)return;
        c.activity=page===1?result.rows:c.activity.concat(result.rows);
        c.moreActivity=result.more;c.activityPage=page;c.activityError=result.warning||"";
    }catch(error){c.activityError=error.message}
    if(c===current){
        if(!$("drawer").hidden&&$("drawer").dataset.view==="comments")comments();
        if(!c.editing&&document.activeElement!==$("comment")&&document.activeElement!==$("find"))render();
    }
}
async function loadCommits(c){
    const page=(c.commitPage||0)+1;
    const result=await api("commits",{page},null,c);
    c.commitRows=(c.commitRows||[]).concat(result.rows);
    c.moreCommits=result.more;c.commitPage=page;
    if(c===current)render();
}
function menuOptions(b){
    const c=current;
    const pinnedNow=pinned.some(x=>x.url===c.url);
    popup(b,btn("open","在 "+(c.provider==="github"?"GitHub":"GitLab")+" 中打开")+
        btn("copyURL","复制链接")+btn("pin",pinnedNow?"取消置顶":"置顶")+
        btn("refresh","刷新")+btn("startPrivate","私下审查")+btn("commits","提交记录")+btn("review","提交审查")+btn("remote","平台草稿")+
        (!c.merged?"<hr>"+(c.state==="closed"?btn("confirm:reopen","重新打开"):
            btn(c.draft?"confirm:ready":"confirm:draft",c.draft?"标记为可供审查":"转为草稿")+btn("confirm:close","关闭请求")):""));
}
function status(b){
    const c=current;
    if(c.merged){popup(b,btn("open",icon("merge",15,"violet")+"已合并 · "+esc(c.number)));return}
    popup(b,c.state==="closed"?btn("confirm:reopen","重新打开"):
       (c.draft?btn("confirm:ready","标记为可供审查"):c.conflicts?hint("存在合并冲突"):btn("confirm:merge","合并"+(c.provider==="github"?" Pull Request":"合并请求")))+
       (c.auto?btn("confirm:cancelAuto","取消自动合并"):c.draft||c.conflicts?"":btn("confirm:auto","启用自动合并"))+
       btn("confirm:close","关闭请求"));
}
async function labelDialog(){
    const c=current;
    modal("标签",`<div class="row wrap">${c.labels.map((x,i)=>btn("unlabel:"+i,esc(x)+icon("close",12),"tag","移除标签")).join("")}</div>
        <input id="label" placeholder="搜索标签"><div id="labels">${hint("正在加载标签…")}</div>${footer("label","添加标签")}`);
    const values=await api("labels");
    if(!$("labels")||c!==current)return;
    $("label").oninput=()=>{
        c.catalog=values.filter(x=>!c.labels.includes(x)&&x.toLowerCase().includes($("label").value.toLowerCase()));
        $("labels").innerHTML=c.catalog.map((x,i)=>btn("pickLabel:"+i,esc(x),"option")).join("")||hint("未找到匹配的标签");
    };
    $("label").oninput();
}
