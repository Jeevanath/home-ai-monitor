"""Launch on localhost and optionally this machine's Tailscale IPv4 address."""
import argparse
import ipaddress
import socket
import subprocess
from contextlib import ExitStack

import uvicorn
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api.routes import app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tailscale", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    hosts = ["127.0.0.1"]
    if args.tailscale:
        address = subprocess.check_output(["tailscale", "ip", "-4"], text=True).strip()
        if ipaddress.ip_address(address) not in ipaddress.ip_network("100.64.0.0/10"):
            parser.error("No Tailscale IPv4 address available")
        hosts.append(address)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts + ["localhost"])
    with ExitStack() as stack:
        sockets = []
        for host in hosts:
            sockets.append(stack.enter_context(socket.create_server((host, args.port))))
            print(f"http://{host}:{args.port}", flush=True)
        uvicorn.Server(uvicorn.Config(app, proxy_headers=False)).run(sockets=sockets)


if __name__ == "__main__":
    main()
