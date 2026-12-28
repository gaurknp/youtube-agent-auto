"""Public YouTube RSS / Atom feed fetcher (zero API key required)."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

import requests

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


def resolve_channel_id(identifier: str) -> str | None:
    """Resolve a UC... channel ID, @handle, or YouTube channel URL to a UC... ID."""
    s = identifier.strip()
    if not s:
        return None
    if re.fullmatch(r"UC[a-zA-Z0-9_-]{22}", s):
        return s
    m = re.search(r"channel/(UC[a-zA-Z0-9_-]{22})", s)
    if m:
        return m.group(1)

    url = s if s.startswith("http") else f"https://www.youtube.com/{s.lstrip('/')}"
    try:
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if resp.ok:
            m2 = re.search(r'"externalId":"(UC[a-zA-Z0-9_-]{22})"', resp.text)
            if m2:
                return m2.group(1)
            m3 = re.search(r'channel_id=(UC[a-zA-Z0-9_-]{22})', resp.text)
            if m3:
                return m3.group(1)
    except Exception:
        return None
    return None


def fetch_channel_feed(channel_input: str) -> dict[str, Any]:
    """Fetch up to 15 recent public videos + view counts from YouTube's public Atom feed."""
    cid = resolve_channel_id(channel_input)
    if not cid:
        return {"channel_input": channel_input, "error": "Could not resolve channel ID", "videos": []}

    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    last_err = ""
    for attempt in range(2):
        try:
            resp = requests.get(feed_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}, timeout=15)
            resp.raise_for_status()
            root = ET.fromstring(resp.text)
            channel_title = root.findtext("atom:title", default=cid, namespaces=NS)
            videos = []
            for entry in root.findall("atom:entry", NS):
                title = entry.findtext("atom:title", default="", namespaces=NS)
                published = entry.findtext("atom:published", default="", namespaces=NS)
                link_el = entry.find("atom:link", NS)
                url = link_el.attrib.get("href", "") if link_el is not None else ""
                group = entry.find("media:group", NS)
                views = 0
                if group is not None:
                    comm = group.find("media:community", NS)
                    if comm is not None:
                        stats = comm.find("media:statistics", NS)
                        if stats is not None:
                            views = int(stats.attrib.get("views", "0") or 0)
                videos.append({
                    "channel": channel_title,
                    "channel_id": cid,
                    "title": title,
                    "views": views,
                    "url": url,
                    "published": published[:10],
                })
            if videos:
                return {"channel": channel_title, "channel_id": cid, "videos": videos}
        except Exception as exc:
            last_err = str(exc)
    return {"channel_input": channel_input, "channel_id": cid, "error": last_err or "Empty feed", "videos": []}
