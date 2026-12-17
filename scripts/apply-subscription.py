#!/usr/bin/env python3
"""Convert a decoded proxy subscription into a local sing-box mixed proxy.

Supports vmess://, vless://, trojan:// and ss:// links. Invalid/placeholder
nodes (0.0.0.0:1) are skipped. Outbounds are placed in a urltest group so
CLIProxyAPI only needs one local socks address.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE = Path(__file__).resolve().parent
SUB = BASE / "subscription.txt"
CONFIG = BASE / "config" / "sing-box.json"


def b64decode(s: str) -> str:
    s = s.strip()
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s).decode("utf-8", "replace")


def valid_host_port(host: str, port: int) -> bool:
    if not host or port <= 0 or port > 65535:
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_unspecified or ip.is_loopback:
            return False
    except ValueError:
        pass
    return True


def parse(line: str) -> dict | None:
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    try:
        if line.startswith("vmess://"):
            d = json.loads(b64decode(line[len("vmess://"):]))
            host = d.get("add")
            port = int(d.get("port") or 0)
            if not valid_host_port(host, port):
                return None
            ob = {"type": "vmess", "tag": d.get("ps") or "vmess", "server": host, "server_port": port,
                  "uuid": d.get("id"), "alter_id": int(d.get("aid") or 0), "security": d.get("scy") or "auto"}
            if d.get("net") and d.get("net") != "tcp":
                ob["transport"] = {"type": d["net"]}
            if d.get("tls") == "tls":
                ob["tls"] = {"enabled": True, "server_name": d.get("sni") or host, "insecure": True}
            return ob
        u = urlparse(line)
        q = parse_qs(u.query)
        host, port = u.hostname, u.port or 0
        if not valid_host_port(host, port):
            return None
        tag = unquote(u.fragment or f"{u.scheme}-{host}")
        if u.scheme == "vless":
            security = (q.get("security") or ["none"])[0]
            net = (q.get("type") or ["tcp"])[0]
            ob = {"type": "vless", "tag": tag, "server": host, "server_port": port,
                  "uuid": u.username, "flow": (q.get("flow") or [""])[0] or None}
            if security != "none":
                tls = {"enabled": True, "server_name": (q.get("sni") or [host])[0],
                       "insecure": True}
                tls["utls"] = {"enabled": True, "fingerprint": (q.get("fp") or ["chrome"])[0]}
                if security == "reality":
                    tls["reality"] = {"enabled": True,
                                      "public_key": (q.get("pbk") or [""])[0],
                                      "short_id": (q.get("sid") or [""])[0]}
                ob["tls"] = tls
            if net in ("ws", "websocket"):
                ob["transport"] = {"type": "ws", "path": (q.get("path") or ["/"])[0],
                                   "headers": {"Host": (q.get("host") or [host])[0]}}
            elif net == "xhttp":
                # Floweb xhttp/REALITY nodes stall on /assets with sing-box's http transport.
                # These endpoints also accept plain TCP REALITY (vision-capable on several nodes),
                # so deliberately leave transport empty for stability.
                pass
            elif net == "grpc":
                ob["transport"] = {"type": "grpc", "service_name": (q.get("serviceName") or [""])[0]}
            return ob
        if u.scheme == "trojan":
            return {"type": "trojan", "tag": tag, "server": host, "server_port": port,
                    "password": u.username,
                    "tls": {"enabled": True, "server_name": (q.get("sni") or [host])[0],
                            "insecure": True}}
        if u.scheme == "ss":
            try:
                method_password = b64decode(u.username)
            except Exception:
                method_password = u.username
            if ":" not in method_password:
                return None
            method, password = method_password.split(":", 1)
            return {"type": "shadowsocks", "tag": tag, "server": host, "server_port": port,
                    "method": method, "password": password}
    except Exception:
        return None
    return None


def main():
    outbounds = []
    seen = set()
    for line in SUB.read_text(errors="replace").splitlines():
        ob = parse(line)
        if not ob:
            continue
        key = (ob["type"], ob["server"], ob["server_port"], ob.get("uuid") or ob.get("password"))
        if key in seen:
            continue
        seen.add(key)
        outbounds.append(ob)
    if not outbounds:
        print("No usable proxy nodes in subscription; leaving config unchanged", file=sys.stderr)
        return 1
    region_groups = {}
    for i, ob in enumerate(outbounds):
        name = ob.get("tag", "")
        # Tags come from subscription fragments, e.g. "🇳🇱 Нидерланды 1".
        country = name.split()[0] if name else "unknown"
        ob["tag"] = f"node-{i+1}"
        region_groups.setdefault(country, []).append(ob["tag"])
    # Pin known-stable nodes per country from live diagnostics.
    stable_by_country = {"🇳🇱": "node-3", "🇫🇮": "node-9", "🇸🇪": "node-15", "🇺🇸": "node-22", "🇵🇱": "node-28"}
    for country, preferred in stable_by_country.items():
        tags = region_groups.get(country)
        if tags and preferred in tags:
            region_groups[country] = [preferred] + [t for t in tags if t != preferred]

    extra = []
    for idx, (country, tags) in enumerate(region_groups.items(), 1):
        codes = {"🇳🇱":"nl", "🇫🇮":"fi", "🇸🇪":"se", "🇺🇸":"us", "🇵🇱":"pl"}
        slug = codes.get(country) or "".join(ch for ch in country if ch.isalnum()) or "region"
        group_tag = f"region-{slug}-{idx}"
        extra.append({"type": "urltest", "tag": group_tag, "outbounds": tags,
                      "url": "https://chatgpt.com/backend-api/wham/usage", "interval": "10m"})
    selector = {"type": "selector", "tag": "proxy", "outbounds": ["auto"] + [g["tag"] for g in extra], "default": "auto"}
    urltest = {"type": "urltest", "tag": "auto", "outbounds": [g["tag"] for g in extra],
               "url": "https://chatgpt.com/backend-api/wham/usage", "interval": "10m"}
    inbounds = [{"type": "mixed", "tag": "mixed-in", "listen": "127.0.0.1", "listen_port": 40082, "users": []}]
    for idx, group in enumerate(extra, 1):
        inbounds.append({"type": "mixed", "tag": f"region-in-{idx}", "listen": "127.0.0.1",
                         "listen_port": 40090 + idx, "users": []})
    per_account_ports = {"forte": 40091, "uphills": 40092, "grim": 40094, "gaermananorzton": 40095}
    for idx, g in enumerate(inbounds[1:], 1):
        port = g["listen_port"]
        account = next((a for a, pp in per_account_ports.items() if pp == port), None)
        if account:
            g["tag"] = f"account-{account}-in"
        else:
            g["tag"] = f"region-{idx}-in"
    route_rules = []
    for idx, g in enumerate(inbounds[1:], 1):
        route_rules.append({"inbound": g["tag"], "outbound": extra[idx - 1]["tag"]})
    config = {
        "log": {"level": "info", "timestamp": True},
        "inbounds": inbounds,
        "outbounds": outbounds + extra + [selector, urltest, {"type": "direct", "tag": "direct"}],
        "route": {"rules": route_rules, "final": "proxy"}
    }
    # Save region map for per-account binding.
    (BASE / "regions.json").write_text(json.dumps(region_groups, ensure_ascii=False, indent=2))
    config["experimental"] = {"clash_api": {"external_controller": "127.0.0.1:9098"}}
    CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2))
    print(f"wrote {CONFIG} with {len(outbounds)} usable nodes in {len(region_groups)} regions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
