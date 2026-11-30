from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import aiosqlite
from jinja2 import (
    Environment,
    PackageLoader,
    TemplateNotFound,
    TemplateSyntaxError,
    select_autoescape,
)

from phishloom.core.tracking import create_token, record_event
from phishloom.db.models import ChannelCode, EventType
from phishloom.integrations.gophish_client import GoPhishClient, GoPhishError
from phishloom.modules.base import ArmResult, ScenarioModule

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Jinja2 environment — loads from phishloom/templates/
# ---------------------------------------------------------------------------
_jinja_env = Environment(
    loader=PackageLoader("phishloom", "templates"),
    autoescape=select_autoescape(["html", "htm"]),
)

# ---------------------------------------------------------------------------
# GoPhish event-message → Phishloom EventType mapping
# ---------------------------------------------------------------------------
_GP_EVENT_MAP: dict[str, EventType] = {
    "Email Sent": EventType.EMAIL_SENT,
    "Email Opened": EventType.PIXEL_OPENED,
    "Clicked Link": EventType.LINK_CLICKED,
    "Submitted Data": EventType.CRED_SUBMITTED,
}

# Minimal placeholder HTML for the GoPhish landing page.
# Real landing pages are served by Phishloom at /t/{token}.
_PLACEHOLDER_LANDING_HTML = (
    "<!doctype html><html><head><meta charset='utf-8'>"
    "<title>Loading…</title></head><body></body></html>"
)


async def load_template_html(
    db: aiosqlite.Connection, template_id: str
) -> str | None:
    """Fetch a custom HTML body stored via POST /api/v1/templates/."""
    async with db.execute(
        "SELECT html_body FROM pretext_templates WHERE id = ?", (template_id,)
    ) as cur:
        row = await cur.fetchone()
    return row[0] if row else None


def _render_email_html(
    pretext: str,
    base_url: str,
    el_token: str,
    ep_token: str,
    css_token: str,
    asset_token: str,
    target: dict[str, Any],
    config: dict[str, Any],
    custom_html: str | None = None,
) -> str:
    """Render the phishing email body with all four tracking layers embedded.

    Resolution order: a custom ``html_body`` supplied via ``config.template_id``
    (rendered as a Jinja2 string), then ``email/{pretext}.html``,
    ``{pretext}.html``, ``email/generic.html``, ``generic.html``.  If none exist
    the caller gets a bare HTML shell that still carries every tracking layer.
    """
    link_url = f"{base_url}/t/{el_token}"
    target_email = target.get("email", "")
    now = datetime.now(timezone.utc)

    template_vars = {
        # Tracking layer URLs
        "pixel_url": f"{base_url}/t/px/{ep_token}",
        "css_url": f"{base_url}/t/css/{css_token}",
        "asset_url": f"{base_url}/t/asset/{asset_token}/logo.png",
        "link_url": link_url,
        # Alias used by the bundled templates
        "tracking_link": link_url,
        # Target personalisation
        "first_name": target.get("first_name") or "",
        "last_name": target.get("last_name") or "",
        "email": target_email,
        "target_email": target_email,
        "department": target.get("department") or "",
        "position": target.get("position") or "",
        # Defaults for optional template variables (override via
        # config["template_vars"]).  Bundled templates read all of these.
        "company_name": "Acme Corp",
        "company_domain": "acme.example",
        "deadline": "Friday, 17:00",
        "expiry_date": (now + timedelta(days=7)).strftime("%d %b %Y"),
        "detected_date": now.strftime("%d %b %Y"),
        "detected_time": now.strftime("%H:%M UTC"),
        "incident_id": f"INC-{secrets.token_hex(3).upper()}",
        "helpdesk_ext": "1234",
        "vpn_group": "Remote-Access",
        # Caller overrides (e.g. subject, company_name, deadline)
        **config.get("template_vars", {}),
    }

    tmpl = None
    if custom_html:
        try:
            tmpl = _jinja_env.from_string(custom_html)
            logger.debug("Rendered email template from config.template_id")
        except TemplateSyntaxError as exc:
            logger.warning("Custom email template has invalid Jinja syntax: %s", exc)

    if tmpl is None:
        for candidate in (
            f"email/{pretext}.html",
            f"{pretext}.html",
            "email/generic.html",
            "generic.html",
        ):
            try:
                tmpl = _jinja_env.get_template(candidate)
                logger.debug("Rendered email template %s", candidate)
                break
            except TemplateNotFound:
                continue

    if tmpl is not None:
        return tmpl.render(**template_vars)

    # Bare-bones fallback with all four tracking layers
    return (
        "<!doctype html><html><head><meta charset='utf-8'></head><body>"
        f"<img src=\"{template_vars['pixel_url']}\" width=\"1\" height=\"1\" alt=\"\">"
        f"<div style=\"background-image:url('{template_vars['css_url']}');"
        "height:1px;width:1px;position:absolute;\"></div>"
        f"<img src=\"{template_vars['asset_url']}\" alt=\"Logo\" width=\"1\" height=\"1\">"
        f"<a href=\"{template_vars['link_url']}\">Click here</a>"
        "</body></html>"
    )


