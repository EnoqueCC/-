# 设计规格：真实充电物理 + 多枪独立交易

- 日期：2026-07-27
- 状态：已确认，待实现
- 目标读者：实现本功能的开发者 / AI Agent（本文自包含，无需额外上下文）
- 影响文件：`backend/ocpp_simulator.py`、`backend/simulator_manager.py`、`backend/app.py`、`frontend/*`、`tests/test_simulator.py`

---

## 1. 背景与目标

现有模拟器是一个功能完整的 OCPP 1.6J 充电桩模拟器，但仿真在**物理层**高度简化，且**多枪是装饰性的**：

- `electrical_output()`（`backend/ocpp_simulator.py:361`）返回的功率与 SOC 无关 → SOC 呈直线上升、功率/电压/电流恒定，只有 ±2V/±0.2A 抖动。
- 设备级只维护**单一交易**（`self.transaction_id`、`self.connector_status`、`self.soc`、`self.vehicle` 等），`snapshot()`（`:243`）中只有 1 号枪 `operational=True`，其余枪永远 `Available/Unavailable`。
- 所有 `StatusNotification / StartTransaction / MeterValues` 硬编码 `connectorId=1`。

**使用目标**：本模拟器用于（a）测试 OCPP 平台，（b）用模拟设备验证 app 功能。因此"真实感"的验收标准是**平台收到的 OCPP 数据**与 **app 显示的状态**都连续、自洽、随时间真实变化，而非追求电化学精度。

### 本次要做

1. **单次充电会话的真实电气演化**：功率随 SOC 递减（CC-CV 三段），电压随 SOC 上升、电流随之变化。真实时间推进。
2. **多枪独立交易**：一条 WebSocket 连接下挂 N 把枪，每把枪有独立的状态、交易、车辆、SOC、电表、电气输出；报文携带正确 `connectorId`；按实际在充枪数做功率共享。
3. 指令按 `(deviceId, connectorId)` 定位。

### 明确不做（本轮范围外）

时间加速、OCPP Smart Charging（SetChargingProfile）、温度模型、随机故障事件、启动握手/预充斜坡、效率随功率变化、电池老化（SOH）。效率保持固定常量。

---

## 2. 术语

- **设备 / 桩（Device / Charge Point）**：一个 `OcppSimulator` 实例，一条 WebSocket、一个 `chargePointId`、一次 BootNotification、一个心跳循环。
- **枪 / 连接器（Connector）**：设备下的一路充电通道，OCPP `connectorId ∈ {1..N}`。`connectorId=0` 表示整桩（用于整桩级 StatusNotification / ChangeAvailability）。
- **会话 / 交易（Transaction）**：某把枪上的一次充电，从 `StartTransaction` 到 `StopTransaction`。
- **车辆档案（VehicleProfile）**：插在某把枪上的车的限制参数。**每把枪各自持有一份。**

---

## 3. 数据模型

### 3.1 设备级（保留在 `SimulatorConfig`，基本不变）

沿用现有字段：`server_url / charge_point_id / append_id / auto_reconnect / vendor / model / heartbeat_interval / meter_interval / power_kw / max_current_a / voltage / phase_count / device_form / connector_count / connector_standard / power_distribution / module_count / simultaneous_sessions`。

语义变化：
- `power_kw`：整桩总功率预算（在活跃枪之间分配）。
- `max_current_a / voltage / phase_count`：桩侧每枪可提供的电流/电压上限与相数。
- `connector_standard`：新建枪的默认充电口标准（每把枪可各自覆盖，见 3.3）。
- `simultaneous_sessions`：**最多可同时处于 `Charging` 的枪数**。超出时新会话进入 `SuspendedEVSE` 排队（见 5.4）。
- `battery_capacity_kwh / initial_soc / target_soc`：**降级为"新建枪时车辆档案的默认值"**，不再是设备级充电状态。设备级不再持有 `soc/meter/transaction`。

### 3.2 车辆档案（`VehicleProfile`，不变，但改为每枪一份）

沿用现有字段与校验（`:113`）：`name / battery_capacity_kwh / initial_soc / target_soc / max_power_kw / max_current_a / min_voltage_v / max_voltage_v / efficiency / connector_standard / onboard_charger_kw`。

