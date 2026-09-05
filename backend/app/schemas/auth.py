from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class ClinicBrief(BaseModel):
    id: int
    name: str


class AuthUser(BaseModel):
    id: int
    name: str
    email: str
    role: str
    clinic: ClinicBrief


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: AuthUser
