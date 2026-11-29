"""Request and response bodies for the contact form."""
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, EmailStr, Field, field_validator


class SupportTopic(StrEnum):
    GENERAL = "general"
    ACCOUNT = "account"
    SETUP = "setup"  # connecting a system, onboarding
    BILLS = "bills"
    AUTOMATION = "automation"
    PRIVACY = "privacy"
    INSTALLER = "installer"  # installer and partner enquiries


TOPIC_LABELS: dict[SupportTopic, str] = {
    SupportTopic.GENERAL: "General question",
    SupportTopic.ACCOUNT: "Account and sign-in",
    SupportTopic.SETUP: "Connecting my system",
    SupportTopic.BILLS: "Bills and tariff",
    SupportTopic.AUTOMATION: "Automation and safety",
    SupportTopic.PRIVACY: "Privacy and my data",
    SupportTopic.INSTALLER: "Installer or partner enquiry",
}


def _collapse(value: str) -> str:
    """Trim and fold runs of whitespace to one space (single-line fields)."""
    return " ".join(value.split())


class ContactRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    topic: SupportTopic
    subject: str = Field(min_length=3, max_length=150)
    message: str = Field(min_length=20, max_length=5000)
    # Honeypot: hidden from people, filled by naive bots. Any value marks the request as spam.
    website: str = Field(default="", max_length=200)

    @field_validator("name", "subject", mode="before")
    @classmethod
    def _single_line(cls, value: object) -> object:
        return _collapse(value) if isinstance(value, str) else value

    @field_validator("message", mode="before")
    @classmethod
    def _trim(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ContactReceipt(BaseModel):
    reference: str
    created_at: datetime