`min_voltage_v / max_voltage_v` 的语义仍是**车辆可接受的输入电压窗口**（用于兼容性判断与 CV 段目标电压），不是电芯 OCV。会话内的动态电压见 4.2。

### 3.3 新增：连接器（Connector）

新建一个连接器单元（建议 `@dataclass` + 少量方法，或轻量 class），把原本设备级的充电状态下沉到每把枪。每个 `Connector` 持有：

```
connector_id: int                 # 1..N
standard: str                     # 该枪充电口标准，默认取 config.connector_standard
vehicle: VehicleProfile           # 该枪独立的车辆档案
status: str                       # Available/Preparing/Charging/SuspendedEV/SuspendedEVSE/Finishing/Reserved/Unavailable/Faulted
error_code: str = "NoError"
pre_fault_status: str | None
transaction_id: int | None
id_tag: str | None
meter_wh: float                   # 该枪累计电表读数
transaction_meter_start_wh: float
soc: float                        # 该枪当前 SOC（= vehicle.initial_soc 起充）
transaction_started_at: float | None   # time.monotonic()
last_meter_tick: float | None
pending_availability: str | None
```

每个 `Connector` 暴露：
- `electrical_output(power_budget_kw) -> (power_kw, voltage_v, current_a)`：给定该枪本 tick 分到的功率预算，返回实际电气量（见第 4 节）。
- `power_demand_kw() -> float`：不受整桩预算约束时该枪的功率需求（用于功率分配，见 4.3）。
- `voltage_compatible() / connector_compatible() -> bool`：兼容性判断，改为基于本枪的 `standard` 与 `vehicle`。

`OcppSimulator` 持有 `self.connectors: list[Connector]`（长度 = `config.connector_count`）。设备级不再有 `soc/meter_wh/transaction_id/connector_status/vehicle` 等单值字段（保留 `self.config`）。

> 兼容性：若代码其它位置读取 `self.vehicle`，改为 `self.connectors[0].vehicle`；`connectorCount` 变化时重建/裁剪 `self.connectors`，保留已有枪的状态。

---

## 4. 充电物理模型

所有公式在 `Connector.electrical_output()` 内实现。以下为**每 tick**（真实时间 1 秒）计算。相关可调常量集中定义为模块级常量：

```
CHARGE_CV_KNEE_SOC = 80.0    # 进入 CV 段的 SOC 阈值（%）
CHARGE_CURRENT_FLOOR = 0.10  # CV 段末端电流降至最大电流的比例
PACK_VOLTAGE_LOW_FRAC = 0.82 # 0% SOC 时直流包电压 = 顶压 × 该比例
```

### 4.1 有效限值

```
V_top   = min(config.voltage, vehicle.max_voltage_v)      # CV 段目标顶压
I_max   = min(config.max_current_a, vehicle.max_current_a) # 每相电流上限
P_ceil  = min(power_budget_kw, vehicle.max_power_kw)       # 功率上限（含整桩分配）
若 standard ∈ {GB/T AC, Type 1, Type 2}: P_ceil = min(P_ceil, vehicle.onboard_charger_kw)
```

兼容性短路：若 `not connector_compatible()`（枪与车充电口标准不同）或 `not voltage_compatible()`（`config.voltage < vehicle.min_voltage_v`），返回 `(0.0, config.voltage, 0.0)`。

### 4.2 直流：电压随 SOC 上升 + CC-CV 三段

```
s   = soc / 100
V   = V_low + (V_top - V_low) * s          # V_low = V_top * PACK_VOLTAGE_LOW_FRAC
# CV 段电流衰减
if soc <= CHARGE_CV_KNEE_SOC:
    I_taper = I_max
else:
    frac    = (soc - CHARGE_CV_KNEE_SOC) / (100 - CHARGE_CV_KNEE_SOC)   # 0→1
    I_taper = I_max * (1 - (1 - CHARGE_CURRENT_FLOOR) * frac)
# 先按电流算功率，再受功率上限约束
P_from_I = V * I_taper * phase_count / 1000
P        = min(P_from_I, P_ceil)
I        = P * 1000 / (V * phase_count)     # 实际电流（受功率上限回算）
return (P, V, I)
```

