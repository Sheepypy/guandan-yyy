"""启动掼蛋后端服务。依赖优先从工程内 .pydeps 加载。"""

import os
import socket
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".pydeps"))

import uvicorn  # noqa: E402

def start_discovery_responder(http_port):
    """Answer the phone's UDP probe so the APK can find this backend on the LAN by itself."""
    def serve():
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("0.0.0.0", 8014))
            while True:
                data, addr = sock.recvfrom(64)
                if data.strip() == b"GUANDAN_CAPTURE?":
                    sock.sendto(f"GUANDAN_CAPTURE {http_port}".encode(), addr)
        except OSError as error:
            print(f"LAN discovery disabled: {error}", flush=True)

    threading.Thread(target=serve, name="lan-discovery", daemon=True).start()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8011"))
    start_discovery_responder(port)
    uvicorn.run(
        "src.api.app:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=port,
        reload=False,
    )
