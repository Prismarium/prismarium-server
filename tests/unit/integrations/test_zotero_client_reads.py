"""How ZoteroClient reads from pyzotero: collections, one item, and a PDF attachment, with pyzotero replaced."""
from unittest.mock import MagicMock

import pytest

from prismarium.integrations.zotero.client import ZoteroClient, ZoteroClientError


@pytest.fixture
def client():
    c = ZoteroClient.__new__(ZoteroClient)           # no network, no credentials
    c._client = MagicMock()
    return c


def _collection(key, name, deleted=False):
    return {"key": key, "version": 1, "data": {"key": key, "name": name, "deleted": deleted}}


def test_collections_are_requested_with_a_limit_of_100(client):
    client._client.collections.return_value = []
    client.get_collections()
    client._client.collections.assert_called_once_with(limit=100)


def test_trashed_collections_are_left_out(client):
    client._client.collections.return_value = [_collection("A", "Kept"), _collection("B", "Trashed", deleted=True)]
    assert [c.key for c in client.get_collections()] == ["A"]


def test_a_failure_listing_collections_is_a_zotero_client_error(client):
    client._client.collections.side_effect = RuntimeError("503")
    with pytest.raises(ZoteroClientError, match="Failed to retrieve collections"):
        client.get_collections()


def test_a_missing_item_and_a_failed_lookup_are_both_none(client):
    client._client.item.return_value = None
    assert client.get_item("NOPE") is None
    client._client.item.side_effect = RuntimeError("network down")
    assert client.get_item("NOPE") is None


def test_the_pdf_is_the_first_child_attachment_with_a_pdf_content_type(client):
    client._client.children.return_value = [
        {"data": {"key": "NOTE1", "contentType": ""}},
        {"data": {"key": "HTML1", "contentType": "text/html"}},
        {"data": {"key": "PDF1", "contentType": "application/pdf"}},
        {"data": {"key": "PDF2", "contentType": "application/pdf"}},
    ]
    client._client.file.return_value = b"%PDF-bytes"
    assert client.get_pdf_bytes("ITEM") == b"%PDF-bytes"
    client._client.file.assert_called_once_with("PDF1")


def test_an_item_with_no_pdf_child_has_no_pdf_bytes(client):
    client._client.children.return_value = [{"data": {"key": "H", "contentType": "text/html"}}]
    assert client.get_pdf_bytes("ITEM") is None
    client._client.file.assert_not_called()


def test_a_failure_finding_or_fetching_the_pdf_is_none(client):
    client._client.children.side_effect = RuntimeError("x")
    assert client.get_pdf_bytes("ITEM") is None
    client._client.children.side_effect = None
    client._client.children.return_value = [{"data": {"key": "P", "contentType": "application/pdf"}}]
    client._client.file.side_effect = RuntimeError("x")
    assert client.get_pdf_bytes("ITEM") is None
