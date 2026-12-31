// Public Pi Coding Agent SDK. No file discovery or untrusted project extensions.
import {randomUUID} from "node:crypto";
import {createInterface} from "node:readline";
import {createAgentSession, createExtensionRuntime, createCodingTools, createGrepTool,
        ModelRuntime, SessionManager, SettingsManager} from "@earendil-works/pi-coding-agent";
import {createAssistantMessageEventStream,getCurrentSystemPrompt,getCurrentTools} from "@earendil-works/pi-ai";
import {join} from "node:path";
const input = createInterface({input:process.stdin});
const send = data => process.stdout.write(JSON.stringify(data)+"\n");
const emit = event => send({event});
let running = false, session;
const pending = new Map();
const rpc = (kind,id,name,args) => new Promise((resolve,reject)=>{
  if (pending.has(id)) return reject(Error("Duplicate tool call"));
  pending.set(id,resolve);
  send({kind,id,name,args});
});
const blocks = items => (items||[]).filter(x=>x.type==="text").map(x=>x.text).join("\n");
// Pi prompt 只接受文本和内嵌图片。引用只在本轮暂存，在送回宿主前恢复，
// 不在 Node 读盘，也不让图片数据随每次工具循环穿过进程边界。
function imageBridge() {
  const refs = new Map();
  const prefix = "[drifox-image-"+randomUUID()+"-";
  function encode(messages) {
    return messages.map(m=>{
      if(m.role!=="user" || !Array.isArray(m.content)) return m;
      const parts=m.content.map(part=>{
        if(part?.type!=="image_ref") return part;
        const key=prefix+refs.size+"]";
        refs.set(key,part);
        return {type:"text",text:key};
      });
      return {...m,content:parts};
    });
  }
  function restore(messages) {
    if(!refs.size) return;
    const seen=new Set();
    for(const m of messages) {
      if(m.role!=="user") continue;
      const parts=typeof m.content==="string"?[{type:"text",text:m.content}]:m.content;
      if(!parts.some(p=>p.type==="text" && p.text.includes(prefix))) continue;
      m.content=parts.flatMap(p=>{
        if(p.type!=="text" || !p.text.includes(prefix)) return [p];
        const out=[], lines=[];
        function flush() {
          if(lines.length) out.push({type:"text",text:lines.splice(0).join("\n")});
        }
        for(const line of p.text.split("\n")) {
          if(!refs.has(line)) {lines.push(line);continue;}
          flush();
          seen.add(line);
          out.push(refs.get(line));
        }
        flush();
        return out;
      });
    }
    if(seen.size!==refs.size) throw Error("Pi 未能保留完整图片附件，已停止发送");
  }
  return {encode,restore};
}
function content(value) {
  if(typeof value==="string") return [{type:"text",text:value}];
  return (value||[]).flatMap(x=>{
    if(typeof x==="string") return [{type:"text",text:x}];
    if(x.type==="image_ref") throw Error("Pi 未处理的图片引用");
    if(x.text) return [{type:"text",text:x.text}];
    const url=x.image_url?.url||x.url||"";
    const m=/^data:(image\/[\w.+-]+);base64,(.+)$/.exec(url);
    if(m) return [{type:"image",mimeType:m[1],data:m[2]}];
    if(x.type==="image" && x.data) return [x];
    if(x.type==="image_url" || x.type==="image") throw Error("Pi 仅支持内嵌图片");
    return [];
  });
}
function prepare(config,model) {
  const mgr=SessionManager.inMemory(config.cwd);
  const prompts=[];
  const messages=config.messages.filter(m=>{
    if(m.role==="system" || m.role==="developer") {
      prompts.push(blocks(content(m.content)));return false;
    }
    return true;
  });
  const last=messages.pop();
  if(last?.role!=="user") throw Error("Pi 需要用户消息");
  for(const m of messages) {
    const timestamp=Date.now();
    const parts=content(m.content);
    if(m.role==="user") mgr.appendMessage({role:"user",content:parts,timestamp});
    if(m.role==="tool") mgr.appendMessage({role:"toolResult",toolCallId:m.tool_call_id,
        toolName:m.name,content:parts,isError:m.success===false,timestamp});
    if(m.role==="assistant") {
      for(const call of m.tool_calls||[]) {
        const f=call.function||call;
        parts.push({type:"toolCall",id:call.id,name:f.name,arguments:
           typeof f.arguments==="string"?JSON.parse(f.arguments||"{}"):f.arguments});
      }
      mgr.appendMessage({role:"assistant",api:model.api,provider:model.provider,model:model.id,
        content:parts,timestamp,stopReason:m.tool_calls?.length?"toolUse":"stop",
        usage:{input:0,output:0,cacheRead:0,cacheWrite:0,totalTokens:0,cost:model.cost}});
    }
  }
  return {mgr,prompts,user:content(last.content)};
}
function bindTools(config) {
  const originals=new Map([...createCodingTools(config.cwd),createGrepTool(config.cwd)].map(t=>[t.name,t]));
  return config.tools.map(f=>{
    const native=config.native.includes(f.name);
    const tool=native?originals.get(f.name):{
      name:f.name, label:f.name, description:f.description||f.name,
      parameters:f.parameters||{type:"object",properties:{}}
    };
    if(!tool) throw Error("Unknown Pi tool "+f.name);
    return {...tool,async execute(id,args,signal,onUpdate,ctx){
      const reply=await rpc(native?"authorize":"invoke",id,f.name,args);
      if(signal?.aborted) throw Error("aborted");
      if(!reply.ok) throw Error(reply.content||"Tool denied");
      let result;
      try {
        if(native || reply.target){
          const name=reply.target?.name||f.name;
          send({native:name,id});
          result=await originals.get(name).execute(id,reply.target?.arguments||args,signal,onUpdate,ctx);
        } else {
          result={content:[{type:"text",text:reply.content||""}],details:{},terminate:!!reply.end_turn};
        }
      } catch(error) {
        await rpc("after_tool",id,f.name,{ok:false,content:String(error)});
        throw error;
      }
      const after=await rpc("after_tool",id,f.name,{ok:true,content:blocks(result.content)});
      if(after.content!==undefined) result={...result,content:[{type:"text",text:after.content}]};
      return result;
    }};
  });
}
// Public Pi model provider. DriFox emits live deltas directly to all session subscribers.
// Only the completed message crosses back into Pi to drive its next agent step.
function transcript(context) {
  const messages=[];
  const prompt=getCurrentSystemPrompt(context.messages);
  if(prompt) messages.push({role:"system",content:prompt});
  for(const m of context.messages){
    if(m.role==="system") continue;
    const items=typeof m.content==="string"?[{type:"text",text:m.content}]:m.content;
    const text=blocks(items);
    if(m.role==="toolResult"){
      messages.push({role:"tool",tool_call_id:m.toolCallId,name:m.toolName,content:text,success:!m.isError});
    }else if(m.role==="assistant"){
      const row={role:"assistant",content:text};
      const calls=items.filter(x=>x.type==="toolCall");
      if(calls.length) row.tool_calls=calls.map(c=>({id:c.id,type:"function",
        function:{name:c.name,arguments:JSON.stringify(c.arguments)}}));
      const thinking=items.filter(x=>x.type==="thinking").map(x=>x.thinking).join("");
      if(thinking)row.reasoning_content=thinking;
      messages.push(row);
    }else if(m.role==="user"){
      const parts=items.map(x=>x.type==="image"?
        {type:"image_url",image_url:{url:"data:"+x.mimeType+";base64,"+x.data}}:x);
      messages.push({role:"user",content:parts.some(x=>x.type==="image_url")?parts:text});
    }
  }
  const tools=getCurrentTools(context.messages).map(({name,description,parameters})=>({name,description,parameters}));
  return {messages,tools};
}

