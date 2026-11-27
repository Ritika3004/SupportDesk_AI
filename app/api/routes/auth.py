import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_tenant_db, require_roles
from app.api.schemas import GuestIn, LoginIn, RegisterCompanyIn, TokenOut, UserCreateIn, UserOut
from app.core.config import get_settings
from app.core.db import system_session
from app.core.ratelimit import enforce_rate_limit
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Company, User

router = APIRouter(prefix="/auth", tags=["auth"])


def _ip_key(request: Request, action: str) -> str:
    return f"ip:{request.client.host if request.client else 'na'}:{action}"


@router.post("/register-company", response_model=TokenOut, status_code=201)
async def register_company(body: RegisterCompanyIn, request: Request) -> TokenOut:
    await enforce_rate_limit(
        _ip_key(request, "register"), get_settings().auth_rate_limit_per_minute
    )
    async with system_session() as session:
        company = Company(name=body.company_name, slug=body.company_slug)
        session.add(company)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, "Company slug already taken") from exc
        admin = User(
            company_id=company.id,
            email=body.admin_email.lower(),
            full_name=body.admin_name,
            hashed_password=hash_password(body.admin_password),
            role="admin",
        )
        session.add(admin)
        await session.commit()
        token = create_access_token(admin.id, company.id, admin.role)
        return TokenOut(
            access_token=token, role=admin.role, user_id=admin.id, company_id=company.id
        )


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, request: Request) -> TokenOut:
    await enforce_rate_limit(_ip_key(request, "login"), get_settings().auth_rate_limit_per_minute)
    async with system_session() as session:
        row = (
            await session.execute(
                select(User)
                .join(Company, Company.id == User.company_id)
                .where(Company.slug == body.company_slug, User.email == body.email.lower())
            )
        ).scalar_one_or_none()
    if row is None or not row.is_active or not verify_password(body.password, row.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    token = create_access_token(row.id, row.company_id, row.role)
    return TokenOut(access_token=token, role=row.role, user_id=row.id, company_id=row.company_id)


@router.post("/users", response_model=UserOut, status_code=201)
async def create_user(
    body: UserCreateIn,
    admin: CurrentUser = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> User:
    user = User(
        company_id=admin.company_id,  # always the admin's own company
        email=body.email.lower(),
        full_name=body.full_name,
        hashed_password=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already exists") from exc
    return user


@router.post("/guest", response_model=TokenOut, status_code=201)
async def guest_login(body: GuestIn, request: Request) -> TokenOut:
    """Anonymous visitor session for the embeddable website widget."""
    await enforce_rate_limit(_ip_key(request, "guest"), get_settings().auth_rate_limit_per_minute)
    async with system_session() as session:
        company = (
            await session.execute(select(Company).where(Company.slug == body.company_slug))
        ).scalar_one_or_none()
        if company is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown company")
        user = User(
            company_id=company.id,
            email=f"guest-{secrets.token_hex(6)}@guest.invalid",
            full_name=(body.name or "").strip()[:100],
            hashed_password=hash_password(secrets.token_urlsafe(16)),
            role="customer",
            is_guest=True,
        )
        session.add(user)
        await session.commit()
        token = create_access_token(user.id, company.id, user.role)
        return TokenOut(access_token=token, role=user.role, user_id=user.id, company_id=company.id)


public_router = APIRouter(prefix="/public", tags=["public"])


@public_router.get("/companies/{slug}")
async def public_company(slug: str) -> dict:
    async with system_session() as session:
        company = (
            await session.execute(select(Company).where(Company.slug == slug))
        ).scalar_one_or_none()
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown company")
    return {"name": company.name, "slug": company.slug}
