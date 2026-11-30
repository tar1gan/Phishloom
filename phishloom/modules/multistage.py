from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Any

import aiosqlite

from phishloom.core.tracking import record_event
from phishloom.db.models import EventType
from phishloom.modules.base import ArmResult, ScenarioModule


class MultistageModule(ScenarioModule):
    name = "multistage"
    required_integrations = ["gophish"]

    async def arm(
        self,
        campaign: dict,
        targets: list[dict],
        config: dict,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> ArmResult:
        stages = config.get("stages", [])
        if not stages:
            return ArmResult(success=False, error="No stages defined in config")

        # Insert stage definitions
        for stage in stages:
            stage_id = str(uuid.uuid4())
            await db.execute(
                """INSERT OR IGNORE INTO stages
                   (id, campaign_id, stage_number, scenario_type, config, trigger_event)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    stage_id,
                    campaign["id"],
                    stage["number"],
                    stage["type"],
                    json.dumps(stage.get("config", {})),
                    stage.get("trigger"),
                ),
            )

        # Initialize all targets at stage 1
        now = datetime.now(timezone.utc).isoformat()
        for tgt in targets:
            await db.execute(
                """INSERT OR IGNORE INTO target_stage (campaign_id, target_id, current_stage, updated_at)
                   VALUES (?, ?, 1, ?)""",
                (campaign["id"], tgt["id"], now),
            )

        await db.commit()

        # Arm stage 1 using the appropriate submodule
        stage1 = stages[0]
        submodule = self._get_submodule(stage1["type"])
        stage1_result = await submodule.arm(
            campaign, targets, stage1.get("config", {}), db, resources
        )
        if not stage1_result.success:
            return ArmResult(success=False, error=f"Stage 1 arm failed: {stage1_result.error}")

        return ArmResult(
            success=True,
            gophish_ids=stage1_result.gophish_ids,
            tokens=stage1_result.tokens,
            extra={
                "stage1_arm_result": {
                    "gophish_ids": stage1_result.gophish_ids,
                    "tokens": stage1_result.tokens,
                    "extra": stage1_result.extra,
                },
                "stages": stages,
            },
        )

    async def launch(
        self,
        campaign: dict,
        arm_result: ArmResult,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> None:
        stages = arm_result.extra.get("stages", [])
        if not stages:
            return

        stage1 = stages[0]
        submodule = self._get_submodule(stage1["type"])

        stage1_arm = arm_result.extra.get("stage1_arm_result", {})
        reconstructed = ArmResult(
            success=True,
            gophish_ids=stage1_arm.get("gophish_ids", {}),
            tokens=stage1_arm.get("tokens", {}),
            extra=stage1_arm.get("extra", {}),
        )
        await submodule.launch(campaign, reconstructed, db, resources)

    async def poll(
        self,
        campaign: dict,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> list[dict]:
        new_events: list[dict] = []

        async with db.execute(
            "SELECT * FROM stages WHERE campaign_id = ? ORDER BY stage_number ASC",
            (campaign["id"],),
        ) as cur:
            stages = [dict(r) for r in await cur.fetchall()]

        async with db.execute(
            "SELECT * FROM target_stage WHERE campaign_id = ?", (campaign["id"],)
        ) as cur:
            target_stages = {r["target_id"]: r["current_stage"] for r in await cur.fetchall()}

        async with db.execute(
            """SELECT DISTINCT target_id, event_type FROM events
               WHERE campaign_id = ?""",
            (campaign["id"],),
        ) as cur:
            target_events: dict[str, set] = {}
            async for row in cur:
                target_events.setdefault(row["target_id"], set()).add(row["event_type"])

        for target_id, current_stage in target_stages.items():
            next_stages = [s for s in stages if s["stage_number"] == current_stage + 1]
            if not next_stages:
                continue

            next_stage = next_stages[0]
            trigger = next_stage.get("trigger_event")
            if not trigger:
                continue

            target_event_types = target_events.get(target_id, set())
            if trigger not in target_event_types:
                continue

            async with db.execute(
                "SELECT * FROM targets WHERE id = ?", (target_id,)
            ) as cur:
                tgt_row = await cur.fetchone()
            if not tgt_row:
                continue

            tgt = dict(tgt_row)
            stage_config = json.loads(next_stage.get("config") or "{}")
            submodule = self._get_submodule(next_stage["scenario_type"])

            stage_arm = await submodule.arm(campaign, [tgt], stage_config, db, resources)
            if stage_arm.success:
                await submodule.launch(campaign, stage_arm, db, resources)

            now = datetime.now(timezone.utc).isoformat()
            await db.execute(
                "UPDATE target_stage SET current_stage = ?, updated_at = ? WHERE campaign_id = ? AND target_id = ?",
                (current_stage + 1, now, campaign["id"], target_id),
            )

            new_events.append({
                "type": "stage_advanced",
                "target_id": target_id,
                "to_stage": current_stage + 1,
            })

        await db.commit()
        return new_events

    async def teardown(
        self,
        campaign: dict,
        arm_result: ArmResult,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> None:
        stages = arm_result.extra.get("stages", [])
        if stages:
            stage1 = stages[0]
            submodule = self._get_submodule(stage1["type"])
            stage1_arm = arm_result.extra.get("stage1_arm_result", {})
            reconstructed = ArmResult(
                success=True,
                gophish_ids=stage1_arm.get("gophish_ids", {}),
                tokens=stage1_arm.get("tokens", {}),
                extra=stage1_arm.get("extra", {}),
            )
            await submodule.teardown(campaign, reconstructed, db, resources)

    def _get_submodule(self, scenario_type: str) -> ScenarioModule:
        from phishloom.modules.credential_harvest import CredentialHarvestModule
        from phishloom.modules.quishing import QuishingModule
        from phishloom.modules.aitm_mfa import AitmMfaModule

        registry = {
            "credential_harvest": CredentialHarvestModule(),
            "quishing": QuishingModule(),
            "aitm_mfa": AitmMfaModule(),
        }
        module = registry.get(scenario_type)
        if not module:
            raise ValueError(f"Unknown scenario type for multistage: {scenario_type}")
        return module
