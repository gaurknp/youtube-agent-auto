"""YouTube Data API v3 OAuth2 & Resumable Video Publisher (pure requests, zero heavy deps)."""
from __future__ import annotations

import json
import mimetypes
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
OAUTH_CLIENT_PATH = DATA_DIR / "youtube_oauth.json"
TOKENS_PATH = DATA_DIR / "youtube_tokens.json"
HISTORY_PATH = DATA_DIR / "publish_history.json"

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
YT_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
YT_THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"

VALID_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
VALID_PRIVACY = {"private", "unlisted", "public"}


def _read_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_oauth_client() -> dict[str, str]:
    """Load Google OAuth2 client_id & client_secret from file or environment."""
    env_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    env_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    data = _read_json(OAUTH_CLIENT_PATH, {})
    # Support raw Google Cloud Console downloaded JSON ("installed" or "web")
    if "installed" in data:
        data = data["installed"]
    elif "web" in data:
        data = data["web"]
    return {
        "client_id": env_id or str(data.get("client_id", "")).strip(),
        "client_secret": env_secret or str(data.get("client_secret", "")).strip(),
    }


def save_oauth_client(payload: dict[str, Any]) -> dict[str, Any]:
    """Save Google OAuth client credentials (accepts either flat dict or Google Console JSON)."""
    if "installed" in payload:
        c = payload["installed"]
    elif "web" in payload:
        c = payload["web"]
    else:
        c = payload
    cleaned = {
        "client_id": str(c.get("client_id", "")).strip(),
        "client_secret": str(c.get("client_secret", "")).strip(),
    }
    _write_json(OAUTH_CLIENT_PATH, cleaned)
    return {"saved": True, "has_client_id": bool(cleaned["client_id"]), "has_client_secret": bool(cleaned["client_secret"])}


def load_tokens() -> dict[str, Any]:
    tokens = _read_json(TOKENS_PATH, {})
    env_refresh = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if env_refresh and not tokens.get("refresh_token"):
        tokens["refresh_token"] = env_refresh
    return tokens


def save_tokens(tokens: dict[str, Any]) -> None:
    _write_json(TOKENS_PATH, tokens)


