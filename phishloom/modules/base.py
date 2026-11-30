from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import aiosqlite


@dataclass
class ArmResult:
    """Carries all provisioned-infrastructure identifiers back to the orchestrator.

    Attributes:
        success: Whether arm() completed without error.
        gophish_ids: Named GoPhish resource IDs created during arm.
            Expected keys (all optional): ``template_id``, ``page_id``,
            ``group_id``, ``smtp_id``, ``campaign_id``.
        tokens: Mapping of *target_id* → primary email-link token for that
            target.  Modules may store additional per-channel tokens in
            ``extra`` if needed.
        extra: Freeform dict for module-specific state that must survive
            from arm() through launch() / poll() / teardown().
        error: Human-readable error message when ``success`` is False.
    """

    success: bool
    gophish_ids: dict[str, int] = field(default_factory=dict)
    tokens: dict[str, str] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class ScenarioModule(ABC):
    """Abstract base class for all Phishloom scenario modules.

    Each concrete module owns the full lifecycle of a single scenario type:
    provisioning external resources (arm), triggering delivery (launch),
    polling for new events (poll), and cleaning up (teardown).

    Class attributes:
        name: Unique scenario slug (matches ``ScenarioType`` enum value).
        required_integrations: Integration names the module depends on
            (e.g. ``["gophish"]``, ``["gophish", "evilginx"]``).
    """

    name: str
    required_integrations: list[str] = []

    @abstractmethod
    async def arm(
        self,
        campaign: dict[str, Any],
        targets: list[dict[str, Any]],
        config: dict[str, Any],
        db: aiosqlite.Connection,
        resources: Any,
    ) -> ArmResult:
        """Provision all external infrastructure required before launch.

        Responsibilities:
        - Create GoPhish objects (sending profile, group, template, landing
          page, campaign) or equivalent external resources.
        - Generate per-target, per-channel tracking tokens and persist them
          via :func:`phishloom.core.tracking.create_token`.
        - Return an :class:`ArmResult` with all provisioned IDs and the
          primary email-link token for each target.

        Args:
            campaign: Campaign row dict from the Phishloom DB (includes
                ``id``, ``name``, ``pretext``, ``config``, etc.).
            targets: List of target row dicts (``id``, ``email``,
                ``first_name``, ``last_name``, ``position``, ``department``).
            config: Scenario-level config extracted from ``campaign["config"]``
                (e.g. sending_profile settings, pretext overrides).
            db: Open aiosqlite connection for Phishloom DB writes.
            resources: :class:`phishloom.deps.AppResources` instance
                providing external service coordinates
                (``.gophish_url``, ``.gophish_api_key``,
                ``.tracking_base_url``).

        Returns:
            :class:`ArmResult` with ``success=True`` and populated IDs/tokens
            on success, or ``success=False`` with ``error`` set on failure.
        """

    @abstractmethod
    async def launch(
        self,
        campaign: dict[str, Any],
        arm_result: ArmResult,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> None:
        """Trigger campaign delivery.

        For GoPhish-backed scenarios this typically means updating the campaign
        launch date to "now" so GoPhish begins sending, or calling the
        appropriate start endpoint.  The campaign must already exist in GoPhish
        (created during arm()).

        Args:
            campaign: Campaign row dict from Phishloom DB.
            arm_result: The :class:`ArmResult` returned by arm().
            db: Open aiosqlite connection.
            resources: :class:`phishloom.deps.AppResources` instance.
        """

    @abstractmethod
    async def poll(
        self,
        campaign: dict[str, Any],
        db: aiosqlite.Connection,
        resources: Any,
    ) -> list[dict[str, Any]]:
        """Collect new events from external data sources.

        Called periodically by the monitoring loop.  Should query external
        services (GoPhish API, Evilginx, etc.) for new activity and persist
        any unseen events into the Phishloom events table via
        :func:`phishloom.core.tracking.record_event`.

        Args:
            campaign: Campaign row dict (contains GoPhish campaign ID in
                ``campaign["config"]["gophish_campaign_id"]`` or similar).
            db: Open aiosqlite connection.
            resources: :class:`phishloom.deps.AppResources` instance.

        Returns:
            List of newly recorded event dicts (as would be returned by
            :func:`phishloom.core.tracking.get_campaign_events`).  Return an
            empty list if there are no new events.
        """

    @abstractmethod
    async def teardown(
        self,
        campaign: dict[str, Any],
        arm_result: ArmResult,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> None:
        """Remove all external infrastructure created during arm().

        Should be idempotent: calling teardown() on already-torn-down
        resources must not raise.

        Args:
            campaign: Campaign row dict from Phishloom DB.
            arm_result: The :class:`ArmResult` returned by arm().
            db: Open aiosqlite connection.
            resources: :class:`phishloom.deps.AppResources` instance.
        """
