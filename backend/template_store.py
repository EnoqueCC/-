from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ocpp_simulator import SimulatorConfig, VehicleProfile


DEVICE_FIELDS = (
    "server_url",
    "append_id",
    "auto_reconnect",
    "vendor",
    "model",
    "heartbeat_interval",
    "meter_interval",
    "power_kw",
    "max_current_a",
    "voltage",
    "phase_count",
    "device_form",
    "connector_count",
    "connector_standard",
    "power_distribution",
    "module_count",
    "simultaneous_sessions",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class TemplateStore:
    """Small persistent template library shared by the API and the web console."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._templates: dict[str, list[dict[str, Any]]] = {"device": [], "vehicle": []}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                for kind in self._templates:
                    records = payload.get(kind, []) if isinstance(payload, dict) else []
                    if isinstance(records, list):
                        self._templates[kind] = []
                        for item in records:
                            if not isinstance(item, dict):
                                continue
                            normalized = dict(item)
                            normalized["data"] = self._normalize(kind, item.get("data", {}))
                            normalized["category"] = self._label(item.get("category"), self._default_category(kind, normalized["data"]))
                            normalized["group"] = self._label(item.get("group"), "未分组")
                            self._templates[kind].append(normalized)
                if int(payload.get("schemaVersion", 1)) < 2:
                    defaults = self._defaults()
                    for kind in self._templates:
                        existing_ids = {item.get("id") for item in self._templates[kind]}
                        self._templates[kind].extend(item for item in defaults[kind] if item["id"] not in existing_ids)
                if int(payload.get("schemaVersion", 1)) < 3:
                    self._save()
                return
            except (OSError, json.JSONDecodeError):
                pass
        self._templates = self._defaults()
        self._save()

    def _defaults(self) -> dict[str, list[dict[str, Any]]]:
        created = _now()
        return {
            "device": [
                {
                    "id": "device-dual-dc",
                    "name": "双枪一体式直流桩",
                    "description": "CCS2 · 双枪动态分配 · 360 kW",
                    "category": "直流充电设备",
                    "group": "公共快充",
                    "data": self._normalize("device", {"powerKw": 360, "connectorCount": 2, "moduleCount": 12}),
                    "createdAt": created,
                    "updatedAt": created,
                },
                {
                    "id": "device-split-triple",
                    "name": "三枪分体式充电堆",
                    "description": "GB/T DC · 三枪动态分配 · 720 kW",
                    "category": "充电堆",
                    "group": "重卡与场站",
                    "data": self._normalize("device", {"powerKw": 720, "maxCurrentA": 800, "deviceForm": "split", "connectorCount": 3, "connectorStandard": "GB/T DC", "moduleCount": 24}),
                    "createdAt": created,
                    "updatedAt": created,
                },
                {
                    "id": "device-ac-wallbox",
                    "name": "交流壁挂桩",
                    "description": "Type 2 · 单枪 · 22 kW",
                    "category": "交流充电设备",
                    "group": "目的地充电",
                    "data": self._normalize("device", {"powerKw": 22, "maxCurrentA": 32, "voltage": 400, "phaseCount": 3, "deviceForm": "wallbox", "connectorStandard": "Type 2"}),
                    "createdAt": created,
                    "updatedAt": created,
                }
            ],
            "vehicle": [
                {
                    "id": "vehicle-default",
                    "name": "标准测试车辆",
                    "description": "537 kWh · 800 kW · 1000 A",
                    "category": "测试车辆",
                    "group": "默认方案",
                    "data": self._normalize("vehicle", {"name": "标准测试车辆"}),
                    "createdAt": created,
                    "updatedAt": created,
                },
                {
                    "id": "vehicle-gbt-bus",
                    "name": "国标电动巴士",
                    "description": "GB/T DC · 350 kWh · 300 kW",
                    "category": "商用车",
                    "group": "巴士",
                    "data": self._normalize("vehicle", {"name": "国标电动巴士", "batteryCapacityKwh": 350, "maxPowerKw": 300, "maxCurrentA": 500, "connectorStandard": "GB/T DC"}),
                    "createdAt": created,
                    "updatedAt": created,
                },
                {
                    "id": "vehicle-type2",
                    "name": "Type 2 乘用车",
                    "description": "Type 2 · 75 kWh · 11 kW OBC",
                    "category": "乘用车",
                    "group": "交流测试",
                    "data": self._normalize("vehicle", {"name": "Type 2 乘用车", "batteryCapacityKwh": 75, "maxPowerKw": 180, "connectorStandard": "Type 2", "onboardChargerKw": 11}),
                    "createdAt": created,
                    "updatedAt": created,
                }
            ],
        }

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps({"schemaVersion": 3, **self._templates}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(self.path)

    @staticmethod
    def _check_kind(kind: str) -> str:
        if kind not in {"device", "vehicle"}:
            raise ValueError("模板类型必须是 device 或 vehicle")
        return kind

    @staticmethod
    def _normalize(kind: str, values: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(values, dict):
            raise ValueError("模板参数必须是 JSON 对象")
        if kind == "device":
            config = SimulatorConfig()
            config.update(values)
            data = asdict(config)
            return {field: data[field] for field in DEVICE_FIELDS}
        vehicle = VehicleProfile()
        vehicle.update(values)
        return asdict(vehicle)

    @staticmethod
    def _label(value: Any, fallback: str) -> str:
        result = str(value or "").strip()
        return result[:60] or fallback

    @staticmethod
    def _default_category(kind: str, data: dict[str, Any]) -> str:
        if kind == "vehicle":
            return "车辆模板"
        return "交流充电设备" if data.get("connector_standard") in {"GB/T AC", "Type 1", "Type 2"} else "直流充电设备"

    def overview(self) -> dict[str, Any]:
        records = self._templates["device"] + self._templates["vehicle"]
        return {
            "deviceTemplates": [dict(item) for item in self._templates["device"]],
            "vehicleTemplates": [dict(item) for item in self._templates["vehicle"]],
            "categories": sorted({str(item.get("category")) for item in records if item.get("category")}),
            "groups": sorted({str(item.get("group")) for item in records if item.get("group")}),
        }

    def get(self, kind: str, template_id: str) -> dict[str, Any]:
        self._check_kind(kind)
        for item in self._templates[kind]:
            if item.get("id") == template_id:
                return dict(item)
        raise ValueError(f"模板 {template_id} 不存在")

    def create(self, kind: str, body: dict[str, Any]) -> dict[str, Any]:
        item = self._prepare(kind, body)
        self._templates[kind].append(item)
        self._save()
        return dict(item)

    def _prepare(self, kind: str, body: dict[str, Any]) -> dict[str, Any]:
        self._check_kind(kind)
        if not isinstance(body, dict):
            raise ValueError("模板数据必须是 JSON 对象")
        name = str(body.get("name") or "").strip()
        if not name:
            raise ValueError("模板名称不能为空")
        if any(str(item.get("name", "")).casefold() == name.casefold() for item in self._templates[kind]):
            raise ValueError(f"模板名称“{name}”已存在")
        created = _now()
        data = self._normalize(kind, body.get("data", {}))
        item = {
            "id": f"{kind}-{uuid.uuid4().hex[:12]}",
            "name": name,
            "description": str(body.get("description") or "").strip(),
            "category": self._label(body.get("category"), self._default_category(kind, data)),
            "group": self._label(body.get("group"), "未分组"),
            "data": data,
            "createdAt": created,
            "updatedAt": created,
        }
        return item

    def preview_import(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Validate parsed spreadsheet rows without modifying persistent data."""
        seen = {
            kind: {str(item.get("name", "")).casefold() for item in self._templates[kind]}
            for kind in self._templates
        }
        results: list[dict[str, Any]] = []
        for entry in rows:
            row_number = int(entry.get("row") or 0)
            body = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
            kind = str(body.get("kind") or "")
            error = str(entry.get("parseError") or "")
            try:
                if error:
                    raise ValueError(error)
                self._check_kind(kind)
                name = str(body.get("name") or "").strip()
                if name.casefold() in seen[kind]:
                    raise ValueError(f"模板名称“{name}”已存在")
                prepared = self._prepare(kind, body)
                seen[kind].add(name.casefold())
                results.append({
                    "row": row_number, "ok": True, "kind": kind, "name": prepared["name"],
                    "category": prepared["category"], "group": prepared["group"], "payload": body,
                })
            except (ValueError, TypeError) as exc:
                results.append({
                    "row": row_number, "ok": False, "kind": kind, "name": str(body.get("name") or ""),
                    "category": str(body.get("category") or ""), "group": str(body.get("group") or ""),
                    "error": str(exc),
                })
        return {
            "total": len(results),
            "valid": sum(1 for item in results if item["ok"]),
            "invalid": sum(1 for item in results if not item["ok"]),
            "rows": results,
        }

    def import_many(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        if not isinstance(items, list) or not items:
            raise ValueError("没有可导入的模板")
        if len(items) > 500:
            raise ValueError("一次最多导入 500 行模板")
        results: list[dict[str, Any]] = []
        changed = False
        for index, body in enumerate(items, start=1):
            kind = str(body.get("kind") or "") if isinstance(body, dict) else ""
            try:
                item = self._prepare(kind, body)
                self._templates[kind].append(item)
                changed = True
                results.append({"index": index, "ok": True, "kind": kind, "id": item["id"], "name": item["name"]})
            except (ValueError, TypeError) as exc:
                results.append({"index": index, "ok": False, "kind": kind, "error": str(exc)})
        if changed:
            self._save()
        return {
            "total": len(results),
            "succeeded": sum(1 for item in results if item["ok"]),
            "failed": sum(1 for item in results if not item["ok"]),
            "results": results,
        }

    def update(self, kind: str, template_id: str, body: dict[str, Any]) -> dict[str, Any]:
        item = self.get(kind, template_id)
        records = self._templates[kind]
        index = next(index for index, record in enumerate(records) if record.get("id") == template_id)
        name = str(body.get("name", item["name"])).strip()
        if not name:
            raise ValueError("模板名称不能为空")
        if any(
            record.get("id") != template_id and str(record.get("name", "")).casefold() == name.casefold()
            for record in records
        ):
            raise ValueError(f"模板名称“{name}”已存在")
        item.update({
            "name": name,
            "description": str(body.get("description", item.get("description", ""))).strip(),
            "category": self._label(body.get("category", item.get("category")), self._default_category(kind, item["data"])),
            "group": self._label(body.get("group", item.get("group")), "未分组"),
            "updatedAt": _now(),
        })
        if "data" in body:
            item["data"] = self._normalize(kind, body["data"])
        records[index] = item
        self._save()
        return dict(item)

    def batch(self, body: dict[str, Any]) -> dict[str, Any]:
        refs = body.get("items")
        if not isinstance(refs, list) or not refs:
            raise ValueError("请至少选择一个模板")
        action = str(body.get("action") or "")
        if action not in {"delete", "organize"}:
            raise ValueError("批量操作必须是 delete 或 organize")
        seen: set[tuple[str, str]] = set()
        results: list[dict[str, Any]] = []
        changed = False
        for ref in refs:
            kind = str(ref.get("kind") or "") if isinstance(ref, dict) else ""
            template_id = str(ref.get("id") or "") if isinstance(ref, dict) else ""
            key = (kind, template_id)
            if key in seen:
                continue
            seen.add(key)
            try:
                self._check_kind(kind)
                item = self.get(kind, template_id)
                if action == "delete":
                    self._templates[kind] = [record for record in self._templates[kind] if record.get("id") != template_id]
                else:
                    if "category" in body:
                        item["category"] = self._label(body.get("category"), self._default_category(kind, item["data"]))
                    if "group" in body:
                        item["group"] = self._label(body.get("group"), "未分组")
                    item["updatedAt"] = _now()
                    index = next(index for index, record in enumerate(self._templates[kind]) if record.get("id") == template_id)
                    self._templates[kind][index] = item
                changed = True
                results.append({"kind": kind, "id": template_id, "ok": True})
            except ValueError as exc:
                results.append({"kind": kind, "id": template_id, "ok": False, "error": str(exc)})
        if changed:
            self._save()
        return {
            "total": len(results),
            "succeeded": sum(1 for item in results if item["ok"]),
            "failed": sum(1 for item in results if not item["ok"]),
            "results": results,
        }
    def delete(self, kind: str, template_id: str) -> None:
        self._check_kind(kind)
        before = len(self._templates[kind])
        self._templates[kind] = [item for item in self._templates[kind] if item.get("id") != template_id]
        if len(self._templates[kind]) == before:
            raise ValueError(f"模板 {template_id} 不存在")
        self._save()

    def resolve(self, body: dict[str, Any]) -> dict[str, Any]:
        """Merge referenced templates beneath explicit creation parameters."""
        device_template_id = str(body.get("deviceTemplateId") or "")
        vehicle_template_id = str(body.get("vehicleTemplateId") or "")
        explicit_config = body.get("config") if isinstance(body.get("config"), dict) else {
            key: value
            for key, value in body.items()
            if key not in {"deviceTemplateId", "vehicleTemplateId", "vehicle"}
        }
        explicit_vehicle = body.get("vehicle") if isinstance(body.get("vehicle"), dict) else {}
        config = dict(self.get("device", device_template_id)["data"]) if device_template_id else {}
        vehicle = dict(self.get("vehicle", vehicle_template_id)["data"]) if vehicle_template_id else {}
        config.update(explicit_config)
        vehicle.update(explicit_vehicle)
        return {"config": config, "vehicle": vehicle}