def build_auth_url(redirect_uri: str) -> dict[str, Any]:
    client = load_oauth_client()
    if not client["client_id"] or not client["client_secret"]:
        return {"ok": False, "error": "Save your Google OAuth Client ID and Client Secret first."}
    params = {
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(YOUTUBE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
    }
    return {"ok": True, "auth_url": f"{GOOGLE_AUTH_URL}?{urlencode(params)}"}


def exchange_code(code: str, redirect_uri: str) -> dict[str, Any]:
    client = load_oauth_client()
    if not client["client_id"] or not client["client_secret"]:
        return {"ok": False, "error": "Missing OAuth client_id / client_secret."}
    resp = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": code.strip(),
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    if not resp.ok:
        return {"ok": False, "error": f"Token exchange failed ({resp.status_code}): {resp.text[:300]}"}
    data = resp.json()
    tokens = load_tokens()
    tokens["access_token"] = data["access_token"]
    if data.get("refresh_token"):
        tokens["refresh_token"] = data["refresh_token"]
    tokens["expires_at"] = int(time.time()) + int(data.get("expires_in", 3600)) - 60
    save_tokens(tokens)
    status = get_youtube_status()
    return {"ok": True, "status": status}


_LAST_TOKEN_ERROR = ""


def refresh_access_token() -> str | None:
    global _LAST_TOKEN_ERROR
    _LAST_TOKEN_ERROR = ""
    client = load_oauth_client()
    tokens = load_tokens()
    refresh_tok = tokens.get("refresh_token", "").strip()
    if not (client["client_id"] and client["client_secret"] and refresh_tok):
        _LAST_TOKEN_ERROR = "Missing client_id, client_secret, or refresh_token."
        return None
    resp = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "refresh_token": refresh_tok,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if not resp.ok:
        _LAST_TOKEN_ERROR = f"OAuth refresh failed ({resp.status_code}): {resp.text[:200]}"
        return None
    data = resp.json()
    tokens["access_token"] = data["access_token"]
    tokens["expires_at"] = int(time.time()) + int(data.get("expires_in", 3600)) - 60
    save_tokens(tokens)
    return tokens["access_token"]


def get_valid_access_token() -> str | None:
    tokens = load_tokens()
    access = tokens.get("access_token", "").strip()
    expires_at = int(tokens.get("expires_at", 0) or 0)
    if access and time.time() < expires_at:
        return access
    return refresh_access_token()


def get_youtube_status() -> dict[str, Any]:
    client = load_oauth_client()
    tokens = load_tokens()
    has_client = bool(client["client_id"] and client["client_secret"])
    has_refresh = bool(tokens.get("refresh_token"))
    result: dict[str, Any] = {
        "has_client": has_client,
        "connected": False,
        "has_refresh_token": has_refresh,
        "channel_title": tokens.get("channel_title", ""),
        "channel_id": tokens.get("channel_id", ""),
    }
    if not has_client or not has_refresh:
        return result

    token = get_valid_access_token()
    if not token:
        result["error"] = _LAST_TOKEN_ERROR or "Refresh token could not be refreshed."
        return result

    try:
        resp = requests.get(
            YT_CHANNELS_URL,
            params={"part": "snippet,statistics", "mine": "true"},
            headers={"Authorization": f"Bearer {token}"},
            timeout=15,
        )
        if resp.ok:
            items = resp.json().get("items", [])
            if items:
                ch = items[0]
                tokens["channel_id"] = ch["id"]
                tokens["channel_title"] = ch["snippet"]["title"]
                save_tokens(tokens)
                result["connected"] = True
                result["channel_id"] = ch["id"]
                result["channel_title"] = ch["snippet"]["title"]
                result["subscribers"] = ch.get("statistics", {}).get("subscriberCount", "0")
            else:
                result["error"] = "Google account has no YouTube channel."
        elif resp.status_code == 403:
            # Token is valid for upload even if youtube.readonly scope wasn't granted
            result["connected"] = True
            result["channel_title"] = tokens.get("channel_title") or "Authorized (Upload Scope)"
        else:
            result["error"] = f"YouTube API error {resp.status_code}: {resp.text[:200]}"
    except Exception as exc:
        result["error"] = str(exc)
    return result


def build_video_metadata(
    title: str,
    description: str,
    tags: list[str] | None = None,
    privacy_status: str = "private",
    publish_at: str = "",
    category_id: str = "22",
    made_for_kids: bool = False,
) -> dict[str, Any]:
    """Validate and format YouTube Data API v3 snippet + status payload."""
    clean_title = (title or "Untitled Video").strip()[:100]
    clean_desc = (description or "").strip()[:5000]
    privacy = privacy_status.lower().strip()
    if privacy not in VALID_PRIVACY:
        privacy = "private"

    # Trim tags to YouTube's 500-char total limit
    clean_tags: list[str] = []
    total_len = 0
    for t in (tags or []):
        tag = str(t).strip()
        if not tag:
            continue
        if total_len + len(tag) + 1 > 480:
            break
        clean_tags.append(tag)
        total_len += len(tag) + 1

    status_obj: dict[str, Any] = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": bool(made_for_kids),
    }
    if publish_at.strip():
        # YouTube requires privacyStatus="private" when scheduling publishAt
        status_obj["privacyStatus"] = "private"
        status_obj["publishAt"] = publish_at.strip()

    return {
        "snippet": {
            "title": clean_title,
            "description": clean_desc,
            "tags": clean_tags,
            "categoryId": str(category_id or "22"),
        },
        "status": status_obj,
    }


def _append_history(entry: dict[str, Any]) -> None:
    history = _read_json(HISTORY_PATH, [])
    history.insert(0, entry)
    _write_json(HISTORY_PATH, history[:50])


def get_publish_history() -> list[dict[str, Any]]:
    return _read_json(HISTORY_PATH, [])


