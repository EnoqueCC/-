from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .simulator_manager import SimulatorManager
from .template_import import build_import_template, parse_import_file
from .template_store import TemplateStore


BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
STATIC_DIR = PROJECT_DIR / "frontend"
DATA_DIR = PROJECT_DIR / "data"


class EventHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self.clients.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self.clients.discard(websocket)

    async def broadcast(self, event: dict[str, Any]) -> None:
        async with self._lock:
            clients = list(self.clients)
        dead: list[WebSocket] = []
        for client in clients:
            try:
                await client.send_json(event)
            except Exception:
                dead.append(client)
        if dead:
            async with self._lock:
                for client in dead:
                    self.clients.discard(client)


hub = EventHub()
manager = SimulatorManager(emit=hub.broadcast)
templates = TemplateStore(DATA_DIR / "templates.json")


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await manager.shutdown()


app = FastAPI(title="Python OCPP 1.6 Fleet Simulator", version="3.4.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
    )


@app.get("/templates", include_in_schema=False)
async def templates_page() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "templates.html",
        headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
    )


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/state")
@app.get("/api/devices")
async def devices() -> dict[str, Any]:
    return manager.overview()


@app.post("/api/devices")
async def create_device(body: dict[str, Any]) -> dict[str, Any]:
    try:
        simulator = manager.create_device(templates.resolve(body))
        state = simulator.snapshot()
        await hub.broadcast({"type": "device_added", "deviceId": state["deviceId"], "data": state})
        return state
    except (ValueError, TypeError) as exc:
        raise bad_request(exc) from exc


@app.post("/api/devices/generate")
async def generate_devices(body: dict[str, Any]) -> dict[str, Any]:
    try:
        resolved = templates.resolve(body)
        created = manager.generate({**body, **resolved})
        await hub.broadcast({"type": "devices_added", "data": created})
        return {"created": created, "count": len(created)}
    except (ValueError, TypeError) as exc:
        raise bad_request(exc) from exc


@app.get("/api/templates")
async def list_templates() -> dict[str, Any]:
    return templates.overview()


@app.get("/api/templates/import/template")
async def download_template_import_file() -> Response:
    return Response(
        content=build_import_template(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=template-batch-import.xlsx"},
    )


@app.post("/api/templates/import/preview")
async def preview_template_import(request: Request, filename: str = "") -> dict[str, Any]:
    try:
        rows = parse_import_file(await request.body(), filename)
        return templates.preview_import(rows)
    except (ValueError, TypeError) as exc:
        raise bad_request(exc) from exc


@app.post("/api/templates/import")
async def import_templates(body: dict[str, Any]) -> dict[str, Any]:
    try:
        result = templates.import_many(body.get("items"))
        if result["succeeded"]:
            await hub.broadcast({"type": "templates_changed", "data": templates.overview()})
        return result
    except (ValueError, TypeError) as exc:
        raise bad_request(exc) from exc


@app.post("/api/templates/batch/actions")
async def batch_templates(body: dict[str, Any]) -> dict[str, Any]:
    try:
        result = templates.batch(body)
        await hub.broadcast({"type": "templates_changed", "data": templates.overview()})
        return result
    except (ValueError, TypeError) as exc:
        raise bad_request(exc) from exc


@app.post("/api/templates/{kind}")
async def create_template(kind: str, body: dict[str, Any]) -> dict[str, Any]:
    try:
        item = templates.create(kind, body)
        await hub.broadcast({"type": "templates_changed", "data": templates.overview()})
        return item
    except (ValueError, TypeError) as exc:
        raise bad_request(exc) from exc


@app.put("/api/templates/{kind}/{template_id}")
async def update_template(kind: str, template_id: str, body: dict[str, Any]) -> dict[str, Any]:
    try:
        item = templates.update(kind, template_id, body)
        await hub.broadcast({"type": "templates_changed", "data": templates.overview()})
        return item
    except (ValueError, TypeError) as exc:
        raise bad_request(exc) from exc


@app.delete("/api/templates/{kind}/{template_id}")
async def delete_template(kind: str, template_id: str) -> dict[str, bool]:
    try:
        templates.delete(kind, template_id)
        await hub.broadcast({"type": "templates_changed", "data": templates.overview()})
        return {"ok": True}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/devices/{device_id}")
async def get_device(device_id: str) -> dict[str, Any]:
    try:
        return manager.get(device_id).snapshot()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.patch("/api/devices/{device_id}")
async def update_device(device_id: str, body: dict[str, Any]) -> dict[str, Any]:
    try:
        return await manager.update_device(device_id, body)
    except (ValueError, RuntimeError, TypeError) as exc:
        raise bad_request(exc) from exc


@app.delete("/api/devices/{device_id}")
async def delete_device(device_id: str) -> dict[str, bool]:
    try:
        await manager.remove_device(device_id)
        return {"ok": True}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/devices/{device_id}/logs")
async def device_logs(device_id: str) -> list[dict[str, Any]]:
    try:
        return manager.get(device_id).logs()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/devices/{device_id}/command")
async def device_command(device_id: str, body: dict[str, Any]) -> dict[str, Any]:
    name = str(body.get("command") or "")
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
    try:
        connector_id = int(body.get("connectorId") or payload.pop("connectorId", 1))
        result = await manager.command(device_id, name, payload, connector_id)
        return {"ok": True, "result": result, "state": manager.get(device_id).snapshot()}
    except (ValueError, RuntimeError, TypeError) as exc:
        simulator = manager.find(device_id)
        if simulator is not None:
            await simulator.log_system(str(exc), error=True)
        raise bad_request(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/batch/command")
async def batch_command(body: dict[str, Any]) -> dict[str, Any]:
    try:
        return await manager.batch_command(body)
    except (ValueError, RuntimeError, TypeError) as exc:
        raise bad_request(exc) from exc


# Compatibility endpoint for scripts built against the former single-device API.
@app.post("/api/command")
async def legacy_command(body: dict[str, Any]) -> dict[str, Any]:
    device_id = str(body.get("deviceId") or manager.first_device_id())
    return await device_command(device_id, body)


@app.websocket("/ws/ui")
async def ui_events(websocket: WebSocket) -> None:
    await hub.connect(websocket)
    try:
        await websocket.send_json({"type": "init", "data": manager.overview()})
        while True:
            if await websocket.receive_text() == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect(websocket)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765)
