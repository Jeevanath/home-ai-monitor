import asyncio
from contextlib import asynccontextmanager, closing
from datetime import datetime, time, timedelta
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ai.questions import answer
from analytics.dashboard import IST, report
from database.archive import connect, sync
from config.settings import (ADMIN_PASSWORD, ADMIN_USERNAME, TESTER_PASSWORD, TESTER_USERNAME,
                             TANK_API_URL, WIZ_RPI_URL, JELLYFIN_URL, JELLYFIN_API_KEY,
                             JELLYFIN_CONTAINER_NAME, MONITORED_STORAGE_PATHS)
import secrets
import requests
import json
import uuid
import shutil
import subprocess

status = {"state": "syncing", "last_sync": None}
model_lock = Lock()


def service_status():
    result = {"jellyfin": {"configured": bool(JELLYFIN_URL), "http": "not_configured", "container": "not_configured"}}
    if JELLYFIN_URL:
        try:
            headers = {"X-Emby-Token": JELLYFIN_API_KEY} if JELLYFIN_API_KEY else {}
            response = requests.get(JELLYFIN_URL.rstrip("/") + "/health", headers=headers, timeout=3)
            result["jellyfin"]["http"] = "healthy" if response.ok else f"http_{response.status_code}"
        except requests.RequestException:
            result["jellyfin"]["http"] = "unreachable"
    try:
        inspected = subprocess.run(["docker", "inspect", "--format", "{{.State.Status}}", JELLYFIN_CONTAINER_NAME],
                                   capture_output=True, text=True, timeout=3, check=False)
        result["jellyfin"]["container"] = inspected.stdout.strip() or "not_found"
    except (OSError, subprocess.TimeoutExpired):
        result["jellyfin"]["container"] = "unavailable"
    return result


def storage_status():
    items = []
    for path in MONITORED_STORAGE_PATHS:
        try:
            disk = shutil.disk_usage(path)
            items.append({"path": path, "mounted": True, "used_percent": round(disk.used * 100 / disk.total, 1),
                          "total_gb": round(disk.total / 1024**3, 1), "used_gb": round(disk.used / 1024**3, 1),
                          "free_gb": round(disk.free / 1024**3, 1)})
        except OSError:
            items.append({"path": path, "mounted": False})
    return items


def refresh():
    try:
        with closing(connect()) as db:
            sync(db)
        status.update(state="synced", last_sync=datetime.now(IST))
    except Exception as error:
        print("Archive sync failed:", type(error).__name__, flush=True)
        status.update(state="offline")


async def loop():
    while True:
        await asyncio.to_thread(refresh)
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()


basic_auth = HTTPBasic()


def app_login(credentials: HTTPBasicCredentials = Depends(basic_auth)):
    valid = ((secrets.compare_digest(credentials.username, ADMIN_USERNAME) and secrets.compare_digest(credentials.password, ADMIN_PASSWORD)) or
             (secrets.compare_digest(credentials.username, TESTER_USERNAME) and secrets.compare_digest(credentials.password, TESTER_PASSWORD)))
    if not valid:
        raise HTTPException(status_code=401, detail="Invalid login", headers={"WWW-Authenticate": "Basic"})
    return credentials.username


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
              dependencies=[Depends(app_login)])


@app.get("/api/me")
def current_user(user: str = Depends(app_login)):
    return {"username": user, "role": "admin" if secrets.compare_digest(user, ADMIN_USERNAME) else "tester"}


def admin_login(credentials: HTTPBasicCredentials = Depends(basic_auth)):
    if not (secrets.compare_digest(credentials.username, ADMIN_USERNAME) and
            secrets.compare_digest(credentials.password, ADMIN_PASSWORD)):
        raise HTTPException(status_code=403, detail="Administrator access required")
    return credentials.username


def lights_login(credentials: HTTPBasicCredentials = Depends(basic_auth)):
    return admin_login(credentials)


class ChatReport(BaseModel):
    created_at: str
    page: str = ""
    conversation: list[dict[str, str]] = Field(default_factory=list, max_length=50)


@app.post("/api/chat-reports")
def save_chat_report(report: ChatReport):
    folder = Path("data/chat_reports")
    folder.mkdir(parents=True, exist_ok=True)
    report_id = uuid.uuid4().hex[:12]
    (folder / f"{report_id}.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return {"id": report_id, "message": "Conversation report submitted."}


@app.get("/chat-reports")
def chat_reports_page(_user: str = Depends(lights_login)):
    reports = []
    folder = Path("data/chat_reports")
    if folder.exists():
        for path in sorted(folder.glob("*.json"), reverse=True):
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                reports.append({"id": path.stem, "created_at": item.get("created_at"),
                                "messages": len(item.get("conversation", []))})
            except (OSError, ValueError):
                continue
    return FileResponse(Path(__file__).with_name("reports.html"))


@app.get("/api/chat-reports")
def chat_reports(_user: str = Depends(lights_login)):
    folder = Path("data/chat_reports")
    result = []
    for path in sorted(folder.glob("*.json"), reverse=True) if folder.exists() else []:
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            result.append({"id": path.stem, "created_at": item.get("created_at"),
                          "messages": len(item.get("conversation", []))})
        except (OSError, ValueError):
            continue
    return {"reports": result}


@app.get("/api/chat-reports/export")
def export_reports(_user: str = Depends(admin_login)):
    from fastapi.responses import JSONResponse
    reports = []
    for path in sorted(Path("data/chat_reports").glob("*.json")):
        try:
            reports.append({"id": path.stem, "report": json.loads(path.read_text(encoding="utf-8"))})
        except (OSError, ValueError):
            raise HTTPException(500, "Could not read all reports. Export cancelled.")
    return JSONResponse({"reports": reports}, headers={"Content-Disposition": 'attachment; filename="conversation-reports.json"', "Cache-Control": "no-store"})


@app.delete("/api/chat-reports")
def delete_reports(_user: str = Depends(admin_login)):
    deleted = 0
    for path in Path("data/chat_reports").glob("*.json"):
        try:
            path.unlink()
            deleted += 1
        except OSError:
            raise HTTPException(500, f"Deleted {deleted} reports; failed to delete remaining reports.")
    return {"deleted": deleted}


@app.get("/api/chat-reports/{report_id}")
def chat_report(report_id: str, _user: str = Depends(lights_login)):
    path = Path("data/chat_reports") / f"{report_id}.json"
    if not path.is_file() or path.name != f"{report_id}.json":
        raise HTTPException(404, "Report not found")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(404, "Report not found")


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))

