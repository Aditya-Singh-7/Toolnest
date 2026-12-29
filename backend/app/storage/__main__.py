"""Check the configured storage for real: ``python -m app.storage``.

Saves, reads and deletes one small test object. For R2 it also checks that the bucket refuses
requests without credentials. Prints no credentials. Exits with 1 if anything is wrong.

The test object is deleted whatever happens, also after Ctrl+C. If that fails, its name is printed.
"""

import io
import urllib.error
import urllib.request
from collections.abc import Callable

from app.core.config import ConfigurationError, Settings, get_settings
from app.storage.base import ObjectMissingError, Storage, StorageError, new_key
from app.storage.factory import create_storage

CONTENT = b"ToolNest storage check\n" * 1000


def _refuses_strangers(settings: Settings, key: str) -> None:
    url = f"{settings.r2_endpoint_url}/{settings.r2_bucket}/{key}"
    try:
        with urllib.request.urlopen(url, timeout=15):  # noqa: S310  (settings require https)
            pass
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code in (400, 401, 403):
            return
        raise StorageError(f"unexpected answer {exc.code}") from None
    except OSError:
        raise StorageError("could not be checked") from None
    raise StorageError("the object can be read without credentials")


def run_checks(settings: Settings, storage: Storage, report: Callable[[str], None] = print) -> bool:
    key = new_key("txt")

    def read() -> None:
        content = storage.open(key)
        try:
            if content.read() != CONTENT:
                raise StorageError("the content is not what was saved")
        finally:
            content.close()

    def delete() -> None:
        storage.delete(key)
        if storage.exists(key):
            raise StorageError("the object is still there")
        try:
            storage.open(key).close()
        except ObjectMissingError:
            return
        raise StorageError("the object can still be read")

    steps: list[tuple[str, Callable[[], object]]] = [
        ("connect", storage.check),
        ("save", lambda: storage.save(key, io.BytesIO(CONTENT), "text/plain")),
        ("read", read),
    ]
    if storage.provider == "r2":
        steps.append(("private", lambda: _refuses_strangers(settings, key)))

    def run(name: str, step: Callable[[], object]) -> bool:
        try:
            step()
        except StorageError as exc:
            report(f"FAIL  {name}: {exc}")
        except Exception as exc:
            # Such as a connection that breaks while reading. The message could contain an address.
            report(f"FAIL  {name}: {type(exc).__name__}")
        else:
            report(f"ok    {name}")
            return True
        return False

    try:
        # Every step runs, so that one report shows all problems.
        passed = all([run(name, step) for name, step in steps])
    finally:
        # Also after a failed save: the object may have arrived although the answer did not.
        deleted = run("delete", delete)
        if not deleted:
            report(f"The test object may still be stored. Delete it by hand: {key}")
    passed = passed and deleted
    report(f"Storage '{storage.provider}' {'works' if passed else 'does NOT work'}.")
    return passed


def main() -> None:
    try:
        settings = get_settings()
    except ConfigurationError as exc:
        raise SystemExit(str(exc)) from None
    raise SystemExit(0 if run_checks(settings, create_storage(settings)) else 1)


if __name__ == "__main__":
    main()
