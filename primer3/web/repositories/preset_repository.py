"""JSON file-based preset CRUD repository."""
from __future__ import annotations

import copy
import json
import logging
import threading
from pathlib import Path
from typing import Any

from ..errors import NotFoundError, ValidationError
from ..primer3_args import validate_raw_primer3_args
from ..settings import get_settings

logger = logging.getLogger(__name__)


# Built-in presets (mirroring DESIGN_PRESETS from analysis.py)
BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "qpcr": {
        "id": "qpcr",
        "name": "qPCR 定量检测",
        "name_en": "qPCR quantification",
        "description": "短扩增子、窄 Tm 区间，适合实时荧光定量 PCR。",
        "description_en": "Short amplicons with a narrow Tm range for real-time qPCR.",
        "template_type": "cDNA / 基因组 DNA",
        "builtin": True,
        "global_args": {
            "PRIMER_NUM_RETURN": 3,
            "PRIMER_PRODUCT_SIZE_RANGE": [[70, 220]],
            "PRIMER_OPT_SIZE": 20,
            "PRIMER_MIN_SIZE": 18,
            "PRIMER_MAX_SIZE": 24,
            "PRIMER_OPT_TM": 60.0,
            "PRIMER_MIN_TM": 57.0,
            "PRIMER_MAX_TM": 63.0,
            "PRIMER_MIN_GC": 35.0,
            "PRIMER_MAX_GC": 65.0,
        },
    },
    "standard_pcr": {
        "id": "standard_pcr",
        "name": "常规 PCR 扩增",
        "name_en": "Standard PCR",
        "description": "通用模板扩增，适合常规验证和片段检测。",
        "description_en": "General-purpose template amplification for validation and fragment checks.",
        "template_type": "普通 DNA 模板",
        "builtin": True,
        "global_args": {
            "PRIMER_NUM_RETURN": 3,
            "PRIMER_PRODUCT_SIZE_RANGE": [[100, 500]],
            "PRIMER_OPT_SIZE": 20,
            "PRIMER_MIN_SIZE": 18,
            "PRIMER_MAX_SIZE": 27,
            "PRIMER_OPT_TM": 60.0,
            "PRIMER_MIN_TM": 57.0,
            "PRIMER_MAX_TM": 63.0,
            "PRIMER_MIN_GC": 35.0,
            "PRIMER_MAX_GC": 65.0,
        },
    },
    "cloning": {
        "id": "cloning",
        "name": "克隆构建扩增",
        "name_en": "Cloning amplification",
        "description": "较长扩增子与更宽松长度，便于克隆片段获取。",
        "description_en": "Longer amplicons and wider size limits for cloning inserts.",
        "template_type": "质粒 / 基因组片段",
        "builtin": True,
        "global_args": {
            "PRIMER_NUM_RETURN": 3,
            "PRIMER_PRODUCT_SIZE_RANGE": [[300, 3000]],
            "PRIMER_OPT_SIZE": 24,
            "PRIMER_MIN_SIZE": 20,
            "PRIMER_MAX_SIZE": 32,
            "PRIMER_OPT_TM": 62.0,
            "PRIMER_MIN_TM": 58.0,
            "PRIMER_MAX_TM": 66.0,
            "PRIMER_MIN_GC": 35.0,
            "PRIMER_MAX_GC": 70.0,
        },
    },
    "sequencing": {
        "id": "sequencing",
        "name": "测序验证引物",
        "name_en": "Sanger validation primers",
        "description": "中等长度产物，适合 Sanger 测序验证。",
        "description_en": "Medium-length products for Sanger sequencing validation.",
        "template_type": "PCR 产物 / 质粒",
        "builtin": True,
        "global_args": {
            "PRIMER_NUM_RETURN": 3,
            "PRIMER_PRODUCT_SIZE_RANGE": [[400, 900]],
            "PRIMER_OPT_SIZE": 21,
            "PRIMER_MIN_SIZE": 18,
            "PRIMER_MAX_SIZE": 26,
            "PRIMER_OPT_TM": 60.0,
            "PRIMER_MIN_TM": 56.0,
            "PRIMER_MAX_TM": 64.0,
        },
    },
    "vector_screening": {
        "id": "vector_screening",
        "name": "质粒/载体鉴定",
        "name_en": "Plasmid/vector screening",
        "description": "用于菌落 PCR、载体插入片段鉴定和构建确认。",
        "description_en": "For colony PCR, vector insert screening, and construct confirmation.",
        "template_type": "质粒载体",
        "builtin": True,
        "global_args": {
            "PRIMER_NUM_RETURN": 3,
            "PRIMER_PRODUCT_SIZE_RANGE": [[300, 1200]],
            "PRIMER_OPT_SIZE": 22,
            "PRIMER_MIN_SIZE": 18,
            "PRIMER_MAX_SIZE": 28,
            "PRIMER_OPT_TM": 60.0,
            "PRIMER_MIN_TM": 57.0,
            "PRIMER_MAX_TM": 64.0,
        },
    },
    "cds_full": {
        "id": "cds_full",
        "name": "CDS 全长扩增",
        "name_en": "Full-length CDS amplification",
        "description": "识别开放阅读框后设计覆盖完整 CDS 的扩增引物。",
        "description_en": "Design primers covering the full CDS after ORF detection.",
        "template_type": "CDS / ORF 序列",
        "builtin": True,
        "global_args": {
            "PRIMER_NUM_RETURN": 3,
            "PRIMER_PRODUCT_SIZE_RANGE": [[300, 3000]],
            "PRIMER_OPT_SIZE": 22,
            "PRIMER_MIN_SIZE": 20,
            "PRIMER_MAX_SIZE": 28,
            "PRIMER_OPT_TM": 62.0,
            "PRIMER_MIN_TM": 58.0,
            "PRIMER_MAX_TM": 66.0,
            "PRIMER_MIN_GC": 35.0,
            "PRIMER_MAX_GC": 70.0,
        },
    },
    "cds_internal": {
        "id": "cds_internal",
        "name": "CDS 内部鉴定",
        "name_en": "Internal CDS validation",
        "description": "在 CDS 内部选择检测片段，适合表达验证和片段鉴定。",
        "description_en": "Select an internal CDS fragment for expression or fragment validation.",
        "template_type": "CDS / cDNA 模板",
        "builtin": True,
        "global_args": {
            "PRIMER_NUM_RETURN": 3,
            "PRIMER_PRODUCT_SIZE_RANGE": [[120, 600]],
            "PRIMER_OPT_SIZE": 21,
            "PRIMER_MIN_SIZE": 18,
            "PRIMER_MAX_SIZE": 26,
            "PRIMER_OPT_TM": 60.0,
            "PRIMER_MIN_TM": 57.0,
            "PRIMER_MAX_TM": 64.0,
            "PRIMER_MIN_GC": 35.0,
            "PRIMER_MAX_GC": 70.0,
        },
    },
    "cds_start_stop": {
        "id": "cds_start_stop",
        "name": "CDS 起止密码子验证",
        "name_en": "CDS start/stop validation",
        "description": "围绕起始或终止密码子设计验证片段。",
        "description_en": "Design validation products around start or stop codons.",
        "template_type": "CDS 边界验证",
        "builtin": True,
        "global_args": {
            "PRIMER_NUM_RETURN": 3,
            "PRIMER_PRODUCT_SIZE_RANGE": [[150, 500]],
            "PRIMER_OPT_SIZE": 21,
            "PRIMER_MIN_SIZE": 18,
            "PRIMER_MAX_SIZE": 26,
            "PRIMER_OPT_TM": 60.0,
            "PRIMER_MIN_TM": 57.0,
            "PRIMER_MAX_TM": 64.0,
            "PRIMER_MIN_GC": 35.0,
            "PRIMER_MAX_GC": 70.0,
        },
    },
}


