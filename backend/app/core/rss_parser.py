"""RSS Feed parser for standard RSS 2.0, Atom, Apple Podcasts, Pocket Casts, and Overcast."""
import re
import xml.etree.ElementTree as ET
from typing import Optional
from app.core.network import get_http_client

ITUNES_LOOKUP_URL = "https://itunes.apple.com/lookup"
UA = "whisperMe/1.0 (Podcast Transcription Tool)"
_NS = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd", "content": "http://purl.org/rss/1.0/modules/content/", "atom": "http://www.w3.org/2005/Atom"}


def resolve_apple_podcast_id(url: str) -> Optional[str]:
    m = re.search(r"/id(\d+)", url)
    return m.group(1) if m else None


def lookup_apple_podcast(podcast_id: str) -> Optional[dict]:
    try:
        resp = get_http_client(trust_env=True).get(ITUNES_LOOKUP_URL, params={"id": podcast_id, "entity": "podcast"}, headers={"User-Agent": UA}, timeout=15.0)
        if resp.status_code == 200:
            results = resp.json().get("results", [])
            return results[0] if results else None
    except Exception:
        pass
    return None


def resolve_apple_episode_url(url: str) -> Optional[dict]:
    pid = resolve_apple_podcast_id(url)
    info = lookup_apple_podcast(pid) if pid else None
    if not info or not info.get("feedUrl"):
        return None
    m = re.search(r"[?&]i=(\d+)", url)
    return {
        "feed_url": info["feedUrl"],
        "podcast_name": info.get("trackName", ""),
        "author": info.get("artistName", ""),
        "image_url": info.get("artworkUrl100", "").replace("100x100", "600x600"),
        "episode_guid": m.group(1) if m else None,
        "source": "apple_podcasts",
    }


def _safe_get_text(el, tag: str) -> str:
    node = el.find(tag) if el is not None else None
    return node.text.strip() if node is not None and node.text else ""


def _clean_html(html: str) -> str:
    if not html:
        return ""
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<br\s*/?>|</p>|</div>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"<[^>]+>", "", html)
    return re.sub(r" {2,}", " ", re.sub(r"\n{3,}", "\n\n", html)).strip()


def _parse_rss_item_to_episode(item, ns: dict, channel_info: dict) -> Optional[dict]:
    enc = item.find("enclosure")
    audio_url = enc.get("url", "") if enc is not None else ""
    if not audio_url:
        return None
    shownotes = _clean_html(_safe_get_text(item, "content:encoded") or _safe_get_text(item, "description"))
    ep_img = item.find("itunes:image")
    return {
        "title": _safe_get_text(item, "title"),
        "audio_url": audio_url,
        "audio_type": enc.get("type", ""),
        "shownotes": shownotes,
        "pub_date": _safe_get_text(item, "pubDate"),
        "duration": _safe_get_text(item, "itunes:duration"),
        "guid": _safe_get_text(item, "guid"),
        "image_url": (ep_img.get("href", "") if ep_img is not None else "") or channel_info.get("image_url", ""),
        "podcast_name": channel_info.get("podcast_name", ""),
        "author": channel_info.get("author", ""),
    }


def parse_rss_feed(feed_url: str, target_guid: str = None) -> Optional[dict]:
    try:
        resp = get_http_client(trust_env=True, follow_redirects=True).get(feed_url, headers={"User-Agent": UA}, timeout=30.0)
        if resp.status_code != 200:
            return None
        for pfx, uri in _NS.items():
            ET.register_namespace(pfx, uri)
        root = ET.fromstring(resp.text)
    except Exception:
        return None

    ch = root.find("channel")
    if ch is None:
        ch = root
    img_el = ch.find("itunes:image")
    ch_info = {
        "podcast_name": _safe_get_text(ch, "title"),
        "author": _safe_get_text(ch, "itunes:author"),
        "image_url": (img_el.get("href", "") if img_el is not None else "") or _safe_get_text(ch, "image/url"),
        "description": _safe_get_text(ch, "description"),
    }
    episodes = [ep for item in ch.findall("item") if (ep := _parse_rss_item_to_episode(item, _NS, ch_info)) and ep.get("audio_url")]
    if not episodes:
        return None
    target = next((ep for ep in episodes if target_guid and (ep.get("guid") == target_guid or target_guid in ep.get("audio_url", ""))), episodes[0])
    return {"podcast_name": ch_info["podcast_name"], "author": ch_info["author"], "image_url": target.get("image_url") or ch_info["image_url"], "description": ch_info["description"], "episode": target}


def _looks_like_rss_url(url: str) -> bool:
    u = url.lower().split("?")[0]
    return any(re.search(p, u) for p in (r"\.xml$", r"\.rss$", r"/feed/?$", r"/rss/?$", r"/podcast\.xml", r"feeds?\.", r"rssfeeds\."))


def resolve_podcast_url(url: str) -> Optional[dict]:
    result = None
    client = get_http_client(trust_env=True, follow_redirects=True)
    if "podcasts.apple.com" in url or "itunes.apple.com" in url:
        if (ai := resolve_apple_episode_url(url)) and ai.get("feed_url"):
            result = parse_rss_feed(ai["feed_url"], target_guid=ai.get("episode_guid"))
            if result:
                result["source"] = "apple_podcasts"
    elif "pca.st" in url or "pocketcasts.com" in url:
        try:
            resp = client.get(url, headers={"User-Agent": UA}, timeout=15.0)
            final = str(resp.url)
            if resp.headers.get("content-type", "").startswith("application/rss"):
                result = parse_rss_feed(final)
            elif "podcasts.apple.com" in final and (ai := resolve_apple_episode_url(final)):
                result = parse_rss_feed(ai["feed_url"])
            elif m := re.search(r'href="(https?://[^"]+/feed[^"]*)"', resp.text):
                result = parse_rss_feed(m.group(1))
        except Exception:
            pass
    elif "overcast.fm" in url:
        try:
            resp = client.get(url, headers={"User-Agent": UA}, timeout=15.0)
            if (m := re.search(r'podcasts\.apple\.com/[^"]+/id(\d+)', resp.text)) and (info := lookup_apple_podcast(m.group(1))) and info.get("feedUrl"):
                result = parse_rss_feed(info["feedUrl"])
        except Exception:
            pass
    elif _looks_like_rss_url(url):
        result = parse_rss_feed(url)

    if result is None:
        try:
            ct = client.head(url, headers={"User-Agent": UA}, timeout=10.0).headers.get("content-type", "")
            if any(k in ct for k in ("rss", "xml", "atom")):
                result = parse_rss_feed(url)
        except Exception:
            pass
    if not result:
        return None
    ep = result.get("episode", {})
    return {
        "title": ep.get("title", result.get("podcast_name", "")),
        "podcast_name": result.get("podcast_name", ""),
        "audio_url": ep.get("audio_url", ""),
        "shownotes": ep.get("shownotes", result.get("description", "")),
        "like_count": 0, "comment_count": 0, "comments": [],
        "image_url": result.get("image_url", ""),
        "source": result.get("source", "rss"),
        "pub_date": ep.get("pub_date", ""),
    }
