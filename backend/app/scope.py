from app.db import get_session
from app.config import get_settings
from app.models import Asset


DEMO_DOMAIN = "training.example"


def scan_domain(asset_id, *, synthetic=False):
    if asset_id is None:
        return get_settings().target_domain
    with get_session() as db:
        asset = db.get(Asset, asset_id)
        if synthetic and asset and asset.kind == "Demo" and asset.value == DEMO_DOMAIN:
            return DEMO_DOMAIN
        if not asset or asset.kind != "Domain" or not asset.verified_at:
            raise ValueError("A verified domain asset is required.")
        return asset.value
