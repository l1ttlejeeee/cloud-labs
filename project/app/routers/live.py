"""WebSocket: живі оновлення дошки та присутність учасників."""
from __future__ import annotations

import asyncio
import secrets

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from ..access import membership
from ..security import decode_token

router = APIRouter()
HEARTBEAT = 20  # с: клієнт надсилає ping, а сервер оновлює присутність


def _is_member(app, board_id: int, user_id: int) -> bool:
    with app.state.sessionmaker() as db:
        return membership(db, board_id, user_id) is not None


@router.websocket("/ws/boards/{board_id}")
async def board_socket(websocket: WebSocket, board_id: int, token: str = ""):
    app = websocket.app
    # Браузер не може додати заголовок Authorization до WebSocket, тому токен передається в запиті.
    user_id = decode_token(token, app.state.settings.jwt_secret)
    if user_id is None or not await run_in_threadpool(_is_member, app, board_id, user_id):
        await websocket.close(code=4403)
        return
    await websocket.accept()
    hub, broker = app.state.hub, app.state.broker
    conn = f"{user_id}:{secrets.token_hex(4)}"
    hub.add(board_id, websocket)

    async def announce() -> None:
        online = await broker.online(board_id)
        await run_in_threadpool(broker.publish, board_id, {"type": "presence", "board_id": board_id,
                                                           "data": {"online": online}})

    await broker.touch(board_id, conn)
    await websocket.send_json({"type": "hello", "data": {"instance": app.state.settings.instance, "broker": broker.kind}})
    await announce()
    try:
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=HEARTBEAT * 2)
            except asyncio.TimeoutError:
                pass
            await broker.touch(board_id, conn)
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(board_id, websocket)
        await broker.leave(board_id, conn)
        await announce()
