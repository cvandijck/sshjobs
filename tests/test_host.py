"""Jobs run through a stand-in for `ssh` that runs each command on this computer."""

import os
import sys
import time
from pathlib import Path

import pytest

from sshjobs import Host, HostError, JobFailed

# Like sshd, hands the command to a shell in the home folder of the host.
SSH_STAND_IN = """\
#!/bin/bash
while [ "$1" = -o ]; do shift 2; done
if [ "$1" = unreachable ]; then echo "no route to host" >&2; exit 255; fi
shift
cd "$HOME" && exec sh -c "$*"
"""

UV_STAND_IN = """\
#!/bin/bash
shift 2
exec {python} "$@"
"""

COPY_SCRIPT = """
import sys
from pathlib import Path
print('copying')
text = Path('in/greeting.txt').read_text()
Path('out/copy.txt').write_text(text + sys.argv[1])
"""


def write_program(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def write_script(text: str) -> Path:
    path = Path('script.py')
    path.write_text(text)
    return path


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Host:
    home = tmp_path / 'home'
    write_program(path=tmp_path / 'bin' / 'ssh', text=SSH_STAND_IN)
    write_program(
        path=home / '.local' / 'bin' / 'uv', text=UV_STAND_IN.format(python=sys.executable)
    )
    monkeypatch.setenv('PATH', f'{tmp_path / "bin"}{os.pathsep}{os.environ["PATH"]}')
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.chdir(tmp_path)
    return Host('my-host')


def test_run_sends_inputs_and_arguments_and_fetches_results(host, capsys):
    Path('greeting.txt').write_text('hello')

    out = host.run(write_script(COPY_SCRIPT), " it's me; $HOME", inputs=['greeting.txt'], out='res')

    assert (out / 'copy.txt').read_text() == "hello it's me; $HOME"
    assert 'copying' in capsys.readouterr().out


def test_job_imports_modules_passed_as_code(host):
    Path('helper.py').write_text('NAME = "helper"')
    script = write_script('import helper\nprint(helper.NAME)')

    job = host.submit(script, code=['helper.py']).wait(show_log=False, every=0.1)

    assert job.log() == 'helper\n'


def test_failed_job_raises_with_its_log(host):
    job = host.submit(write_script('raise SystemExit("out of memory")'))

    with pytest.raises(JobFailed, match='out of memory'):
        job.wait(show_log=False, every=0.1)

    assert job.status() == 'failed'


def test_pushed_data_is_readable_and_replaced_only_on_request(host):
    Path('numbers').mkdir()
    Path('numbers/a.txt').write_text('1')
    assert host.push('numbers') == 'data/numbers'

    Path('numbers/a.txt').write_text('2')
    with pytest.raises(FileExistsError):
        host.push('numbers')
    host.push('numbers', overwrite=True)

    job = host.submit(write_script('print(open("data/numbers/a.txt").read())'))
    assert job.wait(show_log=False, every=0.1).log() == '2\n'


def test_cancel_stops_a_job_picked_up_by_its_id(host):
    submitted = host.submit(write_script('import time\nprint("started")\ntime.sleep(60)'))
    job = host.job(submitted.id)
    deadline = time.monotonic() + 10
    while 'started' not in job.log() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert job.status() == 'running'
    with pytest.raises(RuntimeError, match='still running'):
        job.delete()

    job.cancel()

    assert job.status() == 'cancelled'
    job.delete()
    assert host.jobs() == []


def test_unreachable_host_and_unknown_job_raise_different_errors(host):
    with pytest.raises(ConnectionError, match='no route to host'):
        Host('unreachable').jobs()
    with pytest.raises(HostError):
        host.job('missing').status()


def test_two_inputs_with_one_name_are_refused(host):
    for folder in ('a', 'b'):
        Path(folder).mkdir()
        Path(folder, 'same.txt').write_text(folder)

    with pytest.raises(ValueError, match='same.txt'):
        host.submit(write_script(''), inputs=['a/same.txt', 'b/same.txt'])
