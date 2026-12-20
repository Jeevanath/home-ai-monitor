"""Store original ThingSpeak feeds, scoped by channel and entry ID."""
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config.settings import DATABASE_URL, THINGSPEAK_CHANNEL_ID
from integrations.thingspeak import read_channel

LIMIT = 8000
STEP = timedelta(days=5)


def connect():
    if not DATABASE_URL.startswith("sqlite:///"):
        raise ValueError("The telemetry archive requires a SQLite DATABASE_URL")
    path = Path(DATABASE_URL.removeprefix("sqlite:///"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS feeds (
            channel TEXT, entry_id INTEGER, stamp INTEGER NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(channel, entry_id)
        );
        CREATE INDEX IF NOT EXISTS feed_time ON feeds(channel, stamp);
        CREATE TABLE IF NOT EXISTS sync_progress (
            channel TEXT PRIMARY KEY, through_stamp INTEGER NOT NULL
        );
    """)
    return db


def _batch(bounds):
    start, end = bounds
    fmt = "%Y-%m-%d %H:%M:%S"
    rows = read_channel(start=start.strftime(fmt), end=end.strftime(fmt),
                        results=LIMIT)["feeds"]
    if len(rows) < LIMIT:
        return rows
    if end - start <= timedelta(seconds=1):
        raise RuntimeError("ThingSpeak range exceeds the response limit")
    middle = start + timedelta(seconds=int((end - start).total_seconds()) // 2)
    return _batch((start, middle)) + _batch((middle, end))


def sync(db):
    channel = THINGSPEAK_CHANNEL_ID
    snapshot = read_channel(results=1)
    if not snapshot["feeds"]:
        return
    latest = snapshot["feeds"][-1]
    end = datetime.fromisoformat(latest["created_at"]).astimezone(timezone.utc)
    progress = db.execute("SELECT through_stamp FROM sync_progress WHERE channel=?",
                          (channel,)).fetchone()
    if progress:
        start = datetime.fromtimestamp(progress[0], timezone.utc) - timedelta(minutes=10)
    else:
        start = datetime.fromisoformat(snapshot["channel"]["created_at"]).astimezone(timezone.utc)
        start -= timedelta(seconds=1)
    windows = []
    while start < end:
        stop = min(start + STEP, end)
        windows.append((start, stop))
        start = stop

    def batches(pool):
        for offset in range(0, len(windows), 8):
            yield from pool.map(_batch, windows[offset:offset + 8])

    with ThreadPoolExecutor(max_workers=4) as pool:
        for (_, stop), rows in zip(windows, batches(pool)):
            if stop == end:
                rows.append(latest)
            with db:
                db.executemany(
                    "INSERT OR REPLACE INTO feeds VALUES (?, ?, ?, ?)",
                    ((channel, row["entry_id"], int(datetime.fromisoformat(row["created_at"]).timestamp()),
                      json.dumps(row)) for row in rows)
                )
                db.execute("""INSERT INTO sync_progress VALUES (?, ?)
                              ON CONFLICT(channel) DO UPDATE SET
                              through_stamp=max(through_stamp, excluded.through_stamp)""",
                           (channel, int(stop.timestamp())))
            if len(windows) > 1:
                print("Archived through", stop, flush=True)


def load_window(hours, now):
    with closing(connect()) as db:
        sync(db)
        cutoff = int((now - timedelta(hours=hours)).timestamp())
        rows = db.execute("""
            SELECT payload FROM feeds WHERE channel=? AND stamp >= coalesce(
                (SELECT max(stamp) FROM feeds WHERE channel=? AND stamp < ?), ?
            ) ORDER BY stamp, entry_id
        """, (THINGSPEAK_CHANNEL_ID, THINGSPEAK_CHANNEL_ID, cutoff, cutoff))
        return [json.loads(row[0]) for row in rows]
