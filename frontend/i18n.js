"use strict";

window.i18n = (() => {
  const STORAGE_KEY = "ocpp-simulator-locale";
  const SUPPORTED = new Set(["zh-CN", "pt-BR"]);
  const pt = {
    "OCPP 设备模拟器":"Simulador de dispositivos OCPP","模板库 · OCPP Simulator":"Biblioteca de modelos · OCPP Simulator",
    "多设备充电模拟平台":"Plataforma de simulação de recarga",
    "设备概览":"Visão geral dos dispositivos","设备":"Dispositivos","在线":"Online","充电":"Carregando","故障":"Falhas",
    "模板库":"Biblioteca de modelos","＋ 添加设备":"＋ Adicionar dispositivo","监控和控制所有 OCPP 1.6J 模拟终端。":"Monitore e controle todos os terminais OCPP 1.6J simulados.",
    "批量生成":"Gerar em lote","设备工具栏":"Ferramentas de dispositivos","搜索充电桩 ID 或车辆":"Buscar ID do carregador ou veículo",
    "全部状态":"Todos os status","充电中":"Carregando","离线":"Offline","全选当前设备":"Selecionar dispositivos visíveis","取消当前选择":"Desmarcar seleção visível",
    "批量操作当前结果":"Operar resultados em lote","还没有匹配的设备":"Nenhum dispositivo correspondente","添加一台设备，或调整当前筛选条件。":"Adicione um dispositivo ou ajuste os filtros.",
    "批量操作":"Operações em lote","连接":"Conectar","开始充电":"Iniciar recarga","停止":"Parar","准备中":"Preparando","空闲":"Disponível",
    "车辆暂停":"Suspenso pelo veículo","设备暂停":"Suspenso pelo carregador","结束中":"Finalizando","已预约":"Reservado","不可用":"Indisponível",
    "调整枪状态":"Alterar status do conector","应用设备模板":"Aplicar modelo de dispositivo","应用车辆模板":"Aplicar modelo de veículo","触发 / 恢复故障":"Ativar / limpar falha",
    "清空日志":"Limpar logs","断开":"Desconectar","删除设备":"Excluir dispositivos","取消选择":"Cancelar seleção","枪状态":"Status do conector","设备模板":"Modelo de dispositivo","车辆模板":"Modelo de veículo","批量并发数":"Concorrência do lote",
    "设备详情":"Detalhes do dispositivo","关闭":"Fechar","无交易":"Sem transação","配置":"Configuração","操作":"Operações","日志":"Logs",
    "读取设备模板":"Carregar modelo de dispositivo","存为模板":"Salvar como modelo","连接设置":"Configuração da conexão","CSMS WebSocket 地址":"Endereço WebSocket do CSMS","厂商":"Fabricante","型号":"Modelo",
    "心跳间隔":"Intervalo de heartbeat","表计间隔":"Intervalo de medição","在地址后追加设备 ID":"Adicionar ID do dispositivo ao endereço","断线后自动重连":"Reconectar automaticamente",
    "充电桩能力":"Capacidade do carregador","设备形态":"Formato do dispositivo","一体式充电桩":"Carregador integrado","分体式充电堆":"Sistema modular","壁挂式充电桩":"Wallbox","移动式充电设备":"Carregador móvel",
    "充电口标准":"Padrão do conector","枪口数量":"Quantidade de conectores","并发充电枪数":"Sessões simultâneas","功率分配":"Distribuição de potência","动态共享":"Compartilhamento dinâmico","固定均分":"Divisão fixa","每枪独立":"Independente por conector",
    "功率模块数量":"Quantidade de módulos","最大功率 kW":"Potência máxima kW","最大电流 A":"Corrente máxima A","最高输出电压 V":"Tensão máxima de saída V","相数":"Número de fases","单相 / DC":"Monofásico / CC","三相":"Trifásico",
    "车辆参数":"Parâmetros do veículo","读取":"Carregar","配置目标枪":"Conector a configurar","车辆名称":"Nome do veículo","车辆充电口标准":"Padrão do conector do veículo","车载充电机功率 kW":"Potência do carregador embarcado kW",
    "电池容量 kWh":"Capacidade da bateria kWh","充电效率":"Eficiência de recarga","最低电压 V":"Tensão mínima V","最高电压 V":"Tensão máxima V","初始 SOC %":"SOC inicial %","目标 SOC %":"SOC alvo %",
    "交易进行中可调整功率、电流、电压范围和目标 SOC；初始 SOC 与电池容量会锁定。":"Durante a transação, potência, corrente, tensão e SOC alvo podem ser ajustados; SOC inicial e capacidade ficam bloqueados.",
    "保存配置":"Salvar configuração","连接与启动":"Conexão e inicialização","充电交易":"Transação de recarga","目标枪":"Conector alvo","停止交易":"Encerrar transação","状态与故障":"Status e falhas","连接器状态":"Status do conector","发送状态":"Enviar status","清空":"Limpar",
    "新建设备":"Novo dispositivo","添加模拟充电桩":"Adicionar carregador simulado","充电桩 ID":"ID do carregador","取消":"Cancelar","添加设备":"Adicionar dispositivo",
    "批量创建":"Criação em lote","生成设备序列":"Gerar sequência de dispositivos","ID 前缀":"Prefixo do ID","起始编号":"Número inicial","设备数量":"Quantidade de dispositivos","编号宽度":"Largura da numeração","生成设备":"Gerar dispositivos",
    "Excel 批量导入":"Importação em lote do Excel","批量创建模板":"Criar modelos em lote","1. 下载模板并填写":"1. Baixe e preencha o modelo","设备与车辆模板可写在同一个工作表中，模板类型和模板名称为必填项。":"Modelos de dispositivo e veículo podem ficar na mesma planilha; tipo e nome são obrigatórios.","下载 Excel 模板":"Baixar modelo Excel","拖拽 Excel 到这里，或点击选择文件":"Arraste o Excel aqui ou clique para selecionar","支持 .xlsx、.csv，最多 500 行，文件不超过 5 MB":"Aceita .xlsx e .csv, até 500 linhas e 5 MB","导入预览":"Prévia da importação","重新选择":"Selecionar novamente","Excel 行":"Linha do Excel","类型":"Tipo","类别 / 分组":"Categoria / grupo","校验结果":"Validação","创建有效模板":"Criar modelos válidos","可创建":"Pronto para criar","正在创建…":"Criando…",
    "保存当前参数":"Salvar parâmetros atuais","新建设备模板":"Novo modelo de dispositivo","模板名称":"Nome do modelo","备注（可选）":"Observação (opcional)","例如：园区 360 kW 快充方案":"Ex.: solução de recarga rápida de 360 kW","保存模板":"Salvar modelo",
    "返回设备":"Voltar aos dispositivos","模板资产管理":"Gestão de modelos","＋ 增加模板":"＋ Adicionar modelo","持久化配置":"Configuração persistente","集中管理不同设备与车辆方案，通过分类和分组快速复用。":"Gerencie modelos de dispositivos e veículos por categoria e grupo.",
    "全部模板":"Todos os modelos","模板筛选":"Filtros de modelos","全部":"Todos","车辆":"Veículos","搜索名称、接口或说明":"Buscar nome, conector ou descrição","全部类别":"Todas as categorias","全部分组":"Todos os grupos","选择当前结果":"Selecionar resultados visíveis",
    "没有匹配的模板":"Nenhum modelo correspondente","调整筛选条件，或创建新的参数模板。":"Ajuste os filtros ou crie um novo modelo.","增加模板":"Adicionar modelo","模板批量操作":"Operações em lote de modelos","批量设置类别":"Definir categoria em lote","批量移动到分组":"Mover para grupo em lote","应用分类/分组":"Aplicar categoria/grupo","批量删除":"Excluir em lote",
    "模板参数":"Parâmetros do modelo","模板类型":"Tipo de modelo","类别":"Categoria","分组":"Grupo","说明":"Descrição","简要说明适用场景":"Descreva brevemente o uso","设备能力":"Capacidade do dispositivo","一体式":"Integrado","分体式":"Modular","壁挂式":"Wallbox","移动式":"Móvel","并发枪数":"Conectores simultâneos","功率模块数":"Módulos de potência","最高电压 V":"Tensão máxima V","车辆能力":"Capacidade do veículo","车载充电机 kW":"Carregador embarcado kW",
    "编辑":"Editar","编辑模板":"Editar modelo","新建":"Novo","复制":"Duplicar","副本":"Cópia","删除":"Excluir","暂无说明":"Sem descrição","未分组":"Sem grupo","乘用车":"Veículo de passeio","直流充电设备":"Carregador CC",
    "选择设备模板":"Selecionar modelo de dispositivo","选择车辆模板":"Selecionar modelo de veículo","不使用模板":"Não usar modelo","编辑名称和备注":"Editar nome e observação","复制为新模板":"Duplicar como novo modelo","删除模板":"Excluir modelo","还没有模板":"Nenhum modelo disponível",
    "错误":"Erro","系统":"Sistema","接收":"Recebido","发送":"Enviado","重连中":"Reconectando","连接中":"Conectando","启动":"Iniciar","默认车辆":"Veículo padrão","功率 kW":"Potência kW","电压 V":"Tensão V","电流 A":"Corrente A","详情":"Detalhes",
    "正在连接":"Conectando","交易已停止":"Transação encerrada","充电已启动":"Recarga iniciada","设备和车辆配置已保存":"Configurações salvas","请先选择设备模板":"Selecione um modelo de dispositivo","请先选择车辆模板":"Selecione um modelo de veículo",
    "模板信息已更新":"Informações do modelo atualizadas","已新增模板，原有模板不会被覆盖":"Novo modelo criado sem substituir os existentes","暂无通信记录":"Nenhum registro de comunicação","日志已清空":"Logs limpos","当前没有可批量操作的设备":"Não há dispositivos para operação em lote",
    "请填写要设置的类别或分组":"Informe uma categoria ou um grupo","WebSocket 地址必须以 ws:// 或 wss:// 开头":"O endereço WebSocket deve começar com ws:// ou wss://","充电桩 ID 不能为空":"O ID do carregador é obrigatório","相数只能是 1 或 3":"O número de fases deve ser 1 ou 3",
    "目标 SOC 必须高于初始 SOC":"O SOC alvo deve ser maior que o SOC inicial","车辆最高电压不能低于最低电压":"A tensão máxima do veículo não pode ser menor que a mínima","connectorId 必须是整数":"connectorId deve ser um número inteiro","不能移除有进行中交易的连接器":"Não é possível remover um conector com transação ativa",
    "交易进行中不能修改初始 SOC 或电池容量":"SOC inicial e capacidade da bateria não podem ser alterados durante uma transação","连接正在建立或已经连接":"A conexão está sendo estabelecida ou já está ativa","尚未连接到 OCPP 平台":"Ainda não conectado à plataforma OCPP","连接已关闭":"A conexão foi encerrada","idTag 不能为空":"idTag é obrigatório","请先授权 idTag":"Autorize o idTag primeiro",
    "车辆接受电压范围与充电桩输出不兼容":"A faixa de tensão do veículo é incompatível com o carregador","平台未返回 transactionId":"A plataforma não retornou transactionId","交易进行中不能切换到该状态":"Não é possível mudar para este status durante uma transação","Action 不能为空":"Action é obrigatório",
    "模板类型必须是 device 或 vehicle":"O tipo do modelo deve ser device ou vehicle","模板参数必须是 JSON 对象":"Os parâmetros do modelo devem ser um objeto JSON","模板名称不能为空":"O nome do modelo é obrigatório","请至少选择一个模板":"Selecione pelo menos um modelo","请至少选择一台设备":"Selecione pelo menos um dispositivo"
  };
  const originals = new WeakMap();
  const attributeOriginals = new WeakMap();
  const rules = [
    [/^(\d+) 台设备$/, "$1 dispositivos"],[/^已选择 (\d+) 台$/, "$1 dispositivos selecionados"],[/^(\d+) 条记录$/, "$1 registros"],
    [/^枪 (\d+)$/, "Conector $1"],[/^枪 (\d+) · (.+)$/, "Conector $1 · $2"],[/^交易 #(\d+)$/, "Transação #$1"],[/^交易 #(\d+) · (.+)$/, "Transação #$1 · $2"],
    [/^目标 (\d+)%$/, "Alvo $1%"],[/^(\d+) 枪$/, "$1 conectores"],[/^(\d+) 个$/, "$1"],[/^(\d+) 个结果$/, "$1 resultados"],[/^(\d+) 个模板$/, "$1 modelos"],
    [/^并发 (\d+)$/, "Concorrência $1"],[/^已选择 (\d+) 个$/, "$1 selecionados"],
    [/^选择 (.+)$/, "Selecionar $1"],[/^确定删除设备 (.+)？$/, "Excluir o dispositivo $1?"],[/^确定删除模板“(.+)”？$/, "Excluir o modelo “$1”?"],
    [/^确定删除选中的 (\d+) 台充电桩？设备连接、交易和日志都会被移除，此操作不可撤销。$/, "Excluir os $1 carregadores selecionados? Conexões, transações e logs serão removidos. Esta ação não pode ser desfeita."],
    [/^确定删除选中的 (\d+) 个模板？此操作不可撤销。$/, "Excluir os $1 modelos selecionados? Esta ação não pode ser desfeita."],
    [/^模板已更新$/, "Modelo atualizado"],[/^模板已增加$/, "Modelo adicionado"],[/^模板已删除$/, "Modelo excluído"],[/^模板已复制$/, "Modelo duplicado"],
    [/^设备已添加$/, "Dispositivo adicionado"],[/^已生成 (\d+) 台设备$/, "$1 dispositivos gerados"],[/^设备已删除$/, "Dispositivo excluído"],[/^已选择当前结果中的 (\d+) 台设备$/, "$1 dispositivos visíveis selecionados"],
    [/^已读取“(.+)”，保存后生效$/, "Modelo “$1” carregado; salve para aplicar"],[/^(编辑|新建)(设备|车辆)模板$/, "$1 modelo de $2"],
    [/^(.+) 已执行$/, "$1 executado"],[/^批量操作完成：成功 (\d+)，失败 (\d+)$/, "Operação em lote concluída: $1 com sucesso, $2 com falha"],
    [/^批量删除完成：成功 (\d+)，失败 (\d+)$/, "Exclusão em lote concluída: $1 com sucesso, $2 com falha"],[/^批量创建完成：成功 (\d+)，失败 (\d+)$/, "Criação em lote concluída: $1 com sucesso, $2 com falha"],[/^共 (\d+) 行，可创建 (\d+) 行，需修正 (\d+) 行$/, "$1 linhas: $2 válidas, $3 para corrigir"],
    [/^当前没有进行中的交易$/, "Não há transação ativa"],[/^已有进行中的交易$/, "Já existe uma transação ativa"],
    [/^设备 (.+) 不存在$/, "O dispositivo $1 não existe"],[/^设备 (.+) 已存在$/, "O dispositivo $1 já existe"],[/^connectorId 必须在 (.+) 之间$/, "connectorId deve estar entre $1"],
    [/^当前状态 (.+) 不允许开始交易$/, "O status atual $1 não permite iniciar uma transação"],[/^充电口标准不匹配：连接器 (.+)，车辆 (.+)$/, "Padrões incompatíveis: conector $1, veículo $2"],
    [/^模板名称“(.+)”已存在$/, "Já existe um modelo chamado “$1”"],[/^模板 (.+) 不存在$/, "O modelo $1 não existe"],
    [/^(.+) 失败：(.+)$/, "Falha em $1: $2"]
  ];
  function detect() { const saved=localStorage.getItem(STORAGE_KEY); if(SUPPORTED.has(saved))return saved; return navigator.language?.toLowerCase().startsWith("pt")?"pt-BR":"zh-CN"; }
  let locale=detect();
  function translate(value) {
    const source=String(value??""); if(locale==="zh-CN")return source;
    if(pt[source])return pt[source];
    let result=source;
    for(const [pattern,replacement] of rules)if(pattern.test(result)){result=result.replace(pattern,replacement);break;}
    if(/[\u3400-\u9fff]/.test(result))for(const [key,value] of Object.entries(pt).sort((a,b)=>b[0].length-a[0].length))result=result.split(key).join(value);
    return result;
  }
  function localize(root=document) {
    document.documentElement.lang=locale;
    document.title=translate(originals.get(document) || (originals.set(document,document.title),document.title));
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    let node; while((node=walker.nextNode())) { if(["SCRIPT","STYLE"].includes(node.parentElement?.tagName))continue; if(!originals.has(node))originals.set(node,node.nodeValue); const original=originals.get(node),trimmed=original.trim(); if(!trimmed)continue; const rendered=translate(trimmed); node.nodeValue=original.replace(trimmed,rendered); }
    root.querySelectorAll?.("[placeholder],[title],[aria-label]").forEach(element=>{
      let saved=attributeOriginals.get(element); if(!saved){saved={};attributeOriginals.set(element,saved);}
      for(const attr of ["placeholder","title","aria-label"]){if(!element.hasAttribute(attr))continue;if(!(attr in saved))saved[attr]=element.getAttribute(attr);element.setAttribute(attr,translate(saved[attr]));}
    });
    document.querySelectorAll("[data-locale-select]").forEach(select=>select.value=locale);
  }
  function setLocale(next){if(!SUPPORTED.has(next)||next===locale)return;locale=next;localStorage.setItem(STORAGE_KEY,locale);window.dispatchEvent(new CustomEvent("localechange",{detail:{locale}}));}
  function setText(element,source){if(!element)return;element.textContent=source;const node=element.firstChild;if(node){originals.set(node,source);node.nodeValue=translate(source);}}
  function installSelector(){
    if(document.querySelector("[data-locale-select]"))return;
    const select=document.createElement("select");select.className="language-select";select.dataset.localeSelect="";select.setAttribute("aria-label","Idioma / 语言");select.innerHTML='<option value="zh-CN">中文</option><option value="pt-BR">Português (Brasil)</option>';select.value=locale;select.addEventListener("change",()=>setLocale(select.value));
    const target=document.querySelector(".top-actions,.library-topbar");target?.append(select);
  }
  document.addEventListener("DOMContentLoaded",()=>{installSelector();localize(document);});
  return {get locale(){return locale;},translate,localize,setLocale,setText,number(value,options={}){return new Intl.NumberFormat(locale,options).format(value);}};
})();
