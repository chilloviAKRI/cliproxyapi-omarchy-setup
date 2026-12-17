#!/usr/bin/env python3
"""Local Omarchy-styled dashboard for CLIProxyAPI Codex account limits.

Reads Omarchy colors.toml live, reads round/border values from Hyprland live
config where possible, and fetches rate-limit data from each Codex auth file
using that account's own proxy.
"""
from __future__ import annotations

import glob
import json
import mimetypes
import os
import re
import subprocess
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HOME = Path.home()
AUTH_DIR = HOME / ".cli-proxy-api"
SITE_DIR = Path(__file__).resolve().parent / "site"
USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
CACHE_TTL = 45

_cache: dict[str, tuple[float, dict]] = {}


def run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, text=True, capture_output=True, timeout=5).stdout.strip()
    except Exception:
        return ""


def current_theme_name() -> str:
    out = run(["omarchy", "theme", "current"])
    return out.splitlines()[0].strip() if out else "flexoki-light"


def theme_slug(name: str) -> str:
    s = name.strip().lower().replace(" ", "-")
    return re.sub(r"[^a-z0-9-]", "", s)


def theme_paths(slug: str) -> list[Path]:
    return [
        HOME / ".config" / "omarchy" / "themes" / slug / "colors.toml",
        Path("/usr/share/omarchy/themes") / slug / "colors.toml",
    ]


def load_theme() -> dict:
    slug = theme_slug(current_theme_name())
    for p in theme_paths(slug):
        try:
            with p.open("rb") as f:
                d = tomllib.load(f)
            return {
                "name": current_theme_name(),
                "slug": slug,
                "source": str(p),
                "mode": d.get("mode", "dark"),
                "accent": d.get("accent", "#205EA6"),
                "selection": d.get("selection", d.get("muted", "#CECDC3")),
                "muted": d.get("muted", "#878580"),
                "background": d.get("background", "#100F0F"),
                "dark_background": d.get("dark_background", d.get("background", "#100F0F")),
                "darker_background": d.get("darker_background", d.get("dark_background", "#000000")),
                "lighter_background": d.get("lighter_background", d.get("background", "#1C1C1C")),
                "foreground": d.get("foreground", "#FFFCF0"),
                "dark_foreground": d.get("dark_foreground", d.get("foreground", "#CECDC3")),
                "light_foreground": d.get("light_foreground", d.get("foreground", "#878580")),
                "red": d.get("red", "#D14D41"),
                "yellow": d.get("yellow", "#D0A215"),
                "orange": d.get("orange", "#D0A215"),
                "green": d.get("green", "#879A39"),
                "cyan": d.get("cyan", "#3AA99F"),
                "blue": d.get("blue", d.get("accent", "#205EA6")),
                "magenta": d.get("magenta", "#CE5D97"),
                "brown": d.get("brown", "#683b15"),
            }
        except Exception:
            pass
    return {
        "name": "fallback", "slug": "fallback", "source": "", "mode": "dark",
        "accent": "#205EA6", "selection": "#CECDC3", "muted": "#878580",
        "background": "#100F0F", "dark_background": "#100F0F",
        "darker_background": "#000000", "lighter_background": "#1C1C1C",
        "foreground": "#FFFCF0", "dark_foreground": "#CECDC3",
        "light_foreground": "#878580", "red": "#D14D41", "yellow": "#D0A215",
        "orange": "#D0A215", "green": "#879A39", "cyan": "#3AA99F",
        "blue": "#205EA6", "magenta": "#CE5D97", "brown": "#683b15",
    }


def hypr_option(path: str) -> int | None:
    out = run(["hyprctl", "getoption", path])
    m = re.search(r"int:\s*(\d+)", out)
    return int(m.group(1)) if m else None


def load_hypr() -> dict:
    rounding = hypr_option("decoration:rounding")
    border = hypr_option("general:border_size")
    if rounding is None:
        look = HOME / ".config" / "hypr" / "looknfeel.lua"
        if look.exists():
            text = look.read_text()
            m = re.search(r"rounding\s*=\s*(\d+)", text)
            if m:
                rounding = int(m.group(1))
    if rounding is None:
        rounding = 0
    if border is None:
        border = 2
    return {"rounding": rounding, "border_size": border}


def fetch_usage(auth_path: Path) -> dict:
    try:
        d = json.loads(auth_path.read_text())
    except Exception as e:
        return {"error": f"cannot read auth file: {e}"}
    token = d.get("access_token")
    proxy = d.get("proxy_url")
    if not token:
        return {"error": "no access_token in auth file"}
    handlers: dict = {}
    if proxy:
        handlers = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    opener = urllib.request.build_opener(handlers) if handlers else urllib.request.build_opener()
    req = urllib.request.Request(
        USAGE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "codex_cli_rs/0.114.0",
            "Accept": "application/json",
        },
    )
    try:
        with opener.open(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        return {"error": f"HTTP {e.code}: {body}"}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    rate = data.get("rate_limit") or {}
    def window(name: str) -> dict:
        w = rate.get(name) or {}
        used = w.get("used_percent")
        reset = w.get("reset_at")
        return {
            "used_percent": used,
            "remaining_percent": None if used is None else max(0, 100 - used),
            "limit_window_seconds": w.get("limit_window_seconds"),
            "reset_after_seconds": w.get("reset_after_seconds"),
            "reset_at": reset,
            "reset_at_iso": datetime.fromtimestamp(reset, timezone.utc).isoformat() if reset else None,
        }
    return {
        "ok": True,
        "email": data.get("email") or d.get("email"),
        "user_id": data.get("user_id"),
        "account_id": d.get("account_id"),
        "plan_type": data.get("plan_type") or d.get("plan_type"),
        "allowed": rate.get("allowed"),
        "limit_reached": rate.get("limit_reached"),
        "primary": window("primary_window"),
        "secondary": window("secondary_window"),
        "model_usage": data.get("model_usage") or {},
        "credits": data.get("credits") or {},
        "proxy_configured": bool(proxy),
        "source": str(auth_path),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def accounts(force: bool = False) -> list[dict]:
    paths = sorted(glob.glob(str(AUTH_DIR / "codex-*.json")))
    result = []
    now = time.time()
    for p in paths:
        key = str(p)
        if not force and key in _cache and now - _cache[key][0] < CACHE_TTL:
            result.append(_cache[key][1])
            continue
        row = fetch_usage(Path(p))
        row["name"] = Path(p).name
        _cache[key] = (now, row)
        result.append(row)
    return result


def html_page() -> str:
    template = SITE_DIR / "index.html"
    return template.read_text()


class Handler(BaseHTTPRequestHandler):
    server_version = "OmarchyLimits/1.0"

    def log_message(self, fmt: str, *args):
        print(f"{self.address_string()} - {fmt % args}")

    def send_json(self, obj, status: int = 200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/accounts":
            force = "refresh=1" in urlparse(self.path).query
            return self.send_json({"accounts": accounts(force=force)})
        if path == "/api/theme":
            return self.send_json({"theme": load_theme(), "hyprland": load_hypr()})
        if path in ("/", "/index.html"):
            body = html_page().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            candidate = (SITE_DIR / rel).resolve()
            if candidate.is_file() and str(candidate).startswith(str(SITE_DIR.resolve())):
                body = candidate.read_bytes()
                ctype = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        self.send_response(404)
        self.end_headers()


def main():
    port = int(os.environ.get("OMARCHY_LIMITS_PORT", "8765"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Omarchy limits dashboard: http://127.0.0.1:{port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
