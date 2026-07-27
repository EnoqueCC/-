import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from websockets.asyncio.server import serve

from backend.ocpp_simulator import OcppSimulator, SimulatorConfig
from backend.simulator_manager import SimulatorManager
from backend.template_import import HEADERS, _build_xlsx, parse_import_file
from backend.template_store import TemplateStore


class ConfigTests(unittest.TestCase):
    def test_url_appends_encoded_charge_point_id(self):
        config = SimulatorConfig(server_url="ws://localhost/ocpp/", charge_point_id="CP 001")
        self.assertEqual(config.websocket_url(), "ws://localhost/ocpp/CP%20001")

    def test_target_soc_must_exceed_initial_soc(self):
        config = SimulatorConfig(initial_soc=80, target_soc=80)
        with self.assertRaisesRegex(ValueError, "目标 SOC"):
            config.validate()


class SimulatorIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []

        async def handler(websocket):
            async for raw in websocket:
                frame = json.loads(raw)
                if frame[0] != 2:
                    continue
                _, message_id, action, payload = frame
                self.calls.append((action, payload))
                responses = {
                    "BootNotification": {"status": "Accepted", "currentTime": "2026-01-01T00:00:00Z", "interval": 30},
                    "Authorize": {"idTagInfo": {"status": "Accepted"}},
                    "StartTransaction": {"transactionId": 0, "idTagInfo": {"status": "Accepted"}},
                    "Heartbeat": {"currentTime": "2026-01-01T00:00:00Z"},
                }
                await websocket.send(json.dumps([3, message_id, responses.get(action, {})]))

        self.server_context = serve(handler, "127.0.0.1", 0, subprotocols=["ocpp1.6"])
        self.server = await self.server_context.__aenter__()
        self.port = self.server.sockets[0].getsockname()[1]
        self.events = []

        async def emit(event):
            self.events.append(event)

        self.simulator = OcppSimulator(emit=emit)
        await self.simulator.connect({
            "serverUrl": f"ws://127.0.0.1:{self.port}/ocpp",
            "chargePointId": "PY_TEST",
            "appendId": True,
            "autoReconnect": False,
            "connectorCount": 2,
            "simultaneousSessions": 2,
        })
        await self._wait_until(lambda: self.simulator.connected)
        await self._wait_until(lambda: any(action == "BootNotification" for action, _ in self.calls))
        await self._wait_until(lambda: self.simulator.connector_status == "Preparing")

    async def asyncTearDown(self):
        await self.simulator.shutdown()
        await self.server_context.__aexit__(None, None, None)

    async def _wait_until(self, predicate, timeout=2):
        async with asyncio.timeout(timeout):
            while not predicate():
                await asyncio.sleep(0.01)

    async def test_boot_and_heartbeat(self):
        self.assertEqual(self.calls[0][0], "BootNotification")
        self.assertEqual(self.simulator.connector_status, "Preparing")
        self.assertTrue(await self.simulator.boot())
        response = await self.simulator.heartbeat()
        self.assertIn("currentTime", response)
        actions = [action for action, _ in self.calls]
        self.assertIn("BootNotification", actions)
        self.assertIn("StatusNotification", actions)
        self.assertIn("Heartbeat", actions)

    async def test_transaction_id_zero_is_supported(self):
        self.assertTrue(await self.simulator.boot())
        self.assertTrue(await self.simulator.authorize("TEST123"))
        self.assertTrue(await self.simulator.start_transaction("TEST123"))
        self.assertEqual(self.simulator.transaction_id, 0)
        self.assertTrue(await self.simulator.stop_transaction())
        self.assertIsNone(self.simulator.transaction_id)
        self.assertEqual(self.simulator.connector_status, "Preparing")

    async def test_second_connector_uses_its_id_in_transaction_and_meter_calls(self):
        self.assertTrue(await self.simulator.authorize("SECOND", 2))
        self.assertTrue(await self.simulator.start_transaction("SECOND", 2))
        await self.simulator.send_meter_values(2)
        start = next(payload for action, payload in self.calls if action == "StartTransaction")
        meter = next(payload for action, payload in self.calls if action == "MeterValues")
        self.assertEqual(start["connectorId"], 2)
        self.assertEqual(meter["connectorId"], 2)
        self.assertEqual(meter["transactionId"], 0)


