"""Unified networking, connection pooling, DoH DNS bypass, SSRF validation, and resilient downloads."""
import ipaddress
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from contextlib import contextmanager
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from app.config import get_short_path_name

CURL_CMD = "curl.exe" if sys.platform == "win32" else "curl"
CURL_SSL_ARGS = ["--ssl-no-revoke"] if sys.platform == "win32" else []

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}

STATIC_IP_MAPS = {
    "token-plan-sgp.xiaomimimo.com": "8.222.147.102",
}

_client_lock = threading.Lock()
_clients: dict[tuple[bool, bool], httpx.Client] = {}
_thread_local = threading.local()
_original_getaddrinfo = socket.getaddrinfo
_patch_applied = False


def get_http_client(trust_env: bool = True, follow_redirects: bool = False) -> httpx.Client:
    """Return a shared connection-pooled httpx.Client."""
    key = (trust_env, follow_redirects)
    with _client_lock:
        client = _clients.get(key)
        if client is None or client.is_closed:
            client = httpx.Client(
                trust_env=trust_env,
                follow_redirects=follow_redirects,
                verify=False,
                limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            )
            _clients[key] = client
        return client


def _is_global_ip(ip_str: str) -> bool:
    """Return True iff ip_str is a publicly routable unicast IP (blocks private/loopback/link-local/CGNAT/multicast)."""
    try:
        ip = ipaddress.ip_address(ip_str.split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        # 100.64.0.0/10 (RFC 6598 CGNAT) is not always marked non-global in older Python builds
        if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.IPv4Network("100.64.0.0/10"):
            return False
        return ip.is_global and not ip.is_multicast and not ip.is_unspecified
    except ValueError:
        return False


def validate_url_safety(url: str, resolve_dns: bool = True) -> str:
    """Validate URL scheme, host, and resolved IP against SSRF targets. Returns stripped URL or raises ValueError."""
    clean = (url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"不支持的 URL 协议: {parsed.scheme or '(空)'}（仅允许 http/https）")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL 缺少有效主机名")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError(f"不允许访问内网或本地主机: {host}")

    try:
        ipaddress.ip_address(host.split("%")[0])
        is_literal_ip = True
    except ValueError:
        is_literal_ip = False

    if is_literal_ip:
        if not _is_global_ip(host):
            raise ValueError(f"不允许访问非公网 IP 地址: {host}")
    elif resolve_dns:
        try:
            infos = _original_getaddrinfo(host, None)
            for info in infos:
                resolved_ip = info[4][0]
                # Clash/Mihomo fake-IP (198.18.0.0/15, 2001:2::/48) is a proxy artifact, not a real LAN target.
                if not resolved_ip.startswith(("198.18.", "2001:2:")) and not _is_global_ip(resolved_ip):
                    raise ValueError(f"域名 {host} 解析到非公网 IP ({resolved_ip})，已拦截")
        except ValueError:
            raise
        except Exception:
            pass
    return clean


def resolve_host_via_doh(host: str) -> str | None:
    """Resolve real IP via static map -> AliDNS DoH -> Tencent DoH -> system DNS (ignoring 198.18.x.x fake-IP)."""
    if not host:
        return None
    if host in STATIC_IP_MAPS:
        return STATIC_IP_MAPS[host]
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass

    client = get_http_client(trust_env=False)
    for doh_base in ("https://dns.alidns.com/resolve", "https://doh.pub/dns-query"):
        try:
            resp = client.get(doh_base, params={"name": host, "type": "1"}, timeout=5.0)
            if resp.status_code == 200:
                for ans in resp.json().get("Answer", []):
                    if ans.get("type") == 1:
                        ip = ans.get("data")
                        if ip and not ip.startswith("198.18."):
                            return ip
        except Exception:
            pass

    try:
        ips = _original_getaddrinfo(host, None)
        if ips:
            ip = ips[0][4][0]
            if ip and not ip.startswith("198.18."):
                return ip
    except Exception:
        pass
    return STATIC_IP_MAPS.get(host)


def _safe_getaddrinfo(*args, **kwargs):
    host = args[0] if args else kwargs.get("host")
    override = getattr(_thread_local, "doh_override", None)
    if override and override[0] == host:
        port = args[1] if len(args) > 1 else kwargs.get("port")
        try:
            target_port = int(port) if port is not None else 0
        except (ValueError, TypeError):
            target_port = port
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (override[1], target_port))]
    return _original_getaddrinfo(*args, **kwargs)


def _ensure_patch():
    global _patch_applied
    if not _patch_applied:
        socket.getaddrinfo = _safe_getaddrinfo
        _patch_applied = True


@contextmanager
def doh_dns_bypass(url: str):
    """Thread-safe context manager temporarily mapping a URL's hostname to its DoH-resolved IP."""
    try:
        host = urlparse(url).hostname
    except Exception:
        host = None
    if not host:
        yield
        return

    real_ip = resolve_host_via_doh(host)
    if real_ip and not real_ip.startswith("198.18."):
        _ensure_patch()
        _thread_local.doh_override = (host, real_ip)
        try:
            yield
        finally:
            _thread_local.doh_override = None
    else:
        yield


def _reset_files_payload(files):
    """Ensure any file-like objects in an httpx `files` argument are rewound before retry."""
    if not files:
        return files
    if isinstance(files, dict):
        for v in files.values():
            fobj = v[1] if isinstance(v, tuple) and len(v) >= 2 else v
            if hasattr(fobj, "seek"):
                try:
                    fobj.seek(0)
                except Exception:
                    pass
    return files


