from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, field_validator


class CampaignStatus(str, Enum):
    DRAFT = "draft"
    ARMED = "armed"
    ACTIVE = "active"
    MONITORING = "monitoring"
    CLOSED = "closed"


class ScenarioType(str, Enum):
    CREDENTIAL_HARVEST = "credential_harvest"
    AITM_MFA = "aitm_mfa"
    QUISHING = "quishing"
    MULTISTAGE = "multistage"


class PretextType(str, Enum):
    MENTAL_HEALTH = "mental_health_survey"
    DLP = "dlp_notification"
    VPN = "vpn_renewal"
    CUSTOM = "custom"


class OpenStatus(str, Enum):
    CONFIRMED_OPEN = "confirmed_open"
    UNTRACKED_OPEN = "untracked_open"
    UNKNOWN = "unknown"
    NOT_SENT = "not_sent"


class EventType(str, Enum):
    EMAIL_SENT = "email_sent"
    PIXEL_OPENED = "pixel_opened"
    CSS_OPENED = "css_opened"
    ASSET_LOADED = "asset_loaded"
    LINK_CLICKED = "link_clicked"
    QR_SCANNED = "qr_scanned"
    ATTACHMENT_OPENED = "attachment_opened"
    CRED_SUBMITTED = "cred_submitted"
    SESSION_CAPTURED = "session_captured"
    CALLBACK_INITIATED = "callback_initiated"
    STAGE_ADVANCED = "stage_advanced"
    TRAINING_ACKNOWLEDGED = "training_acknowledged"
    REPORTED = "reported"


class ChannelCode(str, Enum):
    EMAIL_LINK = "EL"
    EMAIL_PIXEL = "EP"
    CSS_BG = "CSS"
    ASSET = "ASSET"
    QR_CODE = "QR"
    LANDING = "LP"
    CALLBACK = "CB"
    EVILGINX = "EX"
    DOCUMENT = "DOC"


# --- Pydantic models for API layer ---

class Campaign(BaseModel):
    id: str
    name: str
    scenario_type: ScenarioType
    pretext: PretextType
    status: CampaignStatus = CampaignStatus.DRAFT
    config: dict[str, Any] = {}
    gophish_campaign_id: int | None = None
    created_at: datetime
    armed_at: datetime | None = None
    launched_at: datetime | None = None
    closed_at: datetime | None = None


class CampaignCreate(BaseModel):
    name: str
    scenario_type: ScenarioType
    pretext: PretextType
    config: dict[str, Any] = {}
    target_ids: list[str] = []


class Target(BaseModel):
    id: str
    email: str
    first_name: str | None = None
    last_name: str | None = None
    position: str | None = None
    department: str | None = None
    segment: str | None = None
    tags: list[str] = []


class CampaignTarget(BaseModel):
    campaign_id: str
    target_id: str
    status: str = "pending"


class Token(BaseModel):
    token: str
    campaign_id: str
    target_id: str
    channel: ChannelCode
    payload_url: str | None = None
    created_at: datetime


class Event(BaseModel):
    id: str
    token: str
    campaign_id: str
    target_id: str
    event_type: EventType
    channel: ChannelCode
    timestamp: datetime
    source_ip: str | None = None
    user_agent: str | None = None
    metadata: dict[str, Any] = {}


class Submission(BaseModel):
    id: str
    token: str
    campaign_id: str
    target_id: str
    username: str | None = None
    password: str | None = None
    otp: str | None = None
    form_fields: dict[str, Any] = {}
    browser_fingerprint: dict[str, Any] = {}
    geo: dict[str, Any] = {}
    time_on_page: int | None = None
    timestamp: datetime


class Stage(BaseModel):
    id: str
    campaign_id: str
    stage_number: int
    scenario_type: ScenarioType
    config: dict[str, Any] = {}
    trigger_event: EventType | None = None


class TargetStage(BaseModel):
    campaign_id: str
    target_id: str
    current_stage: int = 1
    updated_at: datetime


class PretextTemplate(BaseModel):
    id: str
    name: str
    category: PretextType
    subject: str
    html_body: str
    text_body: str | None = None
    landing_type: str | None = None
    tags: list[str] = []
    created_at: datetime


class EvilginxSession(BaseModel):
    id: str
    campaign_id: str
    target_id: str | None = None
    phishlet: str
    username: str | None = None
    tokens: dict[str, Any] = {}
    cookies: dict[str, Any] = {}
    user_agent: str | None = None
    source_ip: str | None = None
    captured_at: datetime


class CampaignMetrics(BaseModel):
    total_targets: int = 0
    emails_sent: int = 0
    emails_opened: int = 0
    untracked_opens: int = 0
    links_clicked: int = 0
    qr_scanned: int = 0
    attachments_opened: int = 0
    creds_submitted: int = 0
    sessions_captured: int = 0
    callbacks_initiated: int = 0
    training_acknowledged: int = 0
    reported: int = 0

    @property
    def open_rate(self) -> float:
        if not self.emails_sent:
            return 0.0
        return round((self.emails_opened + self.untracked_opens) / self.emails_sent, 4)

    @property
    def click_rate(self) -> float:
        if not self.emails_sent:
            return 0.0
        return round(self.links_clicked / self.emails_sent, 4)

    @property
    def submit_rate(self) -> float:
        if not self.emails_sent:
            return 0.0
        return round(self.creds_submitted / self.emails_sent, 4)

    @property
    def report_rate(self) -> float:
        if not self.emails_sent:
            return 0.0
        return round(self.reported / self.emails_sent, 4)
