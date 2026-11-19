"""Tenant-resolution middleware.

Establishes the ambient :class:`TenantContext` for each request so tenant-aware
repositories, caches and loggers scope automatically. Resolution order

1. ``X-Tenant-ID`` header (integer tenant id) — the fast path used by the SPA
   and service-to-service calls behind the gateway.
2. ``X-Tenant`` + ``X-Organization`` slugs — resolved to a tenant id via the DB.
3. ``Host`` header matched against a verified custom domain.

Absent any of these the request runs with **no tenant context** — exactly the
pre-Phase-8 behaviour — so every legacy route keeps working unchanged. The
middleware never rejects a request; enforcement is the repositories' job.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from backend.app.services.saas import context as tenant_context


class TenantMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        ctx = self._resolve(request)
        token = tenant_context.set_context(ctx) if ctx else None
        if ctx:
            request.state.tenant_context = ctx
        try:
            return await call_next(request)
        finally:
            if token is not None:
                tenant_context.reset_context(token)

    def _resolve(self, request: Request):
        authorization = request.headers.get("authorization")
        if not authorization or not authorization.lower().startswith("bearer "):
            return None
        from backend.app.db.database import SessionLocal
        from backend.app.core.security import ALGORITHM, SECRET_KEY
        from backend.app.models.user import User
        from backend.app.services.rbac import user_role_names
        from backend.app.services.saas.provisioning import resolve_user_tenant
        from jose import jwt

        db = SessionLocal()
        try:
            payload = jwt.decode(
                authorization.split(" ", 1)[1],
                SECRET_KEY,
                algorithms=[ALGORITHM],
            )
            email = payload.get("sub")
            if not email:
                return None
            user = db.query(User).filter(User.email == email).first()
            if user is None:
                return None
            tenant = resolve_user_tenant(db, user)
            if tenant is None:
                return None
            roles = set(user_role_names(db, user))
            return tenant_context.TenantContext(
                tenant_id=tenant.id,
                organization_id=tenant.organization_id,
                user_id=user.id,
                is_superadmin="platform_admin" in roles,
            )
        except Exception:
            return None
        finally:
            db.close()
