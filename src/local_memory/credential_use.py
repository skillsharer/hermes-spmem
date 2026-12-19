"""Opt-in fixed HTTPS bearer status check; no general-purpose request proxy."""
from __future__ import annotations

import http.client
import re
import ssl
from urllib.parse import urlsplit


def endpoint(value):
    # Reject URL ambiguity/control characters before urllib normalizes them.
    if (not isinstance(value, str) or not 1 <= len(value) <= 1024
            or not value.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in value)
            or any(c in value for c in "\\?#")):
        raise ValueError("Invalid credential endpoint")
    parsed = urlsplit(value)
    host = parsed.hostname
    if (parsed.scheme != "https" or not host or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443)
            or parsed.netloc.lower() not in (host.lower(), host.lower()+":443")
            or len(host) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                          for label in host.lower().split("."))
            or not parsed.path.startswith("/") or parsed.path.startswith("//")):
        raise ValueError("Expected fixed HTTPS host and absolute path")
    return host.lower(), parsed.path


def bearer(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,4096}=*", value) or len(value) > 4096:
        raise ValueError("Invalid bearer credential")
    return value


def https_status(url, secret):
    """No redirect, proxy, response content, request body or caller parameters."""
    host, path = endpoint(url)
    token = bearer(secret)
    # Build a client context directly to avoid opening SSLKEYLOGFILE.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    # Do not silently downgrade certificate checks on a modified platform.
    if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
        raise RuntimeError("TLS verification required")
    connection = http.client.HTTPSConnection(host, 443, timeout=4, context=context)
    try:
        connection.request("GET", path, headers={"Authorization":"Bearer "+token,
                                                 "Accept":"application/json","Connection":"close"})
        response = connection.getresponse()
        # Do not read the body or forward headers/precise status codes.
        code = response.status
        response.close()
        if 200 <= code < 300:
            return "accepted"
        if code in (401, 403):
            return "rejected"
        return "unavailable"
    finally:
        connection.close()
