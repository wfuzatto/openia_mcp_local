"""HTTPS com DNS validado e IP fixado para impedir SSRF e DNS rebinding."""

import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlsplit


def public_ip(value):
    ip = ipaddress.ip_address(value)
    if ip.version == 6 and ip.ipv4_mapped:
        return False
    return (
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        super().__init__(host, 443, timeout=10, context=ssl.create_default_context())
        self.ip = ip

    def connect(self):
        sock = socket.create_connection((self.ip, 443), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


class Transport:
    def __init__(self, hosts):
        self.hosts = {h.lower().strip() for h in hosts if h.strip()}

    def validate(self, url):
        if not isinstance(url, str) or len(url) > 2048:
            raise ValueError("invalid_url")
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.hostname.lower() not in self.hosts
            or parsed.port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or not parsed.path.startswith("/")
            or any(ord(c) < 33 for c in url)
        ):
            raise ValueError("invalid_url")
        return parsed

    def post(self, url, body, headers):
        parsed = self.validate(url)
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        ips = list(dict.fromkeys(a[4][0] for a in addresses))
        if not ips or not all(public_ip(ip) for ip in ips):
            raise ValueError("non_public_address")
        path = parsed.path + ("?" + parsed.query if parsed.query else "")
        # Conecta ao IP já verificado. TLS valida o nome original.
        conn = PinnedHTTPS(parsed.hostname, ips[0])
        try:
            conn.request("POST", path, body=body, headers=headers)
            response = conn.getresponse()
            raw = response.read(4097)
            if len(raw) > 4096:
                raise ValueError("response_too_large")
            return response.status, raw
        except http.client.HTTPException as exc:
            raise OSError("webhook_http_error") from exc
        finally:
            conn.close()
