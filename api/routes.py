import asyncio
from contextlib import asynccontextmanager, closing
from datetime import datetime, time, timedelta
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ai.questions import answer
from analytics.dashboard import IST, report
from database.archive import connect, sync

status = {"state": "syncing", "last_sync": None}
model_lock = Lock()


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


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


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
    return {**state, **report(now-timedelta(hours=int(hours)), now,
                               verified=state["state"] == "synced")}


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=400)


@app.post("/api/ask")
def ask(body: Question):
    if not model_lock.acquire(blocking=False):
        return {"answer": "The model is busy. Try again shortly."}
    try:
        return {"answer": answer(body.question, status["state"] == "synced")}
    finally:
        model_lock.release()
