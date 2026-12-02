"""Files in the app's cache directory for the Brazilian layers. The age of an
entry is its file modification time, so the same check works for JSON, CSV,
text and PNG. Writes go through a temporary file so a crash never leaves half a
file. The choices the user makes (an on/off switch kept between runs) are not
cache: they go to settings_path(), in the Terrascope config folder.

This package's layers keep their files under <cache-dir>/br (the folder the
single terrascope-br package used, so nothing is downloaded again). A plugin
built on this package gets its own cache folder with Store("<name>"); the
choices stay under the config folder's "br", shared by the Brazilian packages,
so the INMET key and the switches are kept."""

from __future__ import annotations

import os
import time
from pathlib import Path

from terrascope.core import config

SETTINGS_FOLDER = "br"


class Store:
    """Cache and settings paths of one package: <cache-dir>/<cache_folder>."""

    def __init__(self, cache_folder: str, settings_folder: str = SETTINGS_FOLDER) -> None:
        self.cache_folder = cache_folder
        self.settings_folder = settings_folder

    def base_dir(self) -> Path:
        """Read at call time, after the command line was applied."""
        return Path(config.CACHE_DIR) / self.cache_folder

    def path(self, *parts: str) -> Path:
        return self.base_dir().joinpath(*parts)

    def settings_path(self, *parts: str) -> Path:
        """<Terrascope config folder>/br/<parts>, where the choices the user makes are kept (the INMET
        token is there too), so that emptying the cache does not reset them. A core without a config
        folder keeps them in the cache."""
        folder = getattr(config, "USER_CONFIG_DIR", None)
        return (Path(folder) / self.settings_folder if folder else self.base_dir()).joinpath(*parts)


_own = Store("br")


def base_dir() -> Path:
    """<cache-dir>/br. Read at call time, after the command line was applied."""
    return _own.base_dir()

def path(*parts: str) -> Path:
    return _own.path(*parts)

def settings_path(*parts: str) -> Path:
    return _own.settings_path(*parts)

def age(file: Path) -> float | None:
    """Seconds since the file was written, or None when it does not exist."""
    try:
        return max(0.0, time.time() - file.stat().st_mtime)
    except OSError:
        return None

def read_bytes(file: Path) -> bytes | None:
    try:
        return file.read_bytes()
    except OSError:
        return None

def write_bytes(file: Path, data: bytes) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(file.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, file)