class FleetTests(unittest.IsolatedAsyncioTestCase):
    async def test_vehicle_limits_actual_output(self):
        simulator = OcppSimulator(config={
            "chargePointId": "POWER_TEST",
            "powerKw": 800,
            "maxCurrentA": 1000,
            "voltage": 800,
            "vehicle": {"maxPowerKw": 500, "maxCurrentA": 400, "minVoltageV": 600, "maxVoltageV": 900},
        })
        power, voltage, current = simulator.electrical_output()
        self.assertAlmostEqual(power, 262.4)
        self.assertAlmostEqual(voltage, 656)
        self.assertEqual(current, 400)

    async def test_station_negotiates_down_to_vehicle_max_voltage(self):
        simulator = OcppSimulator(config={
            "chargePointId": "VOLTAGE_TEST",
            "powerKw": 120,
            "maxCurrentA": 250,
            "voltage": 1000,
            "phaseCount": 3,
            "vehicle": {"maxPowerKw": 180, "maxCurrentA": 500, "minVoltageV": 200, "maxVoltageV": 800},
        })
        power, voltage, current = simulator.electrical_output()
        self.assertEqual(power, 120)
        self.assertEqual(voltage, 656)
        self.assertAlmostEqual(current, 120000 / (656 * 3))

    async def test_multi_connector_power_distribution_and_port_compatibility(self):
        simulator = OcppSimulator(config={
            "chargePointId": "DUAL_TEST",
            "powerKw": 360,
            "maxCurrentA": 1000,
            "voltage": 800,
            "connectorCount": 2,
            "powerDistribution": "equal",
            "connectorStandard": "CCS2",
            "vehicle": {"maxPowerKw": 300, "connectorStandard": "CCS2"},
        })
        power, _, _ = simulator.electrical_output()
        self.assertEqual(power, 180)
        snapshot = simulator.snapshot()
        self.assertEqual(len(snapshot["connectors"]), 2)
        self.assertTrue(snapshot["connectors"][0]["operational"])
        self.assertTrue(snapshot["connectors"][1]["operational"])
        await simulator.configure_vehicle({"connectorStandard": "GB/T DC"})
        self.assertEqual(simulator.electrical_output()[0], 0)

    async def test_dc_voltage_rises_and_cv_power_tapers(self):
        simulator = OcppSimulator(config={
            "chargePointId": "CURVE_TEST", "powerKw": 800, "maxCurrentA": 400, "voltage": 800,
            "vehicle": {"maxPowerKw": 800, "maxCurrentA": 400, "maxVoltageV": 800},
        })
        connector = simulator.connectors[0]
        connector.soc = 10
        low_power, low_voltage, low_current = connector.electrical_output(800)
        connector.soc = 50
        mid_power, mid_voltage, _ = connector.electrical_output(800)
        connector.soc = 95
        high_power, high_voltage, _ = connector.electrical_output(800)
        self.assertLess(low_voltage, mid_voltage)
        self.assertLess(mid_voltage, high_voltage)
        self.assertLessEqual(high_voltage, 800)
        self.assertAlmostEqual(low_current, 400)
        self.assertLess(high_power, mid_power)

    async def test_dynamic_water_filling_and_fixed_connector_caps(self):
        simulator = OcppSimulator(config={
            "chargePointId": "ALLOCATE_TEST", "connectorCount": 2, "simultaneousSessions": 2,
            "powerKw": 300, "powerDistribution": "dynamic", "maxCurrentA": 1000, "voltage": 800,
            "vehicle": {"maxPowerKw": 300},
        })
        first, second = simulator.connectors
        first.status = second.status = "Charging"
        both = simulator._allocate_power()
        self.assertAlmostEqual(both[first], 150)
        self.assertAlmostEqual(both[second], 150)
        second.status = "Available"
        solo = simulator._allocate_power()
        self.assertGreater(solo[first], both[first])
        simulator.config.power_distribution = "equal"
        fixed = simulator._allocate_power()
        self.assertEqual(fixed[first], 150)

    async def test_connectors_hold_independent_transactions_and_queue(self):
        simulator = OcppSimulator(config={
            "chargePointId": "TRANSACTION_TEST", "connectorCount": 2, "simultaneousSessions": 1,
        })

        async def fake_call(action, payload):
            if action == "Authorize":
                return {"idTagInfo": {"status": "Accepted"}}
            if action == "StartTransaction":
                return {"transactionId": payload["connectorId"] * 10, "idTagInfo": {"status": "Accepted"}}
            return {}

        simulator.call = fake_call
        self.assertTrue(await simulator.authorize("FIRST", 1))
        self.assertTrue(await simulator.start_transaction("FIRST", 1))
        self.assertTrue(await simulator.authorize("SECOND", 2))
        self.assertTrue(await simulator.start_transaction("SECOND", 2))
        self.assertEqual([connector.transaction_id for connector in simulator.connectors], [10, 20])
        self.assertEqual(simulator.connectors[0].status, "Charging")
        self.assertEqual(simulator.connectors[1].status, "SuspendedEVSE")
        self.assertTrue(all(item["operational"] for item in simulator.snapshot()["connectors"]))
        simulator.connectors[0].transaction_id = None
        simulator.connectors[0].status = "Preparing"
        await simulator._promote_queued()
        self.assertEqual(simulator.connectors[1].status, "Charging")
        await simulator.shutdown()

    async def test_new_device_and_vehicle_fields_are_saved(self):
        manager = SimulatorManager()
        state = await manager.update_device("teste0617001", {
            "config": {"deviceForm": "split", "connectorCount": 3, "connectorStandard": "GB/T DC", "powerDistribution": "equal", "moduleCount": 18, "simultaneousSessions": 2},
            "vehicle": {"connectorStandard": "GB/T DC", "onboardChargerKw": 44},
        })
        self.assertEqual(state["config"]["device_form"], "split")
        self.assertEqual(state["config"]["connector_count"], 3)
        self.assertEqual(state["config"]["module_count"], 18)
        self.assertEqual(state["vehicle"]["connector_standard"], "GB/T DC")
        self.assertEqual(state["vehicle"]["onboard_charger_kw"], 44)
        await manager.command("teste0617001", "configure_vehicle", {"name": "二号枪车辆", "maxCurrentA": 180}, 2)
        self.assertEqual(manager.get("teste0617001").connectors[1].vehicle.name, "二号枪车辆")
        self.assertEqual(manager.get("teste0617001").connectors[0].vehicle.max_current_a, 1000)
        await manager.shutdown()

    async def test_manager_generates_unique_devices_and_batches_configuration(self):
        manager = SimulatorManager()
        created = manager.generate({"prefix": "FLEET-", "start": 7, "count": 3, "width": 3})
        self.assertEqual([item["deviceId"] for item in created], ["FLEET-007", "FLEET-008", "FLEET-009"])
        result = await manager.batch_command({
            "deviceIds": ["FLEET-007", "FLEET-008"],
            "command": "configure_vehicle",
            "payload": {"name": "测试车辆", "maxCurrentA": 250},
        })
        self.assertEqual(result["succeeded"], 2)
        self.assertEqual(manager.get("FLEET-007").vehicle.max_current_a, 250)
        deleted = await manager.batch_command({"deviceIds": ["FLEET-007", "FLEET-008"], "command": "delete"})
        self.assertEqual(deleted["succeeded"], 2)
        self.assertIsNone(manager.find("FLEET-007"))
        self.assertIsNone(manager.find("FLEET-008"))
        await manager.shutdown()