function streamDriFox(model,context,options,images){
  const stream=createAssistantMessageEventStream();
  const output={role:"assistant",content:[],provider:model.provider,model:model.id,api:model.api,
    timestamp:Date.now(),stopReason:"stop",usage:{input:0,output:0,cacheRead:0,cacheWrite:0,totalTokens:0,
    cost:{...model.cost,total:0}}};
  (async()=>{
    try {
      stream.push({type:"start",partial:output});
      const request=transcript(context);
      images.restore(request.messages);
      const reply=await rpc("complete","__drifox_infer__",model.id,request);
      if(options?.signal?.aborted) throw Error("cancelled");
      const usage=reply.usage||{};
      output.usage.input=usage.prompt_tokens||0;
      output.usage.output=usage.completion_tokens||0;
      output.usage.totalTokens=usage.total_tokens||output.usage.input+output.usage.output;
      if(reply.reasoning)output.content.push({type:"thinking",thinking:reply.reasoning});
      if(reply.text)output.content.push({type:"text",text:reply.text});
      for(const call of reply.calls){
        const contentIndex=output.content.length;
        const toolCall={...call,type:"toolCall"};
        output.content.push(toolCall);
        stream.push({type:"toolcall_start",contentIndex,partial:output});
        stream.push({type:"toolcall_end",contentIndex,toolCall,partial:output});
        output.stopReason="toolUse";
      }
      stream.push({type:"done",reason:output.stopReason,message:output});
    }catch(error){
      output.stopReason=options?.signal?.aborted?"aborted":"error";
      output.errorMessage=String(error);
      stream.push({type:"error",reason:output.stopReason,error:output});
    }finally{stream.end();}
  })();
  return stream;
}
async function run(config) {
  const cfg=config.model, agentDir=process.env.PI_CODING_AGENT_DIR;
  const provider="drifox";
  const images=imageBridge();
  config.messages=images.encode(config.messages);
  const modelRuntime=await ModelRuntime.create({authPath:join(agentDir,"auth.json"),modelsPath:join(agentDir,"models.json")});
  modelRuntime.registerProvider(provider,{
    api:"drifox-session",baseUrl:"ipc://drifox",apiKey:"session-ipc",authHeader:false,
    streamSimple:(model,context,options)=>streamDriFox(model,context,options,images),
    models:[{id:cfg.id,name:cfg.id,reasoning:false,input:["text","image"],
      contextWindow:cfg.context_window,maxTokens:cfg.max_tokens,cost:{input:0,output:0,cacheRead:0,cacheWrite:0}}]
  });
  const model=modelRuntime.getModel(provider,cfg.id);
  const {mgr,prompts,user}=prepare(config,model);
  const resourceLoader={
    getExtensions:()=>({extensions:[],errors:[],runtime:createExtensionRuntime()}),
    getSkills:()=>({skills:[],diagnostics:[]}),getPrompts:()=>({prompts:[],diagnostics:[]}),
    getThemes:()=>({themes:[],diagnostics:[]}),getAgentsFiles:()=>({agentsFiles:[]}),
    getSystemPrompt:()=>undefined,getSystemPromptSource:()=>undefined,
    getAppendSystemPrompt:()=>prompts,getAppendSystemPromptSources:()=>[],
    extendResources:()=>{},reload:async()=>{},
  };
  const customTools=bindTools(config);
  ({session}=await createAgentSession({model,modelRuntime,agentDir,cwd:config.cwd,
    sessionManager:mgr,resourceLoader,thinkingLevel:"off",tools:customTools.map(t=>t.name),customTools,
    settingsManager:SettingsManager.inMemory({retry:{enabled:false},defaultTools:[]})}));
  let failure="";
  try {
    const names=session.getActiveToolNames();
    if(names.some(k=>!customTools.some(t=>t.name===k)) || customTools.some(t=>!names.includes(t.name)))
      throw Error("Pi 工具绑定与会话授权不一致");
    const agent=session.agent;
    const transform=agent.transformContext?.bind(agent);
    agent.transformContext=async (messages,signal)=>{
      const extra=await rpc("before_model","__drifox_before_model__");
      const added=images.encode(extra.messages).map(m=>({role:"user",content:content(m.content),timestamp:Date.now()}));
      if (added.length) {
        // Pi 1.10 keeps the active loop context separate from Agent state.
        // Keep both in step so later tool rounds and a new prompt see the same history.
        const state = agent.state;
        const shared = messages === state.messages;
        messages.push(...added);
        if (!shared) state.messages = [...state.messages, ...added];
        for (const message of added) mgr.appendMessage(message);
      }
      return transform?transform(messages,signal):messages;
    };
    session.subscribe(event=>{
      const m=event.message;
      if(event.type!=="message_end")return;
      if(m.role==="assistant"){
        if(m.stopReason==="error" || m.stopReason==="aborted"){
          failure=m.errorMessage||m.stopReason;return;
        }
        emit({type:"assistant",text:blocks(m.content),reasoning:m.content.filter(x=>x.type==="thinking").map(x=>x.thinking).join(""),calls:m.content.filter(x=>x.type==="toolCall"),
              usage:{prompt_tokens:m.usage.input,completion_tokens:m.usage.output,total_tokens:m.usage.totalTokens},
              limit:model.contextWindow});
      }
      if(m.role==="toolResult") emit({type:"result",id:m.toolCallId,ok:!m.isError,text:blocks(m.content)});
    });
    await session.prompt(blocks(user),{images:user.filter(x=>x.type==="image"),expandPromptTemplates:false});
    while (!failure) {
      const {messages}=await rpc("pending","__drifox_pending__");
      if(!messages.length) break;
      const next=images.encode(messages).flatMap(m=>content(m.content));
      await session.prompt(blocks(next),{images:next.filter(x=>x.type==="image"),expandPromptTemplates:false});
    }
    if(failure) throw Error(failure);
  } finally {session.dispose();session=undefined;}
}
input.on("line",line=>{
  const msg=JSON.parse(line);
  if(msg.cancel){session?.abort();return;}
  if(msg.config && !running){
    running=true;
    run(msg.config).then(()=>send({done:true}),e=>send({error:String(e.message||e).slice(0,600)}))
      .finally(()=>{running=false;pending.clear();});
  }else if(pending.has(msg.id)){
    pending.get(msg.id)(msg);pending.delete(msg.id);
  }
});
input.on("close",()=>{session?.abort();process.exit(0);});