@app.get("/lights")
def lights_page(_user: str = Depends(lights_login)):
    return FileResponse(Path(__file__).with_name("lights.html"))

@app.get("/api/lights")
def lights(_user: str = Depends(lights_login)):
    if not WIZ_RPI_URL:
        raise HTTPException(503, "Set WIZ_RPI_URL in .env")
    try:
        response = requests.get(WIZ_RPI_URL.rstrip("/") + "/api/lights", timeout=5)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise HTTPException(502, f"WiZ bridge unavailable: {exc}")

class LightPilot(BaseModel):
    dimming: int | None = Field(default=None, ge=10, le=100)
    r: int | None = Field(default=None, ge=0, le=255)
    g: int | None = Field(default=None, ge=0, le=255)
    b: int | None = Field(default=None, ge=0, le=255)
    temp: int | None = Field(default=None, ge=2200, le=6500)


@app.post("/api/lights/{name}/{action}")
def light_action(name: str, action: str, pilot: LightPilot | None = None, _user: str = Depends(lights_login)):
    if action not in {"on", "off", "pilot"}:
        raise HTTPException(400, "Unsupported light action")
    if not WIZ_RPI_URL:
        raise HTTPException(503, "Set WIZ_RPI_URL in .env")
    try:
        response = requests.post(WIZ_RPI_URL.rstrip("/") + f"/api/lights/{name}/{action}", json=pilot.model_dump(exclude_none=True) if action == "pilot" and pilot else {}, timeout=5)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise HTTPException(502, f"WiZ bridge unavailable: {exc}")


@app.get("/tank")
def tank_page(_user: str = Depends(lights_login)):
    return FileResponse(Path(__file__).with_name("tank.html"))


@app.get("/api/tank")
def tank_status(_user: str = Depends(lights_login)):
    if not TANK_API_URL:
        return {"connected": False, "percentage": None, "pump": None, "message": "Tank hardware is not connected yet."}
    try:
        response = requests.get(TANK_API_URL.rstrip("/") + "/api/tank", timeout=5)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise HTTPException(502, f"Tank controller unavailable: {exc}")


@app.post("/api/tank/pump/{action}")
def tank_pump(action: str, _user: str = Depends(lights_login)):
    if action not in {"on", "off"}:
        raise HTTPException(400, "Unsupported pump action")
    if not TANK_API_URL:
        raise HTTPException(503, "Tank hardware is not connected yet")
    try:
        response = requests.post(TANK_API_URL.rstrip("/") + f"/api/tank/pump/{action}", timeout=5)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise HTTPException(502, f"Tank controller unavailable: {exc}")


@app.get("/history")
def history_page():
    return FileResponse(Path(__file__).with_name("powercuts.html"))


@app.get("/api/history")
def history_data(start: str, end: str):
    try:
        from analytics.dashboard import IST, report
        first = datetime.combine(datetime.fromisoformat(start).date(), time.min, IST)
        last = datetime.combine(datetime.fromisoformat(end).date(), time.min, IST) + timedelta(days=1)
        last = min(last, datetime.now(IST))
        if last <= first:
            raise ValueError
    except ValueError:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Choose a valid date range")
    return report(first, last, verified=True)


@app.get("/api/dashboard")
def dashboard(hours: Literal["24", "168", "720", "8760"] = "24"):
    now = datetime.now(IST)
    state = status.copy()
    result = report(now-timedelta(hours=int(hours)), now,
                    verified=state["state"] == "synced")
    try:
        frequency = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq").read_text().strip()
        result["cpu_frequency_mhz"] = round(int(frequency) / 1000, 0)
    except (FileNotFoundError, ValueError, PermissionError):
        result["cpu_frequency_mhz"] = None
    try:
        memory = {line.split(':', 1)[0]: int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines() if ':' in line}
        total = memory['MemTotal']
        available = memory['MemAvailable']
        result['ram_used_percent'] = round((total - available) * 100 / total, 1)
        result['ram_total_mb'] = round(total / 1024)
        result['ram_used_mb'] = round((total - available) / 1024)
    except (FileNotFoundError, KeyError, ValueError):
        result['ram_used_percent'] = result['ram_total_mb'] = result['ram_used_mb'] = None
    storage = storage_status()
    primary = storage[0] if storage else {}
    result['storage'] = storage
    result['disk_used_percent'] = primary.get('used_percent')
    result['disk_total_gb'] = primary.get('total_gb')
    result['disk_used_gb'] = primary.get('used_gb')
    result['services'] = service_status()
    return {**state, **result}


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=400)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=10)


@app.post("/api/ask")
def ask(body: Question):
    if not model_lock.acquire(blocking=False):
        return {"answer": "The model is busy. Try again shortly."}
    try:
        return {"answer": answer(body.question, status["state"] == "synced", body.history)}
    finally:
        model_lock.release()
