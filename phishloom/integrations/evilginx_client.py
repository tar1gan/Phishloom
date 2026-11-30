from __future__ import annotations

import asyncio
import json
import re
from typing import Any


class EvilginxError(Exception):
    pass


class EvilginxClient:
    """
    Wraps Evilginx2 via docker exec CLI commands.
    Evilginx has no REST API — all control is through its interactive CLI.
    """

    def __init__(self, container: str = "evilginx") -> None:
        self.container = container

    async def _run(self, *cmd_parts: str) -> str:
        cmd = ["docker", "exec", self.container, "evilginx", "-p", "/root/.evilginx/phishlets"] + list(cmd_parts)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise EvilginxError(f"Evilginx command failed: {stderr.decode()}")
        return stdout.decode()

    async def _exec_interactive(self, commands: list[str]) -> str:
        """Send commands to Evilginx interactive shell via echo pipe."""
        cmd_str = "\n".join(commands) + "\nexit\n"
        proc = await asyncio.create_subprocess_exec(
            "docker", "exec", "-i", self.container, "evilginx",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate(input=cmd_str.encode())
        return stdout.decode()

    async def enable_phishlet(self, phishlet: str, hostname: str) -> None:
        await self._exec_interactive([
            f"phishlets hostname {phishlet} {hostname}",
            f"phishlets enable {phishlet}",
        ])

    async def disable_phishlet(self, phishlet: str) -> None:
        await self._exec_interactive([f"phishlets disable {phishlet}"])

    async def create_lure(self, phishlet: str, redirect_url: str, tracking_token: str) -> str:
        """Create a lure and return the lure URL with tracking token appended."""
        output = await self._exec_interactive([
            f"lures create {phishlet}",
        ])
        lure_id = self._parse_lure_id(output)
        if lure_id is None:
            raise EvilginxError("Failed to parse lure ID from output")

        await self._exec_interactive([
            f"lures edit {lure_id} redirect_url {redirect_url}",
        ])

        url_output = await self._exec_interactive([
            f"lures get-url {lure_id}",
        ])
        lure_url = self._parse_lure_url(url_output)
        if not lure_url:
            raise EvilginxError("Failed to parse lure URL from output")

        return f"{lure_url}?t={tracking_token}"

    async def delete_lure(self, lure_id: int) -> None:
        await self._exec_interactive([f"lures delete {lure_id}"])

    async def list_lures(self) -> list[dict[str, Any]]:
        output = await self._exec_interactive(["lures"])
        return self._parse_lures(output)

    async def get_sessions(self) -> list[dict[str, Any]]:
        output = await self._exec_interactive(["sessions"])
        return self._parse_sessions(output)

    async def get_session_detail(self, session_id: int) -> dict[str, Any] | None:
        output = await self._exec_interactive([f"sessions {session_id}"])
        return self._parse_session_detail(output)

    async def delete_session(self, session_id: int) -> None:
        await self._exec_interactive([f"sessions delete {session_id}"])

    def _parse_lure_id(self, output: str) -> int | None:
        match = re.search(r"Created lure with ID:\s*(\d+)", output, re.IGNORECASE)
        if match:
            return int(match.group(1))
        match = re.search(r"\[(\d+)\]", output)
        if match:
            return int(match.group(1))
        return None

    def _parse_lure_url(self, output: str) -> str | None:
        match = re.search(r"https?://\S+", output)
        return match.group(0).strip() if match else None

    def _parse_lures(self, output: str) -> list[dict[str, Any]]:
        lures = []
        for line in output.splitlines():
            m = re.match(r"\s*(\d+)\s+(\S+)\s+(\S+)", line)
            if m:
                lures.append({
                    "id": int(m.group(1)),
                    "phishlet": m.group(2),
                    "path": m.group(3),
                })
        return lures

    def _parse_sessions(self, output: str) -> list[dict[str, Any]]:
        sessions = []
        for line in output.splitlines():
            m = re.match(r"\s*(\d+)\s+(\S+)\s+(\S+)\s+(\S+)", line)
            if m:
                sessions.append({
                    "id": int(m.group(1)),
                    "phishlet": m.group(2),
                    "username": m.group(3),
                    "remote_addr": m.group(4),
                })
        return sessions

    def _parse_session_detail(self, output: str) -> dict[str, Any] | None:
        if not output.strip():
            return None
        result: dict[str, Any] = {}
        for line in output.splitlines():
            if ":" in line:
                key, _, val = line.partition(":")
                result[key.strip().lower().replace(" ", "_")] = val.strip()
        tokens_match = re.search(r"tokens:\s*(\{.*?\})", output, re.DOTALL)
        if tokens_match:
            try:
                result["tokens"] = json.loads(tokens_match.group(1))
            except json.JSONDecodeError:
                result["tokens"] = {}
        return result if result else None
