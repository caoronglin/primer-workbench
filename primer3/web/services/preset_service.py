"""Preset management service - delegates to PresetRepository."""
from __future__ import annotations

import logging
from typing import Any

from ..repositories.preset_repository import PresetRepository, get_preset_repository

logger = logging.getLogger(__name__)


class PresetService:
    """Business logic for preset CRUD operations."""

    def __init__(self, repo: PresetRepository | None = None):
        self._repo = repo or get_preset_repository()

    def list_presets(self) -> dict[str, Any]:
        """List all presets with metadata."""
        presets = self._repo.list_presets()
        return {
            "default_preset": "qpcr",
            "presets": presets,
            "count": len(presets),
        }

    def get_preset(self, preset_id: str) -> dict[str, Any]:
        return self._repo.get_preset(preset_id)

    def create_preset(self, data: dict[str, Any]) -> dict[str, Any]:
        return self._repo.create_preset(data)

    def update_preset(self, preset_id: str, data: dict[str, Any]) -> dict[str, Any]:
        return self._repo.update_preset(preset_id, data)

    def delete_preset(self, preset_id: str) -> dict[str, Any]:
        deleted = self._repo.delete_preset(preset_id)
        return {"preset_id": preset_id, "deleted": deleted}

    def import_presets(self, json_str: str) -> dict[str, Any]:
        return self._repo.import_presets(json_str)

    def export_presets(self) -> str:
        return self._repo.export_presets()

    def reset_defaults(self) -> dict[str, Any]:
        removed = self._repo.reset_to_defaults()
        return {"reset": True, "removed_custom_presets": removed}

    def get_preset_global_args(self, preset_id: str | None) -> dict[str, Any]:
        return self._repo.get_preset_global_args(preset_id)


# Singleton
_service: PresetService | None = None


def get_preset_service() -> PresetService:
    global _service
    if _service is None:
        _service = PresetService()
    return _service
