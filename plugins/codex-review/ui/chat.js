// 一次私聊绑定当前修订和发送时的输入。停止后迟到的片段不能写到下一轮。
let activeReview=null;
function chatVisible(){
    return !$("drawer").hidden&&$("drawer").dataset.view==="chat";
}
// 只给本次差异中存在的路径加跳转。模型输出永远不能提供动作名、地址或脚本。
function linkSources(root){
    const files=current.files;
    for(const code of root.querySelectorAll("code")){
        const value=code.textContent;
        if(value.length<=25)code.classList.add("shortCode");
        const match=/^(.+?)(?::|#L)([1-9]\d{0,7})(?:[-–]L?[1-9]\d{0,7})?$/.exec(value);
        const index=files.findIndex(f=>f.name===(match?match[1]:value));
        if(index<0)continue;
        const link=document.createElement("button");
        link.className="source";link.title="定位到差异";
        link.dataset.act="chatFile:"+index;
        if(match)link.dataset.line=match[2];
        // 让路径优先在目录边界换行，使文件名与行号保持在一起。
        if(value.includes("/")){
            const parts=value.split("/");
            code.replaceChildren();
            parts.forEach((part,i)=>{
                const span=document.createElement("span");
                span.textContent=part+(i<parts.length-1?"/":"");
                if(span.textContent.length<=25)span.className="shortCode";
                code.append(span);
            });
        }
        code.replaceWith(link);link.append(code);
    }
}
function showChat(){
    const drawer=$("drawer");
    drawer.hidden=false;drawer.dataset.view="chat";
    placeChat();
    drawer.innerHTML='<div class="row chatbar"><b>关联的聊天</b>'+gap+ico("closeDrawer","close","关闭")+"</div>"+
        current.chat.map(note=>'<div class="note"><b>'+esc(note.title)+'</b><div class="text">'+
            (note.live?esc(note.text):markdown(note.text))+'</div><small class="sub"></small></div>').join("");
    linkSources(drawer);
    if(activeReview)paintReview(activeReview);
    drawer.scrollTop=drawer.scrollHeight;
}
function paintReview(task,piece=""){
    if(!chatVisible()||activeReview!==task)return;
    const drawer=$("drawer"),row=drawer.lastElementChild;
    const follow=drawer.scrollHeight-drawer.scrollTop-drawer.clientHeight<36;
    const {note}=task;
    if(row.firstElementChild.textContent!==note.title)row.firstElementChild.textContent=note.title;
    const text=row.querySelector(".text"),status=row.querySelector("small.sub");
    if(!note.live){
        text.innerHTML=markdown(note.text);
        linkSources(text);
        status.remove();
    }else{
        // 回复中只追加纯文本，保留选区和手动滚动位置。完成后仅格式化这一条。
        if(piece)text.append(piece);
        else if(text.textContent!==note.text)text.textContent=note.text;
        const seconds=Math.floor((performance.now()-task.started)/1000);
        const label=task.phase+(seconds?" · "+seconds+" 秒":"");
        if(status.textContent!==label)status.textContent=label;
    }
    if(follow)drawer.scrollTop=drawer.scrollHeight;
}
function reviewProgress(task,event){
    if(task!==activeReview||task.stopped)return;
    const note=task.note;
    let piece="";
    if(typeof event==="string")task.phase=event;
    else if(event.model){
        note.title="DriFox · "+event.model+" · "+task.scope;
        if(event.count>1){
            task.phase="正在等待分批审查确认…";
            modal("分批审查","<p>本次差异预计调用 "+esc(event.model)+" 共 "+event.count+
                ' 次，每批分别生成报告。确认后开始消耗模型用量。</p><div id="confirmBatches">'+footer("approveBatches","开始审查")+"</div>");
        }
    }else if(event.phase==="reasoning")task.phase="模型正在思考…";
    else if(event.reset){note.text=task.previous;task.phase="正在重新请求…"}
    else if(event.completed){task.previous+=event.completed+"\n\n";note.text=task.previous}
    else if(event.delta){
        task.phase="正在生成回复…";
        piece=event.delta;
        note.text+=piece;
    }
    paintReview(task,piece);
}
function stopReview(){
    const task=activeReview;
    if(!task||task.stopped)return;
    task.stopped=true;
    if(task.sent)rpc("stop").catch(e=>toast(e.message));
    task.cancel();
}
async function privateReview(){
    const c=current,field=$("private"),prompt=field.value.trim();
    if(!c||working||sending||!prompt)return;
    const attachment=c.attachment,all=!!prefs.allFiles&&!attachment?.path;
    const history=c.chat.filter(x=>x.turn).slice(-2).map(x=>x.turn);
    const input={all,prompt,history,instructions:prefs.instructions||"",attachment:attachment?.text||""};
    const note={title:"DriFox",text:"",live:true};
    const task=activeReview={note,started:performance.now(),previous:"",phase:"正在准备私下审查…"};
    const cancelled=new Promise((_,reject)=>{task.cancel=()=>reject(new Error("已取消"))});
    c.chat.push({title:"你",text:prompt},note);
    working=true;c.attachment=null;c.privateText="";field.value="";field.style.height="42px";
    composer();showChat();
    const clock=setInterval(()=>paintReview(task),1000);
    try{
        if(!all&&(c.loadingFiles||!c.files.length)){
            reviewProgress(task,"正在加载差异…");
            await Promise.race([loadFiles(c),cancelled]);
        }
        if(task.stopped||current!==c)throw new Error("已取消");
        if(!all&&c.fileError)throw new Error(c.fileError);
        input.paths=c.files.filter(f=>f.patch&&(!attachment?.path||attachment.path===f.name)).map(f=>f.name);
        if(!all&&!input.paths.length)throw new Error("所选范围尚未加载可用补丁，请先在差异页加载。");
        task.scope=all?"全部可用补丁":input.paths.length+" / "+c.filesTotal+" 个文件";
        task.sent=true;
        const result=await Promise.race([api("private",input,event=>reviewProgress(task,event),c),cancelled]);
        note.text=result.text;
        if(!result.partial)note.turn={question:prompt,answer:result.text};
    }catch(error){
        note.text=error.message;
    }finally{
        clearInterval(clock);
        if($("confirmBatches"))$("layer").hidden=true;
        note.live=false;
        paintReview(task);
        working=false;activeReview=null;
        if(current===c){
            if(!note.turn&&!field.value&&!c.attachment){
                c.attachment=attachment;
                field.value=prompt;
                field.dispatchEvent(new Event("input",{bubbles:true}));
            }else composer();
            if(!chatVisible())toast("私下审查已结束，请在关联的聊天中查看。");
        }
    }
}
