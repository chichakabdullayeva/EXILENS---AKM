"""Build operator-enabled discovery jobs for verified workspace domains."""
import re
from urllib.parse import urlsplit

from sqlalchemy import select

from app.collectors.feeds import https_url
from app.db import get_session
from app.models import Asset
from app.workspaces import normalized_asset


def discovery_jobs(config):
    if config is None:
        return []
    if not isinstance(config, dict):
        raise ValueError("Discovery configuration must be an object.")
    companies = config.get("companies", [])
    hosts = config.get("forum_hosts", [])
    telegram = config.get("telegram", False)
    feed = config.get("darkweb_feed")
    if not isinstance(companies, list) or not all(type(company) is int and company > 0 for company in companies):
        raise ValueError("Discovery companies must be a list of workspace IDs.")
    if not isinstance(hosts, list) or len(hosts) > 10 or not all(isinstance(host, str) for host in hosts):
        raise ValueError("Discovery requires up to ten approved forum hostnames.")
    if type(telegram) is not bool:
        raise ValueError("Discovery Telegram configuration must be true or false.")
    sources = []
    for host in sorted({normalized_asset("Domain", host) for host in hosts}):
        if host.endswith(".onion"):
            raise ValueError("Discovery forum hosts must be public web hostnames.")
        sources.append({"source": "forum_search", "location": host})
    if telegram:
        sources.append({"source": "telegram_search", "location": "t.me"})
    if feed is not None:
        if not isinstance(feed, dict) or not isinstance(feed.get("url"), str):
            raise ValueError("Discovery intelligence feed requires an HTTPS endpoint.")
        url = https_url(feed["url"])
        parsed = urlsplit(url)
        if len(url) > 300 or parsed.query or parsed.hostname.endswith(".onion") or parsed.port not in (None, 443):
            raise ValueError("Use the intelligence provider's HTTPS endpoint without a query string.")
        token_env = feed.get("token_env")
        if token_env is not None and (not isinstance(token_env, str) or not re.fullmatch(r"[A-Z_][A-Z_0-9]*", token_env)):
            raise ValueError("Specify the environment variable containing the intelligence feed token.")
        sources.append({"source": "darkweb_feed", "location": url, "token_env": token_env})
    if not companies or not sources:
        return []
    with get_session() as db:
        domains = db.execute(select(Asset.company_id, Asset.id).where(
            Asset.company_id.in_(companies), Asset.kind == "Domain", Asset.verified_at.is_not(None),
        ).order_by(Asset.id)).all()
    return [{"company": company, "asset": asset, **source} for company, asset in domains for source in sources]
