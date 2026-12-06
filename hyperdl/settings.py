"""Gerenciamento de preferencias do usuario persistidas em settings.json."""

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    """Pasta onde ficam downloads/, separado/ e settings.json.

    Por padrao e a raiz do projeto (comportamento historico). Em producao,
    defina HYPERDL_DATA_DIR para apontar para um volume dedicado.
    """
    custom = os.environ.get("HYPERDL_DATA_DIR", "").strip()
    return Path(custom).expanduser().resolve() if custom else PROJECT_ROOT


class SettingsManager:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {}
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self._data = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                self._data = {}

    def all(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def update(self, values: dict[str, Any]):
        with self._lock:
            self._data.update(values)
            try:
                # Escrita atomica: evita settings.json truncado se o processo cair
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(self._data, f, indent=2, ensure_ascii=False)
                os.replace(tmp, self.path)
            except OSError:
                pass


settings = SettingsManager(data_dir() / "settings.json")
