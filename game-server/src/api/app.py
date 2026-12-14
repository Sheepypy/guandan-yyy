"""Computer-side capture and recognition monitor."""

import os
import socket
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .capture_monitor import router as capture_router
from .mobile_assist import router as mobile_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.discovery = {"available": False, "reason": None}
    host = os.getenv("HOST", "0.0.0.0")
    sock = None
    if host in ("127.0.0.1", "localhost", "::1"):
        app.state.discovery["reason"] = "loopback_only"
    else:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("0.0.0.0", 8014))
            sock.settimeout(0.5)
            port = int(os.getenv("PORT", "8012"))
            app.state.discovery["available"] = True
            def serve():
                while app.state.discovery["available"]:
                    try:
                        data, addr = sock.recvfrom(64)
                        if data.strip() == b"GUANDAN_CAPTURE?":
                            sock.sendto(f"GUANDAN_CAPTURE {port}".encode(), addr)
                    except socket.timeout:
                        continue
                    except OSError:
                        if app.state.discovery["available"]:
                            app.state.discovery.update(available=False, reason="socket_error")
                        break
            threading.Thread(target=serve, name="lan-discovery", daemon=True).start()
        except OSError as error:
            if sock is not None:
                sock.close()
                sock = None
            app.state.discovery["reason"] = "bind_failed"
            print(f"LAN discovery disabled (UDP 8014): {error}", flush=True)
    try:
        yield
    finally:
        app.state.discovery["available"] = False
        if sock is not None:
            sock.close()


app = FastAPI(title="牌桌助手监控服务", version="1.0.0", lifespan=lifespan)


@app.get("/api/mobile/discovery-status")
def discovery_status():
    return app.state.discovery

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(capture_router)
app.include_router(mobile_router, prefix="/api/mobile")
# Compatibility with older Android capture and health requests.
app.include_router(mobile_router, include_in_schema=False)
