"""Tests for email template resolution and variable wiring."""

from __future__ import annotations

import aiosqlite
import pytest

from phishloom.modules.credential_harvest import _render_email_html, load_template_html

BASE = "https://track.example"


def _render(pretext: str, *, custom_html: str | None = None, **config) -> str:
    return _render_email_html(
        pretext=pretext,
        base_url=BASE,
        el_token="camp-000001-EL-aaaaaaaa",
        ep_token="camp-000001-EP-bbbbbbbb",
        css_token="camp-000001-CSS-cccccccc",
        asset_token="camp-000001-ASSET-dddddddd",
        target={"email": "j.doe@acme.example", "first_name": "J", "last_name": "Doe",
                "department": "Finance", "position": "Analyst"},
        config=config,
        custom_html=custom_html,
    )


@pytest.mark.parametrize("pretext", ["mental_health_survey", "vpn_renewal", "dlp_notification"])
def test_bundled_template_is_used(pretext: str) -> None:
    html = _render(pretext)
    # The bare-bones fallback contains no styling and no <table> markup.
    assert "<table" in html.lower()
    assert "{{" not in html and "{%" not in html


@pytest.mark.parametrize("pretext", ["mental_health_survey", "vpn_renewal", "dlp_notification"])
def test_all_tracking_layers_embedded(pretext: str) -> None:
    html = _render(pretext)
    assert f"{BASE}/t/px/camp-000001-EP-bbbbbbbb" in html
    assert f"{BASE}/t/css/camp-000001-CSS-cccccccc" in html
    assert f"{BASE}/t/asset/camp-000001-ASSET-dddddddd/logo.png" in html
    assert f"{BASE}/t/camp-000001-EL-aaaaaaaa" in html


def test_tracking_link_alias_is_resolved() -> None:
    html = _render("mental_health_survey")
    assert 'href=""' not in html
    assert f'href="{BASE}/t/camp-000001-EL-aaaaaaaa"' in html


def test_config_overrides_defaults() -> None:
    html = _render("vpn_renewal", template_vars={"company_name": "Globex", "company_domain": "globex.test"})
    assert "Globex" in html
    assert "helpdesk@globex.test" in html


def test_unknown_pretext_falls_back_to_shell() -> None:
    html = _render("does_not_exist")
    assert f"{BASE}/t/camp-000001-EL-aaaaaaaa" in html
    assert f"{BASE}/t/px/camp-000001-EP-bbbbbbbb" in html


def test_custom_html_body_is_rendered() -> None:
    html = _render(
        "mental_health_survey",
        custom_html="<a href='{{ tracking_link }}'>Hi {{ first_name }}</a>",
    )
    assert f"href='{BASE}/t/camp-000001-EL-aaaaaaaa'" in html
    assert "Hi J" in html


def test_invalid_custom_html_falls_back_to_bundled() -> None:
    html = _render("vpn_renewal", custom_html="{% if %}")
    assert "<table" in html.lower()
    assert f"{BASE}/t/camp-000001-EL-aaaaaaaa" in html


async def test_load_template_html_reads_db_body(tmp_path) -> None:
    db = await aiosqlite.connect(str(tmp_path / "t.db"))
    await db.execute(
        "CREATE TABLE pretext_templates (id TEXT PRIMARY KEY, html_body TEXT NOT NULL)"
    )
    await db.execute(
        "INSERT INTO pretext_templates VALUES (?, ?)", ("tpl-1", "<b>Hello</b>")
    )
    await db.commit()
    assert await load_template_html(db, "tpl-1") == "<b>Hello</b>"
    assert await load_template_html(db, "missing") is None
    await db.close()
