"use strict";
const $ = id => document.getElementById(id);
const el = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
};
const label = v => v === null || v === undefined || v === "" ? "—" : String(v);
const titleCase = v => String(v || "").replaceAll("_"," ").toLowerCase().replace(/\b\w/g,c=>c.toUpperCase());
const timeLabel = v => v ? v.slice(0,16).replace("T"," ") : "—";
let state, busy = false;
const pageNames = {overview:"Operations overview",tracker:"Recurring task tracker",delivery:"Email delivery & review",agents:"Agent monitor",audit:"Audit & run history"};
document.querySelectorAll(".nav").forEach(btn => btn.addEventListener("click", () => {
  document.querySelectorAll(".nav").forEach(b => {b.classList.toggle("active", b===btn); b.setAttribute("aria-current",b===btn?"page":"false");});
  document.querySelectorAll(".page").forEach(p=>p.classList.toggle("hidden",p.id!==btn.dataset.page));
  $("title").textContent=pageNames[btn.dataset.page];
}));
function message(text, error=false){$("message").textContent=text;$("message").classList.toggle("error",error);}
function toggleBusy(value){busy=value;document.querySelectorAll("button:not(.nav)").forEach(b=>b.disabled=value);}
async function refresh(){
  try { const response=await fetch("/api/state"); const data=await response.json(); if(!response.ok)throw Error(data.error); state=data; render(); }
  catch(e){message(e.message||"Could not open sandbox.",true);}
}
async function perform(action){
  if(busy||!state)return;
  toggleBusy(true);message("Running deterministic agent…");
  try{
    const response=await fetch("/api/action",{method:"POST",headers:{"Content-Type":"application/json","X-Sandbox-Token":state.token},body:JSON.stringify({...action,revision:state.revision})});
    const result=await response.json();
    if(!response.ok){if(response.status===409)await refresh();throw Error(result.error);}
    state=result;render();const r=state.last_run;
    message(`Run finished: ${r.Cycles_Created} cycle(s) created · ${r.Completions_Processed} completed · ${r.Emails_Sent} simulated digest(s).`);
  }catch(e){message(e.message||"Operation failed.",true);}
  finally{toggleBusy(false);}
}
function table(id, rows, columns){
  const root=$(id);root.replaceChildren();
  const head=el("thead"),hr=el("tr");columns.forEach(c=>{const th=el("th",c[1]);th.scope="col";hr.append(th);});head.append(hr);root.append(head);
  const body=el("tbody");
  if(!rows.length){let td=el("td","No records");td.colSpan=columns.length;let tr=el("tr");tr.append(td);body.append(tr);}
  for(const row of rows){
    const tr=el("tr");for(const [key,_,format] of columns){const td=el("td");const value=format?format(row[key],row):label(row[key]);td.append(value instanceof Node?value:document.createTextNode(String(value)));tr.append(td);}body.append(tr);
  }root.append(body);
}
const tag = v => el("span",label(v),"tag "+String(v||""));
const btn=(text,callback,cls)=>{const b=el("button",text,cls);b.type="button";b.addEventListener("click",callback);return b;};
function overview(){
  const report=state.report,s=report.summary,metrics=$("metrics");metrics.replaceChildren();
  const cards=[["Open cycles",s.open,`${s.pending} pending · ${s.scheduled} scheduled`],["Overdue",s.overdue,`${s.escalated} escalated`,"warn"],["Completed",s.completed,s.on_time_pct===null?"No completion yet":s.on_time_pct+"% on time","good"],["Delivery attention",s.delivery_attention,`${s.delivery_backlog} queued · ${s.sent_digests} sent`,"warn"]];
  for(const [name,value,note,cls] of cards){const box=el("div",null,"metric "+(cls||""));box.append(el("label",name),el("strong",value),el("small",note));metrics.append(box);}
  const forecasts=$("forecast");forecasts.replaceChildren();
  const next=report.open_cycles.filter(r=>r.next_alert.kind).sort((a,b)=>a.next_alert.at.localeCompare(b.next_alert.at));
  for(const r of next.slice(0,8)){const line=el("div",null,"task-line"),left=el("div"),right=el("div",null,"date");left.append(el("strong",r.task),el("small",r.employee+" · "+titleCase(r.next_alert.kind)));right.append(el("div",timeLabel(r.next_alert.at)),tag(r.next_alert.state));line.append(left,right);forecasts.append(line);}
  if(!next.length)forecasts.append(el("p","No new alert stages currently forecast.","empty"));
  const workload=$("workload");workload.replaceChildren();const max=Math.max(1,...report.employees.map(r=>r.open));
  for(const r of report.employees){const item=el("div",null,"work-row"),name=el("div",null,"work-label"),bar=el("div",null,"bar");name.append(el("span",r.employee),el("span",r.open+" open"));let segments=[[r.pending+r.scheduled,"pending"],[r.overdue,"late"],[r.escalated,"critical"]];
    const ns="http://www.w3.org/2000/svg", chart=document.createElementNS(ns,"svg");chart.setAttribute("viewBox","0 0 100 4");chart.setAttribute("preserveAspectRatio","none");chart.setAttribute("role","img");chart.setAttribute("aria-label",`${r.pending+r.scheduled} pending or scheduled, ${r.overdue} overdue, ${r.escalated} escalated`);chart.classList.add("work-bar");let offset=0;
    for(const [n,cls] of segments){if(n){const rect=document.createElementNS(ns,"rect");rect.setAttribute("x",String(offset));rect.setAttribute("width",String(100*n/max));rect.setAttribute("height","4");rect.setAttribute("class",cls);chart.append(rect);offset+=100*n/max;}}bar.append(chart);
    item.append(name,bar);workload.append(item);}
  table("employees",report.employees,[["employee","Employee"],["open","Open"],["overdue","Overdue"],["escalated","Escalated"],["completed","Completed"],["on_time_pct","On-time",v=>v===null?"—":v+"%"],["unacknowledged","Unacknowledged"]]);
}
function tracker(){
  const root=$("task-cards");root.replaceChildren();const filter=$("task-filter").value;
  const selected=state.tasks.filter(r=>filter==="all"||(filter==="open"?r.Status!=="Completed":r.Status===filter));
  for(const r of selected){
    const card=el("article",null,"task-card");card.append(tag(r.Status),el("h3",r.Task_Name),el("div",r.Employee+" · "+r.Cycle_Due_Date+" "+r.Due_Time+" IST","taskmeta"));
    if(r.Status==="Completed"){card.append(el("p","Completed by "+r.Completed_By),el("p",timeLabel(r.Completed_At)));root.append(card);continue;}
    const form=el("form"),proof=el("input"),remarks=el("textarea");remarks.placeholder="Optional remarks";remarks.value=r.Remarks||"";remarks.maxLength=1000;
    const proofLabel=el("label",r.Proof_Required==="TICKET"?"Ticket ID":"WhatsApp update posted");
    if(r.Proof_Required==="TICKET"){proof.type="text";proof.value=r.Ticket_ID_or_Link||"";proof.placeholder="OPS-123";proof.maxLength=200;}
    else{proof.type="checkbox";proof.checked=r.Done===true;}
    proofLabel.append(proof);const remarkLabel=el("label","Remarks");remarkLabel.append(remarks);const save=el("button","Save proof & run","primary");save.type="submit";form.append(proofLabel,remarkLabel,save);
    form.addEventListener("submit",e=>{e.preventDefault();perform({action:"proof",cycle_id:r.Cycle_ID,proof:r.Proof_Required==="TICKET"?proof.value:"",done:proof.checked,remarks:remarks.value});});card.append(form);
    if(r.Validation_Message)card.append(el("div",r.Validation_Message,"error-text"));
    if(r.Acknowledged_At)card.append(el("p","Acknowledged · "+timeLabel(r.Acknowledged_At),"muted"));
    else if(r.Manager_Alert_Sent_At||r.Leadership_Escalated_At)card.append(btn("Manager acknowledge",()=>perform({action:"ack",cycle_id:r.Cycle_ID}),"ack"));
    root.append(card);
  }
  if(!selected.length)root.append(el("p","No matching cycles.","empty"));
  table("priority",state.report.open_cycles,[["employee","Employee"],["task","Task"],["status","Status",tag],["risk","Risk",tag],["due_at","Due (IST)",timeLabel],["next_alert","Next policy stage",v=>titleCase(v.kind)||"—"],["next_alert","Eligibility",v=>timeLabel(v.at)]]);
}
function delivery(){
  const outbox=$("outbox");outbox.replaceChildren();
  for(const m of [...state.outbox].reverse()){
    const detail=el("details");detail.append(el("summary",m.subject),el("p","Recorded recipient: "+m.recipient),el("pre",m.body));outbox.append(detail);
  }
  if(!state.outbox.length)outbox.append(el("p","No recorded email yet. Advance to 09:00.","empty"));
  table("ledger",[...state.alerts].reverse(),[["Alert_Type","Type",titleCase],["Cycle_IDs","Cycles"],["Send_Status","State",tag],["Attempts","Attempts"],["Generated_By","Wording"],["Sent_At","Confirmed",timeLabel],["Error","Detail"]]);
  const reviews=$("reviews");reviews.replaceChildren();
  for(const a of state.alerts.filter(r=>["REVIEW_REQUIRED","FAILED"].includes(r.Send_Status))){
    const c=el("div",null,"task-card");c.append(tag(a.Send_Status),el("h3",a.Subject),el("p",a.Error));
    const decision=el("select");for(const x of ["CONFIRM_SENT","RETRY_ONCE","CANCEL"]){const option=el("option",titleCase(x));option.value=x;decision.append(option);}
    const evidence=el("textarea");evidence.placeholder="Describe the simulated evidence (12–500 characters)";evidence.maxLength=500;
    const form=el("form");form.append(decision,evidence);const submit=el("button","Apply simulated review","primary");submit.type="submit";form.append(submit);
    form.addEventListener("submit",e=>{e.preventDefault();perform({action:"review",alert_id:a.Alert_ID,decision:decision.value,evidence:evidence.value});});c.append(form);reviews.append(c);
  }
}
function audit(){
  table("findings",state.report.findings,[["severity","Severity",tag],["code","Code"],["cycle_id","Cycle"],["description","Finding"]]);
  table("runs",state.runs,[["Started","Wall-clock start",timeLabel],["Outcome","Outcome",tag],["Cycles_Created","Created"],["Completions_Processed","Completed"],["Emails_Sent","Delivered"],["Delivery_Attempts","Attempts"],["Review_Required","Review"],["Duration_Ms","ms"]]);
  $("events").textContent=state.last_run.events.join("\n")||"No state changes in the most recent run.";
}
function agentMonitor(){
  const trace=state.last_run.agent_trace||[],registry=state.agent_registry||[],root=$("agent-metrics");root.replaceChildren();
  const cards=[["Specialist agents",registry.length,"Fixed supervisor graph"],["Stages executed",trace.filter(t=>t.state==="OK"||t.state==="ATTENTION").length,"Recurrence runs twice"],["Wording (AI / template)",(state.last_run.AI_Generated||0)+" / "+(state.last_run.Template_Generated||0),"Sandbox uses templates"],["Needs attention",trace.filter(t=>t.state==="FAILED"||t.state==="ATTENTION").length,"Inspect trace below"]];
  for(const [name,value,note] of cards){const card=el("div",null,"metric");card.append(el("label",name),el("strong",value),el("small",note));root.append(card);}
  table("agent-trace",trace,[["agent","Specialist",titleCase],["phase","Phase",titleCase],["state","Outcome",tag],["mode","Execution",titleCase],["duration_ms","Duration",v=>v===null?"Within delivery":label(v)+" ms"],["metrics","Result",v=>Object.entries(v||{}).map(([k,n])=>titleCase(k)+": "+n).join(" · ")||"—"],["reason","Skip reason",titleCase]]);
  table("agent-specs",registry,[["name","Agent",titleCase],["mode","Mode",titleCase],["capability","Responsibility"]]);
}
function render(){ $("clock").textContent=timeLabel(state.clock);$("time-input").value=state.clock.slice(0,16);overview();tracker();delivery();audit();agentMonitor();}
$("run").addEventListener("click",()=>perform({action:"run"}));
document.querySelectorAll(".advance").forEach(b=>b.addEventListener("click",()=>perform({action:"advance",minutes:Number(b.dataset.minutes)})));
$("time-form").addEventListener("submit",e=>{e.preventDefault();perform({action:"set_clock",clock:$("time-input").value});});
$("reset").addEventListener("click",()=>{if(window.confirm("Reset all simulated tasks, emails and run history?"))perform({action:"reset"});});
$("task-filter").addEventListener("change",tracker);
for(const [id,mode] of [["lost","lost"],["reject","reject"]])$(id).addEventListener("click",()=>perform({action:"fault",mode,minutes:Number($("fault-minutes").value)}));
$("export").addEventListener("click",()=>{if(!state)return;const blob=new Blob([JSON.stringify(state.report,null,2)],{type:"application/json"}),url=URL.createObjectURL(blob),a=el("a");a.href=url;a.download="allo-sandbox-report.json";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);});
$("export-agents").addEventListener("click",()=>{if(!state)return;const blob=new Blob([JSON.stringify({clock:state.clock,agent_trace:state.last_run.agent_trace||[],operational_summary:state.last_run.operational_summary||{}},null,2)],{type:"application/json"}),url=URL.createObjectURL(blob),a=el("a");a.href=url;a.download="allo-agent-trace.json";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);});
refresh();
