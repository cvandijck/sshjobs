"""The `sshjobs` command, through its entry point."""

from pathlib import Path

import pytest

from tests.utils import write_script

from sshjobs.__main__ import main

pytestmark = pytest.mark.usefixtures('host')


def test_run_passes_everything_after_args_to_the_script(capsys):
    script = write_script('import sys\nprint(sys.argv[1:])\nopen("out/a.txt", "w").write("done")')

    assert main(['run', 'my-host', str(script), '--out', 'res', '--args', '--out', 'x y']) == 0

    captured = capsys.readouterr()
    assert captured.out == "['--out', 'x y']\n"
    assert '[sshjobs] started ' in captured.err
    assert Path('res/a.txt').read_text() == 'done'


def test_submitted_job_can_be_followed_by_its_printed_id(capsys):
    main(['submit', 'my-host', str(write_script('print("hello")'))])
    job_id = capsys.readouterr().out.strip()

    assert main(['wait', 'my-host', job_id]) == 0
    assert capsys.readouterr().out == 'hello\n'
    main(['jobs', 'my-host'])
    assert capsys.readouterr().out.split() == ['done', job_id]
    main(['delete', 'my-host', job_id])
    main(['jobs', 'my-host'])
    assert capsys.readouterr().out == ''


def test_failed_job_shows_its_log_once_and_exits_with_an_error(capsys):
    script = write_script('raise SystemExit("out of memory")')

    assert main(['run', 'my-host', str(script)]) == 1

    captured = capsys.readouterr()
    assert (captured.out + captured.err).count('out of memory') == 1
    assert captured.err.strip().endswith(' failed')


def test_data_commands_push_list_pull_and_delete(capsys):
    Path('numbers.txt').write_text('1')
    assert main(['push', 'my-host', 'numbers.txt', '--name', 'n.txt']) == 0
    main(['data', 'my-host'])
    assert capsys.readouterr().out.split()[-1] == 'n.txt'
    assert main(['pull', 'my-host', 'n.txt', '--dest', 'back']) == 0
    assert Path('back/n.txt').read_text() == '1'

    assert main(['push', 'my-host', 'numbers.txt', '--name', 'n.txt']) == 1
    assert 'add --overwrite' in capsys.readouterr().err

    assert main(['delete-data', 'my-host', 'n.txt']) == 0
    main(['data', 'my-host'])
    assert capsys.readouterr().out == ''


def test_data_tree_indents_what_is_in_a_folder(capsys):
    Path('photos/raw').mkdir(parents=True)
    Path('photos/raw/a.png').write_text('1')
    main(['push', 'my-host', 'photos'])
    capsys.readouterr()

    def read_names(*options: str) -> list[str]:
        assert main(['data', 'my-host', *options]) == 0
        # The size takes the first eight characters, and two spaces follow it.
        return [line[10:] for line in capsys.readouterr().out.splitlines()]

    assert read_names() == ['photos']
    assert read_names('--tree', '2') == ['photos', '    raw']
    assert read_names('--tree') == ['photos', '    raw', '        a.png']


def test_errors_are_one_line_without_a_traceback(capsys):
    assert main(['run', 'my-host', 'missing.py']) == 1
    assert capsys.readouterr().err == 'sshjobs: there is no missing.py\n'
