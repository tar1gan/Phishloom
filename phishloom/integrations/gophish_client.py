from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx


class GoPhishError(Exception):
    """Raised when GoPhish API returns an error or unexpected response."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GoPhishClient:
    """Async REST client for the GoPhish admin API.

    Usage::

        async with GoPhishClient(url, api_key) as client:
            smtp_id = await client.create_sending_profile({...})
    """

    def __init__(self, url: str, api_key: str, verify_ssl: bool = False) -> None:
        self._base = url.rstrip("/") + "/api"
        self._api_key = api_key
        self._verify_ssl = verify_ssl
        self._client: httpx.AsyncClient | None = None

    # ------------------------------------------------------------------ #
    # Context-manager helpers                                              #
    # ------------------------------------------------------------------ #

    async def __aenter__(self) -> "GoPhishClient":
        self._client = httpx.AsyncClient(
            headers={"Authorization": self._api_key},
            verify=self._verify_ssl,
            timeout=30.0,
        )
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------ #
    # Internal helpers                                                     #
    # ------------------------------------------------------------------ #

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError(
                "GoPhishClient must be used as an async context manager."
            )
        return self._client

    async def _post(self, path: str, payload: dict[str, Any]) -> Any:
        url = f"{self._base}{path}"
        resp = await self._http().post(url, json=payload)
        return self._parse(resp)

    async def _get(self, path: str) -> Any:
        url = f"{self._base}{path}"
        resp = await self._http().get(url)
        return self._parse(resp)

    async def _delete(self, path: str) -> None:
        url = f"{self._base}{path}"
        resp = await self._http().delete(url)
        # GoPhish DELETE may return 200 with body or 204 — handle both
        if resp.status_code not in (200, 204):
            raise GoPhishError(
                f"DELETE {path} failed with HTTP {resp.status_code}",
                status_code=resp.status_code,
            )
        if resp.content:
            data = resp.json()
            if isinstance(data, dict) and not data.get("success", True):
                raise GoPhishError(
                    data.get("message", "GoPhish DELETE error"),
                    status_code=resp.status_code,
                )

    @staticmethod
    def _parse(resp: httpx.Response) -> Any:
        """Validate HTTP status and GoPhish envelope, return the data payload."""
        if resp.status_code >= 500:
            raise GoPhishError(
                f"GoPhish server error: HTTP {resp.status_code}",
                status_code=resp.status_code,
            )
        try:
            body = resp.json()
        except Exception as exc:
            raise GoPhishError(
                f"GoPhish returned non-JSON response (HTTP {resp.status_code})"
            ) from exc

        # GoPhish API wraps most responses in {"success": bool, "message": str, "data": ...}
        # Some endpoints (e.g. GET campaign results) return the resource directly.
        if isinstance(body, dict) and "success" in body:
            if not body.get("success", True):
                raise GoPhishError(
                    body.get("message", "GoPhish API error"),
                    status_code=resp.status_code,
                )
            return body.get("data", body)

        return body

    # ------------------------------------------------------------------ #
    # Sending profiles                                                     #
    # ------------------------------------------------------------------ #

    async def create_sending_profile(self, smtp_config: dict[str, Any]) -> int:
        """POST /api/smtp/ — create an SMTP sending profile.

        Args:
            smtp_config: Must include keys expected by GoPhish, e.g.
                ``{"name": "...", "host": "smtp:25", "from_address": "...", ...}``.

        Returns:
            The numeric ID assigned by GoPhish.
        """
        data = await self._post("/smtp/", smtp_config)
        try:
            return int(data["id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise GoPhishError("GoPhish response missing 'id' for sending profile") from exc

    # ------------------------------------------------------------------ #
    # Groups                                                               #
    # ------------------------------------------------------------------ #

    async def create_group(self, name: str, targets: list[dict[str, Any]]) -> int:
        """POST /api/groups/ — create a target group.

        Args:
            name: Group name (must be unique in GoPhish).
            targets: List of dicts with keys
                ``first_name``, ``last_name``, ``email``, ``position``.

        Returns:
            The numeric ID assigned by GoPhish.
        """
        payload = {
            "name": name,
            "targets": [
                {
                    "first_name": t.get("first_name", ""),
                    "last_name": t.get("last_name", ""),
                    "email": t["email"],
                    "position": t.get("position", ""),
                }
                for t in targets
            ],
        }
        data = await self._post("/groups/", payload)
        try:
            return int(data["id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise GoPhishError("GoPhish response missing 'id' for group") from exc

    # ------------------------------------------------------------------ #
    # Templates                                                            #
    # ------------------------------------------------------------------ #

    async def create_template(
        self,
        name: str,
        subject: str,
        html: str,
        text: str | None = None,
    ) -> int:
        """POST /api/templates/ — create an email template.

        Returns:
            The numeric ID assigned by GoPhish.
        """
        payload: dict[str, Any] = {
            "name": name,
            "subject": subject,
            "html": html,
        }
        if text is not None:
            payload["text"] = text
        data = await self._post("/templates/", payload)
        try:
            return int(data["id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise GoPhishError("GoPhish response missing 'id' for template") from exc

    # ------------------------------------------------------------------ #
    # Landing pages                                                        #
    # ------------------------------------------------------------------ #

    async def create_landing_page(
        self,
        name: str,
        html: str,
        capture_creds: bool = False,
        redirect_url: str | None = None,
    ) -> int:
        """POST /api/pages/ — create a landing page.

        For Phishloom-owned redirect chains the landing page is a minimal
        placeholder; real pages are served by Phishloom at ``/t/{token}``.

        Returns:
            The numeric ID assigned by GoPhish.
        """
        payload: dict[str, Any] = {
            "name": name,
            "html": html,
            "capture_credentials": capture_creds,
            "capture_passwords": capture_creds,
        }
        if redirect_url is not None:
            payload["redirect_url"] = redirect_url
        data = await self._post("/pages/", payload)
        try:
            return int(data["id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise GoPhishError("GoPhish response missing 'id' for landing page") from exc

    # ------------------------------------------------------------------ #
    # Campaigns                                                            #
    # ------------------------------------------------------------------ #

    async def create_campaign(
        self,
        name: str,
        template_id: int,
        page_id: int,
        smtp_id: int,
        group_id: int,
        launch_date: datetime | None = None,
    ) -> int:
        """POST /api/campaigns/ — create and queue a campaign.

        Args:
            launch_date: UTC-aware datetime.  If *None*, GoPhish uses "now".

        Returns:
            The numeric campaign ID assigned by GoPhish.
        """
        if launch_date is None:
            launch_date = datetime.now(timezone.utc)

        # GoPhish expects RFC 3339 / ISO 8601 with a Z suffix.
        launch_str = launch_date.strftime("%Y-%m-%dT%H:%M:%S+00:00")

        payload: dict[str, Any] = {
            "name": name,
            "template": {"id": template_id},
            "page": {"id": page_id},
            "smtp": {"id": smtp_id},
            "groups": [{"id": group_id}],
            "launch_date": launch_str,
        }
        data = await self._post("/campaigns/", payload)
        try:
            return int(data["id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise GoPhishError("GoPhish response missing 'id' for campaign") from exc

    async def get_campaigns(self) -> list[dict[str, Any]]:
        """GET /api/campaigns/ — list all campaigns (used for health-check probe)."""
        data = await self._get("/campaigns/")
        return data if isinstance(data, list) else []

    async def get_campaign_results(self, campaign_id: int) -> dict[str, Any]:
        """GET /api/campaigns/{id}/results — fetch campaign event timeline.

        Returns:
            The raw GoPhish results dict (``id``, ``name``, ``status``, ``results``).
        """
        data = await self._get(f"/campaigns/{campaign_id}/results")
        if not isinstance(data, dict):
            raise GoPhishError(
                f"Unexpected GoPhish results format for campaign {campaign_id}"
            )
        return data

    async def complete_campaign(self, campaign_id: int) -> None:
        """DELETE /api/campaigns/{id} — mark campaign as complete in GoPhish."""
        await self._delete(f"/campaigns/{campaign_id}")

    # ------------------------------------------------------------------ #
    # Cleanup helpers                                                      #
    # ------------------------------------------------------------------ #

    async def delete_group(self, group_id: int) -> None:
        """DELETE /api/groups/{id}."""
        await self._delete(f"/groups/{group_id}")

    async def delete_template(self, template_id: int) -> None:
        """DELETE /api/templates/{id}."""
        await self._delete(f"/templates/{template_id}")

    async def delete_landing_page(self, page_id: int) -> None:
        """DELETE /api/pages/{id}."""
        await self._delete(f"/pages/{page_id}")
