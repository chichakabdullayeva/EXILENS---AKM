"""Operator-credentialed public sources added in release 1.26: Bluesky, GitLab public snippets, Mastodon and
reviewed public Matrix rooms.

Each is read once per run for every workspace and matched with `app.auto_monitoring.fan_out`, like the catalog and
the gist stream. Each stays off until the platform operator saves the credential the provider requires (see
`ready()`); nothing is read anonymously where the provider asks for an account. Read positions are kept in platform
settings so each run reads only what is new.

* **Bluesky**: post search (`app.bsky.feed.searchPosts`) needs a signed-in session, so the operator saves a handle
  and an *app password* (never the account password). One search per verified domain, newest posts since the last
  read.
* **GitLab**: the documented list of public snippets (`GET /snippets/public`) with a token of the operator's account
  (read_api); raw files are read only from gitlab.com, size-capped.
* **Mastodon**: full-text search covers only posts whose authors opted in to search, and needs a token of an account
  on the operator's chosen instance (read:search). One search per verified domain.
* **Matrix**: only rooms an administrator listed, read with the operator's access token through the client API's
  `/messages`. EXILENS never joins a room: a room that is not world-readable (or that the account has not been let
  into by its moderators) answers 403 and is reported as refused.
"""
import html
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit

from app.collectors.http import RateLimited, https_only, read_json, read_text

TAG = re.compile(r"<[^>]+>")
FIRST_WINDOW = timedelta(hours=6)
OVERLAP = timedelta(minutes=5)
MAX_DOMAINS = 200
RUN_SECONDS = 150

BLUESKY_HOST = "https://bsky.social"
GITLAB_API = "https://gitlab.com/api/v4/snippets/public"
GITLAB_RAW_HOST = "gitlab.com"
MATRIX_ROOM = re.compile(r"^[!#][A-Za-z0-9._=\-/+]{1,200}:[A-Za-z0-9.\-]{1,200}(?::\d{1,5})?$")
SOURCES = {"bluesky": "bsky.app", "gitlab_snippets": "gitlab.com/snippets", "mastodon": "mastodon",
           "matrix": "matrix"}


def ready(source):
    from app import platform_settings as ps
    if source == "bluesky":
        return bool(ps.get("bluesky_handle") and ps.get("bluesky_app_password"))
    if source == "gitlab_snippets":
        return bool(ps.get("gitlab_token"))
    if source == "mastodon":
        return bool(ps.get("mastodon_instance") and ps.get("mastodon_token"))
    if source == "matrix":
        return bool(ps.get("matrix_homeserver") and ps.get("matrix_token") and matrix_rooms())
    return False


def plain(text):
    return html.unescape(TAG.sub(" ", text or "")).strip()


def when(value):
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else None
    except ValueError:
        return None
    return moment.astimezone(timezone.utc) if moment and moment.tzinfo else moment


def _since(setting, started):
    from app import platform_settings as ps
    previous = when(ps.get(setting)) or started - FIRST_WINDOW
    return min(previous, started) - OVERLAP


