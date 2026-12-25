"""Accessible Chess WebSocket server with reconnectable in-memory rooms.
Rooms survive player disconnects and retain the move log while this service process stays alive.
A server restart (including a host restart) still clears rooms; use persistent storage for restart-proof recovery.
"""
import asyncio, secrets, string, time
from dataclasses import dataclass, field
from typing import Dict, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI(title="Accessible Chess Match Server")
ROOM_TTL_SECONDS = 60 * 60
RECONNECT_GRACE_SECONDS = 10 * 60

@dataclass
class Room:
    code: str
    host_name: str
    host_color: str
    host_token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    guest_name: str = ""
    guest_color: str = "black"
    guest_token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    host: Optional[WebSocket] = None
    guest: Optional[WebSocket] = None
    created_at: float = field(default_factory=time.time)
    last_activity: float = field(default_factory=time.time)
    moves: list = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

rooms: Dict[str, Room] = {}

def make_code():
    for _ in range(100):
        code = ''.join(secrets.choice(string.digits) for _ in range(6))
        if code not in rooms:
            return code
    raise RuntimeError('Could not allocate a unique room code')

async def safe_send(ws, payload):
    if ws:
        try: await ws.send_json(payload)
        except Exception: pass

@app.get('/')
async def health():
    return {'service': 'Accessible Chess', 'status': 'online'}

@app.websocket('/ws')
async def chess_socket(ws: WebSocket):
    await ws.accept()
    room = None; role = None; name = ''
    try:
        req = await ws.receive_json(); action = req.get('type')
        name = str(req.get('name', '')).strip()[:32]
        if action == 'create':
            if not name:
                await safe_send(ws, {'type':'error','message':'Please enter your name.'}); return
            code = make_code()
            room = Room(code=code, host_name=name, host_color='black' if req.get('preferred_color') == 'black' else 'white', host=ws)
            rooms[code] = room; role = 'host'
            await safe_send(ws, {'type':'created','code':code,'resume_token':room.host_token,'message':'Match created. Share this code with your opponent.'})
        elif action == 'join':
            code = str(req.get('code','')).strip(); room = rooms.get(code)
            if not room or time.time()-room.created_at > ROOM_TTL_SECONDS:
                rooms.pop(code, None); await safe_send(ws, {'type':'error','message':'Match not found or the code has expired.'}); return
            async with room.lock:
                if room.guest_name:
                    await safe_send(ws, {'type':'error','message':'This match already has two players.'}); return
                room.guest_name = name
                pref = 'black' if req.get('preferred_color') == 'black' else 'white'
                room.guest_color = pref if pref != room.host_color else ('black' if room.host_color == 'white' else 'white')
                room.guest = ws; room.last_activity = time.time(); role = 'guest'
            await safe_send(ws, {'type':'joined','code':code,'resume_token':room.guest_token})
            await safe_send(room.host, {'type':'opponent_connected','name':name})
            await safe_send(room.host, {'type':'connected','color':room.host_color,'name':room.host_name,'opponent':room.guest_name,'code':code,'resume_token':room.host_token})
            await safe_send(ws, {'type':'connected','color':room.guest_color,'name':room.guest_name,'opponent':room.host_name,'code':code,'resume_token':room.guest_token})
        elif action == 'resume':
            code = str(req.get('code','')).strip(); token = str(req.get('resume_token',''))
            room = rooms.get(code)
            if not room or time.time()-room.last_activity > RECONNECT_GRACE_SECONDS:
                await safe_send(ws, {'type':'error','message':'This match is no longer available. Please create a new match.'}); return
            if secrets.compare_digest(token, room.host_token): role='host'; old=room.host; room.host=ws; name=room.host_name; color=room.host_color; opponent=room.guest_name
            elif room.guest_name and secrets.compare_digest(token, room.guest_token): role='guest'; old=room.guest; room.guest=ws; name=room.guest_name; color=room.guest_color; opponent=room.host_name
            else:
                await safe_send(ws, {'type':'error','message':'Reconnect credentials are invalid.'}); return
            room.last_activity=time.time()
            if old and old is not ws: await safe_send(old, {'type':'replaced','message':'This player reconnected from another connection.'})
            await safe_send(ws, {'type':'resumed','code':code,'color':color,'name':name,'opponent':opponent,'moves':room.moves,'message':'Reconnected. Restoring match moves.'})
            await safe_send(room.guest if role=='host' else room.host, {'type':'opponent_reconnected','name':name})
        else:
            await safe_send(ws, {'type':'error','message':'Unknown request.'}); return

        while True:
            msg = await ws.receive_json(); typ = msg.get('type'); room.last_activity=time.time()
            target = room.guest if role=='host' else room.host
            if typ == 'move':
                uci = str(msg.get('uci',''))[:5]
                if len(uci) not in (4,5): continue
                room.moves.append(uci)
                await safe_send(target, {'type':'move','uci':uci})
                await safe_send(ws, {'type':'move_ack','ply':len(room.moves)})
            elif typ in ('resign','draw_offer','draw_accept'):
                await safe_send(target, {'type':typ,'name':name})
            elif typ == 'ping': await safe_send(ws, {'type':'pong'})
    except WebSocketDisconnect: pass
    except Exception: pass
    finally:
        if room and role:
            if role == 'host' and room.host is ws: room.host=None
            elif role == 'guest' and room.guest is ws: room.guest=None
            room.last_activity=time.time()
            other = room.guest if role=='host' else room.host
            await safe_send(other, {'type':'opponent_disconnected','name':name,'reconnect_seconds':RECONNECT_GRACE_SECONDS})
