from __future__ import annotations

import asyncio
import contextlib
import json
import math
import random
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from urllib.parse import quote

from websockets.asyncio.client import ClientConnection, connect as ws_connect


EventCallback = Callable[[dict[str, Any]], Awaitable[None]]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class SimulatorConfig:
    server_url: str = "ws://iotadmin.evowatt.com.br/ocpp/"
    charge_point_id: str = "teste0617001"
    append_id: bool = True
    auto_reconnect: bool = True
    vendor: str = "Evowatt"
    model: str = "Python OCPP Simulator"
    heartbeat_interval: int = 30
    meter_interval: int = 10
    power_kw: float = 800.0
    max_current_a: float = 1000.0
    voltage: float = 1000.0
    phase_count: int = 1
    device_form: str = "integrated"
    connector_count: int = 1
    connector_standard: str = "CCS2"
    power_distribution: str = "dynamic"
    module_count: int = 1
    simultaneous_sessions: int = 1
    battery_capacity_kwh: float = 537.0
    initial_soc: float = 0.0
    target_soc: float = 100.0

    def update(self, values: dict[str, Any]) -> None:
        aliases = {
            "serverUrl": "server_url",
            "chargePointId": "charge_point_id",
            "appendId": "append_id",
            "autoReconnect": "auto_reconnect",
            "heartbeatInterval": "heartbeat_interval",
            "meterInterval": "meter_interval",
            "powerKw": "power_kw",
            "maxCurrentA": "max_current_a",
            "phaseCount": "phase_count",
            "deviceForm": "device_form",
            "connectorCount": "connector_count",
            "connectorStandard": "connector_standard",
            "powerDistribution": "power_distribution",
            "moduleCount": "module_count",
            "simultaneousSessions": "simultaneous_sessions",
            "batteryCapacityKwh": "battery_capacity_kwh",
            "initialSoc": "initial_soc",
            "targetSoc": "target_soc",
        }
        for key, value in values.items():
            field = aliases.get(key, key)
            if hasattr(self, field):
                setattr(self, field, value)
        self.validate()

    def validate(self) -> None:
        if not str(self.server_url).lower().startswith(("ws://", "wss://")):
            raise ValueError("WebSocket 地址必须以 ws:// 或 wss:// 开头")
        if not str(self.charge_point_id).strip():
            raise ValueError("充电桩 ID 不能为空")
        self.heartbeat_interval = _bounded_int(self.heartbeat_interval, 1, 86400, "心跳间隔")
        self.meter_interval = _bounded_int(self.meter_interval, 1, 86400, "表计间隔")
        self.power_kw = _bounded_float(self.power_kw, 0, 1500, "充电功率")
        self.max_current_a = _bounded_float(self.max_current_a, 0, 3000, "充电桩最大电流")
        self.voltage = _bounded_float(self.voltage, 100, 1500, "电压")
        self.phase_count = int(self.phase_count)
        if self.phase_count not in (1, 3):
            raise ValueError("相数只能是 1 或 3")
        self.device_form = str(self.device_form).strip().lower()
        if self.device_form not in {"integrated", "split", "wallbox", "mobile"}:
            raise ValueError("设备形态必须是 integrated、split、wallbox 或 mobile")
        self.connector_count = _bounded_int(self.connector_count, 1, 12, "枪口数量")
        self.connector_standard = _connector_standard(self.connector_standard, "设备充电口标准")
        self.power_distribution = str(self.power_distribution).strip().lower()
        if self.power_distribution not in {"dynamic", "equal", "independent"}:
            raise ValueError("功率分配方式必须是 dynamic、equal 或 independent")
        self.module_count = _bounded_int(self.module_count, 1, 100, "功率模块数量")
        self.simultaneous_sessions = _bounded_int(self.simultaneous_sessions, 1, self.connector_count, "并发充电枪数")
        self.battery_capacity_kwh = _bounded_float(self.battery_capacity_kwh, 1, 1000, "电池容量")
        self.initial_soc = _bounded_float(self.initial_soc, 0, 100, "初始 SOC")
        self.target_soc = _bounded_float(self.target_soc, 1, 100, "目标 SOC")
        if self.target_soc <= self.initial_soc:
            raise ValueError("目标 SOC 必须高于初始 SOC")

    def websocket_url(self) -> str:
        base = str(self.server_url).strip().rstrip("/")
        if self.append_id:
            return f"{base}/{quote(str(self.charge_point_id).strip(), safe='')}"
        return base


