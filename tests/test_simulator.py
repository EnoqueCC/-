import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from websockets.asyncio.server import serve

from backend.ocpp_simulator import OcppSimulator, SimulatorConfig
from backend.simulator_manager import SimulatorManager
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
        self.assertEqual(power, 320)
        self.assertEqual(voltage, 800)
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
        self.assertEqual(voltage, 800)
        self.assertEqual(current, 50)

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
        self.assertFalse(snapshot["connectors"][1]["operational"])
        await simulator.configure_vehicle({"connectorStandard": "GB/T DC"})
        self.assertEqual(simulator.electrical_output()[0], 0)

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


if __name__ == "__main__":
    unittest.main()
