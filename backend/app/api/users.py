from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import hash_password, role_required
from app.models.user import User
from app.schemas.user import UserCreate, UserOut
from app.services import audit

router = APIRouter(tags=["users"])


@router.get("/users", response_model=list[UserOut])
def list_users(
    user: User = Depends(role_required("owner")), db: Session = Depends(get_db)
) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.clinic_id == user.clinic_id)
            .order_by(User.created_at, User.id)
        )
    )


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    user: User = Depends(role_required("owner")),
    db: Session = Depends(get_db),
) -> User:
    email = body.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )
    new_user = User(
        clinic_id=user.clinic_id,
        name=body.name,
        email=email,
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(new_user)
    db.flush()
    audit.log(
        db,
        clinic_id=user.clinic_id,
        actor_id=user.id,
        action="user.created",
        entity_type="user",
        entity_id=new_user.id,
        meta={"role": body.role},
    )
    db.commit()
    db.refresh(new_user)
    return new_user