@dataclass
class VehicleProfile:
    """The EV-side limits that shape a transaction independently from the EVSE."""

    name: str = "默认车辆"
    battery_capacity_kwh: float = 537.0
    initial_soc: float = 0.0
    target_soc: float = 100.0
    max_power_kw: float = 800.0
    max_current_a: float = 1000.0
    min_voltage_v: float = 200.0
    max_voltage_v: float = 1000.0
    efficiency: float = 0.95
    connector_standard: str = "CCS2"
    onboard_charger_kw: float = 22.0

    def update(self, values: dict[str, Any]) -> None:
        aliases = {
            "batteryCapacityKwh": "battery_capacity_kwh",
            "initialSoc": "initial_soc",
            "targetSoc": "target_soc",
            "maxPowerKw": "max_power_kw",
            "maxCurrentA": "max_current_a",
            "minVoltageV": "min_voltage_v",
            "maxVoltageV": "max_voltage_v",
            "connectorStandard": "connector_standard",
            "onboardChargerKw": "onboard_charger_kw",
        }
        for key, value in values.items():
            field = aliases.get(key, key)
            if hasattr(self, field):
                setattr(self, field, value)
        self.validate()

    def validate(self) -> None:
        self.name = str(self.name).strip() or "默认车辆"
        self.battery_capacity_kwh = _bounded_float(self.battery_capacity_kwh, 1, 2000, "电池容量")
        self.initial_soc = _bounded_float(self.initial_soc, 0, 100, "初始 SOC")
        self.target_soc = _bounded_float(self.target_soc, 1, 100, "目标 SOC")
        self.max_power_kw = _bounded_float(self.max_power_kw, 0, 1500, "车辆最大功率")
        self.max_current_a = _bounded_float(self.max_current_a, 0, 3000, "车辆最大电流")
        self.min_voltage_v = _bounded_float(self.min_voltage_v, 50, 1500, "车辆最低电压")
        self.max_voltage_v = _bounded_float(self.max_voltage_v, 50, 1500, "车辆最高电压")
        self.efficiency = _bounded_float(self.efficiency, 0.5, 1, "充电效率")
        self.connector_standard = _connector_standard(self.connector_standard, "车辆充电口标准")
        self.onboard_charger_kw = _bounded_float(self.onboard_charger_kw, 0, 1000, "车载充电机功率")
        if self.target_soc <= self.initial_soc:
            raise ValueError("目标 SOC 必须高于初始 SOC")
        if self.max_voltage_v < self.min_voltage_v:
            raise ValueError("车辆最高电压不能低于最低电压")


def _bounded_int(value: Any, minimum: int, maximum: int, label: str) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}不是有效整数") from exc
    if not minimum <= result <= maximum:
        raise ValueError(f"{label}必须在 {minimum}–{maximum} 之间")
    return result


def _bounded_float(value: Any, minimum: float, maximum: float, label: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}不是有效数字") from exc
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise ValueError(f"{label}必须在 {minimum:g}–{maximum:g} 之间")
    return result


CONNECTOR_STANDARDS = {"GB/T DC", "GB/T AC", "CCS1", "CCS2", "CHAdeMO", "Type 1", "Type 2", "NACS", "MCS"}


def _connector_standard(value: Any, label: str) -> str:
    result = str(value).strip()
    if result not in CONNECTOR_STANDARDS:
        raise ValueError(f"{label}不受支持")
    return result


