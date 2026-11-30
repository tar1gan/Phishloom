from __future__ import annotations

import pytest
import aiosqlite
import os
import tempfile

from phishloom.core.tracking import generate_token, create_token, resolve_token, record_event
from phishloom.core.inference import compute_open_status
from phishloom.db.migrations import run_migrations
from phishloom.db.models import ChannelCode, EventType, OpenStatus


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
async def seeded_db(db):
    """DB with a campaign and target pre-seeded."""
    from datetime import datetime, timezone
    import json
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT INTO campaigns (id, name, scenario_type, pretext, status, config, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("camp-1", "Test Campaign", "credential_harvest", "mental_health_survey", "active", "{}", now),
    )
    await db.execute(
        "INSERT INTO targets (id, email, first_name) VALUES (?, ?, ?)",
        ("target-1", "test@company.com", "Test"),
    )
    await db.execute(
        "INSERT INTO campaign_targets (campaign_id, target_id) VALUES (?, ?)",
        ("camp-1", "target-1"),
    )
    await db.commit()
    return db


class TestTokenGeneration:
    def test_token_format(self):
        token = generate_token("campaign-uuid-1234", "target-uuid-5678", ChannelCode.EMAIL_LINK)
        parts = token.split("-")
        assert len(parts) == 4
        assert parts[2] == "EL"
        assert len(parts[3]) == 8

    def test_unique_tokens(self):
        tokens = {generate_token("camp", "tgt", ChannelCode.EMAIL_PIXEL) for _ in range(100)}
        assert len(tokens) == 100

    def test_channel_codes(self):
        for channel in ChannelCode:
            token = generate_token("c", "t", channel)
            assert channel.value in token


class TestTokenDB:
    async def test_create_and_resolve(self, seeded_db):
        token = await create_token(seeded_db, "camp-1", "target-1", ChannelCode.EMAIL_LINK, "https://example.com")
        resolved = await resolve_token(seeded_db, token)
        assert resolved is not None
        assert resolved["campaign_id"] == "camp-1"
        assert resolved["target_id"] == "target-1"
        assert resolved["payload_url"] == "https://example.com"

    async def test_resolve_unknown_token(self, seeded_db):
        result = await resolve_token(seeded_db, "nonexistent-token")
        assert result is None


class TestEventRecording:
    async def test_record_event(self, seeded_db):
        token = await create_token(seeded_db, "camp-1", "target-1", ChannelCode.EMAIL_PIXEL)
        event_id = await record_event(
            seeded_db, token, EventType.PIXEL_OPENED,
            source_ip="1.2.3.4", user_agent="Mozilla/5.0"
        )
        assert event_id is not None

        async with seeded_db.execute(
            "SELECT * FROM events WHERE id = ?", (event_id,)
        ) as cur:
            row = await cur.fetchone()
        assert row is not None
        assert row["event_type"] == "pixel_opened"
        assert row["source_ip"] == "1.2.3.4"

    async def test_unknown_token_raises(self, seeded_db):
        with pytest.raises(ValueError):
            await record_event(seeded_db, "bad-token", EventType.LINK_CLICKED)


class TestInferenceEngine:
    def test_confirmed_open_from_pixel(self):
        events = [{"event_type": "pixel_opened"}]
        assert compute_open_status(events) == OpenStatus.CONFIRMED_OPEN

    def test_confirmed_open_from_css(self):
        events = [{"event_type": "css_opened"}]
        assert compute_open_status(events) == OpenStatus.CONFIRMED_OPEN

    def test_confirmed_open_from_asset(self):
        events = [{"event_type": "asset_loaded"}]
        assert compute_open_status(events) == OpenStatus.CONFIRMED_OPEN

    def test_untracked_open_clicked_no_pixel(self):
        events = [{"event_type": "link_clicked"}]
        assert compute_open_status(events) == OpenStatus.UNTRACKED_OPEN

    def test_untracked_open_submitted_no_pixel(self):
        events = [{"event_type": "cred_submitted"}]
        assert compute_open_status(events) == OpenStatus.UNTRACKED_OPEN

    def test_unknown_when_no_events(self):
        assert compute_open_status([]) == OpenStatus.UNKNOWN

    def test_confirmed_takes_priority_over_action(self):
        events = [
            {"event_type": "link_clicked"},
            {"event_type": "pixel_opened"},
        ]
        assert compute_open_status(events) == OpenStatus.CONFIRMED_OPEN
