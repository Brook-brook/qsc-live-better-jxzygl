"use strict";
const $ = id => document.getElementById(id);
const el = (tag, text) => {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
};
let state, search, selected, offer, toast, busy = false, mode = "demo";
function notify(msg, error = false, delay = 5000) {
  clearTimeout(toast);
  $("notice").className = error ? "error" : "";
  $("notice").textContent = msg;
  $("notice").hidden = !msg;
  if (delay) toast = setTimeout(() => $("notice").hidden = true, delay);
}
async function api(cmd, extra = {}) {
  const response = await fetch("/api", {
    method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify({cmd, day:$("day").value, ...extra})
  });
  if (!response.ok) throw Error("连接失败");
  return response.json();
}
async function task(fn) {
  if (busy) return;
  busy = true;
  document.querySelector("main").inert = true;
  document.querySelector("header").inert = true;
  notify("正在处理，请留意学校窗口…", false, 0);
  try {
    const result = await fn();
    notify(result?.msg, result?.error, result?.error ? 12000 : 5000);
  } catch {
    notify("无法连接本机服务，请检查终端。提交中断时先核查学校记录。", true, 12000);
  } finally {
    document.querySelector("main").inert = false;
    document.querySelector("header").inert = false;
    busy = false;
  }
}
function drawProfile() {
  $("fields").replaceChildren();
  const groups = [
    ["活动信息", {title:"借用事项全称", phone:"联系电话", count:"跨学院参与人数", college:"涉及学院", details:"详细理由（至少 20 字）"}],
    ...[["leader","活动负责人"],["organizer","活动组织者"],["teacher","指导老师"]].map(([k,label]) =>
      [label,{[k]:"姓名",[k+"Dept"]:"所在单位",[k+"Phone"]:"手机号码"}])
  ];
  for (const [heading, fields] of groups) {
    const group = el("fieldset",""); group.append(el("legend",heading));
    for (const [key, label] of Object.entries(fields)) {
      const input = el(key === "details" ? "textarea" : "input","");
      input.name = key; input.value = state.profile[key]; input.required = true;
      input.maxLength = 300;
      if (/phone/i.test(key)) { input.type="tel"; input.pattern="1[3-9][0-9]{9}"; }
      if (key === "details") input.minLength = 20;
      if (key === "count") {input.type="number"; input.min=1; input.max=99;}
      const wrapper = el("label",label); wrapper.append(input); group.append(wrapper);
    }
    $("fields").append(group);
  }
}
function tab(name) {
  for (const [id, panel] of [["home","work"],["people","settings"],["logs","activity"]]) {
    $(id).classList.toggle("active",id===name);
    $(panel).hidden = id!==name;
  }
  window.scrollTo(0,0);
}
function reset() {
  selected = search = offer = null;
  $("next").hidden = $("preview").hidden = true;
  draw();
}
const filterKeys = ["building","min_seats","max_seats"];
function setFilters(data) {
  for (const key of filterKeys) $(key).value = data[key];
}
function filters() {
  return {building:$("building").value, min_seats:$("min_seats").valueAsNumber, max_seats:$("max_seats").valueAsNumber};
}
function changed() {
  const f = filters();
  return filterKeys.some(k=>f[k]!==state.filters[k]);
}
function describe(f) {
  return f.building+"、"+state.roomType+"、"+f.min_seats+"–"+f.max_seats+" 座";
}
function validSeats(f) {
  return ["min_seats","max_seats"].every(k=>$(k).validity.valid) && f.min_seats<=f.max_seats;
}
async function saveFilters() {
  const f = filters();
  if (!validSeats(f))
    return {error:true,msg:"座位数请输入 1–9999 的整数，最少座位不能超过最多座位。"};
  if (state.plan==="auto" && !confirm("修改条件将关闭每周自动提交，保存后需重新授权。继续？"))
    return {error:true,msg:"未保存，计划仍使用原条件。"};
  const r = await api("filters",{filters:f});
  if (!r.error) {
    state = await api("state");
    $("plan").value = state.plan;
    setFilters(state.filters);
    reset();
  }
  return r;
}
function drawHero(day) {
  // Saved profiles always include a phone number. The initial sample does not.
  const title = state.profile.phone ? state.profile.title : "教室预约工作台";
  $("heroTitle").textContent = title;
  $("heroTitle").title = title;
  $("headline").textContent = day ? day.replaceAll("-"," / ") : "请选择日期";
  const f = filters();
  $("heroBuilding").textContent = f.building;
  const range = f.min_seats===f.max_seats ? f.min_seats : f.min_seats+"–"+f.max_seats;
  $("heroSeats").textContent = validSeats(f) ? range+" 座" : "";
}
function draw() {
  const demo = mode === "demo", day = $("day").value;
  const dirty = changed();
  $("saveFilters").disabled = !dirty;
  $("filterInfo").textContent = state.roomType+" · "+(dirty?"待保存":"已保存");
  $("defaults").disabled = Boolean(offer) || filterKeys.every(k=>filters()[k]===state.defaults[k]);
  for (const key of filterKeys) $(key).disabled=Boolean(offer);
  drawHero(day);
  $("query").disabled = !$("day").validity.valid;
  $("manual").disabled = $("query").disabled;
  $("slot").textContent = day+" · 11–13 节";
  $("title").textContent = state.profile.title;
  $("count").textContent = state.profile.count+" 人";
  $("badge").textContent = demo ? "演练" : "真实";
  $("badge").className = demo ? "" : "real";
  $("demo").classList.toggle("active",demo);
  $("live").classList.toggle("active",!demo);
  $("manual").hidden = demo;
  $("query").textContent = (dirty?"保存并":"")+(demo ? "查询模拟教室" : "查询学校教室");
  $("help").textContent = demo ? (state.plan==="auto"
    ? "本页仅演练。每周自动提交仍已开启，如需暂停请在「每周计划」中关闭。"
    : "使用模拟数据，不连接学校，也不会提交申请。") :
    "查询会尝试复用上次登录。首次校外使用请点 WebVPN，进入教室借用页。若自动查询失败，可在学校窗口按相同条件查询后读取当前页。";
  $("prepare").textContent = demo ? "生成演练草稿" : "填写学校借用表单";
  $("prepare").disabled = !selected || Boolean(offer);
  $("shuffle").disabled = !search || search.rooms.length < 2 || Boolean(offer);
  $("room").textContent = selected || "尚未选择";
  $("total").textContent = search ? search.rooms.length+" 间" : "待查询";
  $("rooms").replaceChildren();
  if (!search || !search.rooms.length)
    $("rooms").append(el("p",search ? "未找到符合条件的教室。" : "查询后选择一间教室。"));
  for (const r of search?.rooms || []) {
    const btn = el("button",r.name);
    btn.append(el("span",r.seats+" 座"));
    btn.className = selected === r.name ? "selected" : "";
    btn.setAttribute("aria-pressed", String(selected===r.name));
    btn.disabled = Boolean(offer);
    btn.onclick = () => { selected = r.name; $("preview").hidden = true; draw(); };
    $("rooms").append(btn);
  }
}
async function query(cmd) {
  reset();
  if (!$("day").validity.valid) return {error:true,msg:"请选择今天或之后的周六。"};
  if (changed()) {
    const saved = await saveFilters();
    if (saved.error) return saved;
  }
  const r = await api(cmd,{filters:state.filters});
  if (!r.error) { search = r; selected = r.chosen; }
  draw();
  return r;
}
function records() {
  $("events").replaceChildren(...state.events.map(e=>el("p",e.at+"　"+e.msg)));
  $("records").replaceChildren();
  if (!state.records.length) $("records").append(el("p","暂无真实申请。演练仅写入最近操作。"));
  for (const row of state.records) {
    const label = row.state==="审核通过" ? "终审通过 · 预约成功" : row.state;
    const block = el("div",row.day+"　"+row.room+"　"+label); block.className="record";
    if (row.due && ["auto","live"].includes(state.plan)) {
      const time = new Date(row.due*1000).toLocaleString("zh-CN", {
        timeZone:"Asia/Shanghai",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false
      });
      block.append(el("small","计划查终审 · "+time+" 北京时间"));
    }
    const check = el("button","查询审核"), release = el("button","解除本机防重锁");
    check.className = release.className = "link";
    check.onclick = () => refresh("history",{day:row.day});
    release.onclick = () => {
      if (prompt("请先在学校确认没有生效或在审的申请。解除只删除本机记录。输入 "+row.day+" 确认。")===row.day)
        refresh("release",{day:row.day,confirm:row.day});
    };
    if (row.state==="待核对活动表单") {
      const reopen = el("button","恢复原表单");
      reopen.className = "link";
      reopen.onclick = () => {
        const address = prompt("粘贴这条记录对应的 one.zju.edu.cn 活动申请链接。此操作只打开原表单，不重新借用。");
        if (!address) return;
        task(async()=>{
          const result = await api("reopen",{day:row.day,address});
          if (result.error) return result;
          tab("home"); mode="live"; $("day").value=row.day; reset(); selected=row.room;
          return step(result);
        });
      };
      block.append(reopen);
    }
    block.append(check,release); $("records").append(block);
  }
}
function refresh(cmd, extra) {
  task(async()=>{
    const r = cmd && await api(cmd,extra);
    state = await api("state"); records();
    if (cmd==="release" || (cmd==="history" && offer && extra.day===$("day").value &&
        state.records.some(row=>row.day===extra.day && row.state!=="待核对活动表单"))) reset();
    return r;
  });
}
function step(r) {
  offer = r.action ? r : null;
  $("next").hidden = !offer;
  if (offer) $("next").textContent = {advance:"确认下一步 · 可能创建申请",resume:"继续填表",submit:"确认向学校提交"}[r.action];
  if (r.preview) {
    const d = r.preview;
    $("preview").hidden = false;
    $("preview").replaceChildren(el("b","草稿已校验 · 未提交"),el("p",d.details),
      el("p",d.contact_name+" · "+d.contact_phone),el("p","涉及学院 · "+state.profile.college));
  }
  draw(); return r;
}
$("next").onclick = () => {
  const question = offer.action==="submit" ? "已核对人员、单位、活动信息和时间，确认向学校正式提交？" :
    "请先核查本人借用记录，确认无重复申请，且学校页面日期、节次和教室无误。下一步可能创建申请，继续？";
  if (offer.action==="resume" || confirm($("day").value+"　"+selected+"\n"+question))
    task(async()=>step(await api(offer.action,{token:offer.token})));
};
$("prepare").onclick = () => {
  if (mode==="live" && !state.profile.phone) {
    tab("people"); notify("请先填写并保存活动资料。"); return;
  }
  task(async()=>step(await api("prepare",{key:search.key,room:selected})));
};
$("shuffle").onclick = () => {
  const choices=search.rooms.filter(r=>r.name!==selected);
  selected=choices[Math.floor(Math.random()*choices.length)].name;
  $("preview").hidden=true;draw();
};
$("home").onclick=()=>tab("home");
$("people").onclick=()=>tab("people");
$("logs").onclick=()=>{tab("logs");refresh();};
$("refresh").onclick=()=>refresh();
$("vpn").onclick=()=>task(()=>api("vpn"));
$("login").onclick=()=>task(()=>api("login"));
for (const k of filterKeys) $(k).oninput=reset;
$("defaults").onclick=()=>{setFilters(state.defaults);reset();};
$("saveFilters").onclick=()=>task(saveFilters);
$("day").onchange=()=>{reset(); if(mode==="demo" && !changed())task(()=>query(mode));};
$("query").onclick=()=>task(()=>query(mode));
$("manual").onclick=()=>{if(confirm("已在学校确认"+describe(filters())+"、"+$("day").value+" 第 11–13 节，并完成查询？")) task(()=>query("manual"));};
for (const id of ["live","demo"]) $(id).onclick=()=>{if (mode!==id){mode=id;reset();if(id==="demo" && !changed())task(()=>query(mode));}};
$("profile").onsubmit=e=>{
  e.preventDefault();
  task(async()=>{
    const r=await api("save",{data:Object.fromEntries(new FormData(e.target))});
    if(!r.error){state=await api("state");$("plan").value=state.plan;reset();tab("home");}
    return r;
  });
};
$("plan").onchange=()=>task(async()=>{
  const plan=$("plan").value;
  if (plan!=="off" && changed()) {
    $("plan").value=state.plan;
    return {error:true,msg:"请先保存教室条件，再启用每周计划。"};
  }
  const authorize=plan==="auto" ? prompt("每周一 08:00 使用已保存的活动资料，随机选择当周六第 11–13 节的教室（"+describe(state.filters)+"），向学校提交真实申请。错过后周一当天会补跑，若现在已过 08:00，启用后可能立即提交。补跑提交后 3 小时查终审。请先手动验证。输入「确认每周自动提交」授权，取消则不启用。") : "";
  const r=await api("plan",plan==="off" ? {plan} : {plan,authorize,filters:state.filters});
  if(r.error) $("plan").value=state.plan;
  else {state.plan=$("plan").value;draw();}
  return r;
});
$("forget").onclick=()=>{if(confirm("关闭学校窗口，清除学校与 WebVPN 登录并停用计划？请先保存未完成的内容。"))task(async()=>{
  const r=await api("forget");
  if(!r.error){state=await api("state");$("plan").value=state.plan;reset();}
  return r;
});};
$("clear").onclick=()=>{if(confirm("清除本机人员资料和学校登录会话，同时停用计划？"))task(async()=>{
  const r=await api("clear");if(!r.error) location.reload();return r;
});};
task(async()=>{
  state=await api("state");
  $("building").replaceChildren(...state.buildings.map(name=>el("option",name)));
  setFilters(state.filters);
  $("day").value=state.day; $("day").step="7"; $("day").min=state.day;
  $("plan").value=state.plan; drawProfile();
  await query("demo");
});