该模型自然产生三段真实曲线：
- **CC 段（低 SOC，V·I_max < P_ceil）**：电流≈`I_max` 恒定，电压随 SOC 爬升，功率上升。
- **CP 段（中 SOC，V·I_max ≥ P_ceil）**：功率顶在 `P_ceil`，电压继续升，电流下降。
- **CV 段（SOC > 80%）**：`I_taper` 压低电流 → 功率下降，SOC 增速放缓。

### 4.3 交流

交流电网电压不随 SOC 上升。令 `V = config.voltage`（恒定），功率上限由 `onboard_charger_kw` 主导，仍套用 4.2 的 `I_taper` 与 `P = min(V*I_taper*phase/1000, P_ceil)`、`I = P*1000/(V*phase)`。表现为交流段电流在高 SOC 平滑下降。

### 4.4 SOC 与电表累计（在 tick 内）

沿用现有 `_tick_meter()` 思路，改为按枪：

```
elapsed_h = (now - last_meter_tick) / 3600
if status == "Charging":
    P, _, _ = electrical_output(budget)
    meter_wh += elapsed_h * P * 1000
    gained_pct = (meter_wh - transaction_meter_start_wh)/1000 * vehicle.efficiency
                 / vehicle.battery_capacity_kwh * 100
    soc = min(vehicle.target_soc, vehicle.initial_soc + gained_pct)
if soc >= vehicle.target_soc and status == "Charging":
    set_status(connector, "SuspendedEV")   # 充满停充
```

---

## 5. 多枪与功率分配

### 5.1 每 tick 分配流程（设备级仿真循环）

设备维护**一个**仿真循环（不是每枪一个 asyncio 任务），每秒：

1. 收集 `active = [c for c in connectors if c.status == "Charging"]`。
2. 计算每枪需求 `demand[c] = c.power_demand_kw()`（= 4.1/4.2 在 `power_budget = +∞` 下算得的 `P`，即只受桩每枪电流/电压与车限制、不受整桩总预算约束）。
3. 按 `config.power_distribution` 把整桩预算 `config.power_kw` 分给 active（见 5.2），得到 `budget[c]`。
4. 对每枪调用 `electrical_output(budget[c])` 并累计电表/SOC（4.4）。
5. `_emit_state()` 广播设备快照。

### 5.2 分配算法

```
def allocate(active, budget, distribution, connector_count, demand):
    if distribution in ("equal", "independent"):
        cap = budget / connector_count            # 每枪固定份额
        return {c: cap for c in active}
    # dynamic：按需求做 water-filling，富余功率回流给高需求枪
    remaining = budget
    result = {c: 0.0 for c in active}
    pending = set(active)
    while pending and remaining > 1e-6:
        share = remaining / len(pending)
        satisfied = [c for c in pending if demand[c] - result[c] <= share + 1e-9]
        if not satisfied:                         # 都吃不满份额 → 平均分完退出
            for c in pending: result[c] += share; 
            remaining = 0; break
        for c in satisfied:
            grant = demand[c] - result[c]
            result[c] += grant; remaining -= grant; pending.discard(c)
    return result
```

最终每枪功率 = `min(demand[c], budget[c])`，在 `electrical_output` 内通过 `P_ceil = min(power_budget, ...)` 自动生效。

- `equal`：每枪恒得 `power_kw/connector_count`，与其它枪是否在充无关。
- `dynamic`：仅 1 枪在充可接近整桩功率；多枪按需分配；某枪 taper 降需求后富余回流。
- `independent`：每枪独占 `power_kw/connector_count`，互不影响。

### 5.3 兼容非活跃枪

非 `Charging` 枪不参与分配。`power_demand_kw()` 对未充电枪返回 0。

### 5.4 并发上限 `simultaneous_sessions`

- 开始交易时，若当前 `Charging` 枪数已达 `simultaneous_sessions`，该枪成功建立交易但状态置 `SuspendedEVSE`（整桩功率不足，排队等待），不计入 active 分配。
- 每 tick 检查：若有 `SuspendedEVSE`（因排队）的枪且当前 `Charging` 数 < `simultaneous_sessions`，将最早等待的枪切回 `Charging`。
- 记录日志说明进入/退出排队。

---

## 6. OCPP 协议行为（多枪）

