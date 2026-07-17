from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class DeviceInfo(BaseModel):
    name: str = ""
    os: str = ""
    machine_id: str = ""
    app_version: str = ""


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    device: DeviceInfo = Field(default_factory=DeviceInfo)


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)
