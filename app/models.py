"""Pydantic schema for the incoming webhook payload.

The order of the fields matters: when several required fields are missing, the
first one in this order is the one reported as `missing_field`.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

Tier = Literal["starter", "pro", "business", "enterprise"]
Channel = Literal["email", "chat", "phone"]


class Ticket(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=10_000)
    customer_tier: Tier
    channel: Channel
    customer_id: Optional[str] = Field(default=None, max_length=50)
    # Optional wording request from the support agent for a re-draft ("shorter", "ask which account type"). It is
    # not stored and never reaches the rules or the search: it can only steer the model's wording (see model_stage).
    agent_note: Optional[str] = Field(default=None, max_length=300)


class WebhookEvent(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    ticket: Ticket
