"""Who's calling: the Supabase access token the dashboard sends with each request."""

from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from config import SUPABASE_URL

# Supabase signs access tokens with a key pair and publishes the public half here.
# The client caches the keys and refetches when it meets a new one.
_keys = jwt.PyJWKClient(f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json")
_bearer = HTTPBearer(auto_error=False)


class User(BaseModel):
    id: UUID
    # The token's claims, handed to Postgres so row-level security knows who this is
    claims: dict[str, Any]


def verify(token: str) -> User:
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            _keys.get_signing_key_from_jwt(token).key,
            algorithms=["ES256", "RS256"],
            audience="authenticated",
        )
    except jwt.PyJWKClientConnectionError as error:
        raise HTTPException(
            503, "Can't reach Supabase to check the sign-in."
        ) from error
    except jwt.PyJWTError as error:
        raise HTTPException(401, "Your sign-in has expired. Sign in again.") from error
    return User(id=UUID(claims["sub"]), claims=claims)


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise HTTPException(401, "Sign in first.")
    return verify(credentials.credentials)


def user_from_query(access_token: Annotated[str | None, Query()] = None) -> User:
    """For URLs an <img> loads, which can't send headers."""
    if access_token is None:
        raise HTTPException(401, "Sign in first.")
    return verify(access_token)


CurrentUser = Annotated[User, Depends(current_user)]
