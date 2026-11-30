from __future__ import annotations

import csv
import io
import os
import tempfile

import aiosqlite
import pytest

from phishloom.core.export import build_campaign_export, rows_to_csv
from phishloom.core.tracking import create_token, record_event
from phishloom.db.migrations import run_migrations
from phishloom.db.models import ChannelCode, EventType


@pytest.fixture
async def db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    await run_migrations(conn)
    yield conn
    await conn.close()
    os.unlink(db_path)


@pytest.fixture
async def campaign_with_events(db):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()

    await db.execute(
        "INSERT INTO campaigns (id, name, scenario_type, pretext, status, config, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("c1", "Export Test", "credential_harvest", "dlp_notification", "monitoring", "{}", now),
    )
    await db.execute(
        "INSERT INTO targets (id, email, first_name, last_name, department) VALUES (?, ?, ?, ?, ?)",
        ("t1", "alice@co.com", "Alice", "Smith", "Finance"),
    )
    await db.execute(
        "INSERT INTO targets (id, email, first_name, last_name, department) VALUES (?, ?, ?, ?, ?)",
        ("t2", "bob@co.com", "Bob", "Jones", "IT"),
    )
    await db.execute("INSERT INTO campaign_targets VALUES (?, ?, ?)", ("c1", "t1", "engaged"))
    await db.execute("INSERT INTO campaign_targets VALUES (?, ?, ?)", ("c1", "t2", "pending"))
    await db.commit()

    # Alice: opened + clicked + submitted
    ep_tok = await create_token(db, "c1", "t1", ChannelCode.EMAIL_PIXEL)
    el_tok = await create_token(db, "c1", "t1", ChannelCode.EMAIL_LINK, "https://landing.com")
    await record_event(db, ep_tok, EventType.PIXEL_OPENED, source_ip="1.1.1.1")
    await record_event(db, el_tok, EventType.LINK_CLICKED, source_ip="1.1.1.1")

    from phishloom.core.tracking import record_submission
    await record_submission(db, el_tok, "alice@co.com", "Secret123", time_on_page=42, source_ip="1.1.1.1")

    # Bob: no events (not opened)
    return db


class TestExport:
    async def test_build_export_returns_all_targets(self, campaign_with_events):
        rows = await build_campaign_export(campaign_with_events, "c1")
        assert len(rows) == 2
        emails = {r["target_email"] for r in rows}
        assert "alice@co.com" in emails
        assert "bob@co.com" in emails

    async def test_alice_confirmed_open(self, campaign_with_events):
        rows = await build_campaign_export(campaign_with_events, "c1")
        alice = next(r for r in rows if r["target_email"] == "alice@co.com")
        assert alice["open_status"] == "confirmed_open"
        assert alice["captured_username"] == "alice@co.com"
        assert alice["captured_password"] == "Secret123"
        assert alice["time_on_page_sec"] == 42

    async def test_bob_unknown(self, campaign_with_events):
        rows = await build_campaign_export(campaign_with_events, "c1")
        bob = next(r for r in rows if r["target_email"] == "bob@co.com")
        assert bob["open_status"] == "unknown"
        assert bob["captured_password"] == ""

    async def test_rows_to_csv_valid(self, campaign_with_events):
        rows = await build_campaign_export(campaign_with_events, "c1")
        csv_str = rows_to_csv(rows)
        reader = csv.DictReader(io.StringIO(csv_str))
        parsed = list(reader)
        assert len(parsed) == 2
        assert "target_email" in parsed[0]
        assert "captured_password" in parsed[0]

    def test_rows_to_csv_empty(self):
        assert rows_to_csv([]) == ""
