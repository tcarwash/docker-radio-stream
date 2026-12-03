"""Reusable Twitch title updates, with device login and rotating token storage."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import fcntl
from contextlib import contextmanager

SCOPE = "channel:manage:broadcast"
AUTH = "https://id.twitch.tv/oauth2/"
HELIX = "https://api.twitch.tv/helix/channels"

class TwitchError(RuntimeError):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason
        super().__init__(f"Twitch API: {status} {reason}")

def request(url, method="GET", form=None, payload=None, headers=None):
    headers = dict(headers or {})
    data = None
    if form is not None:
        data = urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    try:
        with urlopen(Request(url, data=data, headers=headers, method=method), timeout=15) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except HTTPError as e:
        # Only expose known OAuth status codes, never response bodies or tokens.
        try: reason = json.loads(e.read()).get("message", "")
        except (ValueError, OSError): reason = ""
        allowed = {"authorization_pending", "slow_down", "access_denied", "expired_token"}
        raise TwitchError(e.code, reason if reason in allowed else "request failed") from None
    except URLError:
        raise TwitchError(0, "connection failed") from None

def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".twitch-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp): os.unlink(temp)

@contextmanager
def token_lock(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path)+".lock", os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield

def validate(client, token):
    info = request(AUTH+"validate", headers={"Authorization": "OAuth "+token})
    if info.get("client_id") != client or SCOPE not in info.get("scopes", []) or not info.get("user_id"):
        raise TwitchError(403, "wrong client or missing broadcast permission")
    return info

def login(client, path):
    with token_lock(path):
        device = request(AUTH+"device", "POST", form={"client_id":client,"scopes":SCOPE})
        print("Open:", device["verification_uri"], flush=True)
        print("Enter code:", device["user_code"], flush=True)
        deadline = time.monotonic()+device["expires_in"]
        interval = max(5, device["interval"])
        while time.monotonic()+interval < deadline:
            time.sleep(interval)
            try:
                tokens = request(AUTH+"token", "POST", form={"client_id":client,"scopes":SCOPE,
                    "device_code":device["device_code"],"grant_type":"urn:ietf:params:oauth:grant-type:device_code"})
            except TwitchError as e:
                if e.reason == "authorization_pending": continue
                if e.reason == "slow_down": interval += 5; continue
                raise
            info = validate(client, tokens["access_token"])
            save(path, dict(tokens, client_id=client, broadcaster_id=info["user_id"]))
            print("Authorized Twitch channel:", info.get("login", info["user_id"]))
            return
        raise TwitchError(400, "device authorization expired")

def set_title(path, title):
    if not title.strip() or len(title)>140:
        raise ValueError("Twitch title must contain 1–140 characters")
    with token_lock(path):
        tokens = json.loads(Path(path).read_text())
        client = tokens["client_id"]
        def refresh():
            new = request(AUTH+"token","POST",form={"client_id":client,
                "grant_type":"refresh_token","refresh_token":tokens["refresh_token"]})
            tokens.update(new)
            save(path,tokens)
        refreshed=False
        for attempt in range(2):
            try:
                info=validate(client,tokens["access_token"])
                if info["user_id"] != tokens["broadcaster_id"]:
                    raise TwitchError(403,"authorized channel changed")
                request(HELIX+"?"+urlencode({"broadcaster_id":info["user_id"]}),"PATCH",
                    payload={"title":title}, headers={"Client-Id":client,
                    "Authorization":"Bearer "+tokens["access_token"]})
                return
            except TwitchError as e:
                if e.status!=401 or refreshed: raise
                refresh()
                refreshed=True

def default_title(app, frequency, mode="usb"):
    return f"{app} LIVE | {frequency/1000:.6f}".rstrip("0").rstrip(".") + f" MHz {mode.upper()}"

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token-file", default=os.environ.get("TWITCH_TOKEN_FILE","/state/arcade/twitch-oauth.json"))
    sub=parser.add_subparsers(dest="action",required=True)
    auth=sub.add_parser("login")
    auth.add_argument("--client-id",required=True)
    title=sub.add_parser("title")
    title.add_argument("text")
    args=parser.parse_args()
    try:
        if args.action=="login": login(args.client_id,args.token_file)
        else: set_title(args.token_file,args.text)
    except (TwitchError,ValueError,OSError,KeyError) as exc:
        parser.exit(1, f"Twitch authorization/title operation failed: {type(exc).__name__}. {exc if isinstance(exc,TwitchError) else 'Check local configuration.'}\n")
if __name__=="__main__": main()
