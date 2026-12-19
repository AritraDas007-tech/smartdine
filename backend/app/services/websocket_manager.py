from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from fastapi import WebSocket


class WebSocketManager:
    """
    Manages tenant-isolated native FastAPI WebSocket connections across
    staff groups (kitchen, waiter, admin) and customer table sessions.
    """

    VALID_STAFF_GROUPS = {"kitchen", "waiter", "admin"}

    def __init__(self) -> None:
        # restaurant_id -> group_name -> client_key -> WebSocket
        self._group_connections: Dict[int, Dict[str, Dict[str, WebSocket]]] = {}
        # restaurant_id -> session_id -> client_key -> WebSocket
        self._session_connections: Dict[int, Dict[int, Dict[str, WebSocket]]] = {}

    async def connect_group(
        self,
        websocket: WebSocket,
        restaurant_id: int,
        group: str,
        client_key: str,
    ) -> None:
        """
        Accepts and registers a staff WebSocket under (restaurant_id, group, client_key).
        Replaces any existing duplicate connection for the same client_key.
        """
        if group not in self.VALID_STAFF_GROUPS:
            raise ValueError(f"Unsupported WebSocket group: {group}")

        await websocket.accept()

        rest_groups = self._group_connections.setdefault(restaurant_id, {})
        group_clients = rest_groups.setdefault(group, {})

        existing = group_clients.get(client_key)
        if existing is not None and existing is not websocket:
            try:
                await existing.close(code=1000, reason="Replaced by new connection")
            except Exception:
                pass

        group_clients[client_key] = websocket

    async def connect_customer_session(
        self,
        websocket: WebSocket,
        restaurant_id: int,
        session_id: int,
        client_key: str,
    ) -> None:
        """
        Accepts and registers a customer WebSocket under (restaurant_id, session_id, client_key).
        Replaces any existing duplicate connection for the same client_key.
        """
        await websocket.accept()

        rest_sessions = self._session_connections.setdefault(restaurant_id, {})
        session_clients = rest_sessions.setdefault(session_id, {})

        existing = session_clients.get(client_key)
        if existing is not None and existing is not websocket:
            try:
                await existing.close(code=1000, reason="Replaced by new connection")
            except Exception:
                pass

        session_clients[client_key] = websocket

    def disconnect_group(
        self,
        websocket: WebSocket,
        restaurant_id: int,
        group: str,
        client_key: str,
    ) -> None:
        """Safely removes a staff WebSocket if it matches the currently registered socket."""
        rest_groups = self._group_connections.get(restaurant_id)
        if not rest_groups:
            return
        group_clients = rest_groups.get(group)
        if not group_clients:
            return

        if group_clients.get(client_key) is websocket:
            del group_clients[client_key]

        if not group_clients:
            del rest_groups[group]
        if not rest_groups:
            del self._group_connections[restaurant_id]

    def disconnect_customer_session(
        self,
        websocket: WebSocket,
        restaurant_id: int,
        session_id: int,
        client_key: str,
    ) -> None:
        """Safely removes a customer WebSocket if it matches the currently registered socket."""
        rest_sessions = self._session_connections.get(restaurant_id)
        if not rest_sessions:
            return
        session_clients = rest_sessions.get(session_id)
        if not session_clients:
            return

        if session_clients.get(client_key) is websocket:
            del session_clients[client_key]

        if not session_clients:
            del rest_sessions[session_id]
        if not rest_sessions:
            del self._session_connections[restaurant_id]

    @staticmethod
    def build_event(event_type: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Builds a standardized JSON event envelope."""
        return {
            "event": event_type,
            "data": data,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    async def broadcast_to_group(
        self,
        restaurant_id: int,
        group: str,
        event_type: str,
        data: Dict[str, Any],
    ) -> int:
        """
        Broadcasts an event to all connected clients in a restaurant's staff group.
        Cleans up any broken connections encountered during send.
        Returns the count of successfully notified clients.
        """
        group_clients = self._group_connections.get(restaurant_id, {}).get(group)
        if not group_clients:
            return 0

        payload = self.build_event(event_type, data)
        stale: List[Tuple[str, WebSocket]] = []
        sent_count = 0

        for client_key, ws in list(group_clients.items()):
            try:
                await ws.send_json(payload)
                sent_count += 1
            except Exception:
                stale.append((client_key, ws))

        for client_key, ws in stale:
            self.disconnect_group(ws, restaurant_id, group, client_key)

        return sent_count

    async def broadcast_to_groups(
        self,
        restaurant_id: int,
        groups: Iterable[str],
        event_type: str,
        data: Dict[str, Any],
    ) -> int:
        """Broadcasts the same event to multiple staff groups within a restaurant."""
        total = 0
        for group in groups:
            total += await self.broadcast_to_group(restaurant_id, group, event_type, data)
        return total

    async def broadcast_to_customer_session(
        self,
        restaurant_id: int,
        session_id: int,
        event_type: str,
        data: Dict[str, Any],
    ) -> int:
        """
        Broadcasts an event to all connected clients in a specific table session
        within the given restaurant.
        """
        session_clients = self._session_connections.get(restaurant_id, {}).get(session_id)
        if not session_clients:
            return 0

        payload = self.build_event(event_type, data)
        stale: List[Tuple[str, WebSocket]] = []
        sent_count = 0

        for client_key, ws in list(session_clients.items()):
            try:
                await ws.send_json(payload)
                sent_count += 1
            except Exception:
                stale.append((client_key, ws))

        for client_key, ws in stale:
            self.disconnect_customer_session(ws, restaurant_id, session_id, client_key)

        return sent_count

    async def emit_order_created(
        self,
        restaurant_id: int,
        order_data: Dict[str, Any],
    ) -> None:
        """Notifies kitchen and admin groups when a new order is placed."""
        await self.broadcast_to_groups(
            restaurant_id=restaurant_id,
            groups=("kitchen", "admin"),
            event_type="order_created",
            data=order_data,
        )

    async def emit_order_status_changed(
        self,
        restaurant_id: int,
        table_session_id: int,
        new_status: str,
        order_data: Dict[str, Any],
    ) -> None:
        """
        Dispatches status-specific events to kitchen/waiter groups and
        `order_status_changed` to the originating customer table session.
        """
        status_group_events = {
            "ACCEPTED": [("kitchen", "order_accepted")],
            "PREPARING": [("kitchen", "order_preparing")],
            "READY": [("kitchen", "order_ready"), ("waiter", "order_ready")],
            "SERVED": [("waiter", "order_served"), ("admin", "order_served")],
        }

        for group, event_name in status_group_events.get(new_status, []):
            await self.broadcast_to_group(
                restaurant_id=restaurant_id,
                group=group,
                event_type=event_name,
                data=order_data,
            )

        await self.broadcast_to_customer_session(
            restaurant_id=restaurant_id,
            session_id=table_session_id,
            event_type="order_status_changed",
            data=order_data,
        )

    async def emit_payment_completed(
        self,
        restaurant_id: int,
        table_session_id: int,
        payment_data: Dict[str, Any],
        order_data: Dict[str, Any],
    ) -> None:
        """
        Broadcasts `payment_completed` and `order_completed` to admin, waiter,
        and the originating customer table session.
        """
        await self.broadcast_to_groups(
            restaurant_id=restaurant_id,
            groups=("admin", "waiter"),
            event_type="payment_completed",
            data=payment_data,
        )
        await self.broadcast_to_groups(
            restaurant_id=restaurant_id,
            groups=("admin", "waiter"),
            event_type="order_completed",
            data=order_data,
        )
        await self.broadcast_to_customer_session(
            restaurant_id=restaurant_id,
            session_id=table_session_id,
            event_type="payment_completed",
            data=payment_data,
        )
        await self.broadcast_to_customer_session(
            restaurant_id=restaurant_id,
            session_id=table_session_id,
            event_type="order_completed",
            data=order_data,
        )

    def get_group_connection_count(self, restaurant_id: int, group: str) -> int:
        """Returns the number of active connections in a restaurant staff group."""
        return len(self._group_connections.get(restaurant_id, {}).get(group, {}))

    def get_session_connection_count(self, restaurant_id: int, session_id: int) -> int:
        """Returns the number of active connections for a customer table session."""
        return len(self._session_connections.get(restaurant_id, {}).get(session_id, {}))


# Singleton WebSocket manager instance shared across routers
ws_manager = WebSocketManager()
