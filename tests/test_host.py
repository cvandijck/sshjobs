"""Jobs run through a stand-in for `ssh` that runs each command on this computer."""

import time
from pathlib import Path

import pytest

from tests.utils import write_script

from sshjobs import AccessError, Host, HostError, JobFailed

COPY_SCRIPT = """
import sys
from pathlib import Path
print('copying')
text = Path('in/greeting.txt').read_text()
Path('out/copy.txt').write_text(text + sys.argv[1])
"""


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
    assert host.job_statuses() == {job.id: 'cancelled'}
    job.delete()
    assert host.jobs() == []


def test_pull_copies_data_back_and_replaces_only_on_request(host):
    Path('numbers').mkdir()
    Path('numbers/a b.txt').write_text('new')
    host.push('numbers')
    Path('back/numbers').mkdir(parents=True)
    Path('back/numbers/old.txt').write_text('old')

    with pytest.raises(FileExistsError):
        host.pull('numbers', dest='back')
    folder = host.pull('data/numbers', dest='back', overwrite=True)
    file = host.pull('numbers/a b.txt')

    assert [path.name for path in folder.iterdir()] == ['a b.txt']
    assert file.read_text() == 'new'
    assert [path.name for path in Path('back').iterdir()] == ['numbers']


def test_data_lists_what_is_there_until_it_is_deleted(host):
    assert host.data() == []
    for name in ('b.txt', 'a.txt'):
        Path(name).write_text('x')
        host.push(name)
    assert [entry.name for entry in host.data()] == ['a.txt', 'b.txt']

    host.delete_data('a.txt')

    assert [entry.name for entry in host.data()] == ['b.txt']
    with pytest.raises(HostError, match='there is no data/a.txt'):
        host.delete_data('a.txt')
    with pytest.raises(HostError, match='there is no data/a.txt'):
        host.pull('a.txt', dest='back')


def test_data_lists_folders_to_the_given_depth_before_their_contents(host):
    Path('b/c d').mkdir(parents=True)
    Path('b/c d/deep.txt').write_text('x')
    Path('b/a.txt').write_text('x')
    Path('b.txt').write_text('x')
    host.push('b')
    host.push('b.txt')

    two_levels = ['b', 'b/a.txt', 'b/c d', 'b.txt']
    assert [entry.name for entry in host.data(depth=2)] == two_levels
    all_levels = ['b', 'b/a.txt', 'b/c d', 'b/c d/deep.txt', 'b.txt']
    assert [entry.name for entry in host.data(depth=None)] == all_levels


@pytest.mark.parametrize('name', ['', '.', '..', 'a/../..', '/etc', 'data/..'])
def test_names_outside_data_are_refused(host, name):
    with pytest.raises(ValueError, match='not the name'):
        host.delete_data(name)


def test_missing_uv_is_named_before_the_job_starts(host, host_uv):
    host_uv.unlink()

    with pytest.raises(HostError, match='uv is not installed'):
        host.submit(write_script(''))

    assert host.jobs() == []


def test_wait_retries_a_lost_connection_but_not_a_refused_one(host, monkeypatch, capsys):
    monkeypatch.setattr('sshjobs.host.time.sleep', lambda seconds: setattr(lost, 'name', 'refused'))
    lost = Host('unreachable')

    with pytest.raises(AccessError, match='Permission denied'):
        lost.job('job').wait()

    assert capsys.readouterr().err.count('trying again') == 1


def test_interrupted_wait_leaves_the_job_running_and_says_so(host, monkeypatch, capsys):
    job = host.submit(write_script('import time\ntime.sleep(60)'))

    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr('sshjobs.host.time.sleep', interrupt)
        with pytest.raises(KeyboardInterrupt):
            job.wait()

    assert f'{job.id} keeps running' in capsys.readouterr().err
    assert job.status() == 'running'
    job.cancel()


def test_unreachable_host_and_unknown_job_raise_different_errors(host):
    with pytest.raises(ConnectionError, match='No route to host'):
        Host('unreachable').jobs()
    with pytest.raises(HostError):
        host.job('missing').status()


def test_two_inputs_with_one_name_are_refused(host):
    for folder in ('a', 'b'):
        Path(folder).mkdir()
        Path(folder, 'same.txt').write_text(folder)

    with pytest.raises(ValueError, match='same.txt'):
        host.submit(write_script(''), inputs=['a/same.txt', 'b/same.txt'])
