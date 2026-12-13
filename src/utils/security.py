"""Security utilities for sanitizing stream URLs, credentials, and filenames."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

_CREDENTIALS_PATTERN = re.compile(r"(rtsp[s]?://)([^/@\s]+)@", re.IGNORECASE)
_SAFE_FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9._-]+")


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


def strip_rtsp_credentials(url: str) -> tuple[str, bool]:
    """Remove any embedded username/password from an RTSP URL.

    Returns (credential_free_url, had_credentials).
    """
    parts = urlsplit(url)
    had_creds = parts.username is not None or parts.password is not None
    host_part = parts.hostname or ""
    if ":" in host_part and not host_part.startswith("["):
        host_part = f"[{host_part}]"
    port_part = f":{parts.port}" if parts.port is not None else ""
    clean_netloc = f"{host_part}{port_part}"
    clean_url = urlunsplit((parts.scheme, clean_netloc, parts.path, parts.query, parts.fragment))
    return clean_url, had_creds


def inject_rtsp_credentials(
    base_url: str,
    username: str | None = None,
    password: str | None = None,
) -> str:
    """Temporarily attach credentials to a credential-free RTSP URL in memory."""
    if not username and not password:
        return base_url
    parts = urlsplit(base_url)
    host_part = parts.hostname or ""
    if ":" in host_part and not host_part.startswith("["):
        host_part = f"[{host_part}]"
    port_part = f":{parts.port}" if parts.port is not None else ""
    user_enc = quote(username or "", safe="")
    pass_enc = quote(password or "", safe="")
    netloc = f"{user_enc}:{pass_enc}@{host_part}{port_part}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def sanitize_error_message(message: str, secret_urls: list[str] | None = None) -> str:
    """Strip any raw RTSP credentials from an error message."""
    sanitized = _CREDENTIALS_PATTERN.sub(r"\1***:***@", message)
    if secret_urls:
        for raw in secret_urls:
            if raw:
                sanitized = sanitized.replace(raw, sanitize_rtsp_url(raw))
    return sanitized


def sanitize_filename(filename: str) -> str:
    """Return a safe single-segment filename stripped of directory traversal tokens."""
    base = Path(filename).name
    cleaned = _SAFE_FILENAME_PATTERN.sub("_", base).strip("._")
    return cleaned or "video"
