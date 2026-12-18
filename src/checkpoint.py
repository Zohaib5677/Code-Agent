import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional

CHECKPOINT_FILE = "_checkpoint.json"


@dataclass
class CheckpointData:
    project_name: str
    output_dir: str
    skeleton: dict
    plan: dict
    clarifications: Optional[str]
    completed_batch_ids: List[int]
    written_files: List[str]
    total_batches: int


class CheckpointManager:
    def __init__(self, output_dir: Path):
        self._path = output_dir / CHECKPOINT_FILE

    def exists(self) -> bool:
        return self._path.exists()

    def save(self, data: CheckpointData) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps(asdict(data), indent=2, default=str), encoding="utf-8"
            )
        except Exception:
            pass

    def load(self) -> Optional[CheckpointData]:
        if not self._path.exists():
            return None
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return CheckpointData(**raw)
        except Exception:
            return None

    def clear(self) -> None:
        try:
            if self._path.exists():
                self._path.unlink()
        except Exception:
            pass

    @property
    def path(self) -> Path:
        return self._path