def get_recent_channel_titles(limit: int = 25) -> list[str]:
    """Fetch recent uploaded video titles from the connected YouTube channel (for GitHub Actions deduplication)."""
    token = get_valid_access_token()
    if not token:
        return []
    try:
        ch_resp = requests.get(
            YT_CHANNELS_URL,
            params={"part": "contentDetails", "mine": "true"},
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if not ch_resp.ok:
            return []
        items = ch_resp.json().get("items", [])
        if not items:
            return []
        uploads_pl = items[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
        if not uploads_pl:
            return []
        pl_resp = requests.get(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={"part": "snippet", "playlistId": uploads_pl, "maxResults": min(50, limit)},
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if not pl_resp.ok:
            return []
        return [
            it.get("snippet", {}).get("title", "")
            for it in pl_resp.json().get("items", [])
            if it.get("snippet", {}).get("title")
        ]
    except Exception:
        return []


def publish_video(
    video_path: str,
    title: str,
    description: str,
    tags: list[str] | None = None,
    thumbnail_path: str = "",
    privacy_status: str = "private",
    publish_at: str = "",
    category_id: str = "22",
    made_for_kids: bool = False,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Upload video + optional thumbnail to YouTube (or validate & simulate in dry_run mode)."""
    metadata = build_video_metadata(
        title=title,
        description=description,
        tags=tags,
        privacy_status=privacy_status,
        publish_at=publish_at,
        category_id=category_id,
        made_for_kids=made_for_kids,
    )

    vp = Path(video_path.strip()) if video_path and video_path.strip() else None
    if not dry_run:
        if vp is None or not vp.is_file():
            return {"ok": False, "error": f"Video file not found: {video_path}"}
        if vp.suffix.lower() not in VALID_VIDEO_EXTS:
            return {"ok": False, "error": f"Unsupported video extension: {vp.suffix}"}

    tp = Path(thumbnail_path.strip()) if thumbnail_path and thumbnail_path.strip() else None
    if tp is not None and not dry_run and not tp.is_file():
        return {"ok": False, "error": f"Thumbnail file not found: {thumbnail_path}"}

    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if dry_run:
        fake_id = f"DRYRUN_{int(time.time())}"
        record = {
            "ok": True,
            "dry_run": True,
            "video_id": fake_id,
            "watch_url": f"https://youtube.com/watch?v={fake_id}",
            "studio_url": f"https://studio.youtube.com/video/{fake_id}/edit",
            "title": metadata["snippet"]["title"],
            "privacy_status": metadata["status"]["privacyStatus"],
            "publish_at": metadata["status"].get("publishAt", ""),
            "video_file": str(vp) if vp else "(none — metadata-only dry run)",
            "thumbnail_file": str(tp) if tp else "",
            "published_at": now_iso,
            "metadata": metadata,
        }
        _append_history(record)
        return record

    token = get_valid_access_token()
    if not token:
        detail = f" ({_LAST_TOKEN_ERROR})" if _LAST_TOKEN_ERROR else ""
        return {"ok": False, "error": f"YouTube channel not connected{detail}. Reconnect OAuth2 in the YouTube Publish tab."}

    file_size = vp.stat().st_size  # type: ignore[union-attr]
    mime_type, _ = mimetypes.guess_type(str(vp))
    mime_type = mime_type or "video/mp4"

    # Step 1: Initiate resumable upload session
    init_resp = requests.post(
        YT_UPLOAD_URL,
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_size),
            "X-Upload-Content-Type": mime_type,
        },
        json=metadata,
        timeout=30,
    )
    if not init_resp.ok:
        return {"ok": False, "error": f"Upload init failed ({init_resp.status_code}): {init_resp.text[:300]}"}

    upload_url = init_resp.headers.get("Location")
    if not upload_url:
        return {"ok": False, "error": "YouTube did not return a resumable upload Location header."}

    # Step 2: Stream video in 4 MB chunks
    chunk_size = 4 * 1024 * 1024
    video_data = None
    with open(vp, "rb") as fh:  # type: ignore[arg-type]
        start = 0
        while start < file_size:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            end = start + len(chunk) - 1
            put_resp = requests.put(
                upload_url,
                headers={
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Content-Type": mime_type,
                },
                data=chunk,
                timeout=300,
            )
            if put_resp.status_code in (200, 201):
                video_data = put_resp.json()
                break
            if put_resp.status_code == 308:
                start = end + 1
                continue
            return {"ok": False, "error": f"Chunk upload failed ({put_resp.status_code}): {put_resp.text[:300]}"}

    if not video_data or not video_data.get("id"):
        return {"ok": False, "error": "Upload finished without returning a video ID."}

    video_id = video_data["id"]
    thumb_uploaded = False
    thumb_error = ""

    # Step 3: Optional thumbnail upload
    if tp is not None and tp.is_file():
        t_mime, _ = mimetypes.guess_type(str(tp))
        t_resp = requests.post(
            YT_THUMB_URL,
            params={"videoId": video_id, "uploadType": "media"},
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": t_mime or "image/png",
            },
            data=tp.read_bytes(),
            timeout=60,
        )
        if t_resp.ok:
            thumb_uploaded = True
        else:
            thumb_error = f"Thumbnail upload failed ({t_resp.status_code}): {t_resp.text[:200]}"

    record = {
        "ok": True,
        "dry_run": False,
        "video_id": video_id,
        "watch_url": f"https://youtube.com/watch?v={video_id}",
        "studio_url": f"https://studio.youtube.com/video/{video_id}/edit",
        "title": metadata["snippet"]["title"],
        "privacy_status": metadata["status"]["privacyStatus"],
        "publish_at": metadata["status"].get("publishAt", ""),
        "video_file": str(vp),
        "thumbnail_uploaded": thumb_uploaded,
        "thumbnail_error": thumb_error,
        "published_at": now_iso,
    }
    _append_history(record)
    return record
