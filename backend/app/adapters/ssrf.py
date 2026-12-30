"""SSRF-safe outbound HTTP guard and bounded request client.

Security invariants:
- Only http/https schemes permitted (https required when strict_https=True).
- No embedded credentials in URLs.
- Hostname must match admin-configured MONITORING_ALLOWED_HOSTS.
- Port must match MONITORING_ALLOWED_PORTS.
- Resolved IP addresses are checked to block link-local metadata (169.254.0.0/16,
  fe80::/10) and any unspecified/multicast ranges.
- HTTP redirects are NOT followed automatically; if a server responds with 3xx,
  the response is rejected with SSRFBlockedError so redirects cannot escape allowlists.
- Response bodies are read with a strict maximum byte cap.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx


class SSRFBlockedError(ValueError):
    """Raised when an outbound URL or resolved address fails SSRF allowlist policy."""


_BLOCKED_NETWORKS = (
    ipaddress.ip_network("169.254.0.0/16"),  # AWS/GCP/Azure link-local metadata
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
    ipaddress.ip_network("::/128"),
)


def _is_ip_blocked(addr_str: str) -> bool:
    ip = ipaddress.ip_address(addr_str)
    if ip.is_multicast or ip.is_unspecified or ip.is_link_local:
        return True
    return any(ip in net for net in _BLOCKED_NETWORKS)


def validate_outbound_url(
    url: str,
    *,
    allowed_hosts: list[str],
    allowed_ports: set[int],
    resolve_dns: bool = True,
    strict_https: bool = False,
) -> str:
    """Validate scheme, credentials, host allowlist, port allowlist, and resolved IPs."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    allowed_schemes = {"https"} if strict_https else {"http", "https"}
    if parsed.scheme not in allowed_schemes or not parsed.hostname:
        raise SSRFBlockedError(
            f"URL scheme must be one of {sorted(allowed_schemes)} with an explicit hostname."
        )
    if parsed.username or parsed.password:
        raise SSRFBlockedError("Embedded credentials in URLs are forbidden.")

    hostname = parsed.hostname.lower().strip(".")
    allowlist_normalized = {h.strip().lower().strip(".") for h in allowed_hosts if h.strip()}
    if hostname not in allowlist_normalized:
        raise SSRFBlockedError(f"Host '{hostname}' is not in MONITORING_ALLOWED_HOSTS.")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port not in allowed_ports:
        raise SSRFBlockedError(f"Port {port} is not in MONITORING_ALLOWED_PORTS.")

    # Direct IP literal check before DNS resolution.
    try:
        ipaddress.ip_address(hostname)
        is_literal = True
    except ValueError:
        is_literal = False

    if is_literal and _is_ip_blocked(hostname):
        raise SSRFBlockedError(f"IP address '{hostname}' is in a blocked range.")

    if resolve_dns and not is_literal:
        try:
            infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise SSRFBlockedError(f"DNS resolution failed for host '{hostname}'.") from exc
        if not infos:
            raise SSRFBlockedError(f"No IP addresses resolved for host '{hostname}'.")
        for info in infos:
            resolved_ip = str(info[4][0]).split("%", 1)[0]
            if _is_ip_blocked(resolved_ip):
                raise SSRFBlockedError(
                    f"Resolved IP '{resolved_ip}' for '{hostname}' is in a blocked range."
                )

    return cleaned


class SafeHTTPClient:
    """Thin bounded httpx wrapper enforcing SSRF validation, no redirects, and max bytes."""

    def __init__(
        self,
        *,
        allowed_hosts: list[str],
        allowed_ports: set[int],
        timeout_seconds: float = 10.0,
        max_response_bytes: int = 2 * 1024 * 1024,
        transport: httpx.BaseTransport | None = None,
        resolve_dns: bool = True,
    ) -> None:
        self._allowed_hosts = allowed_hosts
        self._allowed_ports = allowed_ports
        self._timeout = timeout_seconds
        self._max_bytes = max_response_bytes
        self._transport = transport
        self._resolve_dns = resolve_dns

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, str | int | float] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, object]:
        safe_url = validate_outbound_url(
            url,
            allowed_hosts=self._allowed_hosts,
            allowed_ports=self._allowed_ports,
            resolve_dns=self._resolve_dns,
        )
        with (
            httpx.Client(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client,
            client.stream("GET", safe_url, params=params, headers=headers) as resp,
        ):
            if 300 <= resp.status_code < 400:
                raise SSRFBlockedError(
                    f"Redirect response ({resp.status_code}) rejected by SSRF policy."
                )
            resp.raise_for_status()
            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > self._max_bytes:
                    raise ValueError(
                        f"Response exceeded max allowed size of {self._max_bytes} bytes."
                    )
                chunks.append(chunk)
        import json

        data = json.loads(b"".join(chunks).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object response from monitoring provider.")
        return data
