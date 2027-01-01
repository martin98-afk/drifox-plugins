function displayDialog(){
    const order=prefs.order||Object.keys(sections).filter(k=>k!=="search");
    modal("显示选项",'<b>视图</b><div class="row">'+
        [false,true].map((v,n)=>btn("compact:"+n,n?"紧凑":"详细",!!prefs.compact===v?"selected":"")).join("")+'</div><hr><b>分区</b>'+
        order.map((k,i)=>'<div class="line">'+btn("visibility:"+k,icon(prefs.hidden?.includes(k)?"circle":"check")+sections[k],"grow")+
            (i?btn("up:"+i,"↑","","上移"):"")+(i<order.length-1?btn("down:"+i,"↓","","下移"):"")+"</div>").join(""));
}
function displayOption(cmd,arg){
    if(cmd==="compact")prefs.compact=arg==="1";
    else if(cmd==="visibility"){
        const hidden=new Set(prefs.hidden||[]);
        if(!hidden.delete(arg))hidden.add(arg);
        prefs.hidden=[...hidden];
    }else{
        const items=prefs.order||Object.keys(sections).filter(k=>k!=="search");
        const i=+arg,j=i+(cmd==="up"?-1:1);
        [items[i],items[j]]=[items[j],items[i]];
        prefs.order=items;
    }
    list();remember();displayDialog();
}
function reviewers(c){
    const users=c.reviewers.map(x=>x.name).concat(c.teams);
    modal("请求审查",'<div class="row wrap">'+users.map((x,i)=>btn("unreviewer:"+i,esc(x)+icon("close",12),"tag","移除审查人")).join("")+
        '</div><input id="reviewer" placeholder="'+(c.provider==="github"?"输入用户名或组织/团队":"输入用户名")+'">'+footer("request","请求审查"));
}
function confirmStatus(c,action){
    const titles={merge:"合并请求",auto:"启用自动合并",cancelAuto:"取消自动合并",close:"关闭请求",reopen:"重新打开请求",ready:"标记为可供审查",draft:"转为草稿"};
    const choice=action==="merge"||action==="auto";
    const methods=[["merge",c.provider==="github"?"合并提交":"项目默认方式"],["squash","压缩合并"]];
    if(c.provider==="github")methods.push(["rebase","变基合并"]);
    modal(titles[action],'<p>'+esc(c.repo)+" "+esc(c.number)+" · "+esc(c.title)+'</p><p>'+esc(c.source)+" → "+esc(c.target)+'</p>'+
        (choice?methods.map(([key,title],n)=>'<label><input type="radio" name="mergeMethod" value="'+key+'" '+(!n?"checked":"")+'>'+title+'</label>').join(""):"")+
        (action==="auto"?"<p>启用后，一旦平台的合并条件满足就会合并，可能立即生效。</p>":"")+footer("run:"+action,"确认"));
}
function reactions(b,id){
    popup(b,["+1","-1","laugh","hooray","confused","heart","rocket","eyes"].map((k,j)=>
        btn("react:"+k+(id==null?"":":"+id),["👍","👎","😄","🎉","😕","❤️","🚀","👀"][j]+" "+k)).join(""));
}
function changeComment(note,remove){
    current.targetNote=note;
    const body=remove?'<p>此操作会从平台删除评论，无法撤销。</p><div class="text">'+esc(note.text)+'</div>':
        '<textarea id="edited" rows="5">'+esc(note.text)+'</textarea>';
    modal(remove?"删除评论":"编辑评论",body+footer(remove?"delete":"editComment",remove?"删除":"保存修改"));
}
function startReply(row,quote){
    current.targetNote=row;
    const text=quote?row.text.split("\n").map(x=>"> "+x).join("\n")+"\n\n":"";
    modal("回复 "+esc(row.author.name),'<textarea id="reply" rows="4" placeholder="回复…">'+esc(text)+'</textarea>'+footer("replyTo","发布回复"));
}
function fileTree(c){
    $("drawer").hidden=false;
    $("drawer").dataset.view="tree";
    $("drawer").innerHTML='<div class="row"><b>文件</b>'+gap+ico("closeDrawer","close","关闭文件树")+
        '</div><div class="toolbar"><div class="search">'+icon("search",14)+'<input id="treeQuery" placeholder="搜索文件"></div></div><div id="tree"></div>';
    $("treeQuery").oninput=()=>drawTree(c);
    drawTree(c);
}
function drawTree(c){
    const root=new Map(), term=$("treeQuery").value.toLowerCase();
    const names=c.paths||c.files.map(f=>f.name);
    names.forEach((name,n)=>{
        if(!name.toLowerCase().includes(term))return;
        let node=root;
        const parts=name.split("/"),file=parts.pop();
        for(const dir of parts){
            if(!node.has(dir+"/"))node.set(dir+"/",new Map());
            node=node.get(dir+"/");
        }
        node.set(file,n);
    });
    function branch(map){
        let html="";
        for(const [name,value] of map){
            if(typeof value==="number")html+=btn("jump:"+value,(c.seen.has(names[value])?icon("check",13,"green"):"")+esc(name),"option",names[value]);
            else html+="<details open><summary>"+esc(name.slice(0,-1))+"</summary>"+branch(value)+"</details>";
        }
        return html;
    }
    $("tree").innerHTML=(branch(root)||hint("未找到匹配的文件"))+(!c.paths&&c.moreFiles?btn("filesMore","加载更多文件","option"):"");
}
async function locate(c,name,line,old=false){
    c.tab="diff";
    if(c.loadingFiles)await c.fileRequest;
    if(c!==current)return;
    const path=c.paths?.indexOf(name)??-1;
    if(path>=0&&!c.files.some(f=>f.name===name))await loadFiles(c,Math.floor(path/30)+1);
    while(c===current&&!c.files.some(f=>f.name===name)&&c.moreFiles&&!c.loadingFiles&&!c.fileError){
        await loadFiles(c);
    }
    if(c!==current)return;
    const pos=c.files.findIndex(f=>f.name===name);
    if(pos<0){toast(c.fileError||"未找到文件");return}
    c.filterPath="";c.folded.delete(pos);c.seen.delete(name);c.limit=Math.max(c.limit,pos+1);
    if(line)c.long.add(pos);
    $("drawer").hidden=true;render();
    const row=line&&patchRows(c.files[pos]).find(x=>(old?x.old:x.line)===line);
    const target=row&&document.querySelector('[data-act="line:'+pos+':'+row.i+'"]');
    if(target){
        target.scrollIntoView({block:"center"});target.parentElement.classList.add("located");
    }else $("file-"+pos)?.scrollIntoView();
}
function suggestionsFor(row,id){
    if(current.merged||current.state==="closed"||!row.changes)return "";
    return row.changes.map((change,n)=>{
        const added=current.batch?.some(v=>v.key===change.key);
        return '<div class="row">'+btn("applyOne:"+id+":"+n,added?"预览并提交":"应用建议","light")+
            btn("batch:"+id+":"+n,added?"从批次移除":"添加到批次","dim")+"</div>";
    }).join("");
}
async function preview(c){
    const changes=await api("preview",{batch:c.batch});
    if(current!==c)return;
    const canEdit=c.provider==="github";
    modal("审查建议",'<p>将在源分支 '+esc(c.sourceRepo)+' · '+esc(c.source)+' 创建一次提交。提交后，当前版本的待处理行评论不会自动迁移。</p>'+
        changes.map(change=>{
            const i=c.batch.findIndex(x=>x.key===change.key);
            return '<b>'+esc(change.path)+':'+change.from+'–'+change.to+'</b><pre class="del">'+esc(change.original)+'</pre>'+
                (change.delete?hint("移除所选行"):'<pre class="add">'+esc(change.replacement)+'</pre>')+
                (canEdit?'<details><summary>编辑建议</summary><textarea rows="4" id="change-'+i+'">'+esc(change.text)+'</textarea>'+btn("changeSuggestion:"+i,"更新预览")+'</details>':"");
        }).join("")+'<input id="commitTitle" value="应用 '+changes.length+' 条审查建议"><div class="row">'+
        btn("clear","清空批次","red")+gap+btn("dismiss","取消")+btn("commitSuggestions","提交更改","primary")+'</div>');
}
async function fullFile(c,file){
    const text=await api("source",{path:file.name});
    if(current!==c)return;
    modal(esc(file.name),text.image?'<img class="preview" alt="" src="'+esc(text.image)+'">':'<pre>'+esc(text)+'</pre>');
}
function inboxTable(group=""){
    const categories=[["","全部"],["created","我创建的"],["requested","待我审查"],["team","团队"],["draft","草稿"],["merged","已合并"],["recent","最近查看"]];
    const seen=new Set(),allowed=new Set((group==="recent"?recent:group?groups[group]||[]:[]).map(x=>x.url));
    const rows=listing.map((x,i)=>({...x,i})).filter(x=>{
        if(seen.has(x.url)||group&&!(group==="draft"?x.draft:allowed.has(x.url)))return false;
        seen.add(x.url);return true;
    });
    modal("代码审查",'<div id="table" class="toolbar">'+categories.map(([key,title])=>btn("tableGroup:"+key,title,group===key?"selected":"")).join("")+
        '</div><div class="search">'+icon("search")+'<input id="inboxFilter" placeholder="搜索标题、仓库或作者"></div>'+
        (rows.map(x=>btn("select:"+x.i,'<span class="grow"><b>'+esc(x.title)+'</b><br><span class="dim small">'+esc(x.repo)+" "+esc(x.number)+" · "+esc(x.author.name)+'</span></span><small>'+since(x.updated||x.created)+'</small>',"line item")).join("")||hint("暂无审查请求")));
    $("inboxFilter").oninput=()=>{
        for(const row of $("modal").querySelectorAll(".item"))row.hidden=!row.textContent.toLowerCase().includes($("inboxFilter").value.toLowerCase());
    };
}
async function remoteDrafts(c){
    const value=await api("pending");
    if(c!==current)return;
    if(!value.notes)return toast("平台上没有待提交的审查");
    c.remote=value;
    const canDecide=account[c.provider]?.name!==c.author.name&&!c.merged&&c.state!=="closed";
    const choices=[["COMMENT","评论"],["APPROVE","批准"],["REQUEST_CHANGES","请求更改"]];
    modal("平台草稿",'<p>'+esc(c.repo)+" "+esc(c.number)+" · 仅处理平台已有内容，不包含本地草稿。</p>"+
        value.notes.map(x=>'<div class="note"><small>'+esc(x.path)+(x.line?":"+x.line:"")+'</small><div class="text">'+esc(x.body)+'</div></div>').join("")+
        (c.provider==="github"?'<textarea id="remoteBody" rows="3" placeholder="审查意见">'+esc(value.summary)+'</textarea><div class="row">'+
            choices.filter((_,i)=>!i||canDecide).map(([v,t],i)=>'<label><input type="radio" name="remoteDecision" value="'+v+'" '+(!i?"checked":"")+'>'+t+'</label>').join("")+"</div>":"")+
        '<div class="row">'+btn("confirmDrop","放弃平台草稿","red")+gap+btn("dismiss","取消")+btn("sendRemote","提交到平台","primary")+'</div>');
}
