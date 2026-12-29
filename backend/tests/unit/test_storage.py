"""Local storage, and the R2 adapter against botocore's response stubs (no network)."""

import io

import pytest
from botocore.exceptions import EndpointConnectionError
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber

from app.storage.__main__ import _refuses_strangers, run_checks
from app.storage.base import ObjectMissingError, StorageError, new_key
from app.storage.factory import create_storage
from app.storage.local import LocalStorage
from app.storage.r2 import R2Storage
from tests.unit.test_config import R2


@pytest.fixture
def local(tmp_path):
    return LocalStorage(tmp_path / "storage")


def test_local_round_trip(local, tmp_path):
    key = new_key("pdf")
    assert not local.exists(key)
    local.save(key, io.BytesIO(b"data"), "application/pdf")
    assert local.exists(key)
    with local.open(key) as content:
        assert content.read() == b"data"
    local.delete(key)
    local.delete(key)
    assert not local.exists(key)
    assert list((tmp_path / "storage").iterdir()) == []
    with pytest.raises(ObjectMissingError):
        local.open(key)


@pytest.mark.parametrize(
    "key",
    ["../x.pdf", "/etc/passwd", "C:/x.pdf", f"{'a' * 32}/../{'a' * 32}.pdf", new_key("pdf") + "\n"],
)
def test_unsafe_keys_are_refused(local, key):
    for action in (local.open, local.delete, local.exists):
        with pytest.raises(ValueError, match="Invalid storage key"):
            action(key)


def test_interrupted_save_leaves_nothing_visible(local, tmp_path):
    class Broken(io.BytesIO):
        def read(self, *_):
            raise OSError("client went away")

    key = new_key("pdf")
    with pytest.raises(StorageError):
        local.save(key, Broken(), "application/pdf")
    assert not local.exists(key)
    assert not [p for p in (tmp_path / "storage").rglob("*") if p.is_file()]


@pytest.fixture
def r2(make_settings):
    storage = create_storage(make_settings(**R2))
    assert isinstance(storage, R2Storage)
    with Stubber(storage._client) as stub:
        yield storage, stub
        stub.assert_no_pending_responses()


def test_r2_client_configuration(make_settings):
    client = create_storage(make_settings(**R2))._client
    assert client.meta.endpoint_url == R2["r2_endpoint_url"]
    assert client.meta.region_name == "auto"
    assert client.meta.config.signature_version == "s3v4"


def test_r2_requests(r2):
    storage, stub = r2
    key = new_key("pdf")
    target = {"Bucket": "bucket", "Key": key}
    # No ACL is sent, so nothing can become public by accident.
    stub.add_response("put_object", {}, target | {"Body": ANY, "ContentType": "application/pdf"})
    stub.add_response("get_object", {"Body": StreamingBody(io.BytesIO(b"data"), 4)}, target)
    stub.add_response("head_object", {}, target)
    stub.add_response("delete_object", {}, target)
    storage.save(key, io.BytesIO(b"data"), "application/pdf")
    content = storage.open(key)
    assert content.read(100) == b"data"
    content.close()
    assert storage.exists(key)
    storage.delete(key)


def test_r2_missing_objects(r2):
    storage, stub = r2
    key = new_key("pdf")
    stub.add_client_error("get_object", "NoSuchKey", http_status_code=404)
    stub.add_client_error("head_object", "404", http_status_code=404)
    with pytest.raises(ObjectMissingError):
        storage.open(key)
    assert not storage.exists(key)


def test_r2_failures_do_not_reveal_details(r2, monkeypatch):
    storage, stub = r2
    key = new_key("pdf")
    stub.add_client_error("put_object", "AccessDenied", "key r2-key-sentinel", 403)
    with pytest.raises(StorageError) as error:
        storage.save(key, io.BytesIO(b""), "application/pdf")
    assert "sentinel" not in str(error.value)
    assert not isinstance(error.value, ObjectMissingError)

    def offline(**_):
        raise EndpointConnectionError(endpoint_url="https://x")

    monkeypatch.setattr(storage._client, "delete_object", offline)
    with pytest.raises(StorageError):
        storage.delete(key)


def test_local_check(local, tmp_path):
    local.check()
    with pytest.raises(StorageError):
        LocalStorage(tmp_path / "storage", min_free_bytes=2**62).check()
    (tmp_path / "file").touch()
    with pytest.raises(StorageError):
        LocalStorage(tmp_path / "file").check()


def test_check_command_with_local_storage(make_settings, tmp_path):
    settings = make_settings(local_storage_dir=tmp_path / "storage", storage_min_free_bytes=0)
    lines = []
    assert run_checks(settings, create_storage(settings), lines.append)
    steps = [f"ok    {name}" for name in ("connect", "save", "read", "delete")]
    assert lines == [*steps, "Storage 'local' works."]
    assert list((tmp_path / "storage").iterdir()) == []


def test_check_command_notices_a_public_bucket(make_settings, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *_, **__: io.BytesIO(b"readable"))
    with pytest.raises(StorageError, match="without credentials"):
        _refuses_strangers(make_settings(**R2), new_key("txt"))