- **BootNotification / Heartbeat**：整桩一次，不变。
- **StatusNotification**：每把枪用自己的 `connectorId` 上报。整桩级状态（如 ChangeAvailability connectorId=0）作用于全部枪。启动/重连后应为每把枪各发一次当前状态。
- **StartTransaction / StopTransaction / MeterValues**：携带对应枪的 `connectorId` 与 `transactionId`；`MeterValues` 的 `sampledValue`（`Energy/Power/SoC/Voltage/Current`）取自该枪。
- **RemoteStartTransaction**：payload 若含 `connectorId` 则针对该枪；否则选择一把可用（`Available/Preparing`）枪。无可用枪 → `Rejected`。
- **RemoteStopTransaction**：按 payload 的 `transactionId` 找到对应枪并停止。
- **UnlockConnector**：按 payload `connectorId` 定位并解锁该枪。
- **TriggerMessage**：payload 含 `connectorId` 时针对该枪触发；不含 `connectorId` 时，`StatusNotification` 对全部枪各发一次，`Heartbeat` 整桩发一次，`MeterValues` 对全部有进行中交易的枪各发一次。
- **ChangeAvailability**：`connectorId=0` 作用全部枪，否则作用指定枪；交易中则 `Scheduled`，结束后应用（沿用现有 `pending_availability` 逻辑，改为按枪）。
- **Reset**：整桩级，关闭连接触发重连（不变）。
- **重连恢复**：重连后对每把有进行中交易的枪恢复其仿真/上报任务，并逐枪补发状态（扩展现有 `_connection_loop` 中的恢复逻辑）。

---

## 7. 快照（Snapshot）Schema

`OcppSimulator.snapshot()` 返回：

```jsonc
{
  "deviceId": "…",
  "connection": "connected|connecting|reconnecting|disconnected",
  "connected": true,
  "errorCode": "NoError",                 // 整桩汇总：任一枪 Faulted 则取其 code
  "reconnectAttempt": 0,
  "config": { …asdict(config)… },
  // —— 整桩汇总（供列表/概览与向后兼容）——
  "connectorStatus": "…",                 // 代表性状态：优先 Charging，其次首枪
  "transactionId": null,                  // 首个活跃交易，或 null
  "energyKwh": 0.0,                        // 各枪能量之和
  "powerKw": 0.0,                          // 各枪实际功率之和
  "soc": 0.0,                             // 首个活跃枪 SOC，否则首枪
  "activeSessions": 0,
  // —— 每枪明细（新数据源）——
  "connectors": [
    {
      "connectorId": 1,
      "standard": "CCS2",
      "status": "Charging",
      "errorCode": "NoError",
      "transactionId": 12,
      "idTag": "ABC",
      "operational": true,               // 恒为 true（不再有装饰枪）
      "powerKw": 182.4,
      "voltageV": 611.2,
      "currentA": 298.5,
      "soc": 47.3,
      "energyKwh": 15.2,
      "durationSeconds": 300,
      "vehicle": { …asdict(vehicle)… }
    }
    // …其余枪…
  ]
}
```

设备级汇总字段保留是为了让现有列表视图/概览与旧脚本平滑过渡；**真实每枪数据在 `connectors[]`**。

---

## 8. 后端 API 改动（`backend/app.py` + `simulator_manager.py`）

### 8.1 命令按 connectorId 定位

`POST /api/devices/{device_id}/command` 的 body 增加可选 `connectorId`（默认 1）：

- **连接器级命令**（需要 `connectorId`）：`authorize / start_transaction / stop_transaction / quick_start / configure_vehicle / set_status / toggle_fault / send_meter_values`。
- **设备级命令**（忽略 `connectorId`）：`connect / disconnect / boot / heartbeat / configure / custom_call / clear_logs`。

`SimulatorManager.command()` 与 `OcppSimulator` 对应方法签名增加 `connector_id: int = 1`，在方法内定位 `self.connectors[connector_id-1]` 并校验范围。

### 8.2 批量命令

`POST /api/batch/command` body 增加可选 `connectorId`，对每个设备的该枪执行。

### 8.3 创建/生成设备

- `POST /api/devices` 与 `/api/devices/generate`：`config` 支持 `connectorCount`（已有）；可选 `connectors: [{ "standard": "...", "vehicle": {...} }, …]` 为每把枪指定标准与车辆档案。缺省时所有枪用 `config.connector_standard` 与默认车辆档案（由 `battery_capacity_kwh/initial_soc/target_soc` 等设备级默认值构造）。
- 模板解析（`template_store.py`）保持工作：设备模板给桩参数，车辆模板给默认车辆档案；多枪时默认套用到每把枪。

