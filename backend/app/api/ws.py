import json
from datetime import datetime, timezone
from typing import Optional, Set
import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_from_token_str, get_db
from app.core.security import decode_token
from app.models.table import SessionStatus, TableSession
from app.models.user import User, UserRole
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/ws", tags=["WebSockets"])

KITCHEN_WS_ROLES: Set[UserRole] = {UserRole.chef, UserRole.manager}
WAITER_WS_ROLES: Set[UserRole] = {UserRole.waiter, UserRole.manager}
ADMIN_WS_ROLES: Set[UserRole] = {UserRole.owner, UserRole.manager, UserRole.cashier}


def _extract_ws_token(websocket: WebSocket, query_token: Optional[str]) -> Optional[str]:
    """Extracts JWT from query parameter `token` or `Authorization: Bearer` header."""
    if query_token:
        return query_token.strip()
    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


async def _authenticate_staff_ws(
    websocket: WebSocket,
    token: Optional[str],
    allowed_roles: Set[UserRole],
    db: Session,
) -> Optional[User]:
    """
    Validates staff JWT and role before accepting a WebSocket connection.
    Closes the socket with code 1008 if authentication or authorization fails.
    """
    raw_token = _extract_ws_token(websocket, token)
    if not raw_token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Missing authentication token")
        return None

    try:
        user = get_current_user_from_token_str(raw_token, db)
    except HTTPException as exc:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=exc.detail)
        return None

    user_role = user.role if isinstance(user.role, UserRole) else UserRole(str(user.role))
    if user_role not in allowed_roles:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Insufficient role permissions")
        return None

    return user


async def _authenticate_customer_ws(
    websocket: WebSocket,
    token: Optional[str],
    db: Session,
) -> Optional[TableSession]:
    """
    Validates a customer table session JWT (`type == "session"`) and verifies
    the corresponding TableSession is active in the database.
    """
    raw_token = _extract_ws_token(websocket, token)
    if not raw_token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Missing session token")
        return None

    try:
        payload = decode_token(raw_token)
        if payload.get("type") != "session":
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token type")
            return None
        session_id = int(payload["sub"])
        restaurant_id = int(payload["restaurant_id"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid or expired session token")
        return None

    session = (
        db.query(TableSession)
        .filter(
            TableSession.id == session_id,
            TableSession.restaurant_id == restaurant_id,
            TableSession.status == SessionStatus.active,
        )
        .first()
    )
    if not session:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Active table session not found")
        return None

    return session


async def _listen_with_heartbeat(websocket: WebSocket) -> None:
    """
    Keeps the WebSocket open and responds to client `ping` heartbeats
    until the client disconnects.
    """
    while True:
        raw_message = await websocket.receive_text()
        if raw_message.strip().lower() == "ping":
            await websocket.send_json({
                "event": "pong",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            continue

        try:
            parsed = json.loads(raw_message)
            if isinstance(parsed, dict) and parsed.get("type") == "ping":
                await websocket.send_json({
                    "event": "pong",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
        except (json.JSONDecodeError, TypeError):
            # Ignore non-JSON/unknown client messages on listen-only channels
            pass


async def _handle_staff_ws(
    websocket: WebSocket,
    group: str,
    allowed_roles: Set[UserRole],
    token: Optional[str],
    db: Session,
) -> None:
    user = await _authenticate_staff_ws(websocket, token, allowed_roles, db)
    if not user:
        return

    client_key = f"user:{user.id}"
    await ws_manager.connect_group(
        websocket=websocket,
        restaurant_id=user.restaurant_id,
        group=group,
        client_key=client_key,
    )
    try:
        await _listen_with_heartbeat(websocket)
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect_group(
            websocket=websocket,
            restaurant_id=user.restaurant_id,
            group=group,
            client_key=client_key,
        )


@router.websocket("/kitchen")
async def kitchen_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> None:
    """Real-time WebSocket feed for Kitchen Display staff (chef, manager)."""
    await _handle_staff_ws(websocket, "kitchen", KITCHEN_WS_ROLES, token, db)


@router.websocket("/waiter")
async def waiter_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> None:
    """Real-time WebSocket feed for Waiter Portal staff (waiter, manager)."""
    await _handle_staff_ws(websocket, "waiter", WAITER_WS_ROLES, token, db)


@router.websocket("/admin")
async def admin_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> None:
    """Real-time WebSocket feed for Admin staff (owner, manager, cashier)."""
    await _handle_staff_ws(websocket, "admin", ADMIN_WS_ROLES, token, db)


@router.websocket("/customer")
async def customer_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(None),
    client_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> None:
    """Real-time WebSocket feed for customer order tracking within a table session."""
    session = await _authenticate_customer_ws(websocket, token, db)
    if not session:
        return

    client_key = f"session:{session.id}:{client_id.strip() if client_id else 'default'}"
    await ws_manager.connect_customer_session(
        websocket=websocket,
        restaurant_id=session.restaurant_id,
        session_id=session.id,
        client_key=client_key,
    )
    try:
        await _listen_with_heartbeat(websocket)
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect_customer_session(
            websocket=websocket,
            restaurant_id=session.restaurant_id,
            session_id=session.id,
            client_key=client_key,
        )
