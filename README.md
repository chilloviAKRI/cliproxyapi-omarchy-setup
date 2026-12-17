# CLIProxyAPI — Omarchy setup

Sanitized local copy of the CLIProxyAPI/Codex/VPN setup used on this machine.

Secrets, tokens, proxy credentials, subscription payloads, and generated sing-box configs are intentionally excluded. Replace every `REPLACE_WITH_*` and `USER:PASS@HOST:PORT` value before using.

## Contents

- `config/config.yaml` — sanitized CLIProxyAPI config with multi-account routing/failover settings.
- `config/codex-config.toml` — Codex provider pointed at CLIProxyAPI.
- `scripts/apply-subscription.py` — converts a decoded proxy subscription into a local sing-box mixed-proxy config with regional inbound ports.
- `scripts/fetch-subscription.sh` — fetches a subscription, optionally through a bootstrap proxy.
- `systemd/` — user units for CLIProxyAPI, the subscription test copy, sing-box bridge, and limits dashboard.
- `dashboard/` — Omarchy-themed local limits dashboard.

## Safety

- Do not commit auth JSON files, `.env`, generated subscription files, or tokens.
- `account/rateLimitResetCredit/consume` and `POST /wham/rate-limit-reset-credits/consume` are mutating; use only if explicitly intended.
- Safe read-only reset-credit check: `GET https://chatgpt.com/backend-api/wham/rate-limit-reset-credits`.

## GitHub push

This repo is ready locally but was not pushed because GitHub authentication is unavailable (`gh` not installed, sudo install blocked, no token/SSH key configured).