def _finish(setting, source, started, items):
    from app import platform_settings as ps
    from app.auto_monitoring import fan_out
    count = fan_out(source, SOURCES[source], items) if items else 0
    ps.save(setting, started.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return count


def _domains():
    from app.auto_monitoring import verified_domains
    return sorted({domain for _, domain in verified_domains()})[:MAX_DOMAINS]


# -- Bluesky -------------------------------------------------------------------------------------------------

def bluesky_session(handle, app_password, *, post=None):
    reply = read_json(f"{BLUESKY_HOST}/xrpc/com.atproto.server.createSession", provider="Bluesky", method="POST",
                      body={"identifier": handle, "password": app_password}, get=post, limit=200_000)
    token = reply.get("accessJwt") if isinstance(reply, dict) else None
    if not isinstance(token, str) or not token:
        raise ValueError("Bluesky did not return a session.")
    return token


def bluesky_url(post):
    author = (post.get("author") or {}).get("handle") if isinstance(post.get("author"), dict) else None
    uri = post.get("uri") if isinstance(post.get("uri"), str) else ""
    rkey = uri.rsplit("/", 1)[-1] if uri.startswith("at://") and "/app.bsky.feed.post/" in uri else None
    if not (isinstance(author, str) and rkey and re.fullmatch(r"[A-Za-z0-9._:~-]{1,64}", rkey)):
        return None
    return f"https://bsky.app/profile/{quote(author, safe='.:')}/post/{rkey}"


def bluesky_watch(*, get=None, post=None, now=None):
    from app import platform_settings as ps
    started = now or datetime.now(timezone.utc)
    since = _since("bluesky_since", started)
    domains = _domains()
    items = []
    if domains:
        token = bluesky_session(ps.get("bluesky_handle"), ps.get("bluesky_app_password"), post=post)
        deadline = time.monotonic() + RUN_SECONDS
        for domain in domains:
            if time.monotonic() > deadline:
                break
            reply = read_json(f"{BLUESKY_HOST}/xrpc/app.bsky.feed.searchPosts", provider="Bluesky", get=get,
                              headers={"Authorization": f"Bearer {token}"}, limit=3_000_000,
                              params={"q": domain, "sort": "latest", "limit": 100,
                                      "since": since.strftime("%Y-%m-%dT%H:%M:%SZ")})
            for entry in (reply.get("posts") or []) if isinstance(reply, dict) else []:
                if not isinstance(entry, dict) or not isinstance(entry.get("record"), dict):
                    continue
                url, text = bluesky_url(entry), str(entry["record"].get("text", ""))[:20_000]
                if url and text:
                    author = (entry.get("author") or {}).get("handle", "")
                    items.append((url, f"bluesky:{author}"[:128], text, when(entry["record"].get("createdAt"))))
    return _finish("bluesky_since", "bluesky", started, items)


# -- GitLab public snippets ----------------------------------------------------------------------------------

def gitlab_raw_allowed(url):
    if not isinstance(url, str) or len(url) > 1024:
        return False
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.hostname == GITLAB_RAW_HOST and parts.port is None
            and not parts.username and "/raw" in parts.path)


def gitlab_watch(*, get=None, now=None, max_files=150):
    from app import platform_settings as ps
    from app.signals import mentions_domain
    started = now or datetime.now(timezone.utc)
    since = _since("gitlab_since", started)
    domains = _domains()
    items = []
    if domains:
        token = ps.get("gitlab_token")
        headers = {"PRIVATE-TOKEN": token}
        snippets = read_json(GITLAB_API, provider="GitLab", get=get, headers=headers, limit=5_000_000,
                             params={"per_page": 100, "created_after": since.strftime("%Y-%m-%dT%H:%M:%SZ")})
        read = 0
        deadline = time.monotonic() + RUN_SECONDS
        for snippet in snippets if isinstance(snippets, list) else []:
            if not isinstance(snippet, dict) or snippet.get("visibility") not in (None, "public"):
                continue
            url = snippet.get("web_url")
            if not (isinstance(url, str) and url.startswith("https://gitlab.com/")):
                continue
            files = snippet.get("files") if isinstance(snippet.get("files"), list) else [{"raw_url": snippet.get("raw_url")}]
            author = (snippet.get("author") or {}).get("username", "") if isinstance(snippet.get("author"), dict) else ""
            for meta in files[:10]:
                raw = meta.get("raw_url") if isinstance(meta, dict) else None
                if read >= max_files or time.monotonic() > deadline or not gitlab_raw_allowed(raw):
                    continue
                read += 1
                try:
                    text = read_text(raw, provider="GitLab", get=get, headers=headers, limit=1_000_000)
                except RateLimited:
                    raise
                except ValueError:
                    continue   # one unavailable or oversized file must not stop the run
                if "\x00" in text[:8192]:
                    continue
                if any(mentions_domain(text, d) for d in domains):
                    items.append((url[:1024], f"gitlab:{author}"[:128], text[:200_000], when(snippet.get("created_at"))))
    return _finish("gitlab_since", "gitlab_snippets", started, items)


# -- Mastodon ------------------------------------------------------------------------------------------------

def mastodon_base():
    from app import platform_settings as ps
    value = ps.get("mastodon_instance").strip().rstrip("/")
    if not value.startswith("https://"):
        value = "https://" + value
    return https_only(value)


