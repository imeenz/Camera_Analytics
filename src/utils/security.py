"""Security utilities for sanitizing stream URLs and credentials."""

from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

_CREDENTIALS_PATTERN = re.compile(r"(rtsp[s]?://)([^/@\s]+)@", re.IGNORECASE)


def sanitize_rtsp_url(url: str) -> str:
    """Mask embedded credentials in an RTSP URL so secrets never appear in logs or reports."""
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        if parts.username is not None or parts.password is not None:
            host_part = parts.hostname or ""
            if ":" in host_part and not host_part.startswith("["):
                host_part = f"[{host_part}]"
            port_part = f":{parts.port}" if parts.port is not None else ""
            masked_netloc = f"***:***@{host_part}{port_part}"
            return urlunsplit((parts.scheme, masked_netloc, parts.path, parts.query, parts.fragment))
    except Exception:
        pass
    return _CREDENTIALS_PATTERN.sub(r"\1***:***@", url)


def sanitize_error_message(message: str, secret_urls: list[str] | None = None) -> str:
    """Strip any raw RTSP credentials from an error message."""
    sanitized = _CREDENTIALS_PATTERN.sub(r"\1***:***@", message)
    if secret_urls:
        for raw in secret_urls:
            if raw:
                sanitized = sanitized.replace(raw, sanitize_rtsp_url(raw))
    return sanitized
