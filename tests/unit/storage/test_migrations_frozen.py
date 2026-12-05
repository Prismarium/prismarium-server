"""A migration that has shipped is never edited: data frozen at that version must still upgrade the same way.

Each hash below is of the migration function's source as released. If one of these tests fails, you changed a shipped
migration. Do not update the hash: add a new migration step for the new version instead. (The only reason to update a
hash is a comment or formatting change that leaves the behavior identical, and a reviewer should confirm that.)"""
import hashlib
import inspect

import pytest

from prismarium.storage.models import vault_models as vm

SHIPPED = {
    "_migrate_chat_v1_to_v2": "9389a98bc99d7e5ce5635c26a5c39c398bfad9412d1f3c6355341326f92bcc91",
    "_migrate_chat_v2_to_v3": "3dc9a3dff3acab2d31fa73f3ba9e8cd6f35657f0a6fd86807a32f01e0efa68ff",
    "_migrate_chat_v3_to_v4": "8568c1c1a991ea112fe108bb80c0bf72203f6bc4ce69cf7b5fdaf9888fda9279",
    "_migrate_chat_v4_to_v5": "d5173f165e456502023aa6b8b47f187c39cbcfa129f8a00efa12a819b771448d",
    "_migrate_message_v1_to_v2": "d7b3d4f969c91acbd83612dbae26a5d73f61b8bdd2117616aba8438531c25f8e",
}


@pytest.mark.parametrize("name,expected", sorted(SHIPPED.items()))
def test_a_shipped_migration_is_unchanged(name, expected):
    source = inspect.getsource(getattr(vm, name))
    assert hashlib.sha256(source.encode()).hexdigest() == expected, f"{name} was edited; add a new migration instead"


def test_every_version_below_the_current_one_has_a_migration_and_each_is_in_the_frozen_list():
    chain = vm.Chat.MIGRATIONS
    assert sorted(chain) == list(range(1, vm.Chat.SCHEMA_VERSION))
    assert {fn.__name__ for fn in chain.values()} <= set(SHIPPED)
