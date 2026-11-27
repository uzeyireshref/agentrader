"""Exact browser boundary for local mode or one explicit HTTPS reverse proxy origin.

The API remains loopback-only. Forwarded identity/host/proto headers are not trusted.
The TLS proxy must preserve Host and Origin and support WebSocket upgrades.
"""
import re
from urllib.parse import urlsplit


def boundary_error(connection, settings=None, *, websocket=False):
    authority = connection.headers.get('host', '')
    origin = connection.headers.get('origin')
    public_origin = getattr(settings, 'public_origin', '')
    if public_origin:
        configured = urlsplit(public_origin)
        hosts = {configured.netloc}
        if configured.port in (None, 443):
            hosts.update((configured.hostname, configured.hostname + ':443'))
        if not authority.isascii() or authority.lower() not in hosts:
            return 'INVALID_HOST'
        origins = {'https://' + host for host in hosts}
        if origin is not None and origin.isascii():
            origin = origin.lower()
    else:
        if not re.fullmatch(r'(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?', authority):
            return 'INVALID_HOST'
        if not websocket and connection.url.scheme != 'http':
            return 'LOCAL_HTTP_REQUIRED'
        origins = {'http://' + authority}
    if (websocket and origin is None) or (origin is not None and origin not in origins):
        return 'CROSS_ORIGIN_DENIED'
    return None
