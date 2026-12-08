"""Automated security & configuration tests for production deployment artifacts.

Validates:
- `docker-compose.yml` (local multi-container workflow with fail-closed auth & readiness probe)
- `docker-compose.prod.yml` (hardened production overlay parsed cleanly by `yaml.safe_load`)
- `deploy/Caddyfile` (automatic HTTPS TLS, security headers, RFC 1918 metrics ACL, routing)
- `.env.production.example` (production invariants, `CHANGE_ME_` placeholders, zero real secrets)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_compose_yaml(filename: str) -> dict[str, Any]:
    path = REPO_ROOT / filename
    assert path.is_file(), f"Missing expected deployment file: {path}"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{filename} must parse to a YAML mapping"
    return data


def _parse_active_env_vars(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        assert "=" in line, f"Malformed env assignment line: {raw_line!r}"
        key, value = line.split("=", 1)
        parsed[key.strip()] = value.strip()
    return parsed


def _extract_block(text: str, header_pattern: str) -> str:
    """Extract a brace-delimited Caddyfile block starting at `header_pattern`."""
    match = re.search(header_pattern, text)
    assert match is not None, f"Missing expected Caddyfile block matching {header_pattern!r}"
    brace_start = text.find("{", match.start())
    assert brace_start != -1, f"Opening brace not found for block {header_pattern!r}"
    depth = 0
    for idx in range(brace_start, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[match.start() : idx + 1]
    raise AssertionError(f"Unclosed brace in Caddyfile block matching {header_pattern!r}")


def test_base_docker_compose_enforces_safety_readiness_and_local_defaults() -> None:
    compose = _load_compose_yaml("docker-compose.yml")
    services: dict[str, Any] = compose["services"]

    assert {"postgres", "api", "worker", "web"}.issubset(services.keys())

    # Local dev stack binds host ports strictly to 127.0.0.1 loopback (never 0.0.0.0)
    for svc_name in ("postgres", "api", "web"):
        ports = services[svc_name].get("ports", [])
        assert ports, f"{svc_name} should expose a loopback port in local docker-compose.yml"
        for port_mapping in ports:
            assert str(port_mapping).startswith("127.0.0.1:"), (
                f"{svc_name} port {port_mapping!r} must bind strictly to 127.0.0.1"
            )

    for svc_name in ("api", "worker"):
        env: dict[str, Any] = services[svc_name]["environment"]
        assert env["SONDERANCE_ENV"] == "production"
        assert env["SONDERANCE_ALLOW_SYNTHETIC_RECORDS"] == "false"
        auth_mode = str(env["SONDERANCE_AUTH_MODE"])
        assert auth_mode in ("enforced", "${SONDERANCE_AUTH_MODE:-enforced}")
        proxy_hops = str(env["SONDERANCE_TRUSTED_PROXY_HOPS"])
        assert proxy_hops in ("0", "${SONDERANCE_TRUSTED_PROXY_HOPS:-0}")
        assert str(env["SONDERANCE_LLM_PROVIDER"]) in ("none", "${SONDERANCE_LLM_PROVIDER:-none}")

    api_cmd = str(services["api"]["command"])
    assert "alembic upgrade head" in api_cmd
    assert "sonderance-api" in api_cmd
    assert "--seed-curated" in api_cmd
    assert "--seed-bundled-manifests" in api_cmd
    assert "--host 0.0.0.0" in api_cmd
    assert "--port 8000" in api_cmd

    healthcheck_cmd = " ".join(str(part) for part in services["api"]["healthcheck"]["test"])
    assert "/api/v1/ready" in healthcheck_cmd
    assert "/api/v1/health" not in healthcheck_cmd


def test_production_compose_overlay_hardens_services_and_caddy_tls() -> None:
    prod = _load_compose_yaml("docker-compose.prod.yml")
    services: dict[str, Any] = prod["services"]
    volumes: dict[str, Any] = prod["volumes"]
    networks: dict[str, Any] = prod["networks"]

    assert {"caddy", "postgres", "api", "worker", "web"}.issubset(services.keys())
    assert {
        "sonderance_caddy_data",
        "sonderance_caddy_config",
        "sonderance_editions",
        "sonderance_backups",
    }.issubset(volumes.keys())
    assert {"sonderance_edge", "sonderance_internal"}.issubset(networks.keys())

    # Caddy TLS reverse proxy configuration
    caddy = services["caddy"]
    assert caddy["image"] == "caddy:2.9-alpine"
    assert "80:80" in caddy["ports"]
    assert "443:443" in caddy["ports"]
    caddy_volumes = [str(v) for v in caddy["volumes"]]
    assert "./deploy/Caddyfile:/etc/caddy/Caddyfile:ro" in caddy_volumes
    assert "sonderance_caddy_data:/data" in caddy_volumes
    assert "sonderance_caddy_config:/config" in caddy_volumes
    assert "sonderance_editions:/srv/sonderance/editions:ro" in caddy_volumes
    assert "no-new-privileges:true" in caddy["security_opt"]
    assert "sonderance_internal" not in caddy.get("networks", [])

    # Internal services never declare public host ports in the production overlay
    for internal_svc in ("postgres", "api", "web"):
        assert "ports" not in services[internal_svc], (
            f"{internal_svc} must not publish external host ports in docker-compose.prod.yml"
        )
        assert services[internal_svc].get("expose"), (
            f"{internal_svc} should declare internal expose ports in docker-compose.prod.yml"
        )
        assert "no-new-privileges:true" in services[internal_svc]["security_opt"]

    # Postgres requires explicit non-default password and stays off the public edge network
    pg_env = services["postgres"]["environment"]
    assert ":?" in str(pg_env["POSTGRES_PASSWORD"])
    assert "sonderance_edge" not in services["postgres"].get("networks", [])
    assert "sonderance_internal" in services["postgres"].get("networks", [])

    # Hardened API & Worker invariants
    for svc_name in ("api", "worker"):
        svc = services[svc_name]
        env = svc["environment"]
        assert env["SONDERANCE_ENV"] == "production"
        assert env["SONDERANCE_ALLOW_SYNTHETIC_RECORDS"] == "false"
        assert env["SONDERANCE_AUTH_MODE"] == "enforced"
        assert env["SONDERANCE_REQUIRE_STEWARD_ATTESTATION"] == "true"
        assert env["SONDERANCE_TRUSTED_PROXY_HOPS"] == "1"
        assert env["SONDERANCE_ENABLE_HSTS"] == "true"
        assert env["SONDERANCE_STRUCTURED_JSON_LOGS"] == "true"
        assert ":?" in str(env["SONDERANCE_SESSION_SIGNING_SECRET"])
        assert ":?" in str(env["SONDERANCE_ADMIN_API_TOKENS"])
        assert ":?" in str(env["SONDERANCE_DATABASE_URL"])
        assert "no-new-privileges:true" in svc["security_opt"]
        svc_volumes = [str(v) for v in svc["volumes"]]
        assert "sonderance_backups:/var/lib/sonderance/backups" in svc_volumes
        assert "sonderance_editions:/var/lib/sonderance/editions" in svc_volumes

    # Worker enables the built-in durable scheduler at 2.0s poll interval
    assert services["worker"]["command"] == [
        "sonderance-worker",
        "--poll-interval",
        "2.0",
        "--enable-scheduler",
    ]


def test_production_caddyfile_enforces_tls_headers_metrics_acl_and_routing() -> None:
    caddyfile_path = REPO_ROOT / "deploy" / "Caddyfile"
    assert caddyfile_path.is_file(), "Missing deploy/Caddyfile"
    content = caddyfile_path.read_text(encoding="utf-8")

    # Structural brace balance check
    assert content.count("{") == content.count("}"), "Unbalanced braces in deploy/Caddyfile"

    # Automatic HTTPS site address with localhost fallback
    assert "{$SONDERANCE_DOMAIN:localhost}" in content

    # Defense-in-depth HTTP security headers
    header_block = _extract_block(content, r"\bheader\s*\{")
    assert "Strict-Transport-Security" in header_block
    assert "includeSubDomains" in header_block
    assert 'X-Content-Type-Options "nosniff"' in header_block
    assert 'X-Frame-Options "DENY"' in header_block
    assert 'Referrer-Policy "strict-origin-when-cross-origin"' in header_block
    assert 'Permissions-Policy "camera=(), microphone=(), geolocation=()"' in header_block
    assert "-Server" in header_block

    # /api/v1/metrics restricted strictly to private RFC 1918 & loopback CIDRs
    matcher_block = _extract_block(content, r"@internal_metrics\s*\{")
    for cidr in ("127.0.0.0/8", "::1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"):
        assert cidr in matcher_block, f"Missing private/loopback CIDR {cidr} in @internal_metrics"

    metrics_block = _extract_block(content, r"handle\s+/api/v1/metrics\*?\s*\{")
    assert "@internal_metrics" in metrics_block
    assert "reverse_proxy api:8000" in metrics_block
    assert "403" in metrics_block

    # /api/* and /ark:/* proxy to api:8000 with forwarding headers
    for route_pattern in (r"handle\s+/api/\*\s*\{", r"handle\s+/ark:/\*\s*\{"):
        route_block = _extract_block(content, route_pattern)
        assert "reverse_proxy api:8000" in route_block
        assert "X-Forwarded-For" in route_block
        assert "X-Forwarded-Proto" in route_block
        assert "X-Real-IP" in route_block

    # Static 30-year offline archival editions with immutable caching
    editions_block = _extract_block(content, r"handle_path\s+/editions/\*\s*\{")
    assert "root * /srv/sonderance/editions" in editions_block
    assert "public, max-age=31536000, immutable" in editions_block
    assert "file_server" in editions_block

    # Remaining frontend routes proxy to web:8080
    assert "reverse_proxy web:8080" in content


def test_production_env_example_uses_change_me_placeholders_and_zero_real_secrets() -> None:
    env_path = REPO_ROOT / ".env.production.example"
    assert env_path.is_file(), "Missing .env.production.example"
    raw_text = env_path.read_text(encoding="utf-8")
    env_vars = _parse_active_env_vars(raw_text)

    expected_static_values = {
        "SONDERANCE_DOMAIN": "sonderance.example.org",
        "SONDERANCE_PUBLIC_BASE_URL": "https://sonderance.example.org",
        "SONDERANCE_ENV": "production",
        "SONDERANCE_ALLOW_SYNTHETIC_RECORDS": "false",
        "SONDERANCE_AUTH_MODE": "enforced",
        "SONDERANCE_REQUIRE_STEWARD_ATTESTATION": "true",
        "SONDERANCE_TRUSTED_PROXY_HOPS": "1",
        "SONDERANCE_ENABLE_HSTS": "true",
        "SONDERANCE_STRUCTURED_JSON_LOGS": "true",
        "SONDERANCE_LLM_PROVIDER": "none",
        "POSTGRES_USER": "sonderance",
        "POSTGRES_DB": "sonderance",
    }
    for key, expected in expected_static_values.items():
        assert env_vars.get(key) == expected, (
            f"Expected {key}={expected!r}, got {env_vars.get(key)!r}"
        )

    # Every active secret value must be an explicit CHANGE_ME_ placeholder
    assert env_vars["POSTGRES_PASSWORD"].startswith("CHANGE_ME_")
    session_secret = env_vars["SONDERANCE_SESSION_SIGNING_SECRET"]
    assert session_secret.startswith("CHANGE_ME_")
    assert len(session_secret) >= 32

    for token_var in ("SONDERANCE_ADMIN_API_TOKENS", "SONDERANCE_STEWARD_API_TOKENS"):
        tokens = json.loads(env_vars[token_var])
        assert isinstance(tokens, list) and len(tokens) >= 1
        assert all(isinstance(tok, str) and tok.startswith("CHANGE_ME_") for tok in tokens), (
            f"All tokens in {token_var} must be explicit CHANGE_ME_ placeholders"
        )

    # Optional ORCID OAuth & Ring 2 / upstream keys are documented as commented-out templates
    for optional_key in (
        "SONDERANCE_ORCID_CLIENT_ID",
        "SONDERANCE_ORCID_CLIENT_SECRET",
        "SONDERANCE_ORCID_REDIRECT_URI",
        "SONDERANCE_LLM_API_KEY",
        "SONDERANCE_ANTHROPIC_API_KEY",
        "CENSUS_API_KEY",
        "NARA_API_KEY",
        "COURTLISTENER_API_TOKEN",
    ):
        assert optional_key not in env_vars, f"{optional_key} should be commented out by default"
        assert f"# {optional_key}=" in raw_text, f"Missing documented comment for {optional_key}"

    # Zero leaked real secret patterns anywhere in .env.production.example
    forbidden_secret_patterns = [
        r"\bsk-[A-Za-z0-9_-]{16,}\b",
        r"\bsk-ant-[A-Za-z0-9_-]{16,}\b",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"\bghp_[A-Za-z0-9]{20,}\b",
        r"\bgithub_pat_[A-Za-z0-9_]{20,}\b",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b",
        r"\b[0-9a-f]{32,}\b",
    ]
    for pattern in forbidden_secret_patterns:
        assert re.search(pattern, raw_text) is None, (
            f"Detected potential real secret matching {pattern!r} in .env.production.example"
        )