_CHEMISTRY_GLOBAL_ARGS = {
    "PRIMER_SALT_MONOVALENT": 50.0,
    "PRIMER_SALT_DIVALENT": 1.5,
    "PRIMER_DNTP_CONC": 0.25,
    "PRIMER_DNA_CONC": 50.0,
}

# Keep chemistry conditions explicit on every built-in preset so API consumers
# do not accidentally inherit a different Primer3 runtime default.
for _preset in BUILTIN_PRESETS.values():
    _preset["global_args"] = {**_CHEMISTRY_GLOBAL_ARGS, **_preset["global_args"]}

BUILTIN_PRESETS["promoter"] = {
    "id": "promoter",
    "name": "启动子区域扩增",
    "name_en": "Promoter-region amplification",
    "description": "用于转录起始位点附近的启动子区域扩增。",
    "description_en": "For amplification around a transcription start site.",
    "template_type": "基因组启动子区域",
    "builtin": True,
    "global_args": {
        **_CHEMISTRY_GLOBAL_ARGS,
        "PRIMER_NUM_RETURN": 3,
        "PRIMER_PRODUCT_SIZE_RANGE": [[150, 800]],
        "PRIMER_OPT_SIZE": 22,
        "PRIMER_MIN_SIZE": 18,
        "PRIMER_MAX_SIZE": 28,
        "PRIMER_OPT_TM": 60.0,
        "PRIMER_MIN_TM": 57.0,
        "PRIMER_MAX_TM": 63.0,
        "PRIMER_MIN_GC": 30.0,
        "PRIMER_MAX_GC": 70.0,
    },
}


