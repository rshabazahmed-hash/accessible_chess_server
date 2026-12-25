"""Small WebSocket room server for Accessible Chess Stage 3.

Install: pip install fastapi uvicorn
Run locally: uvicorn online_server:app --host 0.0.0.0 --port 8000
For public use, deploy behind HTTPS/WSS (for example on a cloud host).
"""
import asyncio
import secrets
import string
import time
from dataclasses import dataclass, field
from typing import Dict, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI(title="Accessible Chess Match Server")
ROOM_TTL_SECONDS = 15 * 60

@dataclass
class Room:
    code: str
    host: WebSocket
    host_name: str
    guest: Optional[WebSocket] = None
    guest_name: str = ""
    host_color: str = "white"
    guest_color: str = "black"
    created_at: float = field(default_factory=time.time)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

rooms: Dict[str, Room] = {}


def make_code():
    alphabet = string.digits
    for _ in range(100):
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if code not in rooms:
            return code
    raise RuntimeError("Could not allocate a unique room code")


async def send_json(ws: WebSocket, payload):
    await ws.send_json(payload)


@app.get("/")
async def health():
    return {"service": "Accessible Chess", "status": "online"}


@app.websocket("/ws")
async def chess_socket(ws: WebSocket):
    await ws.accept()
    room = None
    player_color = None
    try:
        request = await ws.receive_json()
        action = request.get("type")
        name = str(request.get("name", "")).strip()[:32]
        if not name:
            await send_json(ws, {"type": "error", "message": "Please enter your name."})
            await ws.close()
            return

        if action == "create":
            code = make_code()
            room = Room(code=code, host=ws, host_name=name, host_color="black" if request.get("preferred_color") == "black" else "white")
            rooms[code] = room
            player_color = "white"
            await send_json(ws, {"type": "created", "code": code, "message": "Match created. Share this code with your opponent."})
        elif action == "join":
            code = str(request.get("code", "")).strip()
            room = rooms.get(code)
            if not room or time.time() - room.created_at > ROOM_TTL_SECONDS:
                rooms.pop(code, None)
                await send_json(ws, {"type": "error", "message": "Match not found or the code has expired."})
                await ws.close()
                return
            async with room.lock:
                if room.guest is not None:
                    await send_json(ws, {"type": "error", "message": "This match already has two players."})
                    await ws.close()
                    return
                room.guest = ws
                room.guest_name = name
                guest_preference = "black" if request.get("preferred_color") == "black" else "white"
                room.guest_color = guest_preference if guest_preference != room.host_color else ("black" if room.host_color == "white" else "white")
            player_color = room.guest_color
        else:
            await send_json(ws, {"type": "error", "message": "Unknown request."})
            await ws.close()
            return

        if room.guest is not None:
            await send_json(room.host, {"type": "connected", "color": room.host_color, "name": room.host_name, "opponent": room.guest_name, "code": room.code})
            await send_json(room.guest, {"type": "connected", "color": room.guest_color, "name": room.guest_name, "opponent": room.host_name, "code": room.code})

        while True:
            message = await ws.receive_json()
            msg_type = message.get("type")
            if msg_type == "move" and room.guest is not None:
                target = room.guest if ws is room.host else room.host
                await send_json(target, {"type": "move", "uci": str(message.get("uci", ""))[:5]})
            elif msg_type in ("resign", "draw_offer", "draw_accept") and room.guest is not None:
                target = room.guest if ws is room.host else room.host
                await send_json(target, {"type": msg_type, "name": name})
            elif msg_type == "ping":
                await send_json(ws, {"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if room:
            if room.host is ws:
                if room.guest:
                    try:
                        await send_json(room.guest, {"type": "opponent_disconnected", "name": room.host_name})
                    except Exception:
                        pass
                rooms.pop(room.code, None)
            elif room.guest is ws:
                rooms.pop(room.code, None)
                try:
                    await send_json(room.host, {"type": "opponent_disconnected", "name": name})
                except Exception:
                    pass
