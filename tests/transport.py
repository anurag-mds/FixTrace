"""Local transport test using a temporary certificate, never a LAN listener."""
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import tempfile
import time

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from support import env, art
sys.path.insert(0,str(Path.cwd()))
from backend.lan import local_address

assert local_address("192.168.1.42")=="192.168.1.42"
for address in ("0.0.0.0","203.0.113.5","127.0.0.1"):
    try:
        local_address(address)
    except ValueError:
        continue
    raise AssertionError("Invalid bind address accepted")

with tempfile.TemporaryDirectory(dir=art) as folder:
    key=ec.generate_private_key(ec.SECP256R1())
    name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,"localhost")])
    now=datetime.now(timezone.utc)
    cert=(x509.CertificateBuilder().issuer_name(name).subject_name(name)
          .public_key(key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(minutes=10))
          .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]),False)
          .sign(key,hashes.SHA256()))
    private=Path(folder)/"temporary.key"
    public=Path(folder)/"temporary.crt"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    public.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    context=ssl.create_default_context(cafile=str(public))
    proc=subprocess.Popen([sys.executable,"-m","uvicorn","backend.main:app","--host","127.0.0.1",
                           "--port","8128","--no-proxy-headers","--ssl-certfile",str(public),
                           "--ssl-keyfile",str(private),"--log-level","warning"],env=env)
    try:
        with httpx.Client(base_url="https://127.0.0.1:8128",verify=context,trust_env=False) as client:
            for attempt in range(80):
                assert proc.poll() is None
                try:
                    assert client.get("/").status_code==200
                    break
                except httpx.ConnectError:
                    time.sleep(.2)
            response=client.post("/api/register",json={"name":"transfertest","password":secrets.token_urlsafe(20)})
            assert response.is_success
            cookie=response.headers["set-cookie"].lower()
            assert all(flag in cookie for flag in ("secure","httponly","samesite=strict"))
            assert client.get("/api/workspace").is_success
            print("PASS private address guard, local TLS certificate verification and secure cookies")
    finally:
        proc.terminate()
        proc.wait()