class PresetRepository:
    """Manages design presets with built-in defaults and user-defined custom presets.

    Presets are stored as JSON in settings.presets_file.  Built-in presets are
    always available and cannot be deleted, but can be overridden by user presets
    with the same id.
    """

    def __init__(self, presets_file: Path | None = None):
        settings = get_settings()
        self._presets_file = presets_file or settings.presets_file
        self._lock = threading.RLock()
        self._custom_presets: dict[str, dict[str, Any]] = {}
        self._load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _load(self) -> None:
        if self._presets_file.exists():
            try:
                with open(self._presets_file, encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self._custom_presets = data.get("custom_presets", {})
                    if not isinstance(self._custom_presets, dict):
                        self._custom_presets = {}
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Failed to load presets from %s: %s", self._presets_file, exc)
                self._custom_presets = {}

    def _save(self) -> None:
        self._presets_file.parent.mkdir(parents=True, exist_ok=True)
        data = {"custom_presets": self._custom_presets}
        tmp_path = self._presets_file.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp_path.replace(self._presets_file)

    # ------------------------------------------------------------------
    # Merged view
    # ------------------------------------------------------------------
    def _merged(self) -> dict[str, dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        # Start with builtins (deep copy so mutation doesn't affect globals)
        for pid, preset in BUILTIN_PRESETS.items():
            p = copy.deepcopy(preset)
            # Normalize zh/en field names for frontend convenience
            p.setdefault("name_zh", p.get("name", ""))
            p.setdefault("name_en", p.get("name_en", ""))
            p.setdefault("description_zh", p.get("description", ""))
            p.setdefault("description_en", p.get("description_en", ""))
            merged[pid] = p
        # Overlay custom presets
        for pid, preset in self._custom_presets.items():
            p = copy.deepcopy(preset)
            p["builtin"] = False
            p.setdefault("name_zh", p.get("name", ""))
            p.setdefault("name_en", p.get("name_en", ""))
            p.setdefault("description_zh", p.get("description", ""))
            p.setdefault("description_en", p.get("description_en", ""))
            merged[pid] = p
        return merged

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def list_presets(self) -> list[dict[str, Any]]:
        """Return all presets (built-in + custom), sorted by id."""
        with self._lock:
            merged = self._merged()
        return sorted(merged.values(), key=lambda p: (not p.get("builtin", False), p["id"]))

    def get_preset(self, preset_id: str) -> dict[str, Any]:
        """Get a single preset by id. Raises NotFoundError if missing."""
        with self._lock:
            merged = self._merged()
        if preset_id not in merged:
            raise NotFoundError("Preset", preset_id)
        return copy.deepcopy(merged[preset_id])

    def get_preset_global_args(self, preset_id: str | None) -> dict[str, Any]:
        """Return just the global_args dict for a preset (or default qpcr)."""
        pid = preset_id or "qpcr"
        preset = self.get_preset(pid)
        return copy.deepcopy(preset.get("global_args", {}))

    def create_preset(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create a new user-defined preset."""
        preset_id = str(data.get("id", "")).strip()
        # Auto-generate id from name if not provided
        if not preset_id:
            name_base = data.get("name") or data.get("name_en") or data.get("name_zh") or "custom"
            import re
            import uuid
            slug = re.sub(r"[^a-z0-9_-]+", "_", str(name_base).lower()).strip("_")
            if not slug:
                slug = f"custom_{uuid.uuid4().hex[:6]}"
            preset_id = slug
        # Ensure uniqueness
        base_id = preset_id
        counter = 2
        while preset_id in BUILTIN_PRESETS or preset_id in self._custom_presets:
            preset_id = f"{base_id}_{counter}"
            counter += 1
        preset = {
            "id": preset_id,
            "name": data.get("name", data.get("name_zh", preset_id)),
            "name_en": data.get("name_en", ""),
            "name_zh": data.get("name_zh", data.get("name", "")),
            "description": data.get("description", data.get("description_zh", "")),
            "description_en": data.get("description_en", ""),
            "description_zh": data.get("description_zh", data.get("description", "")),
            "template_type": data.get("template_type", ""),
            "builtin": False,
            "global_args": data.get("global_args", {}),
        }
        try:
            validate_raw_primer3_args(preset["global_args"], context="preset global_args")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        with self._lock:
            self._custom_presets[preset_id] = preset
            self._save()
        return copy.deepcopy(preset)

    def update_preset(self, preset_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Update an existing preset. Built-ins are copied to custom on update."""
        with self._lock:
            merged = self._merged()
            if preset_id not in merged:
                raise NotFoundError("Preset", preset_id)

            existing = merged[preset_id]
            updated = copy.deepcopy(existing)
            for key in ("name", "name_en", "description", "description_en",
                        "template_type", "global_args"):
                if key in data:
                    updated[key] = data[key]
            updated["id"] = preset_id
            updated["builtin"] = False  # Once edited, it becomes a user preset
            if "global_args" in data:
                try:
                    validate_raw_primer3_args(updated["global_args"], context="preset global_args")
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc

            self._custom_presets[preset_id] = updated
            self._save()
            return copy.deepcopy(updated)

    def delete_preset(self, preset_id: str) -> bool:
        """Delete a user preset. Returns True if deleted, False if not found.
        Built-in presets cannot be deleted (raises ValidationError)."""
        with self._lock:
            if preset_id in BUILTIN_PRESETS and preset_id not in self._custom_presets:
                raise ValidationError(
                    f"Cannot delete built-in preset '{preset_id}'"
                )
            if preset_id not in self._custom_presets:
                # Check if it exists in builtins but not custom
                if preset_id in BUILTIN_PRESETS:
                    raise ValidationError(
                        f"Cannot delete built-in preset '{preset_id}'"
                    )
                return False
            del self._custom_presets[preset_id]
            self._save()
            return True

    def import_presets(self, json_str: str) -> dict[str, Any]:
        """Import presets from a JSON string. Returns import summary."""
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ValidationError(f"Invalid JSON: {e}") from e

        if isinstance(data, list):
            presets_list = data
        elif isinstance(data, dict):
            presets_list = data.get("presets", list(data.values()))
        else:
            raise ValidationError("Expected a JSON array or object of presets")

        imported = 0
        skipped = 0
        with self._lock:
            for item in presets_list:
                if not isinstance(item, dict) or "id" not in item:
                    skipped += 1
                    continue
                pid = str(item["id"]).strip()
                if not pid:
                    skipped += 1
                    continue
                preset = {
                    "id": pid,
                    "name": item.get("name", pid),
                    "name_en": item.get("name_en", ""),
                    "description": item.get("description", ""),
                    "description_en": item.get("description_en", ""),
                    "template_type": item.get("template_type", ""),
                    "builtin": False,
                    "global_args": item.get("global_args", {}),
                }
                try:
                    validate_raw_primer3_args(preset["global_args"], context="imported preset global_args")
                except ValueError:
                    skipped += 1
                    continue
                self._custom_presets[pid] = preset
                imported += 1
            self._save()
        return {"imported": imported, "skipped": skipped}

    def export_presets(self) -> str:
        """Export all presets (built-in + custom) as a JSON string."""
        with self._lock:
            merged = self._merged()
        data = {"presets": list(merged.values())}
        return json.dumps(data, ensure_ascii=False, indent=2)

    def reset_to_defaults(self) -> int:
        """Remove all custom presets. Returns number removed."""
        with self._lock:
            count = len(self._custom_presets)
            self._custom_presets = {}
            self._save()
        return count


# Singleton
_repo: PresetRepository | None = None


def get_preset_repository() -> PresetRepository:
    global _repo
    if _repo is None:
        _repo = PresetRepository()
    return _repo
