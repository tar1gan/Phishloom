from __future__ import annotations

import io
import os
from typing import Any

import aiosqlite
import qrcode
from PIL import Image

from phishloom.core.tracking import create_token, record_event
from phishloom.db.models import ChannelCode, EventType
from phishloom.integrations.gophish_client import GoPhishClient
from phishloom.modules.base import ArmResult, ScenarioModule

def _qr_dir() -> str:
    """Resolve the QR output directory at call time (env may change in tests)."""
    return os.environ.get("QR_DIR", os.path.join(os.environ.get("DATA_DIR", "./data"), "qr"))


def generate_qr_png(url: str, logo_path: str | None = None) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    if logo_path and os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        logo_size = img.size[0] // 4
        logo = logo.resize((logo_size, logo_size), Image.LANCZOS)
        pos = ((img.size[0] - logo_size) // 2, (img.size[1] - logo_size) // 2)
        img.paste(logo, pos, mask=logo.split()[3] if logo.mode == "RGBA" else None)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class QuishingModule(ScenarioModule):
    name = "quishing"
    required_integrations = ["gophish"]

    async def arm(
        self,
        campaign: dict,
        targets: list[dict],
        config: dict,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> ArmResult:
        gp = GoPhishClient(resources.gophish_url, resources.gophish_api_key)
        base_url = resources.tracking_base_url
        smtp_config = config.get("sending_profile", {})
        logo_path = config.get("qr_logo_path")
        pretext = campaign.get("pretext", "mental_health_survey")

        os.makedirs(_qr_dir(), exist_ok=True)

        token_map: dict[str, str] = {}
        qr_map: dict[str, str] = {}

        for tgt in targets:
            qr_token = await create_token(db, campaign["id"], tgt["id"], ChannelCode.QR_CODE)
            ep_token = await create_token(db, campaign["id"], tgt["id"], ChannelCode.EMAIL_PIXEL)
            css_token = await create_token(db, campaign["id"], tgt["id"], ChannelCode.CSS_BG)
            asset_token = await create_token(db, campaign["id"], tgt["id"], ChannelCode.ASSET)

            qr_scan_url = f"{base_url}/t/qr/{qr_token}"
            qr_png = generate_qr_png(qr_scan_url, logo_path)

            qr_file = os.path.join(_qr_dir(), f"{campaign['id']}_{tgt['id']}.png")
            with open(qr_file, "wb") as f:
                f.write(qr_png)

            token_map[tgt["id"]] = qr_token
            qr_map[tgt["id"]] = {
                "qr_token": qr_token,
                "ep_token": ep_token,
                "css_token": css_token,
                "asset_token": asset_token,
                "qr_file": qr_file,
            }

        email_html = self._build_qr_email_html(
            targets, qr_map, base_url, config, pretext
        )

        try:
            async with GoPhishClient(resources.gophish_url, resources.gophish_api_key) as gp:
                smtp_id = await gp.create_sending_profile(smtp_config)
                gp_targets = [
                    {
                        "first_name": t.get("first_name", ""),
                        "last_name": t.get("last_name", ""),
                        "email": t["email"],
                        "position": t.get("position", ""),
                    }
                    for t in targets
                ]
                group_id = await gp.create_group(f"QR-{campaign['id'][:8]}", gp_targets)
                subject = config.get("email_subject", self._default_subject(pretext))
                template_id = await gp.create_template(
                    name=f"QR-{campaign['id'][:8]}",
                    subject=subject,
                    html=email_html,
                )
                page_id = await gp.create_landing_page(
                    name=f"QR-LP-{campaign['id'][:8]}",
                    html="<html><body>Redirecting...</body></html>",
                )
        except Exception as e:
            return ArmResult(success=False, error=f"GoPhish setup failed: {e}")

        return ArmResult(
            success=True,
            gophish_ids={
                "smtp_id": smtp_id,
                "group_id": group_id,
                "template_id": template_id,
                "page_id": page_id,
            },
            tokens=token_map,
            extra={"qr_map": qr_map, "qr_dir": _qr_dir()},
        )

    async def launch(
        self,
        campaign: dict,
        arm_result: ArmResult,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> None:
        ids = arm_result.gophish_ids
        async with GoPhishClient(resources.gophish_url, resources.gophish_api_key) as gp:
            gp_campaign_id = await gp.create_campaign(
                name=f"Phishloom-QR-{campaign['id'][:8]}",
                template_id=ids["template_id"],
                page_id=ids["page_id"],
                smtp_id=ids["smtp_id"],
                group_id=ids["group_id"],
            )
        await db.execute(
            "UPDATE campaigns SET gophish_campaign_id = ? WHERE id = ?",
            (gp_campaign_id, campaign["id"]),
        )
        await db.commit()

    async def poll(
        self,
        campaign: dict,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> list[dict]:
        if not campaign.get("gophish_campaign_id"):
            return []
        try:
            async with GoPhishClient(resources.gophish_url, resources.gophish_api_key) as gp:
                await gp.get_campaign_results(campaign["gophish_campaign_id"])
        except Exception:
            pass
        return []

    async def teardown(
        self,
        campaign: dict,
        arm_result: ArmResult,
        db: aiosqlite.Connection,
        resources: Any,
    ) -> None:
        ids = arm_result.gophish_ids
        async with GoPhishClient(resources.gophish_url, resources.gophish_api_key) as gp:
            if campaign.get("gophish_campaign_id"):
                try:
                    await gp.complete_campaign(campaign["gophish_campaign_id"])
                except Exception:
                    pass
            if ids.get("group_id"):
                try:
                    await gp.delete_group(ids["group_id"])
                except Exception:
                    pass
            if ids.get("template_id"):
                try:
                    await gp.delete_template(ids["template_id"])
                except Exception:
                    pass
            if ids.get("page_id"):
                try:
                    await gp.delete_landing_page(ids["page_id"])
                except Exception:
                    pass

        qr_dir = arm_result.extra.get("qr_dir") or _qr_dir()
        qr_map = arm_result.extra.get("qr_map", {})
        for info in qr_map.values():
            qr_file = info.get("qr_file") if isinstance(info, dict) else None
            if qr_file and os.path.exists(qr_file):
                os.remove(qr_file)

    def _build_qr_email_html(
        self,
        targets: list[dict],
        qr_map: dict,
        base_url: str,
        config: dict,
        pretext: str,
    ) -> str:
        first_target = targets[0] if targets else {}
        first_qr = qr_map.get(first_target.get("id", ""), {})
        if isinstance(first_qr, dict):
            ep_token = first_qr.get("ep_token", "")
            css_token = first_qr.get("css_token", "")
            asset_token = first_qr.get("asset_token", "")
            qr_token = first_qr.get("qr_token", "")
        else:
            ep_token = css_token = asset_token = qr_token = ""

        qr_image_url = f"{base_url}/t/qr-image/{qr_token}"

        instructions = {
            "mental_health_survey": "Scan QR code di bawah ini untuk mengakses survey kesehatan mental.",
            "dlp_notification": "Scan QR code di bawah ini untuk mengakses portal IT Security dan review insiden Anda.",
            "vpn_renewal": "Scan QR code di bawah ini untuk memperpanjang akses VPN Anda.",
        }.get(pretext, "Scan QR code di bawah ini untuk melanjutkan.")

        return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;font-family:Segoe UI,Arial,sans-serif;background:#f3f2f1;">
<img src="{base_url}/t/px/{ep_token}" width="1" height="1" alt="" style="display:block;height:1px;width:1px;">
<div style="background-image:url('{base_url}/t/css/{css_token}');height:1px;width:1px;position:absolute;opacity:0;"></div>
<table width="100%" cellpadding="0" cellspacing="0">
  <tr><td align="center" style="padding:40px 20px;">
    <table width="600" cellpadding="0" cellspacing="0" style="background:#fff;border-radius:4px;box-shadow:0 2px 8px rgba(0,0,0,.1);">
      <tr><td style="padding:40px;text-align:center;">
        <img src="{base_url}/t/asset/{asset_token}/logo.png" height="40" alt="Company" style="margin-bottom:24px;display:block;margin-left:auto;margin-right:auto;">
        <p style="font-size:14px;color:#323130;line-height:1.5;text-align:left;">
          Dear {{{{.FirstName}}}},<br><br>
          {instructions}
        </p>
        <div style="margin:32px auto;text-align:center;">
          <img src="{qr_image_url}" width="200" height="200" alt="Scan this QR code" style="border:1px solid #edebe9;padding:8px;">
        </div>
        <p style="font-size:12px;color:#605e5c;text-align:left;">
          Gunakan kamera smartphone Anda untuk scan QR code di atas.<br>
          Use your smartphone camera to scan the QR code above.
        </p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>"""

    def _default_subject(self, pretext: str) -> str:
        return {
            "mental_health_survey": "[Wajib] Survey Kesehatan Mental Karyawan",
            "dlp_notification": "[ACTION REQUIRED] DLP Policy Violation",
            "vpn_renewal": "VPN Access Renewal Required",
        }.get(pretext, "Action Required")
