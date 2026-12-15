"""Property-based tests for SSRF guards, DoH resolution, and thread-safe socket bypass."""
import socket
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from app.core.network import doh_dns_bypass, validate_url_safety


@settings(max_examples=40)
@given(
    scheme=st.sampled_from(["file", "ftp", "gopher", "javascript", "data", ""]),
    tail=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789./", min_size=1, max_size=20),
)
def test_prop_ssrf_rejects_non_http_schemes(scheme, tail):
    """Bug #40 (76cc9fe): Non-HTTP(S) URL schemes are always rejected."""
    url = f"{scheme}://{tail}" if scheme else tail
    with pytest.raises(ValueError):
        validate_url_safety(url, resolve_dns=False)


@settings(max_examples=50)
@given(
    ip=st.one_of(
        st.from_regex(r"127\.(?:[0-9]{1,2}|1[0-9]{2}|2[0-4][0-9]|25[0-5])\.(?:0|1)\.(?:1|2)", fullmatch=True),
        st.from_regex(r"169\.254\.(?:1|169)\.(?:1|254)", fullmatch=True),
        st.from_regex(r"100\.(?:6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.0\.1", fullmatch=True),
        st.sampled_from(["10.0.0.1", "172.16.0.1", "192.168.1.1", "0.0.0.0", "[::1]", "[fe80::1]", "[::ffff:127.0.0.1]"]),
    )
)
def test_prop_ssrf_rejects_non_global_ips(ip):
    """I-12: All loopback, RFC1918, link-local, CGNAT, and IPv6 local literals are rejected."""
    with pytest.raises(ValueError):
        validate_url_safety(f"https://{ip}/podcast.mp3", resolve_dns=False)


@settings(max_examples=20)
@given(port=st.one_of(st.just(443), st.just("443"), st.just(None), st.just(8080)))
def test_prop_doh_getaddrinfo_port_coercion(port):
    """Bug #45 (7a35a0a): custom_getaddrinfo coerces str/int/None ports cleanly."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("app.core.network.resolve_host_via_doh", lambda h: "93.184.216.34")
        with doh_dns_bypass("https://example.org/test"):
            res = socket.getaddrinfo("example.org", port)
            assert len(res) == 1
            assert res[0][4][0] == "93.184.216.34"
            assert isinstance(res[0][4][1], int)