class TemplateStoreTests(unittest.TestCase):
    def test_excel_import_previews_valid_and_invalid_rows_then_creates_valid_templates(self):
        def excel_row(**values):
            mapping = {
                "模板类型*": "kind", "模板名称*": "name", "类别": "category", "分组": "group",
                "充电口标准": "connector", "设备最大功率(kW)": "device_power", "电池容量(kWh)": "battery",
            }
            return [values.get(mapping.get(header, ""), "") for header in HEADERS]

        content = _build_xlsx([("模板批量导入", [
            HEADERS,
            excel_row(kind="设备", name="园区 480kW", category="直流充电设备", group="园区", connector="CCS2", device_power=480),
            excel_row(kind="车辆", name="物流车 120kWh", category="商用车", group="车队", connector="GB/T DC", battery=120),
            excel_row(kind="unknown", name="错误类型"),
        ])])
        rows = parse_import_file(content, "templates.xlsx")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["payload"]["data"]["powerKw"], 480)
        self.assertEqual(rows[1]["payload"]["data"]["batteryCapacityKwh"], 120)

        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory) / "templates.json")
            preview = store.preview_import(rows)
            self.assertEqual(preview["valid"], 2)
            self.assertEqual(preview["invalid"], 1)
            imported = store.import_many([item["payload"] for item in preview["rows"] if item["ok"]])
            self.assertEqual(imported["succeeded"], 2)
            self.assertEqual(store.get("device", imported["results"][0]["id"])["data"]["power_kw"], 480)

    def test_csv_import_reports_duplicate_names_before_creation(self):
        content = "模板类型,模板名称,类别,分组\ndevice,重复模板,测试,一组\ndevice,重复模板,测试,二组\n".encode("utf-8")
        rows = parse_import_file(content, "templates.csv")
        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory) / "templates.json")
            preview = store.preview_import(rows)
            self.assertEqual(preview["valid"], 1)
            self.assertEqual(preview["invalid"], 1)
            self.assertIn("已存在", preview["rows"][1]["error"])

    def test_templates_persist_and_merge_with_explicit_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "templates.json"
            store = TemplateStore(path)
            device = store.create("device", {"name": "园区快充", "data": {"powerKw": 360, "voltage": 750}})
            vehicle = store.create("vehicle", {"name": "测试巴士", "data": {"name": "测试巴士", "maxCurrentA": 300}})

            reloaded = TemplateStore(path)
            resolved = reloaded.resolve({
                "deviceTemplateId": device["id"],
                "vehicleTemplateId": vehicle["id"],
                "chargePointId": "CP-TEMPLATE",
                "powerKw": 400,
            })

            self.assertEqual(resolved["config"]["chargePointId"], "CP-TEMPLATE")
            self.assertEqual(resolved["config"]["powerKw"], 400)
            self.assertEqual(resolved["config"]["voltage"], 750)
            self.assertEqual(resolved["config"]["connector_count"], 1)
            self.assertEqual(resolved["config"]["connector_standard"], "CCS2")
            self.assertEqual(resolved["vehicle"]["name"], "测试巴士")
            self.assertEqual(resolved["vehicle"]["max_current_a"], 300)
            self.assertEqual(resolved["vehicle"]["connector_standard"], "CCS2")

    def test_template_names_are_unique_per_kind(self):
        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory) / "templates.json")
            store.create("device", {"name": "自定义桩", "data": {}})
            with self.assertRaisesRegex(ValueError, "已存在"):
                store.create("device", {"name": "自定义桩", "data": {}})

    def test_template_categories_groups_and_batch_management(self):
        with tempfile.TemporaryDirectory() as directory:
            store = TemplateStore(Path(directory) / "templates.json")
            first = store.create("device", {"name": "园区双枪", "category": "直流设备", "group": "园区", "data": {"connectorCount": 2}})
            second = store.create("vehicle", {"name": "物流车", "category": "商用车", "group": "车队", "data": {"name": "物流车"}})
            overview = store.overview()
            self.assertIn("直流设备", overview["categories"])
            self.assertIn("车队", overview["groups"])

            organized = store.batch({
                "action": "organize",
                "items": [{"kind": "device", "id": first["id"]}, {"kind": "vehicle", "id": second["id"]}],
                "group": "巴西测试组",
            })
            self.assertEqual(organized["succeeded"], 2)
            self.assertEqual(store.get("device", first["id"])["group"], "巴西测试组")
            self.assertEqual(store.get("vehicle", second["id"])["group"], "巴西测试组")

            deleted = store.batch({"action": "delete", "items": [{"kind": "device", "id": first["id"]}]})
            self.assertEqual(deleted["succeeded"], 1)
            with self.assertRaisesRegex(ValueError, "不存在"):
                store.get("device", first["id"])


if __name__ == "__main__":
    unittest.main()
