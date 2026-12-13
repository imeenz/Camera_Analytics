"""Thread-safe YOLO model loader and cache."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from ultralytics import YOLO

from ..config.settings import DEFAULT_MODEL, resolve_project_path
from ..utils.logging_config import get_logger

logger = get_logger(__name__)


class ModelManager:
    """Loads and caches stateless YOLO detection models by weights path and device.

    Tracking state is intentionally NOT managed here; each session creates its
    own tracker instance so concurrent streams never share or corrupt track IDs.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._models: dict[tuple[Path, str | None], Any] = {}

    def get_model(
        self,
        model_name: str | Path = DEFAULT_MODEL,
        device: str | None = None,
    ) -> Any:
        """Return a cached YOLO model instance, loading it on first request."""
        resolved = resolve_project_path(model_name)
        if not resolved.exists():
            raise FileNotFoundError(f"YOLO model weights not found at: {resolved}")

        cache_key = (resolved, device)
        with self._lock:
            if cache_key not in self._models:
                logger.info("Loading YOLO weights from %s (device=%s)", resolved, device or "auto")
                model = YOLO(str(resolved))
                if device is not None:
                    model.to(device)
                self._models[cache_key] = model
            return self._models[cache_key]

    def clear_cache(self) -> None:
        """Clear cached model references."""
        with self._lock:
            self._models.clear()

    @property
    def loaded_models(self) -> list[str]:
        """Return string paths of currently cached models."""
        with self._lock:
            return [str(path) for path, _ in self._models]


_default_model_manager: ModelManager | None = None
_default_manager_lock = threading.Lock()


def get_default_model_manager() -> ModelManager:
    """Return the process-wide default ModelManager singleton."""
    global _default_model_manager
    with _default_manager_lock:
        if _default_model_manager is None:
            _default_model_manager = ModelManager()
        return _default_model_manager
