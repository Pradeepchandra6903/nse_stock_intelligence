"""One-time Fyers OAuth login helper."""

from __future__ import annotations

import argparse
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.integrations.fyers_client import FyersClient


def _extract_auth_code(raw: str) -> str:
    """Accept bare auth code or full redirect URL."""
    raw = raw.strip()
    if not raw:
        return ""

    if raw.startswith("http://") or raw.startswith("https://"):
        query = parse_qs(urlparse(raw).query)
        for key in ("auth_code", "code"):
            if query.get(key):
                return query[key][0]
        return ""

    return raw


def _update_env_access_token(access_token: str) -> None:
    env_path = settings.project_root / ".env"
    if not env_path.exists():
        return

    content = env_path.read_text(encoding="utf-8")
    if re.search(r"^FYERS_ACCESS_TOKEN=", content, flags=re.MULTILINE):
        content = re.sub(
            r"^FYERS_ACCESS_TOKEN=.*$",
            f"FYERS_ACCESS_TOKEN={access_token}",
            content,
            count=1,
            flags=re.MULTILINE,
        )
    else:
        content = content.rstrip() + f"\nFYERS_ACCESS_TOKEN={access_token}\n"
    env_path.write_text(content, encoding="utf-8")


def _wait_for_callback(redirect_uri: str, timeout_seconds: int = 180) -> str:
    parsed = urlparse(redirect_uri)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    expected_path = parsed.path or "/"
    auth_code_holder: dict[str, str | None] = {"code": None}
    server_ref: dict[str, HTTPServer | None] = {"server": None}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.split("?", 1)[0] != expected_path:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"Not found")
                return

            query = parse_qs(urlparse(self.path).query)
            code = (query.get("auth_code") or query.get("code") or [None])[0]
            if code:
                auth_code_holder["code"] = code
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b"<html><body><h2>Fyers login successful.</h2>"
                    b"<p>You can close this tab and return to the terminal.</p></body></html>"
                )
                threading.Thread(target=server_ref["server"].shutdown, daemon=True).start()
            else:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"Missing auth_code in callback URL")

        def log_message(self, format: str, *args) -> None:
            return

    server = HTTPServer((host, port), CallbackHandler)
    server_ref["server"] = server
    server.timeout = 1

    print(f"Waiting for Fyers redirect on {redirect_uri} (timeout {timeout_seconds}s)...")
    elapsed = 0
    while auth_code_holder["code"] is None and elapsed < timeout_seconds:
        server.handle_request()
        elapsed += 1

    return auth_code_holder["code"] or ""


def _exchange_auth_code(auth_code: str) -> str:
    from fyers_apiv3 import fyersModel

    session = fyersModel.SessionModel(
        client_id=settings.fyers_app_id,
        secret_key=settings.fyers_secret_id,
        redirect_uri=settings.fyers_redirect_uri,
        response_type="code",
        grant_type="authorization_code",
    )
    session.set_token(auth_code)
    resp = session.generate_token()
    token = resp.get("access_token")
    if not token:
        raise RuntimeError(f"Login failed: {resp}")
    return token


def main() -> None:
    parser = argparse.ArgumentParser(description="Fyers OAuth login helper")
    parser.add_argument(
        "--code",
        help="Auth code or full redirect URL (avoids terminal paste)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not auto-open the login URL in your browser",
    )
    parser.add_argument(
        "--no-callback",
        action="store_true",
        help="Do not start local callback server; prompt for code instead",
    )
    args = parser.parse_args()

    if not settings.fyers_app_id or not settings.fyers_secret_id:
        print("Set FYERS_APP_ID and FYERS_SECRET_ID in .env first")
        sys.exit(1)

    try:
        from fyers_apiv3 import fyersModel

        session = fyersModel.SessionModel(
            client_id=settings.fyers_app_id,
            secret_key=settings.fyers_secret_id,
            redirect_uri=settings.fyers_redirect_uri,
            response_type="code",
            grant_type="authorization_code",
        )
        auth_url = session.generate_authcode()

        auth_code = _extract_auth_code(args.code or "")
        if not auth_code:
            print("Open this URL in your browser to login:")
            print(auth_url)
            if not args.no_browser:
                webbrowser.open(auth_url, new=2)
                print("Browser opened. Complete login there.")

            if args.no_callback:
                auth_code = _extract_auth_code(
                    input("Paste auth code or full redirect URL: ")
                )
            else:
                auth_code = _wait_for_callback(settings.fyers_redirect_uri)

        if not auth_code:
            print("No auth code received. Try again with:")
            print("  python scripts/fyers_login.py --code \"<auth_code_or_redirect_url>\"")
            sys.exit(1)

        token = _exchange_auth_code(auth_code)
        FyersClient().save_token(token)
        _update_env_access_token(token)
        print("Token saved to data/cache/fyers_token.json")
        print("FYERS_ACCESS_TOKEN updated in .env")
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
