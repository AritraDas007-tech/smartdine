from typing import Generator, List, Union
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import decode_token
from app.models.user import User, UserRole

# Reusable HTTP Bearer auth scheme
security_scheme = HTTPBearer(auto_error=True)


def get_db() -> Generator[Session, None, None]:
    """Database session dependency generator."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user_from_token_str(token: str, db: Session) -> User:
    """Helper to validate token string and return authenticated active User."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = decode_token(token)
        token_type = payload.get("type")
        if token_type != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type",
                headers={"WWW-Authenticate": "Bearer"},
            )

        user_id_raw = payload.get("sub")
        if user_id_raw is None:
            raise credentials_exception
        user_id = int(user_id_raw)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except (jwt.PyJWTError, ValueError):
        raise credentials_exception

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )

    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme),
    db: Session = Depends(get_db)
) -> User:
    """Validates the Bearer access token and returns the authenticated User."""
    return get_current_user_from_token_str(credentials.credentials, db)


def require_roles(*allowed_roles: Union[UserRole, str]):
    """
    Reusable dependency ensuring the current user possesses one of the allowed roles.
    Example: Depends(require_roles(UserRole.owner, UserRole.manager))
    """
    role_values = {
        r.value if isinstance(r, UserRole) else str(r)
        for r in allowed_roles
    }

    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        user_role_value = (
            current_user.role.value
            if isinstance(current_user.role, UserRole)
            else str(current_user.role)
        )
        if user_role_value not in role_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation not permitted. Required roles: {', '.join(sorted(role_values))}",
            )
        return current_user

    return role_checker


def verify_restaurant_access(
    restaurant_id: int,
    current_user: User = Depends(get_current_user)
) -> User:
    """
    Enforces multi-tenant isolation: ensures the authenticated user
    can only view or mutate data belonging to their own restaurant.
    """
    if current_user.restaurant_id != restaurant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to another restaurant's data is forbidden",
        )
    return current_user

def get_public_user(credentials: HTTPAuthorizationCredentials = Depends(security_scheme)) -> dict:
    """
    Validates the customer table-session JWT (type "session") from the Bearer header.
    Returns the session claims. Staff access tokens are rejected by the type check.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate session token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except (jwt.PyJWTError, ValueError):
        raise credentials_exception

    if payload.get("type") != "session":
        raise credentials_exception
    try:
        return {
            "session_id": int(payload["sub"]),
            "restaurant_id": int(payload["restaurant_id"]),
            "table_id": int(payload["table_id"]),
        }
    except (KeyError, TypeError, ValueError):
        raise credentials_exception
