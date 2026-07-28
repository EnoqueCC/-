"use strict";

const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const devices = new Map();
const selected = new Set();
const deviceTemplates = new Map();
const vehicleTemplates = new Map();
let activeId = null;
let visibleIds = [];
let toastTimer = null;
let backendVersionWarned = false;

const statusLabel = {
  Available:"空闲",Preparing:"准备中",Charging:"充电中",SuspendedEV:"车辆暂停",
  SuspendedEVSE:"设备暂停",Finishing:"结束中",Reserved:"已预约",Unavailable:"不可用",Faulted:"故障"
};

function esc(value){return String(value??"").replace(/[&<>'"]/g,char=>({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[char]));}
function showToast(message,type=""){clearTimeout(toastTimer);const toast=$("#toast");toast.textContent=i18n.translate(message);toast.className=`toast show ${type}`;toastTimer=setTimeout(()=>toast.className="toast",3200);}
const nativeConfirm=window.confirm.bind(window);window.confirm=message=>nativeConfirm(i18n.translate(message));
function formatDuration(seconds){const total=Math.max(0,Number(seconds)||0),h=Math.floor(total/3600),m=Math.floor(total%3600/60),s=Math.floor(total%60);return h?`${h}:${String(m).padStart(2,"0")}:${String(s).padStart(2,"0")}`:`${String(m).padStart(2,"0")}:${String(s).padStart(2,"0")}`;}
function statusClass(device){if(device.connectorStatus==="Faulted")return "faulted";if(device.connectorStatus==="Charging")return "charging";if(["connecting","reconnecting"].includes(device.connection))return "connecting";if(device.connected)return "online";return "offline";}

async function request(url,options={}){
  const response=await fetch(url,{...options,headers:{"Content-Type":"application/json",...(options.headers||{})}});
  const data=response.status===204?null:await response.json();
  if(!response.ok)throw new Error(data?.detail||`HTTP ${response.status}`);
  return data;
}

async function refresh(){const data=await request("/api/devices");setOverview(data);}
async function loadTemplates(){setTemplates(await request("/api/templates"));}
function setTemplates(data){
  deviceTemplates.clear();vehicleTemplates.clear();
  (data.deviceTemplates||[]).forEach(item=>deviceTemplates.set(item.id,item));
  (data.vehicleTemplates||[]).forEach(item=>vehicleTemplates.set(item.id,item));
  renderTemplateControls();renderTemplateLibrary();i18n.localize(document);
}
function fillTemplateSelect(select,items,label){
  if(!select)return;const current=select.value;
  select.innerHTML=`<option value="">${label}</option>${[...items.values()].map(item=>`<option value="${esc(item.id)}">${esc(item.name)}</option>`).join("")}`;
  if(items.has(current))select.value=current;
}
function renderTemplateControls(){
  fillTemplateSelect($("#deviceTemplateSelect"),deviceTemplates,"选择设备模板");
  fillTemplateSelect($("#batchDeviceTemplate"),deviceTemplates,"设备模板");
  fillTemplateSelect($("#vehicleTemplateSelect"),vehicleTemplates,"选择车辆模板");
  fillTemplateSelect($("#batchVehicleTemplate"),vehicleTemplates,"车辆模板");
  $$('[data-template-select="device"]').forEach(select=>fillTemplateSelect(select,deviceTemplates,"不使用模板"));
  $$('[data-template-select="vehicle"]').forEach(select=>fillTemplateSelect(select,vehicleTemplates,"不使用模板"));
}
function templateSummary(kind,data){
  return kind==="device"?`${esc(data.connector_standard||"—")} · ${Number(data.connector_count||1)} 枪 · ${Number(data.power_kw).toFixed(0)} kW`:`${esc(data.connector_standard||"—")} · ${Number(data.battery_capacity_kwh).toFixed(0)} kWh · ${Number(data.max_power_kw).toFixed(0)} kW`;
}
function templateList(items,kind){
  return items.size?[...items.values()].map(item=>`<article class="template-item"><div><strong>${esc(item.name)}</strong><p>${esc(item.description||templateSummary(kind,item.data))}</p></div><div class="template-actions"><button data-template-action="edit" data-template-kind="${kind}" data-template-id="${esc(item.id)}" title="编辑名称和备注">编辑</button><button data-template-action="copy" data-template-kind="${kind}" data-template-id="${esc(item.id)}" title="复制为新模板">复制</button><button class="danger" data-template-action="delete" data-template-kind="${kind}" data-template-id="${esc(item.id)}" title="删除模板">×</button></div></article>`).join(""):'<div class="template-empty">还没有模板</div>';
}
function renderTemplateLibrary(){
  if(!$("#deviceTemplateCount"))return;
  $("#deviceTemplateCount").textContent=`${deviceTemplates.size} 个`;$("#vehicleTemplateCount").textContent=`${vehicleTemplates.size} 个`;
  $("#deviceTemplateList").innerHTML=templateList(deviceTemplates,"device");$("#vehicleTemplateList").innerHTML=templateList(vehicleTemplates,"vehicle");
}
function setOverview(data){if(data.schemaVersion!==2&&!backendVersionWarned){backendVersionWarned=true;showToast("当前后端仍是旧版本，请重启 start.cmd 后再保存新增参数","error");}devices.clear();(data.devices||[]).forEach(device=>devices.set(device.deviceId,device));render();}
function updateDevice(device){devices.set(device.deviceId,device);render();if(activeId===device.deviceId)renderDrawer(device,false);}

function filteredDevices(){
  const query=$("#searchInput").value.trim().toLowerCase(),filter=$("#statusFilter").value;
  return [...devices.values()].filter(device=>{
    const matchesText=!query||device.deviceId.toLowerCase().includes(query)||String(device.vehicle?.name||"").toLowerCase().includes(query)||String(device.config?.connector_standard||"").toLowerCase().includes(query)||String(device.config?.model||"").toLowerCase().includes(query);
    const matchesStatus=filter==="all"||(filter==="online"&&device.connected)||(filter==="charging"&&device.connectorStatus==="Charging")||(filter==="faulted"&&device.connectorStatus==="Faulted")||(filter==="offline"&&!device.connected);
    return matchesText&&matchesStatus;
  });
}

function render(){
  const all=[...devices.values()],items=filteredDevices();visibleIds=items.map(item=>item.deviceId);
  $("#totalCount").textContent=all.length;$("#onlineCount").textContent=all.filter(item=>item.connected).length;
  $("#chargingCount").textContent=all.filter(item=>item.connectorStatus==="Charging").length;$("#faultCount").textContent=all.filter(item=>item.connectorStatus==="Faulted").length;
  $("#resultCount").textContent=`${items.length} 台设备`;$("#emptyState").classList.toggle("hidden",items.length>0);
  $("#deviceGrid").innerHTML=items.length?`<div class="fleet-head" aria-hidden="true"><span>设备</span><span>枪口运行状态</span><span>设备汇总</span><span>操作</span></div>${items.map(fleetRowTemplate).join("")}`:"";
  $("#selectedCount").textContent=selected.size;$("#batchBar").classList.toggle("visible",selected.size>0);$("#deselectVisibleBtn").disabled=!visibleIds.some(id=>selected.has(id));i18n.localize(document);
}

function cardTemplate(device){
  const stateClass=statusClass(device),soc=Math.max(0,Math.min(100,Number(device.soc)||0));
  const connectedText=device.connection==="reconnecting"?"重连中":device.connection==="connecting"?"连接中":device.connected?"在线":"离线";
  const stateText=device.connectorStatus==="Faulted"?"故障":connectedText;
  const transaction=device.transactionId===null?"无交易":`交易 #${device.transactionId}`;
  const config=device.config||{},formLabel={integrated:"一体式",split:"分体式",wallbox:"壁挂式",mobile:"移动式"}[config.device_form]||"一体式";
  const primaryCommand=device.transactionId!==null?"stop":device.connected?"quick_start":"connect";
  const primaryLabel=device.transactionId!==null?"停止":device.connected?"启动":"连接";
  const connectorCount=Number(config.connector_count||1);
  const connectorCards=(device.connectors||Array.from({length:connectorCount},(_,index)=>({connectorId:index+1,status:index?device.connected?"Available":"Unavailable":device.connectorStatus,transactionId:index?null:device.transactionId,powerKw:index?0:device.powerKw,soc:index?null:device.soc,operational:true}))).map(connector=>{
    const charging=connector.status==="Charging",label=statusLabel[connector.status]||connector.status;
    const detail=charging?`${Number(connector.powerKw||0).toFixed(1)} kW · ${Number(connector.voltageV||0).toFixed(0)} V · ${Number(connector.currentA||0).toFixed(1)} A · SOC ${Math.round(connector.soc||0)}% · ${formatDuration(connector.durationSeconds||0)}`:label;
    return `<div class="connector-slot ${charging?"charging":""}"><span><i></i>枪 ${connector.connectorId}</span><b>${esc(detail)}</b></div>`;
  }).join("");
  const multiConnectorPanel=connectorCount>1?`<div class="connector-overview">${connectorCards}</div>`:"";
  const singleConnectorPanel=connectorCount===1?`<div class="soc-row"><b>${Math.round(soc)}%</b><span>目标 ${Math.round(device.vehicle?.target_soc??100)}%</span></div><div class="soc-track"><div class="soc-fill" style="width:${soc}%;background:${soc<=15?"var(--red)":soc<=30?"var(--orange)":soc>=(device.vehicle?.target_soc??100)?"var(--green)":"var(--blue)"}"></div></div>`:"";
  return `<article class="device-card ${selected.has(device.deviceId)?"selected":""}" data-device-id="${esc(device.deviceId)}">
    <div class="card-head"><input class="card-check" type="checkbox" aria-label="选择 ${esc(device.deviceId)}" ${selected.has(device.deviceId)?"checked":""}>
      <div class="device-name"><h3>${esc(device.deviceId)}</h3><p>${esc(device.vehicle?.name||"默认车辆")}</p></div><span class="status-dot ${stateClass}">${stateText}</span></div>
    <div class="device-tags"><span>${formLabel}</span><span>${Number(config.connector_count||1)} 枪</span><span>${esc(config.connector_standard||"—")}</span></div>
    <div class="transaction-row"><strong>${esc(statusLabel[device.connectorStatus]||device.connectorStatus)}</strong><span>${transaction}</span></div>
    ${singleConnectorPanel}${multiConnectorPanel}
    <div class="metrics"><div class="metric"><b>${Number(device.powerKw||0).toFixed(1)}</b><span>功率 kW</span></div><div class="metric"><b>${Number(device.voltageV||0).toFixed(0)}</b><span>电压 V</span></div><div class="metric"><b>${Number(device.currentA||0).toFixed(1)}</b><span>电流 A</span></div></div>
    <div class="card-foot"><span>${device.transactionId===null?`${Number(device.energyKwh||0).toFixed(3)} kWh`:formatDuration(device.durationSeconds)}</span><div class="card-actions"><button data-card-command="details">详情</button><button class="primary" data-card-command="${primaryCommand}">${primaryLabel}</button></div></div>
  </article>`;
}

function fleetRowTemplate(device){
  const stateClass=statusClass(device);
  const connectedText=device.connection==="reconnecting"?"重连中":device.connection==="connecting"?"连接中":device.connected?"在线":"离线";
  const stateText=device.connectorStatus==="Faulted"?"故障":connectedText;
  const config=device.config||{},formLabel={integrated:"一体式",split:"分体式",wallbox:"壁挂式",mobile:"移动式"}[config.device_form]||"一体式";
  const connectorCount=Number(config.connector_count||1);
  const connectors=device.connectors||Array.from({length:connectorCount},(_,index)=>({connectorId:index+1,status:index?device.connected?"Available":"Unavailable":device.connectorStatus,transactionId:index?null:device.transactionId,powerKw:index?0:device.powerKw,voltageV:index?0:device.voltageV,currentA:index?0:device.currentA,soc:index?null:device.soc,durationSeconds:index?0:device.durationSeconds}));
  const hasTransaction=connectors.some(item=>item.transactionId!==null&&item.transactionId!==undefined);
  const primaryCommand=hasTransaction?"stop":device.connected?"quick_start":"connect";
  const primaryLabel=hasTransaction?"停止":device.connected?"启动":"连接";
  const chargingCount=connectors.filter(item=>item.status==="Charging").length;
  const connectorRows=connectors.map(connector=>{
    const charging=connector.status==="Charging",faulted=connector.status==="Faulted",soc=Math.max(0,Math.min(100,Number(connector.soc)||0));
    const transaction=connector.transactionId==null?"无交易":`#${connector.transactionId} · ${formatDuration(connector.durationSeconds)}`;
    return `<div class="connector-line ${charging?"charging":""} ${faulted?"faulted":""}">
      <div class="connector-identity"><span class="connector-dot"></span><strong>枪 ${connector.connectorId}</strong><span>${esc(statusLabel[connector.status]||connector.status)}</span></div>
      <div class="connector-reading"><b>${Number(connector.powerKw||0).toFixed(1)}</b><span>kW</span></div>
      <div class="connector-reading"><b>${Number(connector.voltageV||0).toFixed(0)}</b><span>V</span></div>
      <div class="connector-reading"><b>${Number(connector.currentA||0).toFixed(1)}</b><span>A</span></div>
      <div class="connector-soc"><div><span>SOC</span><b>${connector.soc==null?"—":`${Math.round(soc)}%`}</b></div><div class="soc-track"><div class="soc-fill" style="width:${soc}%"></div></div></div>
      <span class="connector-transaction">${esc(transaction)}</span>
    </div>`;
  }).join("");
  return `<article class="device-row ${selected.has(device.deviceId)?"selected":""}" data-device-id="${esc(device.deviceId)}">
    <div class="device-cell"><div class="device-title"><input class="card-check" type="checkbox" aria-label="选择 ${esc(device.deviceId)}" ${selected.has(device.deviceId)?"checked":""}><div><h3>${esc(device.deviceId)}</h3><span class="status-dot ${stateClass}">${stateText}</span></div></div><p>${formLabel} · ${connectorCount} 枪 · ${esc(config.connector_standard||"—")}</p></div>
    <div class="connector-lines">${connectorRows}</div>
    <div class="station-total"><div><b>${chargingCount}<small> / ${connectorCount}</small></b><span>充电中</span></div><div><b>${Number(device.powerKw||0).toFixed(1)}</b><span>总功率 kW</span></div><div><b>${Number(device.energyKwh||0).toFixed(3)}</b><span>电量 kWh</span></div></div>
    <div class="row-actions"><button data-card-command="details">详情</button><button class="primary" data-card-command="${primaryCommand}">${primaryLabel}</button></div>
  </article>`;
}

$("#deviceGrid").addEventListener("click",async event=>{
  const card=event.target.closest(".device-row");if(!card)return;const id=card.dataset.deviceId;
  if(event.target.classList.contains("card-check")){event.target.checked?selected.add(id):selected.delete(id);render();return;}
  const action=event.target.closest("[data-card-command]");
  if(action){
    event.stopPropagation();const command=action.dataset.cardCommand;
    if(command==="details"){openDrawer(id);return;}
    const connectors=devices.get(id)?.connectors||[],target=command==="stop"?connectors.find(item=>item.transactionId!==null):connectors.find(item=>["Available","Preparing"].includes(item.status));
    const payload=command==="quick_start"?{idTag:`EV-${id}`} : command==="stop"?{reason:"Local"}:{};if(target)payload.connectorId=target.connectorId;
    action.disabled=true;await runCommand(id,command,payload,command==="connect"?"正在连接":command==="stop"?"交易已停止":"充电已启动").catch(()=>{});action.disabled=false;return;
  }
  openDrawer(id);
});

function openDrawer(id){activeId=id;renderDrawer(devices.get(id),true);$("#detailDrawer").classList.add("open");$("#drawerBackdrop").classList.add("visible");}
function closeDrawer(){activeId=null;$("#detailDrawer").classList.remove("open");$("#drawerBackdrop").classList.remove("visible");}
$("#closeDrawerBtn").addEventListener("click",closeDrawer);$("#drawerBackdrop").addEventListener("click",closeDrawer);

function setField(form,name,value){const field=form.elements[name];if(!field)return;if(field.type==="checkbox")field.checked=!!value;else if(document.activeElement!==field)field.value=value??"";}
function fillConfigFields(config){const form=$("#deviceForm");setField(form,"serverUrl",config.server_url);setField(form,"vendor",config.vendor);setField(form,"model",config.model);setField(form,"heartbeatInterval",config.heartbeat_interval);setField(form,"meterInterval",config.meter_interval);setField(form,"appendId",config.append_id);setField(form,"autoReconnect",config.auto_reconnect);setField(form,"deviceForm",config.device_form);setField(form,"connectorCount",config.connector_count);setField(form,"connectorStandard",config.connector_standard);setField(form,"powerDistribution",config.power_distribution);setField(form,"moduleCount",config.module_count);setField(form,"simultaneousSessions",config.simultaneous_sessions);setField(form,"powerKw",config.power_kw);setField(form,"stationMaxCurrentA",config.max_current_a);setField(form,"voltage",config.voltage);setField(form,"phaseCount",config.phase_count);}
function fillVehicleFields(vehicle){const form=$("#deviceForm");setField(form,"vehicleName",vehicle.name);setField(form,"vehicleConnectorStandard",vehicle.connector_standard);setField(form,"onboardChargerKw",vehicle.onboard_charger_kw);setField(form,"batteryCapacityKwh",vehicle.battery_capacity_kwh);setField(form,"vehicleMaxPowerKw",vehicle.max_power_kw);setField(form,"vehicleMaxCurrentA",vehicle.max_current_a);setField(form,"efficiency",vehicle.efficiency);setField(form,"minVoltageV",vehicle.min_voltage_v);setField(form,"maxVoltageV",vehicle.max_voltage_v);setField(form,"initialSoc",vehicle.initial_soc);setField(form,"targetSoc",vehicle.target_soc);}
function fillConnectorTargets(device){const options=(device.connectors||[]).map(item=>`<option value="${item.connectorId}">枪 ${item.connectorId} · ${esc(statusLabel[item.status]||item.status)}</option>`).join("");["#vehicleConnectorTarget","#operationConnectorTarget"].forEach(id=>{const select=$(id),current=select.value;select.innerHTML=options;if([...select.options].some(option=>option.value===current))select.value=current;select.closest(".connector-target-row")?.classList.toggle("hidden",(device.connectors||[]).length<=1);});}
function selectedConnector(device,selector="#vehicleConnectorTarget"){const id=Number($(selector)?.value||1);return (device.connectors||[]).find(item=>item.connectorId===id)||(device.connectors||[])[0];}
function renderDrawer(device,fillForm){if(!device)return;const form=$("#deviceForm"),config=device.config||{};fillConnectorTargets(device);const connector=selectedConnector(device),vehicle=connector?.vehicle||device.vehicle||{};
  $("#drawerTitle").textContent=device.deviceId;const cls=statusClass(device);$("#drawerStatus").className=`status-pill ${cls}`;$("#drawerStatus").textContent=statusLabel[device.connectorStatus]||device.connectorStatus;
  $("#drawerTransaction").textContent=device.transactionId===null?"无交易":`交易 #${device.transactionId} · ${formatDuration(device.durationSeconds)}`;
  $("#livePower").textContent=Number(device.powerKw||0).toFixed(1);$("#liveVoltage").textContent=Number(device.voltageV||0).toFixed(0);$("#liveCurrent").textContent=Number(device.currentA||0).toFixed(1);$("#liveSoc").textContent=Math.round(device.soc||0);
  if(fillForm){fillConfigFields(config);fillVehicleFields(vehicle);}i18n.localize($("#detailDrawer"));
}

function formPayload(){const form=$("#deviceForm"),value=name=>form.elements[name].value,number=name=>Number(value(name));return {connectorId:Number($("#vehicleConnectorTarget").value||1),config:{serverUrl:value("serverUrl").trim(),vendor:value("vendor").trim(),model:value("model").trim(),heartbeatInterval:number("heartbeatInterval"),meterInterval:number("meterInterval"),appendId:form.elements.appendId.checked,autoReconnect:form.elements.autoReconnect.checked,deviceForm:value("deviceForm"),connectorCount:number("connectorCount"),connectorStandard:value("connectorStandard"),powerDistribution:value("powerDistribution"),moduleCount:number("moduleCount"),simultaneousSessions:number("simultaneousSessions"),powerKw:number("powerKw"),maxCurrentA:number("stationMaxCurrentA"),voltage:number("voltage"),phaseCount:number("phaseCount")},vehicle:{name:value("vehicleName").trim(),connectorStandard:value("vehicleConnectorStandard"),onboardChargerKw:number("onboardChargerKw"),batteryCapacityKwh:number("batteryCapacityKwh"),maxPowerKw:number("vehicleMaxPowerKw"),maxCurrentA:number("vehicleMaxCurrentA"),efficiency:number("efficiency"),minVoltageV:number("minVoltageV"),maxVoltageV:number("maxVoltageV"),initialSoc:number("initialSoc"),targetSoc:number("targetSoc")}};}
$("#deviceForm").addEventListener("submit",async event=>{event.preventDefault();if(!activeId)return;const payload=formPayload();try{const state=await request(`/api/devices/${encodeURIComponent(activeId)}`,{method:"PATCH",body:JSON.stringify(payload)}),saved=(state.connectors||[]).find(item=>item.connectorId===payload.connectorId)?.vehicle||state.vehicle;if(state.config?.device_form!==payload.config.deviceForm||Number(state.config?.connector_count)!==payload.config.connectorCount||state.config?.connector_standard!==payload.config.connectorStandard||saved?.connector_standard!==payload.vehicle.connectorStandard||Number(saved?.onboard_charger_kw)!==payload.vehicle.onboardChargerKw)throw new Error("后端未接受新增参数，请重启 start.cmd 后重试");updateDevice(state);renderDrawer(state,true);showToast("设备和车辆配置已保存");}catch(error){showToast(error.message,"error");}});
$("#applyDeviceTemplateBtn").addEventListener("click",()=>{const item=deviceTemplates.get($("#deviceTemplateSelect").value);if(!item){showToast("请先选择设备模板","error");return;}fillConfigFields(item.data);showToast(`已读取“${item.name}”，保存后生效`);});
$("#applyVehicleTemplateBtn").addEventListener("click",()=>{const item=vehicleTemplates.get($("#vehicleTemplateSelect").value);if(!item){showToast("请先选择车辆模板","error");return;}fillVehicleFields(item.data);showToast(`已读取“${item.name}”，保存后生效`);});
function openSaveTemplate(kind,item=null){const form=$("#saveTemplateForm");form.reset();form.elements.kind.value=kind;form.elements.templateId.value=item?.id||"";form.elements.name.value=item?.name||"";form.elements.description.value=item?.description||"";i18n.setText($("#saveTemplateTitle"),`${item?"编辑":"新建"}${kind==="device"?"设备":"车辆"}模板`);$("#saveTemplateDialog").showModal();setTimeout(()=>form.elements.name.focus(),50);}
$("#saveDeviceTemplateBtn").addEventListener("click",()=>openSaveTemplate("device"));$("#saveVehicleTemplateBtn").addEventListener("click",()=>openSaveTemplate("vehicle"));
$("#saveTemplateForm").addEventListener("submit",async event=>{event.preventDefault();const form=event.currentTarget,kind=form.elements.kind.value,id=form.elements.templateId.value,payload=formPayload();try{const body={name:form.elements.name.value.trim(),description:form.elements.description.value.trim()};if(!id)body.data=kind==="device"?payload.config:payload.vehicle;await request(id?`/api/templates/${kind}/${encodeURIComponent(id)}`:`/api/templates/${kind}`,{method:id?"PUT":"POST",body:JSON.stringify(body)});await loadTemplates();form.closest("dialog").close();showToast(id?"模板信息已更新":"已新增模板，原有模板不会被覆盖");}catch(error){showToast(error.message,"error");}});

async function runCommand(id,command,payload={},message=""){
  const connectorId=Number(payload.connectorId||1);delete payload.connectorId;try{const data=await request(`/api/devices/${encodeURIComponent(id)}/command`,{method:"POST",body:JSON.stringify({command,connectorId,payload})});if(data.state)updateDevice(data.state);if(message)showToast(message);return data.result;}catch(error){showToast(error.message,"error");throw error;}
}
$("#detailDrawer").addEventListener("click",async event=>{const button=event.target.closest("[data-command]");if(!button||!activeId)return;const command=button.dataset.command;let payload={connectorId:Number($("#operationConnectorTarget").value||1)};if(["authorize","quick_start"].includes(command))payload.idTag=$("#operationIdTag").value.trim();if(command==="stop")payload.reason="Local";if(command==="status")payload.status=$("#operationStatus").value;if(command==="fault")payload.errorCode="OtherError";button.disabled=true;await runCommand(activeId,command,payload,`${command} 已执行`).catch(()=>{});button.disabled=false;});
$("#vehicleConnectorTarget").addEventListener("change",()=>{const device=devices.get(activeId),connector=selectedConnector(device);if(connector)fillVehicleFields(connector.vehicle);});

$$('[data-drawer-tab]').forEach(tab=>tab.addEventListener("click",async()=>{$$('[data-drawer-tab]').forEach(item=>item.classList.toggle("active",item===tab));$$('[data-drawer-panel]').forEach(panel=>panel.classList.toggle("active",panel.dataset.drawerPanel===tab.dataset.drawerTab));if(tab.dataset.drawerTab==="logs"&&activeId)await loadLogs();}));
async function loadLogs(){try{renderLogs(await request(`/api/devices/${encodeURIComponent(activeId)}/logs`));}catch(error){showToast(error.message,"error");}}
function renderLogs(logs){$("#logCount").textContent=`${logs.length} 条记录`;$("#logList").innerHTML=logs.length?logs.map(logTemplate).join(""):'<div class="empty-state"><p>暂无通信记录</p></div>';i18n.localize($("#logList").parentElement);}
function logTemplate(log){const payload=typeof log.payload==="string"?i18n.translate(log.payload):JSON.stringify(log.payload??{},null,2);return `<article class="log-entry ${esc(log.direction)}"><div class="log-meta"><strong>${esc(i18n.translate(log.label||log.direction))}</strong><span>${new Date(log.timestamp).toLocaleTimeString(i18n.locale,{hour12:false})}</span><span>${esc(log.action||"")}</span></div><pre>${esc(payload)}</pre></article>`;}
$("#clearLogsBtn").addEventListener("click",()=>activeId&&runCommand(activeId,"clear_logs",{},"日志已清空").then(()=>renderLogs([])).catch(()=>{}));

$("#searchInput").addEventListener("input",render);$("#statusFilter").addEventListener("change",render);
$("#selectVisibleBtn").addEventListener("click",()=>{visibleIds.forEach(id=>selected.add(id));render();});
$("#batchModeBtn").addEventListener("click",()=>{visibleIds.forEach(id=>selected.add(id));render();if(visibleIds.length)showToast(`已选择当前结果中的 ${visibleIds.length} 台设备`);else showToast("当前没有可批量操作的设备","error");});
$("#deselectVisibleBtn").addEventListener("click",()=>{visibleIds.forEach(id=>selected.delete(id));render();});
$("#clearSelectionBtn").addEventListener("click",()=>{selected.clear();render();});
$("#batchBar").addEventListener("click",async event=>{const button=event.target.closest("[data-batch]");if(!button)return;let command=button.dataset.batch,payload={};if(command==="delete"&&!confirm(`确定删除选中的 ${selected.size} 台充电桩？设备连接、交易和日志都会被移除，此操作不可撤销。`))return;if(command==="quick_start")payload.idTag="EV-{deviceId}";if(command==="stop")payload.reason="Local";if(command==="status")payload.status=$("#batchStatus").value;if(command==="fault")payload.errorCode="OtherError";if(command==="apply_device_template"){const item=deviceTemplates.get($("#batchDeviceTemplate").value);if(!item){showToast("请先选择设备模板","error");return;}command="configure";payload=item.data;}if(command==="apply_vehicle_template"){const item=vehicleTemplates.get($("#batchVehicleTemplate").value);if(!item){showToast("请先选择车辆模板","error");return;}command="configure_vehicle";payload=item.data;}button.disabled=true;try{const result=await request("/api/batch/command",{method:"POST",body:JSON.stringify({deviceIds:[...selected],command,payload,concurrency:Number($("#batchConcurrency").value)})});if(command==="delete")result.results.filter(item=>item.ok).forEach(item=>selected.delete(item.deviceId));showToast(`${command==="delete"?"批量删除":"批量操作"}完成：成功 ${result.succeeded}，失败 ${result.failed}`,result.failed?"error":"");await refresh();}catch(error){showToast(error.message,"error");}finally{button.disabled=false;}});

$("#addBtn").addEventListener("click",()=>$("#addDialog").showModal());$("#generateBtn").addEventListener("click",()=>$("#generateDialog").showModal());
document.addEventListener("change",event=>{const select=event.target.closest('[data-template-select="device"]');if(!select)return;const item=deviceTemplates.get(select.value),form=select.closest("form");if(item&&form?.elements.serverUrl)form.elements.serverUrl.value=item.data.server_url||"";});
$("#addForm").addEventListener("submit",async event=>{event.preventDefault();const form=event.currentTarget;try{const state=await request("/api/devices",{method:"POST",body:JSON.stringify({deviceTemplateId:form.elements.deviceTemplateId.value,vehicleTemplateId:form.elements.vehicleTemplateId.value,chargePointId:form.elements.chargePointId.value.trim(),serverUrl:form.elements.serverUrl.value.trim(),appendId:form.elements.appendId.checked})});devices.set(state.deviceId,state);form.closest("dialog").close();render();openDrawer(state.deviceId);showToast("设备已添加");}catch(error){showToast(error.message,"error");}});
$("#generateForm").addEventListener("submit",async event=>{event.preventDefault();const form=event.currentTarget;try{const data=await request("/api/devices/generate",{method:"POST",body:JSON.stringify({prefix:form.elements.prefix.value,start:Number(form.elements.start.value),count:Number(form.elements.count.value),width:Number(form.elements.width.value),deviceTemplateId:form.elements.deviceTemplateId.value,vehicleTemplateId:form.elements.vehicleTemplateId.value,config:{serverUrl:form.elements.serverUrl.value.trim()}})});data.created.forEach(device=>devices.set(device.deviceId,device));form.closest("dialog").close();render();showToast(`已生成 ${data.count} 台设备`);}catch(error){showToast(error.message,"error");}});
$("#deleteDeviceBtn").addEventListener("click",async()=>{if(!activeId||!confirm(`确定删除设备 ${activeId}？`))return;const id=activeId;try{await request(`/api/devices/${encodeURIComponent(id)}`,{method:"DELETE"});devices.delete(id);selected.delete(id);closeDrawer();render();showToast("设备已删除");}catch(error){showToast(error.message,"error");}});

function connectEvents(){const scheme=location.protocol==="https:"?"wss":"ws",socket=new WebSocket(`${scheme}://${location.host}/ws/ui`);socket.onmessage=event=>{if(event.data==="pong")return;const message=JSON.parse(event.data);if(message.type==="init")setOverview(message.data);else if(message.type==="state")updateDevice(message.data);else if(message.type==="device_added")updateDevice(message.data);else if(message.type==="devices_added"){message.data.forEach(updateDevice);}else if(message.type==="device_removed"){devices.delete(message.deviceId);selected.delete(message.deviceId);render();}else if(message.type==="templates_changed")setTemplates(message.data);else if(message.type==="log"&&message.deviceId===activeId&&$("[data-drawer-panel=logs]").classList.contains("active")){loadLogs();}else if(message.type==="logs_cleared"&&message.deviceId===activeId)renderLogs([]);};socket.onopen=()=>setInterval(()=>socket.readyState===WebSocket.OPEN&&socket.send("ping"),20000);socket.onclose=()=>setTimeout(connectEvents,1500);socket.onerror=()=>socket.close();}

window.addEventListener("localechange",()=>{render();if(activeId)renderDrawer(devices.get(activeId),false);renderTemplateControls();i18n.localize(document);});
Promise.all([refresh(),loadTemplates()]).catch(error=>showToast(error.message,"error"));connectEvents();
