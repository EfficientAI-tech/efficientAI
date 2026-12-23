"""
Local email/password provider.

Verifies app-signed JWTs minted by the `/auth/login` endpoint. The login
endpoint itself lives in `app.api.v1.routes.auth` and uses
`app.core.password.verify_password` for the bcrypt check.

Enabled by listing `local_password` in `auth.providers` in config.yml. No
license check - this is available in OSS to give self-hosters a way to log in
without an external IdP.
"""

from __future__ import annotations

from uuid import UUID

from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session

from app.core.auth.org_access import ensure_organization_active
from app.core.auth.principal import AuthMethod, Principal
from app.core.auth.providers import AuthError, AuthProvider, RawCredential
from app.core.auth.tokens import ISSUER, decode_access_token
from app.core.auth.token_revocation import is_access_jti_revoked


class LocalPasswordProvider(AuthProvider):
    """Verifies Bearer tokens issued by the local /auth/login endpoint."""

    name = "local_password"

    def accepts(self, cred: RawCredential) -> bool:
        if not cred.bearer_token:
            return False
        # Only claim this token if it was minted by us. We peek at the
        # unverified issuer claim; integrity is checked below.
        try:
            import jwt as pyjwt
            unverified = pyjwt.decode(cred.bearer_token, options={"verify_signature": False})
            return unverified.get("iss") == ISSUER
        except Exception:
            return False

    def authenticate(self, cred: RawCredential, db: Session) -> Principal:
        if not cred.bearer_token:
            raise AuthError("Bearer token is required")

        try:
            claims = decode_access_token(cred.bearer_token)
        except JWTError as e:
            raise AuthError(f"Invalid token: {e}")

        try:
            user_id = UUID(claims["sub"])
            org_id = UUID(claims["org_id"])
        except (KeyError, ValueError) as e:
            raise AuthError(f"Malformed token: {e}")

        jti = claims.get("jti")
        if jti and is_access_jti_revoked(jti):
            raise AuthError("Token has been revoked")

        # Confirm the user still exists and is active.
        from app.models.database import OrganizationMember, User

        user = db.query(User).filter(User.id == user_id, User.is_active == True).first()  # noqa: E712
        if not user:
            raise AuthError("User no longer active")

        from app.core.auth.org_credentials import get_credential, resolve_session_epoch

        member = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.user_id == user_id,
                OrganizationMember.organization_id == org_id,
            )
            .first()
        )
        if not member:
            raise AuthError("User is not a member of this organization")

        credential = get_credential(db, user_id=user_id, organization_id=org_id)
        token_epoch = int(claims.get("session_epoch", 0) or 0)
        user_epoch = resolve_session_epoch(credential, user)
        if token_epoch != user_epoch:
            raise AuthError("Session expired — please sign in again")

        ensure_organization_active(db, org_id)

        return Principal(
            organization_id=org_id,
            auth_method=AuthMethod.LOCAL_PASSWORD,
            user_id=user_id,
            email=claims.get("email") or user.email,
            token_sub=claims.get("sub"),
        )
