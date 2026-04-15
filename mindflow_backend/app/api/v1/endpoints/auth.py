from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import get_password_hash, verify_password, create_access_token
from app.db.session import get_db
from app.models.models import User
from app.schemas.schemas import (
    RegisterRequest, LoginRequest, OAuthTokenRequest, TokenResponse, UserResponse
)
import httpx

router = APIRouter()

async def _get_user_by_email(email: str, db: AsyncSession) -> User | None:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()

@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    existing = await _get_user_by_email(body.email, db)
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(
        email=body.email,
        hashed_password=get_password_hash(body.password),
        first_name=body.first_name or "",
        auth_provider="email",
    )
    db.add(user)
    await db.flush()
    
    return TokenResponse(access_token=create_access_token(user.id), user=UserResponse.model_validate(user))

@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await _get_user_by_email(body.email, db)
    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account disabled")
        
    return TokenResponse(access_token=create_access_token(user.id), user=UserResponse.model_validate(user))

@router.post("/oauth", response_model=TokenResponse)
async def oauth_login(body: OAuthTokenRequest, db: AsyncSession = Depends(get_db)):
    # Верификация токена через API провайдера (Google/Apple)
    url = "https://www.googleapis.com/oauth2/v3/userinfo" if body.provider == "google" else "https://appleid.apple.com/auth/userinfo"
    
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {body.token}"})
            if resp.status_code != 200:
                raise HTTPException(status_code=401, detail="Invalid provider token")
            data = resp.json()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OAuth verification failed: {str(e)}")

    email = data.get("email")
    if not email:
        raise HTTPException(status_code=400, detail="Email not provided by provider")

    user = await _get_user_by_email(email, db)
    if not user:
        # Автоматическая регистрация при первом входе через OAuth
        user = User(
            email=email,
            hashed_password=get_password_hash(data.get("sub", "")), # dummy hash
            first_name=data.get("name", {}).get("firstName", "") or data.get("given_name", ""),
            auth_provider=body.provider,
            is_active=True,
        )
        db.add(user)
        await db.flush()
    else:
        user.auth_provider = body.provider

    return TokenResponse(access_token=create_access_token(user.id), user=UserResponse.model_validate(user))