"""Owner-only local files for the saved credential and the pending browser approval."""
import json
import os
import pathlib
import stat
import tempfile

from ._errors import CloudGPUError


def private_text(path, text):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = path.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077 or (hasattr(os, 'getuid') and info.st_uid != os.getuid()):
        raise CloudGPUError('private_directory_required')
    handle, name = tempfile.mkstemp(prefix='.cloudgpu-', dir=path.parent)
    try:
        os.fchmod(handle, 0o600)
        with os.fdopen(handle, 'w') as target:
            target.write(text)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def private_json(path, data):
    private_text(path, json.dumps(data))


def read_private(path):
    try:
        path = pathlib.Path(path)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 65536 or (hasattr(os, 'getuid') and info.st_uid != os.getuid()):
            return None
        with path.open() as source:
            return json.load(source)
    except (OSError, ValueError):
        return None
