from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()

REGISTRY_FILE = "model_registry.json"
MAX_VERSIONS = 10


class ModelRegistry:
    def __init__(self):
        self.registry_path: Path = settings.data_dir / REGISTRY_FILE
        self._registry: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.registry_path.exists():
            return self._create_default()
        try:
            with open(self.registry_path) as f:
                data = json.load(f)
            for key in ["ensemble", "lstm", "online"]:
                if key not in data:
                    data[key] = {"versions": [], "current": None, "history": []}
            return data
        except Exception as e:
            logger.warning(f"Failed to load model registry: {e}")
            return self._create_default()

    def _create_default(self) -> dict[str, Any]:
        return {
            "ensemble": {"versions": [], "current": None, "history": []},
            "lstm": {"versions": [], "current": None, "history": []},
            "online": {"versions": [], "current": None, "history": []},
        }

    def _save(self):
        try:
            self.registry_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.registry_path, "w") as f:
                json.dump(self._registry, f, indent=2, default=str)
        except Exception as e:
            logger.warning(f"Failed to save model registry: {e}")

    def register(
        self,
        model_type: str,
        version: str,
        metrics: dict[str, Any],
        path: str = "",
        metadata: dict[str, Any] | None = None,
    ):
        if model_type not in self._registry:
            logger.error(f"Unknown model type: {model_type}")
            return

        entry = {
            "version": version,
            "created_at": datetime.now(UTC).isoformat(),
            "metrics": metrics,
            "path": path,
            "metadata": metadata or {},
        }

        reg = self._registry[model_type]

        if reg["current"] is not None:
            reg["history"].append({
                "version": reg["current"],
                "swapped_at": datetime.now(UTC).isoformat(),
                "final_metrics": reg["versions"][-1].get("metrics", {})
                if reg["versions"] else {},
            })

        reg["versions"].append(entry)
        reg["current"] = version

        if len(reg["versions"]) > MAX_VERSIONS:
            removed = reg["versions"].pop(0)
            logger.info(f"Pruned old model version: {removed.get('version')}")

        self._save()
        logger.info(f"Registered {model_type} model version {version}")

    def get_current(self, model_type: str) -> dict[str, Any] | None:
        if model_type not in self._registry:
            return None
        current_version = self._registry[model_type]["current"]
        if current_version is None:
            return None
        for v in self._registry[model_type]["versions"]:
            if v["version"] == current_version:
                return v
        return None

    def get_version(self, model_type: str, version: str) -> dict[str, Any] | None:
        if model_type not in self._registry:
            return None
        for v in self._registry[model_type]["versions"]:
            if v["version"] == version:
                return v
        return None

    def get_history(self, model_type: str) -> list[dict[str, Any]]:
        if model_type not in self._registry:
            return []
        reg = self._registry[model_type]
        return reg.get("history", [])

    def get_all_versions(self, model_type: str) -> list[dict[str, Any]]:
        if model_type not in self._registry:
            return []
        return self._registry[model_type].get("versions", [])

    def rollback(self, model_type: str, version: str | None = None) -> bool:
        if model_type not in self._registry:
            return False

        reg = self._registry[model_type]
        versions = reg["versions"]

        if not versions:
            logger.warning(f"No versions to rollback for {model_type}")
            return False

        if version is None:
            if len(versions) < 2:
                logger.warning(f"Need at least 2 versions to rollback {model_type}")
                return False
            target = versions[-2]
        else:
            target = self.get_version(model_type, version)

        if target is None:
            logger.warning(f"Version {version} not found for {model_type}")
            return False

        current = reg["current"]
        reg["history"].append({
            "version": current,
            "swapped_at": datetime.now(UTC).isoformat(),
            "reason": "rollback",
        })

        reg["current"] = target["version"]
        self._save()
        logger.info(f"Rolled back {model_type} to version {target['version']}")
        return True

    def get_summary(self) -> dict[str, Any]:
        summary = {}
        for model_type in ["ensemble", "lstm", "online"]:
            current = self.get_current(model_type)
            summary[model_type] = {
                "current_version": current["version"] if current else None,
                "current_metrics": current["metrics"] if current else None,
                "version_count": len(self._registry[model_type]["versions"]),
                "total_swaps": len(self._registry[model_type]["history"]),
                "current_path": current["path"] if current else None,
            }
        return summary

    def prune_old_versions(self, keep: int = 3):
        for model_type in ["ensemble", "lstm", "online"]:
            versions = self._registry[model_type]["versions"]
            if len(versions) > keep:
                self._registry[model_type]["versions"] = versions[-keep:]
                logger.info(f"Pruned {model_type} to {keep} versions")
        self._save()
