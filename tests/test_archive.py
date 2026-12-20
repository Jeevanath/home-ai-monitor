from contextlib import closing

import pytest

from database import archive
from ai.assistant import analyse_system
from analytics.history import summarize_history
from integrations.telemetry_parser import parse_telemetry
from datetime import datetime, timezone


def test_resume_and_repeat(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(archive, "THINGSPEAK_CHANNEL_ID", "test")
    first = {"entry_id": 1, "created_at": "2026-01-01T00:00:00Z"}
    last = {"entry_id": 2, "created_at": "2026-01-07T00:00:00Z"}
    snapshot = {"channel": {"created_at": first["created_at"]}, "feeds": [last]}
    monkeypatch.setattr(archive, "read_channel", lambda **kwargs: snapshot)
    def fail_second(bounds):
        if bounds[0].day == 5:
            raise RuntimeError("offline")
        return [first]
    monkeypatch.setattr(archive, "_batch", fail_second)
    with closing(archive.connect()) as db:
        with pytest.raises(RuntimeError):
            archive.sync(db)
        assert db.execute("SELECT count(*) FROM feeds").fetchone() == (1,)
        starts = []
        def resume(bounds):
            starts.append(bounds[0])
            return [last]
        monkeypatch.setattr(archive, "_batch", resume)
        archive.sync(db)
        archive.sync(db)
        assert [t.day for t in starts] == [5, 6]
        assert db.execute("SELECT count(*) FROM feeds").fetchone() == (2,)


def test_prompt_includes_history(monkeypatch):
    feed = {"created_at": "2026-01-01T00:00:00Z", "field1": "45"}
    history = summarize_history([feed], 24, datetime(2026, 1, 1, 1, tzinfo=timezone.utc))
    def reply(prompt, schema):
        assert "Detected telemetry gaps: 1" in prompt
        assert "Outside vs CPU" in prompt
        assert "Upload interruption ongoing: True" in prompt
        return '{"recommendation":"check_uploads"}'
    monkeypatch.setattr("ai.assistant.ask_qwen", reply)
    result = analyse_system(parse_telemetry(feed), history)
    assert "restart logs" in result["ai_report"]
    assert result["fan"]["status"] == "UNKNOWN"


def test_parser_reads_diagnostic_fields():
    feed = {"created_at": "2026-01-01T00:00:00Z", "field1": "45",
            "field7": "0.42", "field8": "86400"}
    parsed = parse_telemetry(feed)
    assert parsed["cpu_load"] == 0.42
    assert parsed["uptime_seconds"] == 86400
