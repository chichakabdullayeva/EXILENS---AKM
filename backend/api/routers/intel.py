"""Workspace intelligence inputs: the software inventory (matched against CISA KEV with FIRST EPSS scores), the
workspace's own MISP feed and its own Discord server. Owners change them; every member can read them. Credentials are
stored encrypted and never returned."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import service
from api.security import Principal, require_owner, require_principal

router = APIRouter(prefix="/intel", tags=["intelligence"])


class SoftwareIn(BaseModel):
    vendor: str = Field(min_length=1, max_length=80)
    product: str = Field(min_length=1, max_length=120)
    version: str = Field(default="", max_length=40)
    asset_id: int | None = Field(default=None, ge=1)


@router.get("/software", summary="Software inventory with CISA KEV matches and FIRST EPSS scores")
def software(principal: Principal = Depends(require_principal)):
    from app.software import inventory
    with service():
        return inventory(principal.account_id)


@router.post("/software", status_code=201, summary="Add a product to the software inventory (Owner)")
def add_software(payload: SoftwareIn, principal: Principal = Depends(require_owner)):
    from app.software import add_item
    with service():
        return {"id": add_item(principal.account_id, payload.vendor, payload.product, payload.version, payload.asset_id)}


@router.delete("/software/{item_id}", summary="Remove a product from the software inventory (Owner)")
def delete_software(item_id: int, principal: Principal = Depends(require_owner)):
    from app.software import delete_item
    with service():
        delete_item(principal.account_id, item_id)
    return {"ok": True}


class MispIn(BaseModel):
    url: str = Field(min_length=8, max_length=300)
    api_key: str = Field(min_length=20, max_length=200)


@router.get("/misp", summary="The workspace's MISP connection (the API key is never returned)")
def misp_status(principal: Principal = Depends(require_principal)):
    from app.misp_feed import status
    with service():
        return status(principal.account_id)


@router.put("/misp", summary="Connect the workspace's own MISP instance (Owner; the key is stored encrypted)")
def misp_save(payload: MispIn, principal: Principal = Depends(require_owner)):
    from app.misp_feed import save, status
    with service():
        save(principal.account_id, payload.url, payload.api_key)
        return status(principal.account_id)


@router.delete("/misp", summary="Disconnect the MISP instance and delete its stored key (Owner)")
def misp_remove(principal: Principal = Depends(require_owner)):
    from app.misp_feed import remove
    with service():
        remove(principal.account_id)
    return {"configured": False}


class DiscordIn(BaseModel):
    token: str = Field(min_length=20, max_length=300)
    channels: str = Field(min_length=17, max_length=600)


@router.get("/discord", summary="The workspace's own Discord server connection (the bot token is never returned)")
def discord_status(principal: Principal = Depends(require_principal)):
    from app.discord_connector import status
    with service():
        return status(principal.account_id)


@router.put("/discord", summary="Connect the workspace's own Discord server through its own bot (Owner)")
def discord_save(payload: DiscordIn, principal: Principal = Depends(require_owner)):
    from app.discord_connector import save, status
    with service():
        save(principal.account_id, payload.token, payload.channels)
        return status(principal.account_id)


@router.delete("/discord", summary="Disconnect Discord and delete the stored bot token (Owner)")
def discord_remove(principal: Principal = Depends(require_owner)):
    from app.discord_connector import remove
    with service():
        remove(principal.account_id)
    return {"configured": False}
