from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class CommentSchema(BaseModel):
    """Webhook payload. All four fields are required and must be non-empty."""
    comment_id: str
    post_id: str
    author: str
    content: str = Field(max_length=2000)

    @field_validator("comment_id", "post_id", "author", "content", mode="before")
    @classmethod
    def _non_empty(cls, v, info):
        if isinstance(v, int):
            v = str(v)
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f"'{info.field_name}' must be a non-empty string")
        return v.strip()


class SettingsSchema(BaseModel):
    auto_reply_enabled: Optional[bool] = None
    tone: Optional[Literal["friendly", "professional", "concise"]] = None
    language: Optional[Literal["auto", "English", "Korean"]] = None
    max_chars: Optional[int] = Field(default=None, ge=50, le=2000)
    signature: Optional[str] = Field(default=None, max_length=200)