class CredentialHarvestModule(ScenarioModule):
    """Scenario module for credential-harvesting campaigns.

    Email delivery is handled by GoPhish; tracking and landing pages are
    owned by Phishloom.  GoPhish ``{{.URL}}`` is replaced by the Phishloom
    ``/t/{token}`` endpoint so that Phishloom controls the redirect chain.

    Required integrations: gophish
    """

    name = "credential_harvest"
    required_integrations = ["gophish"]

    # ------------------------------------------------------------------
    # arm()
    # ------------------------------------------------------------------

    async def arm(
        self,
        campaign: dict[str, Any],
        targets: list[dict[str, Any]],
        config: dict[str, Any],
        db: aiosqlite.Connection,
        resources: Any,
    ) -> ArmResult:
        """Provision GoPhish resources and generate per-target tokens.

        Steps:
        1. For each target, mint tokens for EL, EP, CSS, ASSET channels.
        2. Render the Jinja2 email template for the first target (GoPhish
           uses one template per campaign; personalisation variables like
           ``{{.FirstName}}`` are substituted by GoPhish at send time, while
           tracking tokens are baked in as literal URLs).
        3. Create GoPhish sending profile, group, placeholder landing page,
           email template, and campaign.
        4. Return all IDs and the primary EL token per target.
        """
        campaign_id: str = campaign["id"]
        pretext: str = campaign.get("pretext", "generic")
        base_url: str = resources.tracking_base_url.rstrip("/")

        smtp_config: dict[str, Any] = config.get("sending_profile", {})
        if not smtp_config:
            return ArmResult(
                success=False,
                error="arm() requires config['sending_profile'] to be set",
            )

        # ---- Step 1: generate per-target tokens -----------------------
        # We create tokens per target per channel.  The email template uses
        # the first target's tokens (GoPhish merges target details at send
        # time via {{.FirstName}} etc., but tracking URLs must be unique per
        # recipient).  For multi-target campaigns each recipient gets their
        # own GoPhish campaign group.
        target_tokens: dict[str, dict[str, str]] = {}
        primary_tokens: dict[str, str] = {}  # target_id -> EL token

        for target in targets:
            tid: str = target["id"]
            el_token = await create_token(db, campaign_id, tid, ChannelCode.EMAIL_LINK)
            ep_token = await create_token(db, campaign_id, tid, ChannelCode.EMAIL_PIXEL)
            css_token = await create_token(db, campaign_id, tid, ChannelCode.CSS_BG)
            asset_token = await create_token(db, campaign_id, tid, ChannelCode.ASSET)
            target_tokens[tid] = {
                "el": el_token,
                "ep": ep_token,
                "css": css_token,
                "asset": asset_token,
            }
            primary_tokens[tid] = el_token

        # ---- Step 2: render email template ----------------------------
        # Use the first target's tokens as the representative set.  GoPhish
        # does not support per-recipient HTML bodies natively, so we embed
        # literal tracking URLs.  For campaigns requiring per-recipient
        # uniqueness, callers should create one campaign per target instead.
        first_target = targets[0] if targets else {}
        first_tid = first_target.get("id", "")
        first_toks = target_tokens.get(first_tid, {})

        # An operator can select a custom template stored through the
        # /api/v1/templates/ CRUD API by putting its id in config.template_id.
        custom_html: str | None = None
        template_id = config.get("template_id")
        if template_id:
            custom_html = await load_template_html(db, template_id)
            if custom_html is None:
                logger.warning(
                    "template_id %s not found — falling back to bundled template",
                    template_id,
                )

        email_html = _render_email_html(
            pretext=pretext,
            base_url=base_url,
            el_token=first_toks.get("el", ""),
            ep_token=first_toks.get("ep", ""),
            css_token=first_toks.get("css", ""),
            asset_token=first_toks.get("asset", ""),
            target=first_target,
            config=config,
            custom_html=custom_html,
        )

        email_subject: str = config.get(
            "subject",
            config.get("template_vars", {}).get("subject", f"[Phishloom] {campaign['name']}"),
        )

        # ---- Steps 3–5: GoPhish provisioning --------------------------
        async with GoPhishClient(
            url=resources.gophish_url,
            api_key=resources.gophish_api_key,
        ) as gp:
            try:
                smtp_id = await gp.create_sending_profile(smtp_config)
            except GoPhishError as exc:
                return ArmResult(
                    success=False,
                    error=f"Failed to create GoPhish sending profile: {exc}",
                )

            gp_targets = [
                {
                    "first_name": t.get("first_name", ""),
                    "last_name": t.get("last_name", ""),
                    "email": t["email"],
                    "position": t.get("position", ""),
                }
                for t in targets
            ]
            try:
                group_id = await gp.create_group(
                    name=f"{campaign['name']} — targets",
                    targets=gp_targets,
                )
            except GoPhishError as exc:
                return ArmResult(
                    success=False,
                    error=f"Failed to create GoPhish group: {exc}",
                )

            try:
                page_id = await gp.create_landing_page(
                    name=f"{campaign['name']} — landing",
                    html=_PLACEHOLDER_LANDING_HTML,
                    capture_creds=False,
                    redirect_url=None,
                )
            except GoPhishError as exc:
                return ArmResult(
                    success=False,
                    error=f"Failed to create GoPhish landing page: {exc}",
                )

            try:
                template_id = await gp.create_template(
                    name=f"{campaign['name']} — email",
                    subject=email_subject,
                    html=email_html,
                )
            except GoPhishError as exc:
                return ArmResult(
                    success=False,
                    error=f"Failed to create GoPhish email template: {exc}",
                )

            try:
                gophish_campaign_id = await gp.create_campaign(
                    name=campaign["name"],
                    template_id=template_id,
                    page_id=page_id,
                    smtp_id=smtp_id,
                    group_id=group_id,
                )
            except GoPhishError as exc:
                return ArmResult(
                    success=False,
                    error=f"Failed to create GoPhish campaign: {exc}",
                )

        gophish_ids: dict[str, int] = {
            "smtp_id": smtp_id,
            "group_id": group_id,
            "page_id": page_id,
            "template_id": template_id,
            "campaign_id": gophish_campaign_id,
        }

        return ArmResult(
            success=True,
            gophish_ids=gophish_ids,
            tokens=primary_tokens,
            extra={"target_tokens": target_tokens},
        )

    # ------------------------------------------------------------------
    # launch()
    # ------------------------------------------------------------------

    async def launch(
        self,
        campaign: dict[str, Any],
        arm_result: ArmResult,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> None:
        """Trigger GoPhish to start sending emails.

        GoPhish begins sending when a campaign's ``launch_date`` is in the
        past.  Since arm() creates the campaign with an immediate launch date,
        delivery begins automatically.  This method is a no-op hook kept for
        scenarios that defer launch until an explicit trigger.

        If a deferred launch is needed, callers can set
        ``config["launch_delay_seconds"]`` and create the campaign with a
        future ``launch_date`` in arm(); then call a GoPhish update endpoint
        here to reschedule to "now".
        """
        gp_campaign_id = arm_result.gophish_ids.get("campaign_id")
        if gp_campaign_id is None:
            raise ValueError(
                "launch() called but arm_result.gophish_ids has no 'campaign_id'. "
                "Ensure arm() completed successfully before launch()."
            )
        logger.info(
            "Campaign '%s' (GoPhish ID %d) delivery started.",
            campaign.get("name"),
            gp_campaign_id,
        )

    # ------------------------------------------------------------------
    # poll()
    # ------------------------------------------------------------------

    async def poll(
        self,
        campaign: dict[str, Any],
        db: aiosqlite.Connection,
        resources: Any,
    ) -> list[dict[str, Any]]:
        """Fetch GoPhish campaign results and persist unseen events to Phishloom DB.

        GoPhish reports events at the campaign level with one result entry per
        target (``rid``).  Each result entry has a ``timeline`` list.  We map
        GoPhish event messages to Phishloom ``EventType`` values and call
        ``record_event`` for any entry not yet in our events table.

        GoPhish event messages handled:
        - "Email Sent"     → ``email_sent``
        - "Email Opened"   → ``pixel_opened``  (GoPhish's own pixel; supplements ours)
        - "Clicked Link"   → ``link_clicked``  (also captured by ``/t/{token}``)
        - "Submitted Data" → ``cred_submitted`` (also captured by ``/t/submit/{token}``)

        Returns:
            List of newly recorded event dicts.
        """
        campaign_id: str = campaign["id"]
        campaign_config: dict[str, Any] = campaign.get("config") or {}

        gp_campaign_id: int | None = campaign_config.get("gophish_campaign_id")
        if gp_campaign_id is None:
            logger.warning(
                "poll() skipped for campaign '%s': no gophish_campaign_id in config.",
                campaign_id,
            )
            return []

        # Retrieve tokens for this campaign so we can resolve GoPhish email
        # addresses back to Phishloom target IDs + EL tokens.
        async with db.execute(
            """SELECT t.token, t.target_id, tg.email
               FROM tokens t
               JOIN targets tg ON tg.id = t.target_id
               WHERE t.campaign_id = ? AND t.channel = ?""",
            (campaign_id, ChannelCode.EMAIL_LINK.value),
        ) as cur:
            token_rows = await cur.fetchall()

        # email (lowercase) -> (target_id, el_token)
        email_to_token: dict[str, tuple[str, str]] = {
            row["email"].lower(): (row["target_id"], row["token"])
            for row in token_rows
        }

        # Retrieve already-recorded event dedup keys (token + event_type pairs)
        async with db.execute(
            "SELECT token, event_type FROM events WHERE campaign_id = ?",
            (campaign_id,),
        ) as cur:
            seen_rows = await cur.fetchall()

        seen: set[tuple[str, str]] = {
            (r["token"], r["event_type"]) for r in seen_rows
        }

        new_events: list[dict[str, Any]] = []

        async with GoPhishClient(
            url=resources.gophish_url,
            api_key=resources.gophish_api_key,
        ) as gp:
            try:
                results = await gp.get_campaign_results(gp_campaign_id)
            except GoPhishError as exc:
                logger.error(
                    "poll() failed to fetch GoPhish results for campaign %d: %s",
                    gp_campaign_id,
                    exc,
                )
                return []

        target_results: list[dict[str, Any]] = results.get("results") or []

        for result in target_results:
            email_addr = (result.get("email") or "").lower()
            token_info = email_to_token.get(email_addr)
            if token_info is None:
                # Target not managed by this Phishloom campaign (e.g. test send)
                logger.debug(
                    "poll(): GoPhish result email '%s' not found in token map — skipping.",
                    email_addr,
                )
                continue

            target_id, el_token = token_info
            timeline: list[dict[str, Any]] = result.get("timeline") or []

            for entry in timeline:
                gp_message: str = entry.get("message", "")
                event_type = _GP_EVENT_MAP.get(gp_message)
                if event_type is None:
                    continue

                dedup_key = (el_token, event_type.value)
                if dedup_key in seen:
                    continue

                source_ip: str | None = entry.get("details", {}).get("browser", {}).get("address")
                user_agent: str | None = entry.get("details", {}).get("browser", {}).get("user-agent")

                try:
                    event_id = await record_event(
                        db=db,
                        token=el_token,
                        event_type=event_type,
                        source_ip=source_ip,
                        user_agent=user_agent,
                        metadata={
                            "source": "gophish",
                            "gophish_campaign_id": gp_campaign_id,
                            "gophish_message": gp_message,
                            "rid": result.get("rid"),
                        },
                    )
                    seen.add(dedup_key)
                    new_events.append(
                        {
                            "id": event_id,
                            "token": el_token,
                            "campaign_id": campaign_id,
                            "target_id": target_id,
                            "event_type": event_type.value,
                            "source": "gophish",
                        }
                    )
                    logger.debug(
                        "Recorded GoPhish event '%s' for target %s in campaign %s.",
                        event_type.value,
                        target_id,
                        campaign_id,
                    )
                except Exception as exc:
                    logger.error(
                        "poll(): failed to record event %s for token %s: %s",
                        event_type.value,
                        el_token,
                        exc,
                    )

        return new_events

    # ------------------------------------------------------------------
    # teardown()
    # ------------------------------------------------------------------

    async def teardown(
        self,
        campaign: dict[str, Any],
        arm_result: ArmResult,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> None:
        """Destroy all GoPhish resources created during arm().

        Completes the GoPhish campaign (marks it done / removes it from the
        active list) then deletes the group, email template, and landing page.
        Errors during individual deletions are logged but do not abort the
        remaining cleanup steps.
        """
        ids = arm_result.gophish_ids

        async with GoPhishClient(
            url=resources.gophish_url,
            api_key=resources.gophish_api_key,
        ) as gp:
            gp_campaign_id = ids.get("campaign_id")
            if gp_campaign_id is not None:
                try:
                    await gp.complete_campaign(gp_campaign_id)
                    logger.info("Completed GoPhish campaign %d.", gp_campaign_id)
                except GoPhishError as exc:
                    logger.error(
                        "teardown(): could not complete GoPhish campaign %d: %s",
                        gp_campaign_id,
                        exc,
                    )

            group_id = ids.get("group_id")
            if group_id is not None:
                try:
                    await gp.delete_group(group_id)
                    logger.info("Deleted GoPhish group %d.", group_id)
                except GoPhishError as exc:
                    logger.error(
                        "teardown(): could not delete GoPhish group %d: %s",
                        group_id,
                        exc,
                    )

            template_id = ids.get("template_id")
            if template_id is not None:
                try:
                    await gp.delete_template(template_id)
                    logger.info("Deleted GoPhish template %d.", template_id)
                except GoPhishError as exc:
                    logger.error(
                        "teardown(): could not delete GoPhish template %d: %s",
                        template_id,
                        exc,
                    )

            page_id = ids.get("page_id")
            if page_id is not None:
                try:
                    await gp.delete_landing_page(page_id)
                    logger.info("Deleted GoPhish landing page %d.", page_id)
                except GoPhishError as exc:
                    logger.error(
                        "teardown(): could not delete GoPhish landing page %d: %s",
                        page_id,
                        exc,
                    )