def mastodon_watch(*, get=None, now=None):
    from app import platform_settings as ps
    started = now or datetime.now(timezone.utc)
    since = _since("mastodon_since", started)
    domains = _domains()
    items = []
    if domains:
        base, token = mastodon_base(), ps.get("mastodon_token")
        deadline = time.monotonic() + RUN_SECONDS
        for domain in domains:
            if time.monotonic() > deadline:
                break
            reply = read_json(f"{base}/api/v2/search", provider="Mastodon", get=get, limit=3_000_000,
                              headers={"Authorization": f"Bearer {token}"},
                              params={"q": domain, "type": "statuses", "limit": 40, "resolve": "false"})
            for status in (reply.get("statuses") or []) if isinstance(reply, dict) else []:
                if not isinstance(status, dict) or status.get("visibility") not in ("public", "unlisted"):
                    continue
                published = when(status.get("created_at"))
                url = status.get("url") or status.get("uri")
                if not (isinstance(url, str) and url.startswith("https://")) or (published and published < since):
                    continue
                account = (status.get("account") or {}).get("acct", "") if isinstance(status.get("account"), dict) else ""
                items.append((url[:1024], f"mastodon:{account}"[:128], plain(status.get("content"))[:20_000], published))
    return _finish("mastodon_since", "mastodon", started, items)


# -- Matrix --------------------------------------------------------------------------------------------------

def matrix_rooms():
    from app import platform_settings as ps
    rooms = [line.strip() for line in ps.get("matrix_rooms").replace(",", "\n").splitlines() if line.strip()]
    return [room for room in rooms if MATRIX_ROOM.match(room)][:50]


def matrix_base():
    from app import platform_settings as ps
    value = ps.get("matrix_homeserver").strip().rstrip("/")
    if not value.startswith("https://"):
        value = "https://" + value
    return https_only(value)


def matrix_watch(*, get=None, now=None):
    """Read the newest messages of each listed room. A room the account may not read is reported, never joined."""
    from app import platform_settings as ps
    started = now or datetime.now(timezone.utc)
    since = _since("matrix_since", started)
    floor = int(since.timestamp() * 1000)
    items, refused = [], []
    if _domains():
        base, token = matrix_base(), ps.get("matrix_token")
        headers = {"Authorization": f"Bearer {token}"}
        for room in matrix_rooms():
            room_id = room
            try:
                if room.startswith("#"):
                    alias = read_json(f"{base}/_matrix/client/v3/directory/room/{quote(room, safe='')}",
                                      provider="Matrix", get=get, headers=headers, limit=100_000)
                    room_id = alias.get("room_id") if isinstance(alias, dict) else None
                    if not isinstance(room_id, str):
                        continue
                page = read_json(f"{base}/_matrix/client/v3/rooms/{quote(room_id, safe='')}/messages",
                                 provider="Matrix", get=get, headers=headers, limit=3_000_000,
                                 params={"dir": "b", "limit": 100})
            except RateLimited:
                raise
            except ValueError as exc:
                if "HTTP 403" in str(exc):
                    refused.append(room)   # not world-readable and not joined: EXILENS does not join rooms
                    continue
                raise
            for event in (page.get("chunk") or []) if isinstance(page, dict) else []:
                if not isinstance(event, dict) or event.get("type") != "m.room.message":
                    continue
                stamp = event.get("origin_server_ts")
                body = (event.get("content") or {}).get("body") if isinstance(event.get("content"), dict) else None
                event_id = event.get("event_id")
                if not (isinstance(stamp, int) and stamp >= floor and isinstance(body, str) and isinstance(event_id, str)):
                    continue
                url = f"https://matrix.to/#/{quote(room_id, safe='!:')}/{quote(event_id, safe='$')}"
                items.append((url, f"matrix:{room}"[:128], body[:20_000],
                              datetime.fromtimestamp(stamp / 1000, timezone.utc)))
    count = _finish("matrix_since", "matrix", started, items)
    if refused and not items:
        raise ValueError(f"Matrix refused {len(refused)} listed room(s): they are not world-readable. "
                         "EXILENS does not join rooms; remove them or ask the room's moderators.")
    return count
