function patchRows(file){
    const rows=[];
    let before,after;
    file.patch.split("\n").forEach((value,i)=>{
        const hunk=/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(value);
        if(hunk){
            before=+hunk[1];after=+hunk[2];
            rows.push({i,kind:"at",value});return;
        }
        if(!value||before==null||!" +-".includes(value[0]))return;
        const old=value[0]==="+"?0:before++, line=value[0]==="-"?0:after++;
        const kind=!old?"add":!line?"del":"";
        rows.push({i,old,line,kind,value:value.slice(1),sign:value[0]});
    });
    return rows;
}
function inlineEditor(c,n,row){
    return `<div class="note"><b>添加评论</b><div class="dim small">${esc(c.files[n].name)}:${c.editing.startLine?c.editing.startLine+"–":""}${row.line||row.old} · Shift 点击另一行可多选</div>
        <textarea id="inline" rows="3" placeholder="留下评论…">${esc(c.editing.text)}</textarea>
        <div class="row">${row.line?btn("suggest","提出修改建议"):""}${btn("attachLine","添加到聊天")}${gap}
        ${btn("cancelInline","取消")}${btn("direct","评论","light")}${btn("pending",c.editing.edit!=null?"保存":c.drafts.length?"添加到审查":"开始审查","primary")}</div></div>`;
}
function annotations(c,n,row){
    const name=c.files[n].name;
    let html="";
    c.activity.forEach((v,i)=>{
        if(v.kind==="line"&&v.path===name&&v.line&&(v.old?row.old:row.line)===v.line)html+=discussion(v,i);
    });
    c.drafts.forEach((d,i)=>{
        if(d.path===name&&d.index===row.i){
            html+=`<div class="note pending"><div class="dim small">提交前仅你可见</div><div class="text">${esc(d.text)}</div><div class="row">${btn("edit:"+i,"编辑")}${btn("remove:"+i,"删除")}</div></div>`;
        }
    });
    if(c.editing?.file===n&&c.editing.index===row.i)html+=inlineEditor(c,n,row);
    return html?`<tr><td colspan="${prefs.split?6:4}">${html}</td></tr>`:"";
}
function decorate(rows){
    let before=[],after=[];
    function flush(){
        for(let i=0;i<Math.min(before.length,after.length);i++){
            const l=before[i],r=after[i],a=l.value,b=r.value;
            if(prefs.spaces&&a.replace(/\s+/g,"")===b.replace(/\s+/g,"")){
                l.hidden=r.hidden=true;continue;
            }
            if(!prefs.word)continue;
            let start=0,end=0;
            const size=Math.min(a.length,b.length);
            while(start<size&&a[start]===b[start])start++;
            while(end<size-start&&a[a.length-1-end]===b[b.length-1-end])end++;
            if(!start&&!end)continue;
            for(const line of [l,r]){
                const text=line.value,tail=text.length-end;
                line.html=esc(text.slice(0,start))+"<mark>"+esc(text.slice(start,tail))+"</mark>"+esc(text.slice(tail));
            }
        }
        before=[];after=[];
    }
    for(const row of rows){
        if(!["del","add"].includes(row.kind)){flush();continue}
        if(row.kind==="del"&&after.length)flush();
        if(prefs.imports&&/^\s*(?:from\s+\S+\s+import\s|import\s|#include\s|use\s|using\s)/.test(row.value))row.hidden=true;
        if(prefs.spaces&&!row.value.trim())row.hidden=true;
        (row.kind==="del"?before:after).push(row);
    }
    flush();
}
function patch(c,file,n){
    if(!file.patch)return hint("平台没有返回可显示的文本差异。")+btn("open","在原平台查看","option");
    let rows=patchRows(file);
    if(prefs.spaces||prefs.word||prefs.imports){
        decorate(rows);
        rows=rows.filter(row=>!row.hidden||row.i===c.editing?.index||annotations(c,n,row));
    }
    const cut=rows.length>1300&&!c.long.has(n);
    if(cut)rows=rows.slice(0,1300);
    const split=prefs.split;
    function cells(row,old){
        if(!row)return '<td colspan="3"></td>';
        const attr=`class="num ${row.kind}"`;
        const key=`data-act="line:${n}:${row.i}" title="添加评论"`;
        return `${!split||old?`<td ${attr} ${key}>${row.old||""}</td>`:""}${!split||!old?`<td ${attr} ${key}>${row.line||""}</td>`:""}`+
            `<td class="sign ${row.kind}">${row.sign}</td><td class="code ${row.kind}" ${key}>${row.html||esc(row.value)}</td>`;
    }
    const result=[];
    for(let i=0;i<rows.length;i++){
        const row=rows[i];
        if(row.kind==="at"){
            result.push(`<tr class="at"><td colspan="${split?6:4}">${esc(row.value)}</td></tr>`);continue;
        }
        if(!split){result.push("<tr>"+cells(row)+"</tr>",annotations(c,n,row));continue}
        if(!row.kind){result.push("<tr>"+cells(row,true)+cells(row,false)+"</tr>",annotations(c,n,row));continue}
        const left=[],right=[];
        while(rows[i]?.kind==="del")left.push(rows[i++]);
        while(rows[i]?.kind==="add")right.push(rows[i++]);
        i--;
        for(let j=0;j<Math.max(left.length,right.length);j++){
            result.push("<tr>"+cells(left[j],true)+cells(right[j],false)+"</tr>");
            if(left[j])result.push(annotations(c,n,left[j]));
            if(right[j])result.push(annotations(c,n,right[j]));
        }
    }
    return `<div class="patch"><table class="${split?"split":""} ${prefs.wrap?"wrapped":""}"><tbody>${result.join("")}</tbody></table></div>`+
        (cut?btn("full:"+n,"显示完整补丁","option"):"");
}
function fileList(c){
    const result=[];
    let remaining=0;
    c.files.forEach((file,n)=>{
        if(!file.name.toLowerCase().includes(c.filterPath.toLowerCase())||prefs.unviewed&&c.seen.has(file.name))return;
        if(result.length>=c.limit){remaining++;return}
        const opened=!c.folded.has(n), viewed=c.seen.has(file.name);
        result.push(`<div class="file" id="file-${n}"><div class="filebar">
          ${btn("file:"+n,icon(opened?"down":"right",13)+`<span class="cut">${esc(file.name)}</span>`,"grow",file.name)}
          <span class="green">+${file.plus}</span><span class="red">−${file.minus}</span>
          ${ico("source:"+n,"file","查看完整文件","dim")}${ico("seen:"+n,viewed?"check":"circle",viewed?"标记为未查看":"标记为已查看",viewed?"green":"dim")}</div>
          ${opened?patch(c,file,n):""}</div>`);
    });
    if(c.paths&&c.filterPath){
        const loaded=new Set(c.files.map(f=>f.name));
        c.paths.forEach((name,i)=>{
            if(result.length<150&&!loaded.has(name)&&name.toLowerCase().includes(c.filterPath.toLowerCase())){
                result.push(btn("jump:"+i,esc(name),"option"));
            }
        });
    }
    if(!result.length&&!c.loadingFiles)result.push(hint("未找到匹配的文件"));
    if(remaining)result.push(btn("expandList","显示更多文件（"+remaining+"）","option"));
    else if(c.loadingFiles)result.push(hint("正在加载差异…"));
    else if(c.fileError)result.push(hint(c.fileError)+btn("filesMore","重试","option"));
    else if(c.moreFiles)result.push(btn("filesMore",`加载更多文件 · ${c.files.length} / ${esc(c.filesTotal)}`,"option"));
    else if(c.files.length<parseInt(c.filesTotal))result.push(hint(`平台仅提供了 ${c.files.length} / ${c.filesTotal} 个文件。`));
    return result.join("");
}
function diffView(c){
    return `<div class="toolbar">${ico("tree","tree","显示文件树")}<div class="search">${icon("search",14)}<input id="paths" placeholder="搜索文件" value="${esc(c.filterPath)}"></div>
        <span class="small sub">${c.seen.size} / ${esc(c.filesTotal)} 已查看</span>
        ${ico("collapse",c.folded.size===c.files.length?"down":"right","全部折叠或展开")}${ico("diffOptions","settings","差异设置")}</div>
        <div id="files">${fileList(c)}</div>`;
}
function loadFiles(c,chosen=0){
    if(c.loadingFiles)return c.fileRequest;
    c.fileRequest=readFilesPage(c,chosen);
    return c.fileRequest;
}
async function readFilesPage(c,chosen){
    if((!c.moreFiles&&!chosen)||(chosen&&c.pages.has(chosen)))return;
    const page=chosen||c.filePage+1;
    c.loadingFiles=true;c.fileError="";
    if(current===c&&c.tab==="diff")render();
    try{
        const result=await api("files",{page},null,c);
        result.files.forEach(file=>{
            if(c.files.some(x=>x.name===file.name))return;
            const n=c.files.length;
            file.page=page;c.files.push(file);
            if(n>=6||file.patch.length>30000||prefs.foldTests&&/(test|spec)/i.test(file.name))c.folded.add(n);
        });
        c.pages.add(page);
        while(c.pages.has(c.filePage+1))c.filePage++;
        if(!result.more)c.finalPage=page;
        c.moreFiles=c.local?c.files.length<c.filesTotal:!c.finalPage||c.filePage<c.finalPage;
        if(c.provider==="gitlab"){
            c.plus=c.files.reduce((sum,x)=>sum+x.plus,0);
            c.minus=c.files.reduce((sum,x)=>sum+x.minus,0);
        }
    }catch(error){c.fileError=error.message}
    c.loadingFiles=false;
    if(current===c){
        if(c.tab==="diff")render();else header();
        if(!$("drawer").hidden&&$("drawer").dataset.view==="tree")drawTree(c);
    }
}
function beginNote(file,index,edit=null,extend=false){
    const c=current,previous=c.editing;
    const range=extend&&previous?.file===file;
    if(previous?.text&&!range){toast("请先保存当前评论");return}
    const rows=patchRows(c.files[file]);
    const draft=edit==null?null:c.drafts[edit];
    const start=range?Math.min(previous.index,index):draft?.startIndex;
    if(range)index=Math.max(previous.index,index);
    const row=rows.find(x=>x.i===index);
    if(!row||row.kind==="at")return;
    const note={file,index,path:c.files[file].name,line:row.line||row.old,value:row.value,side:!!row.line,
        page:c.files[file].page,edit:range?previous.edit:edit,text:range?previous.text:draft?.text||""};
    if(start!=null&&start<index){
        const part=rows.filter(x=>x.i>=start&&x.i<=index);
        const first=part[0];
        if(!first||part.some(x=>x.kind==="at")||!!first.line!==!!row.line)return toast("请选择同一差异块、同一侧的连续行");
        note.startIndex=start;note.startLine=first.line||first.old;
        note.value=part.filter(x=>!!x.line===!!row.line).map(x=>x.value).join("\n");
    }
    c.editing=note;
    c.tab="diff";c.folded.delete(file);c.filterPath="";c.limit=Math.max(file+1,c.limit);c.long.add(file);
    c.seen.delete(c.editing.path);
    dismiss();render();
    $("inline")?.focus();$("inline")?.scrollIntoView({block:"center"});
}
function saveNote(){
    const c=current,d=c.editing;
    if(!d.text.trim())return toast("请输入评论");
    const note={path:d.path,index:d.index,text:d.text,line:d.line,side:d.side,startIndex:d.startIndex,startLine:d.startLine,page:c.files[d.file].page};
    if(d.edit==null)c.drafts.push(note);else c.drafts[d.edit]=note;
    c.editing=null;saveDrafts(c);render();
}
function reviewDialog(){
    const c=current;
    if(c.editing)return toast("请先保存正在编辑的评论。");
    const canDecide=account[c.provider]?.name!==c.author.name&&!c.merged&&c.state!=="closed";
    modal("提交审查",`<p>${esc(c.repo)} ${esc(c.number)} · ${c.drafts.length} 条待处理评论</p>
        ${c.drafts.map((d,i)=>`<div class="note"><div class="small dim">${esc(d.path)}:${d.startLine?d.startLine+"–":""}${d.line}</div><div class="text">${esc(d.text)}</div>${btn("edit:"+i,"编辑")}${btn("remove:"+i,"删除")}</div>`).join("")}
        <textarea id="body" placeholder="撰写审查意见…" rows="4">${esc(c.review)}</textarea>
        <div class="row wrap">${[["COMMENT","评论"],["APPROVE","批准"],["REQUEST_CHANGES","请求更改"]].filter(([key])=>key==="COMMENT"||canDecide).map(([key,title])=>
        `<label><input type="radio" name="decision" value="${key}" ${key==="COMMENT"?"checked":""}>${title}</label>`).join("")}</div>
        <p>提交后将在 ${c.provider==="github"?"GitHub":"GitLab"} 公开给有权访问此仓库的人。</p>
        <div class="row">${c.drafts.length?btn("discard","放弃","red"):""}${gap}${btn("dismiss","取消")}${btn("submit","提交审查","primary")}</div>`);
}
