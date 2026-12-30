"""Private after-close reports for the existing tablet dashboard."""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import zlib

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

FILE = Path(__file__).resolve().parent.parent / "data" / "latest.scan"
VERSION = b"SIT1"
MAX_BYTES = 64_000_000


def cipher(password, salt):
    # RFC 9106 second recommended Argon2id configuration (64 MiB).
    key = Argon2id(salt=salt, length=32, iterations=3, lanes=4,
                   memory_cost=64 * 1024).derive(password.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))


def pack(report, password):
    if len(password.strip()) < 20:
        raise ValueError("A separate report password of at least 20 characters is required.")
    salt = os.urandom(16)
    raw = json.dumps(report, ensure_ascii=False, separators=(",",":"), allow_nan=False).encode()
    if len(raw)>MAX_BYTES:
        raise ValueError("Report too large")
    return VERSION + salt + cipher(password,salt).encrypt(zlib.compress(raw, 6))


def unpack(blob, password):
    if not blob.startswith(VERSION) or len(blob) < 100 or len(blob)>MAX_BYTES*2:
        raise InvalidToken
    body = cipher(password, blob[4:20]).decrypt(blob[20:])
    obj = zlib.decompressobj()
    data = obj.decompress(body, MAX_BYTES+1)
    if not obj.eof or len(data)>MAX_BYTES:
        raise InvalidToken
    result = json.loads(data)
    if result.get("format") != 1 or not isinstance(result.get("rows"),list):
        raise InvalidToken
    return result


def track_versions(report, prior):
    """Store only the last 20 distinct session summaries in the encrypted report."""
    lab=report.get("strategies",{})
    if not lab:
        return
    history=(prior or {}).get("strategies",{}).get("history",[])
    model=lab.get("ai")
    if not model:
        lab["history"]=history
        return
    rules=model["conditions"]
    previous=[r for r in history if (r["session"],r["scope"])!=(report["session"],report["scope_id"])]
    settings=[report["scope_id"],lab["config"],model.get("family","Original"),rules]
    version=sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest()[:10]
    current=dict(session=report["session"],scope=report["scope_id"],version=version,
                 family=model.get("family","Original"),status=model["status"],mean=model["test"]["mean"],trades=model["test"]["trades"],
                 rules=rules,signals=len(model["picks"]))
    lab["history"]=[current,*previous][:20]


def publish(report, password, path=FILE):
    prior=None
    if path.exists():
        prior = unpack(path.read_bytes(), password)
        if prior["session"] > report["session"]:
            return False
        if (prior["session"] == report["session"] and prior["scope_id"] == report["scope_id"]
                and prior["screenable"] > report["screenable"]):
            return False
    track_versions(report,prior)
    blob = pack(report,password)
    if unpack(blob,password) != report:
        raise RuntimeError("Report validation failed.")
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp = path.with_suffix(".scan.tmp")
    tmp.write_bytes(blob)
    tmp.replace(path)
    return True


def panel(research, now, mode="Quant rankings"):
    """Compatibility entry point for earlier app versions."""
    from services.report_view import panel as render
    return render(research, now, mode)
