# Python OCPP 1.6 模拟器

这是一个由 Python 常驻进程维护 OCPP 1.6J 连接的多充电桩模拟平台。每台设备拥有独立连接、交易、车辆、日志与自动重连任务；浏览器仅作为控制台，因此切换标签页或浏览器计时器节流不会影响 OCPP 心跳。

## 运行

需要 Python 3。项目直接使用系统 Python，不依赖虚拟环境。在终端中执行：

```bat
start.cmd
```

也可以直接双击 `start.cmd`。启动脚本会自动查找 Python，并在首次运行时安装缺少的依赖；`start.cmd` 还会自动绕过 Windows 对本地 PowerShell 脚本的执行策略限制。然后打开：<http://127.0.0.1:8765>

也可以手动安装依赖并启动：

```powershell
python -m pip install --user -r requirements.txt
python -m backend.app
```

## 项目结构

```text
ocpp模拟/
├─ backend/          Python API、设备管理、OCPP 协议与模板存储
├─ frontend/         HTML、CSS 和浏览器端交互
├─ data/             需要跨重启保留的模板数据
├─ scripts/          PowerShell 启动脚本
├─ tests/            自动化测试
├─ 非项目文件/       Python 缓存等可恢复生成物
├─ start.cmd         Windows 双击启动入口
├─ requirements.txt  Python 依赖
└─ README.md         使用与开发说明
```

## 连接稳定性

- Python 传输层每 20 秒发送 WebSocket Ping，并等待最多 20 秒的 Pong。
- OCPP `Heartbeat` 独立按 `BootNotification.conf.interval` 运行。
- 异常断开后按 2、4、8、16、30 秒退避重连。
- 交易过程中断线会继续保留本地交易、SOC 和能量，重新 Boot 后恢复 `MeterValues`。
- 手动断开不会触发自动重连。

## 已实现功能

- 卡片式多设备管理、单台添加与按编号批量生成
- 全选/取消选择、批量连接、Boot、调整枪状态、启动/停止交易、车辆配置和断开
- 持久化设备模板与车辆模板，可在新建、批量生成和已有设备中随时读取
- 每台设备独立设置车辆最大功率、电流、电压范围、电池容量、SOC 与充电效率
- 根据充电桩和车辆双方限制计算实际功率、电流、能量和 SOC
- 充电桩最高电压高于车辆上限时，自动向下协商车辆可接受的实际电压
- BootNotification、Heartbeat、StatusNotification
- Authorize、StartTransaction、MeterValues、StopTransaction
- 故障模拟和故障前状态恢复
- RemoteStartTransaction、RemoteStopTransaction、Reset、UnlockConnector
- ChangeAvailability、GetConfiguration、ChangeConfiguration、TriggerMessage、DataTransfer
- 自定义 OCPP CALL 和按设备隔离的实时日志

设备建立 WebSocket 连接后会自动发送 `BootNotification`；平台接受后自动启动心跳，并将枪状态上报为 `Preparing`（准备中）。充电结束时依次上报 `Finishing`、`Available`，随后自动回到 `Preparing`，便于连续执行下一次充电测试。

批量命令默认最多同时处理 20 台设备。单台失败不会中断其他设备，接口会返回每台设备的成功或失败结果。

## 模板库

页面右上角的“模板库”可查看和删除模板。在设备详情的“配置”页中，可以读取模板或把当前充电桩/车辆参数另存为模板；添加设备、批量生成以及选中多台设备后的批量操作也可以直接套用模板。
模板库支持通过 Excel 批量创建：下载 `.xlsx` 填写模板后，可在导入前预览逐行校验结果；设备与车辆模板可以混合导入，也兼容 UTF-8/GB18030 编码的 `.csv` 文件。单次最多导入 500 行，文件大小上限为 5 MB。

模板持久化保存在 `data/templates.json`。设备模板不会保存充电桩 ID，因此同一模板可以安全地用于不同模拟设备。

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试会启动本地模拟 CSMS，不会连接外部平台。
