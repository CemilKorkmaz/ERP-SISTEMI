"""Kullanıcı yönetimi (yalnızca admin)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import AuditLog, User
from ..schemas import UserCreateIn, UserOut, UserUpdateIn
from ..security import hash_password, require_roles

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserOut])
async def list_users(
    _: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_session),
) -> list[UserOut]:
    users = (await session.scalars(select(User).order_by(User.id))).all()
    return [UserOut.model_validate(u) for u in users]


@router.post("", response_model=UserOut, status_code=201)
async def create_user(
    payload: UserCreateIn,
    admin: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    exists = await session.scalar(select(User).where(User.username == payload.username))
    if exists:
        raise HTTPException(status_code=409, detail="Bu kullanıcı adı zaten kayıtlı")
    user = User(
        username=payload.username.strip(),
        full_name=payload.full_name,
        role=payload.role,
        password_hash=hash_password(payload.password),
    )
    session.add(user)
    session.add(
        AuditLog(
            username=admin.username,
            action="create_user",
            entity="user",
            detail=f"{user.username} ({user.role})",
        )
    )
    await session.commit()
    await session.refresh(user)
    return UserOut.model_validate(user)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int,
    payload: UserUpdateIn,
    admin: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    changes: list[str] = []
    if payload.full_name is not None:
        user.full_name = payload.full_name
        changes.append("full_name")
    if payload.role is not None:
        user.role = payload.role
        changes.append("role")
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changes.append("is_active")
    if payload.password:
        user.password_hash = hash_password(payload.password)
        changes.append("password")
    session.add(
        AuditLog(
            username=admin.username,
            action="update_user",
            entity=f"user:{user.id}",
            detail=",".join(changes),
        )
    )
    await session.commit()
    await session.refresh(user)
    return UserOut.model_validate(user)