class OcppSimulator:
    """A compact OCPP 1.6J charge-point simulator with a durable Python connection."""

    CALL_TIMEOUT = 30.0
    MAX_LOGS = 1000

    def __init__(self, emit: EventCallback | None = None, config: dict[str, Any] | None = None) -> None:
        self.config = SimulatorConfig()
        self.vehicle = VehicleProfile()
        if config:
            vehicle_values = config.get("vehicle") if isinstance(config.get("vehicle"), dict) else {}
            self.config.update({key: value for key, value in config.items() if key != "vehicle"})
            self.vehicle.update(vehicle_values)
        self._emit_callback = emit
        self._ws: ClientConnection | None = None
        self._send_lock = asyncio.Lock()
        self._boot_lock = asyncio.Lock()
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._pending_actions: dict[str, str] = {}
        self._runner: asyncio.Task[None] | None = None
        self._receive_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._meter_task: asyncio.Task[None] | None = None
        self._simulation_task: asyncio.Task[None] | None = None
        self._stop_requested = True
        self._ever_booted = False
        self._reconnect_attempt = 0
        self._connected_since: float | None = None
        self._last_message_at: float | None = None
        self._logs: deque[dict[str, Any]] = deque(maxlen=self.MAX_LOGS)

        self.connection_state = "disconnected"
        self.connector_status = "Available"
        self.error_code = "NoError"
        self.pre_fault_status: str | None = None
        self.transaction_id: int | None = None
        self.id_tag: str | None = None
        self.meter_wh = 0.0
        self._transaction_meter_start_wh = 0.0
        self.soc = self.vehicle.initial_soc
        self.transaction_started_at: float | None = None
        self._last_meter_tick: float | None = None
        self._pending_availability: str | None = None

    @property
    def connected(self) -> bool:
        return self._ws is not None and self.connection_state == "connected"

    def snapshot(self) -> dict[str, Any]:
        duration = 0
        if self.transaction_started_at is not None:
            duration = max(0, int(time.monotonic() - self.transaction_started_at))
        actual_power, actual_voltage, actual_current = self.electrical_output()
        connectors = []
        for connector_id in range(1, self.config.connector_count + 1):
            is_primary = connector_id == 1
            connectors.append({
                "connectorId": connector_id,
                "status": self.connector_status if is_primary else ("Available" if self.connected else "Unavailable"),
                "transactionId": self.transaction_id if is_primary else None,
                "powerKw": round(actual_power if is_primary and self.connector_status == "Charging" else 0, 1),
                "soc": round(self.soc, 1) if is_primary else None,
                "operational": is_primary,
            })
        return {
            "deviceId": self.config.charge_point_id,
            "connection": self.connection_state,
            "connected": self.connected,
            "connectorStatus": self.connector_status,
            "errorCode": self.error_code,
            "transactionId": self.transaction_id,
            "idTag": self.id_tag,
            "energyKwh": round(self.meter_wh / 1000, 3),
            "powerKw": round(actual_power if self.connector_status == "Charging" else 0, 1),
            "voltageV": round(actual_voltage if self.connector_status == "Charging" else 0, 1),
            "currentA": round(actual_current if self.connector_status == "Charging" else 0, 1),
            "soc": round(self.soc, 1),
            "durationSeconds": duration,
            "reconnectAttempt": self._reconnect_attempt,
            "config": asdict(self.config),
            "vehicle": asdict(self.vehicle),
            "connectors": connectors,
        }

    def logs(self) -> list[dict[str, Any]]:
        return list(self._logs)

    async def clear_logs(self) -> None:
        self._logs.clear()
        await self._emit({"type": "logs_cleared"})

    async def _emit(self, event: dict[str, Any]) -> None:
        if self._emit_callback is not None:
            await self._emit_callback(event)

    async def _emit_state(self) -> None:
        await self._emit({"type": "state", "data": self.snapshot()})

    async def _log(
        self,
        direction: str,
        label: str,
        action: str | None = None,
        payload: Any = None,
        message_id: str | None = None,
    ) -> None:
        record = {
            "timestamp": utc_now(),
            "direction": direction,
            "label": label,
            "action": action,
            "id": message_id,
            "payload": payload,
        }
        self._logs.append(record)
        await self._emit({"type": "log", "data": record})

    async def log_system(self, text: str, *, error: bool = False) -> None:
        await self._log("error" if error else "system", "错误" if error else "系统", payload=text)

    async def configure(self, values: dict[str, Any]) -> None:
        vehicle_values = values.get("vehicle") if isinstance(values.get("vehicle"), dict) else {}
        legacy_vehicle_keys = {
            "batteryCapacityKwh": "battery_capacity_kwh",
            "initialSoc": "initial_soc",
            "targetSoc": "target_soc",
        }
        legacy = {target: values[source] for source, target in legacy_vehicle_keys.items() if source in values}
        self.config.update({key: value for key, value in values.items() if key != "vehicle"})
        if vehicle_values or legacy:
            self.vehicle.update({**legacy, **vehicle_values})
        if self.transaction_id is None:
            self.soc = self.vehicle.initial_soc
        await self._emit_state()

    async def configure_vehicle(self, values: dict[str, Any]) -> None:
        blocked = {
            "initialSoc": self.vehicle.initial_soc,
            "initial_soc": self.vehicle.initial_soc,
            "batteryCapacityKwh": self.vehicle.battery_capacity_kwh,
            "battery_capacity_kwh": self.vehicle.battery_capacity_kwh,
        }
        if self.transaction_id is not None:
            changed_locked = any(key in values and float(values[key]) != current for key, current in blocked.items())
            if changed_locked:
                raise RuntimeError("交易进行中不能修改初始 SOC 或电池容量")
        self.vehicle.update(values)
        if self.transaction_id is None:
            self.soc = self.vehicle.initial_soc
        elif self.connector_status == "Charging" and (not self._voltage_compatible() or not self._connector_compatible()):
            await self.set_status("SuspendedEV")
            reason = "充电口标准不匹配" if not self._connector_compatible() else "车辆接受电压范围与充电桩输出不兼容"
            await self.log_system(reason)
        elif self.connector_status == "SuspendedEV" and self.soc < self.vehicle.target_soc and self._voltage_compatible() and self._connector_compatible():
            await self.set_status("Charging")
            await self.log_system("车辆参数已兼容，继续充电")
        await self._emit_state()

    def _voltage_compatible(self) -> bool:
        # Treat the EVSE voltage setting as its available upper limit. A real
        # charger negotiates downward when the EV accepts a lower voltage.
        return float(self.config.voltage) >= self.vehicle.min_voltage_v

    def _connector_compatible(self) -> bool:
        return self.config.connector_standard == self.vehicle.connector_standard

    def electrical_output(self) -> tuple[float, float, float]:
        """Return actual kW, V and per-phase A after EVSE and EV limits."""
        voltage = min(float(self.config.voltage), float(self.vehicle.max_voltage_v))
        if not self._voltage_compatible() or not self._connector_compatible():
            return 0.0, float(self.config.voltage), 0.0
        current = min(float(self.config.max_current_a), float(self.vehicle.max_current_a))
        electrical_kw = voltage * current * self.config.phase_count / 1000
        station_power_kw = float(self.config.power_kw)
        if self.config.power_distribution == "equal":
            station_power_kw /= self.config.connector_count
        elif self.config.power_distribution == "dynamic":
            station_power_kw /= self.config.simultaneous_sessions
        power_kw = min(station_power_kw, float(self.vehicle.max_power_kw), electrical_kw)
        if self.config.connector_standard in {"GB/T AC", "Type 1", "Type 2"}:
            power_kw = min(power_kw, self.vehicle.onboard_charger_kw)
        actual_current = power_kw * 1000 / voltage / self.config.phase_count if voltage else 0.0
        return max(0.0, power_kw), voltage, max(0.0, actual_current)

    async def connect(self, values: dict[str, Any] | None = None) -> None:
        if values:
            await self.configure(values)
        if self._runner and not self._runner.done():
            raise RuntimeError("连接正在建立或已经连接")
        self._stop_requested = False
        self._runner = asyncio.create_task(self._connection_loop(), name="ocpp-connection")
        await asyncio.sleep(0)

    async def disconnect(self) -> None:
        self._stop_requested = True
        runner = self._runner
        if self._ws is not None:
            await self._ws.close(code=1000, reason="manual disconnect")
        if runner is not None:
            runner.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await runner
        await self._cancel_connection_tasks()
        self._runner = None
        self._ws = None
        self.connection_state = "disconnected"
        await self._reject_pending("连接已关闭")
        await self._emit_state()
        await self.log_system("已手动断开连接")

    async def shutdown(self) -> None:
        await self.disconnect()
        await self._cancel_task(self._simulation_task)
        self._simulation_task = None

    async def _connection_loop(self) -> None:
        first_attempt = True
        while not self._stop_requested:
            self.connection_state = "connecting" if first_attempt else "reconnecting"
            await self._emit_state()
            url = self.config.websocket_url()
            await self.log_system(("正在连接 " if first_attempt else "正在重新连接 ") + url)
            try:
                async with ws_connect(
                    url,
                    subprotocols=["ocpp1.6"],
                    ping_interval=20,
                    ping_timeout=20,
                    open_timeout=15,
                    close_timeout=5,
                    max_size=2 * 1024 * 1024,
                ) as websocket:
                    self._ws = websocket
                    self.connection_state = "connected"
                    self._connected_since = time.monotonic()
                    self._last_message_at = self._connected_since
                    was_reconnect = not first_attempt
                    self._reconnect_attempt = 0
                    await self._emit_state()
                    await self.log_system("WebSocket 已重新连接" if was_reconnect else "WebSocket 连接已建立")
                    self._receive_task = asyncio.create_task(self._receive_loop(websocket), name="ocpp-receive")
                    ready_status = self.connector_status if self.transaction_id is not None else "Preparing"
                    accepted = await self.boot(ready_status=ready_status)
                    if accepted and self.transaction_id is not None:
                        await self._ensure_transaction_tasks()
                        await self.log_system(f"交易 #{self.transaction_id} 已在重连后恢复")
                    await self._receive_task
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await self.log_system(f"连接中断：{type(exc).__name__}: {exc}", error=True)
            finally:
                self._ws = None
                await self._cancel_connection_tasks()
                await self._reject_pending("连接已中断")
                self._connected_since = None
                self._last_message_at = None

            if self._stop_requested or not self.config.auto_reconnect:
                break
            self._reconnect_attempt += 1
            delay = min(30, 2 ** min(self._reconnect_attempt, 5))
            self.connection_state = "reconnecting"
            await self._emit_state()
            await self.log_system(f"{delay} 秒后进行第 {self._reconnect_attempt} 次重连")
            try:
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                raise
            first_attempt = False

        self.connection_state = "disconnected"
        await self._emit_state()

    async def _receive_loop(self, websocket: ClientConnection) -> None:
        try:
            async for raw in websocket:
                self._last_message_at = time.monotonic()
                try:
                    frame = json.loads(raw)
                    if not isinstance(frame, list) or not frame:
                        raise ValueError("OCPP 帧必须是非空数组")
                except (json.JSONDecodeError, ValueError) as exc:
                    await self.log_system(f"收到无法解析的消息：{exc}", error=True)
                    continue
                message_type = frame[0]
                if message_type == 2 and len(frame) >= 4:
                    asyncio.create_task(self._handle_call(str(frame[1]), str(frame[2]), frame[3] or {}))
                elif message_type == 3 and len(frame) >= 3:
                    message_id, payload = str(frame[1]), frame[2] or {}
                    pending = self._pending.pop(message_id, None)
                    action = self._pending_actions.pop(message_id, "CallResult")
                    await self._log("received", "接收", f"{action}.conf", payload, message_id)
                    if pending and not pending.done():
                        pending.set_result(payload)
                elif message_type == 4 and len(frame) >= 5:
                    message_id = str(frame[1])
                    pending = self._pending.pop(message_id, None)
                    self._pending_actions.pop(message_id, None)
                    payload = {"errorCode": frame[2], "errorDescription": frame[3], "details": frame[4]}
                    await self._log("error", "错误", "CallError", payload, message_id)
                    if pending and not pending.done():
                        pending.set_exception(RuntimeError(f"{frame[2]}: {frame[3]}"))
                else:
                    await self.log_system(f"收到不支持的 OCPP 帧类型：{message_type}", error=True)
        finally:
            if not self._stop_requested:
                detail = f"平台关闭连接（代码 {websocket.close_code or '未知'}"
                if websocket.close_reason:
                    detail += f"，原因：{websocket.close_reason}"
                await self.log_system(detail + "）", error=True)
                await self._reject_pending("平台已关闭连接")

    async def call(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        websocket = self._ws
        if websocket is None or self.connection_state != "connected":
            raise RuntimeError("尚未连接到 OCPP 平台")
        message_id = uuid.uuid4().hex[:16]
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[message_id] = future
        self._pending_actions[message_id] = action
        frame = [2, message_id, action, payload]
        try:
            async with self._send_lock:
                await websocket.send(json.dumps(frame, ensure_ascii=False, separators=(",", ":")))
            await self._log("sent", "发送", action, payload, message_id)
            return await asyncio.wait_for(future, timeout=self.CALL_TIMEOUT)
        except TimeoutError as exc:
            self._pending.pop(message_id, None)
            self._pending_actions.pop(message_id, None)
            await self.log_system(f"{action} 等待平台响应超时", error=True)
            raise RuntimeError(f"{action} 等待平台响应超时") from exc
        except Exception:
            self._pending.pop(message_id, None)
            self._pending_actions.pop(message_id, None)
            raise

    async def _send_result(self, message_id: str, payload: dict[str, Any]) -> None:
        await self._send_frame([3, message_id, payload], "CallResult", payload, message_id)

    async def _send_error(self, message_id: str, code: str, description: str) -> None:
        payload = {"errorCode": code, "errorDescription": description}
        await self._send_frame([4, message_id, code, description, {}], "CallError", payload, message_id)

    async def _send_frame(self, frame: list[Any], action: str, payload: Any, message_id: str) -> None:
        if self._ws is None:
            raise RuntimeError("连接已关闭")
        async with self._send_lock:
            await self._ws.send(json.dumps(frame, ensure_ascii=False, separators=(",", ":")))
        await self._log("sent", "发送", action, payload, message_id)

    async def _reject_pending(self, reason: str) -> None:
        for future in self._pending.values():
            if not future.done():
                future.set_exception(RuntimeError(reason))
        self._pending.clear()
        self._pending_actions.clear()

    async def boot(self, ready_status: str | None = None) -> bool:
        async with self._boot_lock:
            response = await self.call(
                "BootNotification",
                {"chargePointVendor": self.config.vendor, "chargePointModel": self.config.model},
            )
            if response.get("interval"):
                self.config.heartbeat_interval = _bounded_int(response["interval"], 1, 86400, "平台心跳间隔")
            accepted = response.get("status") == "Accepted"
            if accepted:
                self._ever_booted = True
                if ready_status is not None:
                    self.connector_status = ready_status
                    self.error_code = "NoError"
                await self._start_heartbeat()
                await self.log_system(f"BootNotification 已接受，OCPP 心跳间隔 {self.config.heartbeat_interval} 秒")
                await self.send_status(self.connector_status, self.error_code)
            else:
                await self.log_system(f"BootNotification 状态：{response.get('status', 'Unknown')}", error=True)
            await self._emit_state()
            return accepted

    async def heartbeat(self) -> dict[str, Any]:
        return await self.call("Heartbeat", {})

    async def _start_heartbeat(self) -> None:
        await self._cancel_task(self._heartbeat_task)
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="ocpp-heartbeat")

    async def _heartbeat_loop(self) -> None:
        while not self._stop_requested and self.connected:
            await asyncio.sleep(self.config.heartbeat_interval)
            if not self.connected:
                break
            try:
                await self.heartbeat()
            except Exception as exc:
                await self.log_system(f"Heartbeat 失败：{exc}", error=True)
                break

    async def authorize(self, id_tag: str) -> bool:
        id_tag = id_tag.strip()
        if not id_tag:
            raise ValueError("idTag 不能为空")
        response = await self.call("Authorize", {"idTag": id_tag})
        accepted = response.get("idTagInfo", {}).get("status") == "Accepted"
        if accepted:
            self.id_tag = id_tag
            await self.set_status("Preparing")
            await self.log_system(f"授权通过：{id_tag}")
        else:
            await self.log_system(f"授权被拒绝：{response.get('idTagInfo', {}).get('status', 'Unknown')}", error=True)
        await self._emit_state()
        return accepted

    async def start_transaction(self, id_tag: str | None = None) -> bool:
        if self.transaction_id is not None:
            raise RuntimeError("已有进行中的交易")
        if self.connector_status not in {"Available", "Preparing", "Reserved"}:
            raise RuntimeError(f"当前状态 {self.connector_status} 不允许开始交易")
        tag = (id_tag or self.id_tag or "").strip()
        if not tag:
            raise ValueError("请先授权 idTag")
        self.config.validate()
        if not self._connector_compatible():
            raise RuntimeError(f"充电口标准不匹配：设备 {self.config.connector_standard}，车辆 {self.vehicle.connector_standard}")
        if not self._voltage_compatible():
            raise RuntimeError("车辆接受电压范围与充电桩输出不兼容")
        response = await self.call(
            "StartTransaction",
            {
                "connectorId": 1,
                "idTag": tag,
                "meterStart": round(self.meter_wh),
                "timestamp": utc_now(),
            },
        )
        if response.get("idTagInfo", {}).get("status", "Accepted") != "Accepted":
            await self.log_system("StartTransaction 被平台拒绝", error=True)
            return False
        if response.get("transactionId") is None:
            raise RuntimeError("平台未返回 transactionId")
        self.transaction_id = int(response["transactionId"])
        self.id_tag = tag
        self.soc = self.vehicle.initial_soc
        self._transaction_meter_start_wh = self.meter_wh
        self.transaction_started_at = time.monotonic()
        self._last_meter_tick = self.transaction_started_at
        await self.set_status("Charging")
        await self._ensure_transaction_tasks()
        await self.log_system(f"交易已开始：#{self.transaction_id}")
        await self._emit_state()
        return True

    async def stop_transaction(self, reason: str = "Local") -> bool:
        if self.transaction_id is None:
            raise RuntimeError("当前没有进行中的交易")
        transaction_id = self.transaction_id
        await self._tick_meter()
        await self.call(
            "StopTransaction",
            {
                "transactionId": transaction_id,
                "idTag": self.id_tag,
                "meterStop": round(self.meter_wh),
                "timestamp": utc_now(),
                "reason": reason,
            },
        )
        await self._cancel_task(self._meter_task)
        await self._cancel_task(self._simulation_task)
        self._meter_task = None
        self._simulation_task = None
        self.transaction_id = None
        self.pre_fault_status = None
        await self.set_status("Finishing")
        await asyncio.sleep(0.8)
        next_status = self._pending_availability or "Available"
        self._pending_availability = None
        self.id_tag = None
        self.transaction_started_at = None
        self._last_meter_tick = None
        await self.set_status(next_status)
        if next_status == "Available":
            await asyncio.sleep(0.15)
            await self.set_status("Preparing")
        await self.log_system(f"交易已结束：#{transaction_id}")
        await self._emit_state()
        return True

    async def quick_start(self, id_tag: str) -> bool:
        if not await self.boot():
            return False
        if not await self.authorize(id_tag):
            return False
        return await self.start_transaction(id_tag)

    async def send_status(self, status: str, error_code: str = "NoError") -> dict[str, Any]:
        return await self.call(
            "StatusNotification",
            {"connectorId": 1, "errorCode": error_code, "status": status, "timestamp": utc_now()},
        )

    async def set_status(self, status: str, error_code: str = "NoError") -> None:
        valid = {
            "Available", "Preparing", "Charging", "SuspendedEV", "SuspendedEVSE",
            "Finishing", "Reserved", "Unavailable", "Faulted",
        }
        if status not in valid:
            raise ValueError(f"不支持的连接器状态：{status}")
        if self.transaction_id is not None and status in {"Available", "Preparing", "Reserved", "Unavailable"}:
            raise RuntimeError("交易进行中不能切换到该状态")
        self.connector_status = status
        self.error_code = error_code
        await self._emit_state()
        if self.connected:
            await self.send_status(status, error_code)

    async def toggle_fault(self, error_code: str) -> None:
        if self.connector_status == "Faulted":
            restored = self.pre_fault_status or ("SuspendedEVSE" if self.transaction_id is not None else "Available")
            self.pre_fault_status = None
            await self.set_status(restored, "NoError")
            await self.log_system(f"故障已恢复，状态返回 {restored}")
        else:
            self.pre_fault_status = self.connector_status
            self.connector_status = "Faulted"
            self.error_code = error_code
            await self._emit_state()
            if self.connected:
                await self.send_status("Faulted", error_code)
            await self.log_system(f"已触发故障 {error_code}")

    async def custom_call(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not action.strip():
            raise ValueError("Action 不能为空")
        return await self.call(action.strip(), payload)

    async def _ensure_transaction_tasks(self) -> None:
        if self._simulation_task is None or self._simulation_task.done():
            self._last_meter_tick = time.monotonic()
            self._simulation_task = asyncio.create_task(self._simulation_loop(), name="ocpp-simulation")
        if self._meter_task is None or self._meter_task.done():
            self._meter_task = asyncio.create_task(self._meter_loop(), name="ocpp-meter")

    async def _simulation_loop(self) -> None:
        while self.transaction_id is not None:
            await asyncio.sleep(1)
            await self._tick_meter()

    async def _tick_meter(self) -> None:
        now = time.monotonic()
        if self._last_meter_tick is None:
            self._last_meter_tick = now
            return
        elapsed_hours = max(0.0, now - self._last_meter_tick) / 3600
        if self.connector_status == "Charging":
            actual_power_kw, _, _ = self.electrical_output()
            self.meter_wh += elapsed_hours * actual_power_kw * 1000
            transaction_energy_wh = max(0.0, self.meter_wh - self._transaction_meter_start_wh)
            gained = transaction_energy_wh / 1000 * self.vehicle.efficiency / self.vehicle.battery_capacity_kwh * 100
            self.soc = min(self.vehicle.target_soc, self.vehicle.initial_soc + gained)
        self._last_meter_tick = now
        if self.soc >= self.vehicle.target_soc and self.connector_status == "Charging":
            await self.set_status("SuspendedEV")
            await self.log_system(f"SOC 已达到目标 {self.soc:.0f}%")
        await self._emit_state()

    async def _meter_loop(self) -> None:
        while self.transaction_id is not None:
            if self.connected:
                try:
                    await self.send_meter_values()
                except Exception as exc:
                    await self.log_system(f"MeterValues 失败：{exc}", error=True)
            await asyncio.sleep(self.config.meter_interval)

    async def send_meter_values(self) -> dict[str, Any]:
        if self.transaction_id is None:
            raise RuntimeError("当前没有进行中的交易")
        return await self.call(
            "MeterValues",
            {
                "connectorId": 1,
                "transactionId": self.transaction_id,
                "meterValue": [{"timestamp": utc_now(), "sampledValue": self._sampled_values()}],
            },
        )

    def _sampled_values(self) -> list[dict[str, str]]:
        actual_power_kw, actual_voltage, current = self.electrical_output()
        power_w = round(actual_power_kw * 1000 if self.connector_status == "Charging" else 0)
        values: list[dict[str, str]] = [
            {"value": str(round(self.meter_wh)), "context": "Sample.Periodic", "format": "Raw", "measurand": "Energy.Active.Import.Register", "location": "Outlet", "unit": "Wh"},
            {"value": str(power_w), "context": "Sample.Periodic", "format": "Raw", "measurand": "Power.Active.Import", "location": "Outlet", "unit": "W"},
            {"value": str(round(self.soc)), "context": "Sample.Periodic", "format": "Raw", "measurand": "SoC", "location": "EV", "unit": "Percent"},
        ]
        for phase in range(1, self.config.phase_count + 1):
            voltage = round(actual_voltage + random.uniform(-2, 2), 1)
            amperage = round(max(0, current + random.uniform(-0.2, 0.2)), 2)
            values.extend([
                {"value": str(voltage), "context": "Sample.Periodic", "format": "Raw", "measurand": "Voltage", "phase": f"L{phase}-N", "location": "Outlet", "unit": "V"},
                {"value": str(amperage), "context": "Sample.Periodic", "format": "Raw", "measurand": "Current.Import", "phase": f"L{phase}", "location": "Outlet", "unit": "A"},
            ])
        return values

    async def _handle_call(self, message_id: str, action: str, payload: dict[str, Any]) -> None:
        await self._log("received", "接收", action, payload, message_id)
        try:
            if action == "RemoteStartTransaction":
                accepted = self.transaction_id is None and self.connector_status in {"Available", "Preparing", "Reserved"}
                await self._send_result(message_id, {"status": "Accepted" if accepted else "Rejected"})
                if accepted:
                    asyncio.create_task(self._remote_start(str(payload.get("idTag") or "REMOTE")))
            elif action == "RemoteStopTransaction":
                accepted = self.transaction_id is not None
                await self._send_result(message_id, {"status": "Accepted" if accepted else "Rejected"})
                if accepted:
                    asyncio.create_task(self.stop_transaction("Remote"))
            elif action == "Reset":
                await self._send_result(message_id, {"status": "Accepted"})
                asyncio.create_task(self._soft_reset(str(payload.get("type") or "Soft")))
            elif action == "UnlockConnector":
                await self._send_result(message_id, {"status": "Unlocked"})
            elif action == "ChangeAvailability":
                target = "Unavailable" if payload.get("type") == "Inoperative" else "Available"
                if self.transaction_id is not None:
                    self._pending_availability = target
                    await self._send_result(message_id, {"status": "Scheduled"})
                else:
                    await self._send_result(message_id, {"status": "Accepted"})
                    await self.set_status(target)
            elif action == "GetConfiguration":
                await self._send_result(message_id, self._configuration_response(payload.get("key")))
            elif action == "ChangeConfiguration":
                status = await self._change_configuration(str(payload.get("key")), payload.get("value"))
                await self._send_result(message_id, {"status": status})
            elif action == "TriggerMessage":
                requested = str(payload.get("requestedMessage") or "")
                accepted = requested in {"Heartbeat", "StatusNotification"} or (requested == "MeterValues" and self.transaction_id is not None)
                await self._send_result(message_id, {"status": "Accepted" if accepted else "Rejected"})
                if accepted:
                    asyncio.create_task(self._trigger_message(requested))
            elif action == "DataTransfer":
                await self._send_result(message_id, {"status": "Accepted"})
            else:
                await self._send_error(message_id, "NotImplemented", "模拟器未实现该指令")
        except Exception as exc:
            await self.log_system(f"处理 {action} 失败：{exc}", error=True)

    async def _remote_start(self, id_tag: str) -> None:
        try:
            if await self.authorize(id_tag):
                await self.start_transaction(id_tag)
        except Exception as exc:
            await self.log_system(f"远程启动失败：{exc}", error=True)

    async def _soft_reset(self, reset_type: str) -> None:
        await self.log_system(f"收到 Reset({reset_type})，模拟重新连接")
        self._ever_booted = True
        if self._ws is not None:
            await self._ws.close(code=1012, reason="OCPP reset")

    def _configuration_response(self, requested: Any) -> dict[str, Any]:
        supported = {
            "HeartbeatInterval": str(self.config.heartbeat_interval),
            "MeterValueSampleInterval": str(self.config.meter_interval),
        }
        keys = requested if isinstance(requested, list) and requested else list(supported)
        return {
            "configurationKey": [{"key": key, "readonly": False, "value": supported[key]} for key in keys if key in supported],
            "unknownKey": [key for key in keys if key not in supported],
        }

    async def _change_configuration(self, key: str, value: Any) -> str:
        try:
            parsed = _bounded_int(value, 1, 86400, key)
        except ValueError:
            return "Rejected"
        if key == "HeartbeatInterval":
            self.config.heartbeat_interval = parsed
            if self.connected:
                await self._start_heartbeat()
            return "Accepted"
        if key == "MeterValueSampleInterval":
            self.config.meter_interval = parsed
            return "Accepted"
        return "NotSupported"

    async def _trigger_message(self, requested: str) -> None:
        await asyncio.sleep(0.2)
        try:
            if requested == "Heartbeat":
                await self.heartbeat()
            elif requested == "StatusNotification":
                await self.send_status(self.connector_status, self.error_code)
            elif requested == "MeterValues":
                await self.send_meter_values()
        except Exception as exc:
            await self.log_system(f"TriggerMessage {requested} 失败：{exc}", error=True)

    async def _cancel_connection_tasks(self) -> None:
        current = asyncio.current_task()
        for task in (self._receive_task, self._heartbeat_task, self._meter_task):
            if task is not None and task is not current:
                await self._cancel_task(task)
        self._receive_task = None
        self._heartbeat_task = None
        self._meter_task = None

    @staticmethod
    async def _cancel_task(task: asyncio.Task[Any] | None) -> None:
        if task is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
