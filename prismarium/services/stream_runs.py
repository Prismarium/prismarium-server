"""Stream run records: one JSON file per run, kept under the vault's internal `.vault-files/` folder, which is not
listed, indexed or synced."""
import uuid
from pathlib import Path

from prismarium.storage.models.vault_models import StreamRunRecord


def runs_dir(vault_root: Path, slug: str) -> Path:
    return vault_root / ".vault-files" / "stream-runs" / slug


def save_run_record(vault_root: Path, record: StreamRunRecord) -> Path:
    folder = runs_dir(vault_root, record.slug)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{record.started_at:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}.json"
    tmp = path.with_name(f"{path.name}.tmp")
    try:
        tmp.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path
