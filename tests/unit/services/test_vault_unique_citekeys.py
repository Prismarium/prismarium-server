"""An import whose citekey is already taken gets the next free one (smith2024, smith2024a, ...)."""
import threading

import pytest

from prismarium.services.vault import VaultService, _citekey_suffixes


@pytest.fixture
def vault(tmp_path):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    return v


def _import(vault, citekey, title, key):
    return vault.create_source_with_unique_citekey(
        citekey, title, "body", zotero_key=key, authors=["Jane Smith"], tags=[], year=2024,
    )


def test_the_suffixes_run_from_none_through_a_to_z_and_on_to_aa():
    gen = _citekey_suffixes()
    seq = [next(gen) for _ in range(30)]
    assert seq[:4] == ["", "a", "b", "c"] and seq[26] == "z" and seq[27] == "aa" and seq[28] == "ab"


def test_a_free_citekey_is_used_as_it_is(vault):
    assert _import(vault, "smith2024", "First", "K1").citekey == "smith2024"


def test_a_taken_citekey_gets_the_next_letter(vault):
    keys = [_import(vault, "smith2024", f"Paper {i}", f"K{i}").citekey for i in range(4)]
    assert keys == ["smith2024", "smith2024a", "smith2024b", "smith2024c"]


def test_a_gap_left_by_a_deleted_source_is_reused_before_a_later_letter(vault):
    first = _import(vault, "smith2024", "One", "K1")
    _import(vault, "smith2024", "Two", "K2")
    vault.delete_node(first.slug)
    assert _import(vault, "smith2024", "Three", "K3").citekey == "smith2024"


def test_the_files_carry_their_own_citekey_and_slug(vault):
    a = _import(vault, "smith2024", "One", "K1")
    b = _import(vault, "smith2024", "Two", "K2")
    assert a.slug != b.slug and vault.get_source(b.slug).citekey == "smith2024a"


def test_the_citation_index_maps_each_citekey_to_its_own_source(vault):
    from prismarium.services.renderer import _build_citekey_index

    a = _import(vault, "smith2024", "One", "K1")
    b = _import(vault, "smith2024", "Two", "K2")
    assert _build_citekey_index(vault) == {"smith2024": a.slug, "smith2024a": b.slug}


def test_imports_running_at_the_same_time_never_share_a_citekey(vault):
    results, errors = [], []

    def go(i):
        try:
            results.append(_import(vault, "smith2024", f"Paper {i}", f"K{i}").citekey)
        except Exception as exc:                                        # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and len(results) == 8 and len(set(results)) == 8


def test_the_manual_create_path_still_refuses_a_taken_citekey(vault):
    _import(vault, "smith2024", "One", "K1")
    with pytest.raises(ValueError, match="already in use"):
        vault.create_source_from_citekey_if_free("smith2024", "Two", "b", authors=[], tags=[])
