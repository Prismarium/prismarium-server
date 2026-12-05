import json

from click.testing import CliRunner

from prismarium.cli.commands import schema as schema_module
from prismarium.storage.schema_export import export_schemas, schema_filename


def test_schema_export_command_writes_one_file_per_schema(tmp_path, monkeypatch):
    monkeypatch.setattr(schema_module, "SCHEMAS_DIR", tmp_path / "schemas")

    result = CliRunner().invoke(schema_module.schema_group, ["export"])

    assert result.exit_code == 0, result.output
    expected = export_schemas()
    written = sorted(p.name for p in (tmp_path / "schemas").iterdir())
    assert written == sorted(schema_filename(key) for key in expected)
    assert f"{len(expected)} schemas exported" in result.output
    note = json.loads((tmp_path / "schemas" / "note.schema.json").read_text())
    assert "path" not in note.get("required", [])