def safe_httpx_request(
    method: str,
    url: str,
    headers=None,
    follow_redirects: bool = False,
    timeout: float = 15.0,
    use_doh_fallback: bool = True,
    **kwargs,
) -> httpx.Response:
    """Pooled HTTP request: fast proxy attempt -> direct/DoH fallback with zero dead backoff."""
    req_headers = headers if headers is not None else DEFAULT_HEADERS
    m = method.upper()
    files = kwargs.get("files")

    try:
        client = get_http_client(trust_env=True, follow_redirects=follow_redirects)
        resp = client.request(m, url, headers=req_headers, timeout=timeout, **kwargs)
        if resp.status_code < 400:
            return resp
        resp.raise_for_status()
    except Exception as e:
        print(f"⚠️ [LOG] safe_httpx_request 代理模式({m} {url})失败: {e}，切换直连...")

    _reset_files_payload(files)
    if use_doh_fallback:
        with doh_dns_bypass(url):
            client = get_http_client(trust_env=False, follow_redirects=follow_redirects)
            return client.request(m, url, headers=req_headers, timeout=timeout, **kwargs)
    client = get_http_client(trust_env=False, follow_redirects=follow_redirects)
    return client.request(m, url, headers=req_headers, timeout=timeout, **kwargs)


def resolve_redirects_via_doh(url: str, max_redirects: int = 5) -> str:
    """Resolve HTTP 3xx redirects using DoH-safe client while blocking internal redirect targets."""
    current_url = url
    for _ in range(max_redirects):
        host_name = (urlparse(current_url).hostname or "").lower()
        if "xmcdn.com" in host_name or "xyzcdn.net" in host_name:
            break
        try:
            with doh_dns_bypass(current_url):
                client = get_http_client(trust_env=False, follow_redirects=False)
                resp = client.head(current_url, headers=DEFAULT_HEADERS, timeout=5.0)
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("Location")
                    if loc:
                        next_url = urllib.parse.urljoin(current_url, loc)
                        validate_url_safety(next_url)
                        current_url = next_url
                        continue
                break
        except ValueError:
            raise
        except Exception:
            break
    return current_url


def _stream_to_file(client: httpx.Client, url: str, local_path: str, progress_callback=None, headers=None) -> bool:
    with client.stream("GET", url, headers=headers or {"User-Agent": "whisperMe/1.0"}, timeout=300.0) as resp:
        if resp.status_code != 200:
            return False
        total = int(resp.headers.get("content-length", 0))
        downloaded, last_pct, last_ts = 0, -1.0, 0.0
        with open(local_path, "wb") as f:
            for chunk in resp.iter_bytes(chunk_size=65536):
                f.write(chunk)
                downloaded += len(chunk)
                if progress_callback and total > 0:
                    pct, now = min(95.0, (downloaded / total) * 95.0), time.monotonic()
                    if pct - last_pct >= 1.0 or (now - last_ts) >= 0.5:
                        last_pct, last_ts = pct, now
                        progress_callback(pct)
        return True


def download_file_with_fallback(url: str, local_path: str, progress_callback=None, headers=None):
    """4-tier download fallback: httpx proxy -> httpx DoH direct -> curl proxy -> curl DoH direct."""
    downloaded = False
    for use_proxy in (True, False):
        try:
            if use_proxy:
                downloaded = _stream_to_file(get_http_client(True, True), url, local_path, progress_callback, headers=headers)
            else:
                with doh_dns_bypass(url):
                    downloaded = _stream_to_file(get_http_client(False, True), url, local_path, progress_callback, headers=headers)
            if downloaded:
                break
        except Exception as e:
            if str(e) == "TASK_CANCELLED":
                raise
    if not downloaded:
        short_out, host = get_short_path_name(local_path), urlparse(url).hostname
        cmds = [[CURL_CMD, *CURL_SSL_ARGS, "-L", "-o", short_out, "-s", "--max-time", "300", url]]
        if host and (ip := resolve_host_via_doh(host)):
            cmds.append([CURL_CMD, *CURL_SSL_ARGS, "-L", "-o", short_out, "-s", "--max-time", "300", "--resolve", f"{host}:443:{ip}", url])
        for cmd in cmds:
            try:
                if subprocess.run(cmd, capture_output=True, timeout=310).returncode == 0 and os.path.exists(local_path):
                    downloaded = True
                    break
            except Exception:
                pass
    if not downloaded:
        raise Exception("所有下载方式均失败")
    if progress_callback:
        progress_callback(100.0)


def clean_html_to_text(html_content: str) -> str:
    if not html_content:
        return ""
    soup = BeautifulSoup(html_content, "html.parser")
    for br in soup.find_all(["br", "br/"]):
        br.replace_with("\n")
    for block in soup.find_all(["p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li"]):
        block.insert_before("\n")
        block.insert_after("\n")
    text = re.sub(r"\n\s*\n", "\n\n", soup.get_text(separator=""))
    return "\n".join(line.strip() for line in text.split("\n")).strip()


def find_nested_key(data, target_key):
    if isinstance(data, dict):
        if target_key in data:
            return data[target_key]
        for v in data.values():
            res = find_nested_key(v, target_key)
            if res is not None:
                return res
    elif isinstance(data, list):
        for item in data:
            res = find_nested_key(item, target_key)
            if res is not None:
                return res
    return None
