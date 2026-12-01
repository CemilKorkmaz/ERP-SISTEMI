"""Giriş / oturum işlemleri.

İki uç nokta vardır ve **aynı** kimlik doğrulama mantığını kullanır:

* `POST /api/auth/login` — JSON gövde. Web arayüzü (React) bunu kullanır.
* `POST /api/auth/token` — OAuth2 "password" akışı (form-urlencoded).
  Swagger UI'daki **Authorize** düğmesi bu ucu kullanır; kullanıcı adı/şifre
  girildiğinde token otomatik alınır ve sonraki isteklerde `Bearer` başlığı eklenir.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import AuditLog, User, utcnow
from ..schemas import LoginIn, TokenOut, UserOut
from ..security import create_access_token, get_current_user, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def _authenticate(username: str, password: str, session: AsyncSession) -> TokenOut:
    """Kullanıcı adı/şifre doğrular, denetim kaydı yazar ve JWT üretir."""
    user = await session.scalar(select(User).where(User.username == username.strip()))
    if user is None or not verify_password(password, user.password_hash):
        # Aynı mesaj: kullanıcı adının varlığını sızdırmayız.
        raise HTTPException(
            status_code=401,
            detail="Kullanıcı adı veya şifre hatalı",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Hesabınız devre dışı")

    user.last_login = utcnow()
    session.add(
        AuditLog(
            username=user.username,
            action="login",
            entity="user",
            detail=f"role={user.role}",
        )
    )
    await session.commit()

    token, expires_in = create_access_token(user)
    return TokenOut(
        access_token=token,
        expires_in=expires_in,
        user=UserOut.model_validate(user),
    )


@router.post(
    "/login",
    response_model=TokenOut,
    summary="Giriş (JSON) — web arayüzü",
    description=(
        "Gövdede JSON bekler: `{\"username\": \"admin\", \"password\": \"admin123\"}`. "
        "Dönen `access_token` değeri `Authorization: Bearer <token>` başlığında kullanılır."
    ),
)
async def login(payload: LoginIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    return await _authenticate(payload.username, payload.password, session)


@router.post(
    "/token",
    response_model=TokenOut,
    summary="Giriş (OAuth2 password flow) — Swagger 'Authorize'",
    description=(
        "Form-urlencoded bekler (OAuth2 standardı). Swagger UI sağ üstteki **Authorize** "
        "düğmesi bu ucu kullanır; kullanıcı adı ve şifre yeterlidir, "
        "`client_id`/`client_secret` boş bırakılabilir."
    ),
)
async def token(
    form: OAuth2PasswordRequestForm = Depends(),
    session: AsyncSession = Depends(get_session),
) -> TokenOut:
    return await _authenticate(form.username, form.password, session)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)
