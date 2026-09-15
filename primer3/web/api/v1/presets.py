"""Preset/template management endpoints."""

from fastapi import APIRouter

from ...errors import NotFoundError
from ...services.preset_service import get_preset_service

router = APIRouter(tags=["presets"])


@router.get("/presets")
def list_presets():
    """List all presets (built-in + custom)."""
    return get_preset_service().list_presets()


@router.post("/presets")
def create_preset(body: dict):
    """Create a custom preset."""
    return get_preset_service().create_preset(body)


@router.get("/presets/{preset_id}")
def get_preset(preset_id: str):
    """Get a preset by ID."""
    preset = get_preset_service().get_preset(preset_id)
    if not preset:
        raise NotFoundError("Preset", preset_id)
    return preset


@router.patch("/presets/{preset_id}")
def update_preset(preset_id: str, body: dict):
    """Update a custom preset."""
    return get_preset_service().update_preset(preset_id, body)


@router.delete("/presets/{preset_id}")
def delete_preset(preset_id: str):
    """Delete a custom preset."""
    get_preset_service().delete_preset(preset_id)
    return {"status": "ok", "deleted": preset_id}
