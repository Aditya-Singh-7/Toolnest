from app.core.config import Settings
from app.storage.base import Storage
from app.storage.local import LocalStorage


def create_storage(settings: Settings) -> Storage:
    if settings.storage_provider == "r2":
        # Imported here because the SDK is slow to load and local setups do not need it.
        from app.storage.r2 import R2Storage, create_r2_client

        return R2Storage(create_r2_client(settings), settings.r2_bucket)
    return LocalStorage(settings.local_storage_dir, settings.storage_min_free_bytes)
