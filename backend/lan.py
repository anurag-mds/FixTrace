"""Explicit TLS-only startup on one private IPv4 interface."""
from argparse import ArgumentParser
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import os

import uvicorn


def local_address(value):
    address = IPv4Address(value)
    allowed = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if not any(address in IPv4Network(block) for block in allowed):
        raise ValueError("Use a private LAN IPv4 address.")
    return str(address)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("host", type=local_address)
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    if not args.cert.is_file() or not args.key.is_file():
        parser.error("Provide a TLS certificate and key.")
    if args.key.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Keep the LAN private key outside the project.")
    os.environ.pop("FIXTRACE_KEY", None)
    uvicorn.run("backend.main:app",host=args.host,port=8443,proxy_headers=False,
                ssl_certfile=str(args.cert),ssl_keyfile=str(args.key),access_log=False)


if __name__ == "__main__":
    main()