### 8.4 configure_vehicle

改为作用于指定枪的 `vehicle`；交易中锁定 `initial_soc/battery_capacity_kwh` 的规则（`:330`）按枪判断；兼容/不兼容导致的 `SuspendedEV↔Charging` 切换按枪处理。

---

## 9. 前端改动（`frontend/*`）

按现有代码风格实现（不新增框架）：

1. **设备卡片**：渲染 `connectors[]`，每把枪一行/一块，显示 `connectorId / status / soc / powerKw / voltageV / currentA / 交易时长`。多枪设备同时展示多把枪的实时值。
2. **命令面板**：对连接器级操作提供"目标枪"选择（单枪设备默认 1 号枪、可隐藏选择器，体验基本不变）。
3. **车辆配置**：允许为选定枪单独配置车辆档案。
4. **WebSocket 事件**：`state` 事件的数据结构按第 7 节更新，前端从 `connectors[]` 取值渲染。
5. 兼容现有概览/列表：可继续用设备级汇总字段，但充电明细改用 `connectors[]`。

> 前端仅描述到功能层；DOM/样式细节遵循 `frontend/app.js`、`index.html`、`styles.css`（及新增的 `templates.*`）既有模式。

---

## 10. 验收测试（`tests/test_simulator.py`）

保留现有通过的用例语义，并新增/调整：

### 10.1 物理模型
- **电压随 SOC 上升**：直流枪在 `soc=10` 与 `soc=90` 时 `electrical_output()` 的电压单调增大，且 ≤ `V_top`。
- **CV 段功率下降**：`soc=95` 的功率 < `soc=50` 的功率（同一枪同一预算）。
- **CC 段电流封顶**：低 SOC 且 `V*I_max < P_ceil` 时电流≈`I_max`。
- **兼容性短路**：枪标准与车标准不符 → 输出 `(0, config.voltage, 0)`。
- 迁移现有 `FleetTests`（`electrical_output` 相关）到"给定预算"的新签名；断言值按新公式更新。

### 10.2 多枪独立交易
- 一台 2 枪设备，两把枪各自 `authorize→start_transaction`，各有不同 `transactionId`、各自独立 `soc`；`snapshot["connectors"]` 两把 `operational=True`。
- `MeterValues/StartTransaction` 报文携带正确 `connectorId`（用集成测试的 mock server 收集断言）。

### 10.3 功率分配
- `dynamic`：仅 1 枪在充时其功率 > 两枪同充时单枪功率；一枪停充后另一枪功率回升。
- `equal`：每枪恒为 `power_kw/connector_count`。
- `independent`：一枪需求变化不影响另一枪功率。

### 10.4 并发上限
- `simultaneous_sessions=1` 的 2 枪设备：第 2 把开始交易后进入 `SuspendedEVSE`；第 1 把停充后第 2 把自动转 `Charging`。

### 10.5 向后兼容
- 单枪设备（`connector_count=1`）：不带 `connectorId` 的命令仍作用于 1 号枪；交易生命周期、状态流转与改造前一致。
- `/api/command` 兼容端点仍可用。

全部测试通过命令：
```bash
python -m pytest tests/test_simulator.py -q
```

---

## 11. 实现顺序建议

1. 抽出 `Connector` 单元，把设备级充电状态下沉；单枪路径先跑通并通过现有测试（行为不变）。
2. 加入 4.x 充电物理（曲线 + 动态电压/电流），更新物理相关测试。
3. 扩到多枪：`snapshot` 新结构、报文 `connectorId`、每枪仿真/电表累计。
4. 功率分配（5.x）与并发上限。
5. API 命令的 `connectorId` 路由（8.x）。
6. 前端渲染与命令定位（9.x）。
7. 补齐并跑通全部验收测试（10.x）。

---

## 12. 风险与注意

- **状态字段下沉**是最大改动面，务必先在单枪路径保持行为等价（现有测试为回归基线）。
- **重连恢复**需按枪逐个恢复交易与上报任务，勿遗漏多交易并存情形。
- **快照汇总字段**要与 `connectors[]` 保持自洽，避免前端两处数据打架。
- `connector_count` 动态变更时妥善重建 `self.connectors`，保留仍存在枪的状态。
