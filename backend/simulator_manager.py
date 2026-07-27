from __future__ import annotations

import asyncio
import uuid
from typing import Any, Awaitable, Callable

from .ocpp_simulator import OcppSimulator


EventCallback = Callable[[dict[str, Any]], Awaitable[None]]


class SimulatorManager:
    """Owns independent OCPP simulators and coordinates bounded batch work."""

    def __init__(self, emit: EventCallback | None = None) -> None:
        self._emit_callback = emit
        self._devices: dict[str, OcppSimulator] = {}
        self.create_device({"chargePointId": "teste0617001"})

    def create_device(self, values: dict[str, Any]) -> OcppSimulator:
        config = values.get("config") if isinstance(values.get("config"), dict) else values
        config = dict(config)
        device_id = str(config.get("chargePointId") or config.get("charge_point_id") or "").strip()
        if not device_id:
            raise ValueError("充电桩 ID 不能为空")
        if device_id in self._devices:
            raise ValueError(f"设备 {device_id} 已存在")
        vehicle = values.get("vehicle")
        if isinstance(vehicle, dict):
            config["vehicle"] = vehicle
        if isinstance(values.get("connectors"), list):
            config["connectors"] = values["connectors"]

        async def emit_device(event: dict[str, Any]) -> None:
            if self._emit_callback is not None:
                await self._emit_callback({**event, "deviceId": device_id})

        simulator = OcppSimulator(emit=emit_device, config=config)
        self._devices[device_id] = simulator
        return simulator

    def get(self, device_id: str) -> OcppSimulator:
        try:
            return self._devices[device_id]
        except KeyError as exc:
            raise ValueError(f"设备 {device_id} 不存在") from exc

    def find(self, device_id: str) -> OcppSimulator | None:
        return self._devices.get(device_id)

    def first_device_id(self) -> str:
        if not self._devices:
            raise ValueError("当前没有设备")
        return next(iter(self._devices))

    def snapshots(self) -> list[dict[str, Any]]:
        return [simulator.snapshot() for simulator in self._devices.values()]

    def overview(self) -> dict[str, Any]:
        devices = self.snapshots()
        return {
            "schemaVersion": 2,
            "devices": devices,
            "summary": {
                "total": len(devices),
                "online": sum(1 for item in devices if item["connected"]),
                "charging": sum(1 for item in devices if item["connectorStatus"] == "Charging"),
                "faulted": sum(1 for item in devices if item["connectorStatus"] == "Faulted"),
            },
        }

    async def update_device(self, device_id: str, values: dict[str, Any]) -> dict[str, Any]:
        simulator = self.get(device_id)
        config = values.get("config") if isinstance(values.get("config"), dict) else values
        if "chargePointId" in config and str(config["chargePointId"]).strip() != device_id:
            raise ValueError("设备 ID 创建后不能修改，请新建设备")
        await simulator.configure(config)
        if isinstance(values.get("vehicle"), dict):
            await simulator.configure_vehicle(values["vehicle"], int(values.get("connectorId") or 1))
        return simulator.snapshot()

    async def remove_device(self, device_id: str) -> None:
        simulator = self.get(device_id)
        await simulator.shutdown()
        del self._devices[device_id]
        if self._emit_callback is not None:
            await self._emit_callback({"type": "device_removed", "deviceId": device_id})

    def generate(self, values: dict[str, Any]) -> list[dict[str, Any]]:
        prefix = str(values.get("prefix") or "CP-")
        start = int(values.get("start") or 1)
        count = int(values.get("count") or 1)
        width = int(values.get("width") or 4)
        if not 1 <= count <= 1000:
            raise ValueError("单次生成数量必须在 1–1000 之间")
        if not 1 <= width <= 12:
            raise ValueError("编号宽度必须在 1–12 之间")
        base_config = values.get("config") if isinstance(values.get("config"), dict) else {}
        vehicle = values.get("vehicle") if isinstance(values.get("vehicle"), dict) else {}
        connectors = values.get("connectors") if isinstance(values.get("connectors"), list) else []
        device_ids = [f"{prefix}{number:0{width}d}" for number in range(start, start + count)]
        conflicts = [device_id for device_id in device_ids if device_id in self._devices]
        if conflicts:
            preview = "、".join(conflicts[:3])
            raise ValueError(f"设备已存在：{preview}")
        created: list[dict[str, Any]] = []
        for device_id in device_ids:
            simulator = self.create_device({"config": {**base_config, "chargePointId": device_id}, "vehicle": vehicle, "connectors": connectors})
            created.append(simulator.snapshot())
        return created

    async def command(self, device_id: str, name: str, payload: dict[str, Any], connector_id: int = 1) -> Any:
        simulator = self.get(device_id)
        if name == "connect":
            await simulator.connect(payload)
            return True
        if name == "disconnect":
            await simulator.disconnect()
            return True
        if name == "configure":
            await simulator.configure(payload)
            return True
        if name == "configure_vehicle":
            await simulator.configure_vehicle(payload, connector_id)
            return True
        if name == "boot":
            return await simulator.boot()
        if name == "heartbeat":
            return await simulator.heartbeat()
        if name in {"status", "set_status"}:
            await simulator.set_status(str(payload.get("status") or "Available"), connector_id=connector_id)
            return True
        if name in {"fault", "toggle_fault"}:
            await simulator.toggle_fault(str(payload.get("errorCode") or "OtherError"), connector_id)
            return True
        if name == "authorize":
            return await simulator.authorize(str(payload.get("idTag") or ""), connector_id)
        if name in {"start", "start_transaction", "quick_start"}:
            if isinstance(payload.get("config"), dict):
                await simulator.configure(payload["config"])
            if isinstance(payload.get("vehicle"), dict):
                await simulator.configure_vehicle(payload["vehicle"], connector_id)
            tag = str(payload.get("idTag") or "")
            return await (simulator.quick_start(tag, connector_id) if name == "quick_start" else simulator.start_transaction(tag, connector_id))
        if name in {"stop", "stop_transaction"}:
            return await simulator.stop_transaction(str(payload.get("reason") or "Local"), connector_id)
        if name == "send_meter_values":
            return await simulator.send_meter_values(connector_id)
        if name in {"custom", "custom_call"}:
            custom_payload = payload.get("payload")
            if not isinstance(custom_payload, dict):
                raise ValueError("自定义 Payload 必须是 JSON 对象")
            return await simulator.custom_call(str(payload.get("action") or ""), custom_payload)
        if name == "clear_logs":
            await simulator.clear_logs()
            return True
        raise ValueError(f"未知命令：{name}")

    async def batch_command(self, body: dict[str, Any]) -> dict[str, Any]:
        device_ids = body.get("deviceIds")
        if device_ids == "all" or device_ids is None:
            targets = list(self._devices)
        elif isinstance(device_ids, list):
            targets = list(dict.fromkeys(str(item) for item in device_ids))
        else:
            raise ValueError("deviceIds 必须是设备 ID 数组或 all")
        if not targets:
            raise ValueError("请至少选择一台设备")
        name = str(body.get("command") or "")
        payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
        concurrency = max(1, min(int(body.get("concurrency") or 20), 100))
        operation_id = uuid.uuid4().hex[:12]
        semaphore = asyncio.Semaphore(concurrency)

        async def run(device_id: str) -> dict[str, Any]:
            async with semaphore:
                try:
                    if name == "delete":
                        await self.remove_device(device_id)
                        return {"deviceId": device_id, "ok": True, "result": True}
                    device_payload = dict(payload)
                    if isinstance(device_payload.get("idTag"), str):
                        device_payload["idTag"] = device_payload["idTag"].replace("{deviceId}", device_id)
                    connector_id = int(body.get("connectorId") or device_payload.pop("connectorId", 1))
                    result = await self.command(device_id, name, device_payload, connector_id)
                    return {"deviceId": device_id, "ok": True, "result": result}
                except Exception as exc:
                    return {"deviceId": device_id, "ok": False, "error": str(exc)}

        results = await asyncio.gather(*(run(device_id) for device_id in targets))
        response = {
            "operationId": operation_id,
            "total": len(results),
            "succeeded": sum(1 for result in results if result["ok"]),
            "failed": sum(1 for result in results if not result["ok"]),
            "results": results,
        }
        if self._emit_callback is not None:
            await self._emit_callback({"type": "batch_complete", "data": response})
        return response

    async def shutdown(self) -> None:
        await asyncio.gather(*(simulator.shutdown() for simulator in self._devices.values()), return_exceptions=True)
