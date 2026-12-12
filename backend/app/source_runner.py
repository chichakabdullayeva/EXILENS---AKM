"""One entry point that runs a workspace source for a verified domain."""
import asyncio

SOURCE_TYPES = ("paste", "telegram", "forum", "github_public", "reddit")


def normalize_location(source, location):
    """Validate an owner-supplied source address and return its stored form."""
    location = location.strip()
    if not location or len(location) > 300:
        raise ValueError("Enter a source address of up to 300 characters.")
    if source == "paste":
        from app.collectors.pastes import validate_paste_url
        validate_paste_url(location)
        return location
    if source == "telegram":
        from app.collectors.telegram import normalize_public_channel
        return normalize_public_channel(location).lower()
    if source == "forum":
        from app.collectors.forum_http import forum_destination
        forum_destination(location)
        return location
    if source == "github_public":
        from app.collectors.github_public import normalize_repository
        return normalize_repository(location)
    if source == "reddit":
        from app.collectors.reddit import normalize_subreddit
        return normalize_subreddit(location)
    raise ValueError("Unsupported workspace source.")


def run_source(asset_id, source, location):
    """Check one source now and return the number of new findings."""
    if source == "paste":
        from app.collectors.pastes import scan_configured_pastes
        count, errors = scan_configured_pastes(asset_id=asset_id, urls=[location])
        if errors:
            raise ValueError("Paste check failed.")
        return count
    if source == "telegram":
        from app.collectors.telegram import scan_telegram
        return asyncio.run(scan_telegram(asset_id=asset_id, channels=[location]))
    if source == "forum":
        from app.collectors.feeds import forum
        return forum(asset_id, location)
    if source == "github_public":
        from app.collectors.github_public import public_repository
        return public_repository(asset_id, location)
    if source == "reddit":
        from app.collectors.reddit import subreddit
        return subreddit(asset_id, location)
    raise ValueError("Unknown source.")
