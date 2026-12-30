"""A host that is this computer, reached through a stand-in for `ssh`."""

import os
import shutil
import sys
from pathlib import Path

import pytest

from sshjobs import Host

STAND_IN = Path(__file__).with_name('ssh_stand_in.py')

UV_STAND_IN = """\
#!/bin/bash
shift 2
exec "{python}" "$@"
"""
# Python on Windows ends lines with \r\n, which no real host does.
UV_STAND_IN_ON_WINDOWS = """\
#!/bin/bash
shift 2
set -o pipefail
"{python}" "$@" 2>&1 | tr -d '\\r'
"""


@pytest.fixture
def host_uv(tmp_path: Path) -> Path:
    path = tmp_path / 'home' / '.local' / 'bin' / 'uv'
    path.parent.mkdir(parents=True)
    stand_in = UV_STAND_IN_ON_WINDOWS if sys.platform == 'win32' else UV_STAND_IN
    path.write_text(stand_in.format(python=Path(sys.executable).as_posix()), newline='\n')
    path.chmod(0o755)
    return path


@pytest.fixture
def host(tmp_path: Path, host_uv: Path, monkeypatch: pytest.MonkeyPatch) -> Host:
    # Hides the real uv, so that a test can take the stand-in away.
    folders = os.environ['PATH'].split(os.pathsep)
    without_uv = [folder for folder in folders if not shutil.which('uv', path=folder)]
    monkeypatch.setenv('PATH', os.pathsep.join(without_uv))
    monkeypatch.setenv('SSH_HOME', str(tmp_path / 'home'))
    monkeypatch.setattr('sshjobs.host.SSH_COMMAND', (sys.executable, str(STAND_IN)))
    monkeypatch.chdir(tmp_path)
    return Host('my-host')
