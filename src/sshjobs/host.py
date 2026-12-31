"""Run Python scripts on another computer over SSH, each as a job in its own folder there."""

import codecs
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path, PurePosixPath
from uuid import uuid4

from sshjobs.progress import TransferProgress

SSH_COMMAND = (
    'ssh',
    *('-o', 'BatchMode=yes'),
    *('-o', 'ConnectTimeout=10'),
    *('-o', 'ServerAliveInterval=15'),
)
SSH_CONNECTION_FAILED = 255
# What ssh says when trying again cannot help, because the host or this computer refuses.
SSH_REFUSALS = (
    'Permission denied',
    'Too many authentication failures',
    'Host key verification failed',
    'Bad configuration option',
)

# An SSH command does not load the login profile, so uv has to be found explicitly.
# caffeinate keeps a Mac awake for as long as the job runs.
SET_PATH = 'export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"'
RUN_SCRIPT = """\
{set_path}
export PYTHONUNBUFFERED=1
cd "$(dirname "$0")"
awake=""
command -v caffeinate >/dev/null && awake="caffeinate -i"
$awake uv run --script {command} >log.txt 2>&1
echo $? >exit_code.tmp
mv exit_code.tmp exit_code
"""

CHECK_UV = f"""
{SET_PATH}
if ! command -v uv >/dev/null; then
    echo "uv is not installed there, and jobs need it;" \
        "see https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
fi
"""

# Whether the process lives is checked before exit_code is read. The other way round,
# a job that ends between the two checks would look lost.
PRINT_STATUS_FUNCTION = """
print_status() {
    if [ ! -d "jobs/$1" ]; then echo "there is no job $1" >&2; exit 1; fi
    alive=no
    ps -ww -p "$(cat "jobs/$1/pid")" -o command= | grep -q "$1" && alive=yes
    if [ -e "jobs/$1/exit_code" ]; then cat "jobs/$1/exit_code"; else echo "alive=$alive"; fi
}
"""
STATUS_NAMES = {
    'alive=yes': 'running',
    'alive=no': 'lost',
    '0': 'done',
    'cancelled': 'cancelled',
}


class HostError(RuntimeError):
    """A command on the host failed."""


class AccessError(ConnectionError):
    """SSH refused the connection, so trying again does not help."""


class JobFailed(RuntimeError):
    """The job ended without succeeding."""

    def __init__(self, job: 'Job', status: str, log_tail: str) -> None:
        super().__init__(f'{job.id} {status}. End of its log:\n{log_tail}')
        self.job = job
        self.status = status


@dataclass
class DataEntry:
    """A file or folder in data/ on the host, with the bytes it takes up there.

    The name of an entry inside a folder starts with that folder, such as 'photos/first.png'.
    """

    name: str
    size: int


class Host:
    def __init__(self, name: str, root: str = 'sshjobs') -> None:
        """`name` is what you type after `ssh`. `root` is a folder in the home folder there."""
        self.name = name
        self.root = root

    def run(
        self,
        script: str | Path,
        *args: object,
        inputs: Sequence[str | Path] = (),
        code: Sequence[str | Path] = (),
        out: str | Path = 'out',
    ) -> Path:
        """Run a script, show its log live, and copy its results into the local folder `out`."""
        job = self.submit(script, *args, inputs=inputs, code=code)
        print(f'[sshjobs] started {job.id} on {self.name}', file=sys.stderr)
        job.wait()
        return job.fetch(out)

    def submit(
        self,
        script: str | Path,
        *args: object,
        inputs: Sequence[str | Path] = (),
        code: Sequence[str | Path] = (),
    ) -> 'Job':
        """Start a script and return at once. It keeps running if this computer disconnects.

        `inputs` are files or folders that the script finds in in/.
        `code` are modules or packages that the script imports.
        """
        script = Path(script)
        job_id = f'{datetime.now():%Y%m%d-%H%M%S}-{_validate_name(script.stem)}-{uuid4().hex[:4]}'
        command = shlex.join([script.name, *map(str, args)])
        files = [(script, script.name)]
        files += [(Path(p), Path(p).resolve().name) for p in code]
        files += [(Path(p), f'in/{Path(p).resolve().name}') for p in inputs]
        _validate_files(files)

        # `set -m` gives the job its own process group, so cancel() can stop all of it.
        self._upload(
            files,
            {'run.sh': RUN_SCRIPT.format(set_path=SET_PATH, command=command)},
            f"""
            {CHECK_UV}
            mkdir -p data jobs/{job_id}/in jobs/{job_id}/out
            tar -xf - -C jobs/{job_id}
            cat >/dev/null
            ln -s ../../data jobs/{job_id}/data
            set -m
            nohup bash "$PWD/jobs/{job_id}/run.sh" >/dev/null 2>&1 </dev/null &
            echo $! >jobs/{job_id}/pid
        """,
        )
        return Job(self, job_id)

    def push(self, path: str | Path, name: str | None = None, overwrite: bool = False) -> str:
        """Copy a file or folder to data/ on the host, where every job can read it."""
        path = Path(path)
        name = _validate_name(name or path.resolve().name)
        _validate_files([(path, name)])
        if not overwrite and self._run_command(f'test -e data/{name} && echo yes || true').strip():
            raise FileExistsError(
                f'data/{name} is already on the host; pass overwrite=True to replace it'
            )
        temp = f'data/.upload-{uuid4().hex[:8]}'
        self._upload(
            [(path, name)],
            {},
            f"""
            mkdir -p {temp}
            trap 'rm -rf {temp}' EXIT
            tar -xf - -C {temp}
            cat >/dev/null
            rm -rf data/{name}
            mv {temp}/{name} data/{name}
        """,
        )
        return f'data/{name}'

    def pull(self, name: str, dest: str | Path = '.', overwrite: bool = False) -> Path:
        """Copy a file or folder in data/ on the host into the local folder `dest`.

        `name` may also point inside a folder, such as 'photos/first.png'.
        """
        name = _validate_data_path(name)
        dest = Path(dest)
        target = dest / PurePosixPath(name).name
        if target.exists() and not overwrite:
            raise FileExistsError(f'{target} already exists; pass overwrite=True to replace it')
        source = shlex.quote(f'data/{name}')
        size = self._run_command(f"""
            if [ ! -e {source} ]; then echo "there is no" {source} >&2; exit 1; fi
            du -sk {source}
        """)

        # A transfer that breaks off leaves nothing half-copied behind.
        dest.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.sshjobs-', dir=dest) as temp:
            parent = shlex.quote(str(PurePosixPath('data', name).parent))
            self._download(
                f'tar -cf - -C {parent} {shlex.quote(f"./{target.name}")}',
                dest=Path(temp),
                label=f'receiving {target.name}',
                total=1024 * int(size.split()[0]),
            )
            if target.is_dir():
                shutil.rmtree(target)
            (Path(temp) / target.name).replace(target)
        return target

    def data(self, depth: int | None = 1) -> list[DataEntry]:
        """What push and the jobs left in data/ on the host, by name.

        `depth` is how many levels to list, 1 for only data/ itself and None for all of them.
        Each folder comes right before what is in it.
        """
        if depth is not None and depth < 1:
            raise ValueError(f'depth should be 1 or more, not {depth}')
        # The du of macOS takes no depth together with -a, so awk leaves out what is deeper.
        is_shown = '1' if depth is None else f'NF <= {depth + 1}'
        output = self._run_command(f"""
            set -o pipefail
            mkdir -p data
            cd data
            if [ -n "$(ls)" ]; then du -ak ./* | awk -F/ '{is_shown}'; fi
        """)
        rows = [line.split('\t', 1) for line in output.decode(errors='replace').splitlines()]
        entries = [
            DataEntry(name=path.removeprefix('./'), size=1024 * int(kb)) for kb, path in rows
        ]
        return sorted(entries, key=lambda entry: entry.name.split('/'))

    def delete_data(self, name: str) -> None:
        """Remove a file or folder in data/ from the host."""
        source = shlex.quote(f'data/{_validate_data_path(name)}')
        self._run_command(f"""
            if [ ! -e {source} ]; then echo "there is no" {source} >&2; exit 1; fi
            rm -rf {source}
        """)

    def job(self, job_id: str) -> 'Job':
        """Pick up a job that was started earlier, for example from another script."""
        return Job(self, _validate_name(job_id))

    def jobs(self) -> list['Job']:
        """All jobs still stored on the host, oldest first."""
        output = self._run_command('mkdir -p jobs; ls jobs')
        return [Job(self, job_id) for job_id in output.decode().split()]

    def job_statuses(self) -> dict[str, str]:
        """The status of every job still stored on the host by its id, oldest first."""
        output = self._run_command(f"""
            {PRINT_STATUS_FUNCTION}
            mkdir -p jobs
            for id in $(ls jobs); do echo "$id $(print_status "$id")"; done
        """)
        rows = [line.split(' ', 1) for line in output.decode().splitlines()]
        return {job_id: STATUS_NAMES.get(code, 'failed') for job_id, code in rows}

    def _build_command(self, script: str) -> list[str]:
        root = f'"$HOME"/{shlex.quote(self.root)}'
        script = f'set -e\nmkdir -p {root}\ncd {root}\n{script}'
        return [*SSH_COMMAND, self.name, f'bash -c {shlex.quote(script)}']

    def _run_command(self, script: str) -> bytes:
        result = subprocess.run(
            self._build_command(script), stdin=subprocess.DEVNULL, capture_output=True
        )
        _validate_result(self.name, result.returncode, result.stderr)
        return result.stdout

    def _upload(self, files: list[tuple[Path, str]], texts: dict[str, str], script: str) -> None:
        """Stream files as a tar archive into a script on the host."""
        process = subprocess.Popen(
            self._build_command(script),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        assert process.stdin
        progress = TransferProgress(
            process.stdin,
            label=f'sending to {self.name}',
            total=sum(_compute_size(path) for path, _ in files),
        )
        try:
            with tarfile.open(fileobj=progress, mode='w|', dereference=True) as tar:  # type: ignore
                for path, name in files:
                    tar.add(path, name)
                for name, text in texts.items():
                    member = tarfile.TarInfo(name)
                    member.size = len(text.encode())
                    tar.addfile(member, BytesIO(text.encode()))
        except OSError:
            # If ssh has ended, its message says what went wrong.
            # If not, a local file was unreadable.
            try:
                returncode = process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            else:
                assert process.stderr
                _validate_result(self.name, returncode, process.stderr.read())
            raise
        finally:
            progress.finish()
        _, stderr = process.communicate()
        _validate_result(self.name, process.returncode, stderr)

    def _download(self, script: str, dest: Path, label: str, total: int | None = None) -> None:
        """Unpack the tar archive that a script on the host prints into `dest`."""
        # COPYFILE_DISABLE stops macOS from adding a ._ file next to every real one.
        process = subprocess.Popen(
            self._build_command(f'export COPYFILE_DISABLE=1\n{script}'),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert process.stdout and process.stderr
        progress = TransferProgress(process.stdout, label=label, total=total)
        archive_error = None
        try:
            with tarfile.open(fileobj=progress, mode='r|') as tar:  # type: ignore
                tar.extractall(dest, filter='data')
        except tarfile.ReadError as error:
            archive_error = error
        finally:
            progress.finish()

        process.stdout.read()
        stderr = process.stderr.read()
        # Of a broken archive, the exit code tells the cause better than tarfile does.
        _validate_result(self.name, process.wait(), stderr)
        if archive_error:
            raise archive_error


class Job:
    def __init__(self, host: Host, job_id: str) -> None:
        self.host = host
        self.id = job_id

    def __repr__(self) -> str:
        return f'Job({self.id!r})'

    def status(self) -> str:
        """'running', 'done', 'failed', 'cancelled', or 'lost' (for example after a restart)."""
        output = self.host._run_command(f'{PRINT_STATUS_FUNCTION}\nprint_status {self.id}')
        return STATUS_NAMES.get(output.decode().strip(), 'failed')

    def log(self) -> str:
        """Everything the script has printed so far."""
        return self._read_progress(0)[1].decode(errors='replace')

    def wait(self, show_log: bool = True, every: float = 3) -> 'Job':
        """Wait until the job ends. Raises JobFailed unless it succeeded.

        A dropped connection does not matter: the job goes on, and so does waiting. Only when SSH
        refuses the connection does waiting end, with AccessError.
        """
        try:
            return self._follow(show_log=show_log, every=every)
        except KeyboardInterrupt:
            print(
                f'\n[sshjobs] stopped waiting; {self.id} keeps running on {self.host.name}. '
                'Pick it up again with wait, or stop it with cancel.',
                file=sys.stderr,
            )
            raise

    def _follow(self, show_log: bool, every: float) -> 'Job':
        seen, tail = 0, b''
        # Keeps a character that is split over two reads together.
        decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
        while True:
            try:
                status, new = self._read_progress(seen)
            except AccessError:
                raise
            except ConnectionError as error:
                print(f'[sshjobs] {error}; trying again', file=sys.stderr)
                time.sleep(15)
                continue
            seen += len(new)
            tail = (tail + new)[-2000:]
            if show_log and new:
                sys.stdout.write(decoder.decode(new))
                sys.stdout.flush()
            if status == 'done':
                return self
            if status != 'running':
                raise JobFailed(job=self, status=status, log_tail=tail.decode(errors='replace'))
            time.sleep(every)

    def fetch(self, dest: str | Path = 'out') -> Path:
        """Copy what the job wrote to out/ into the local folder `dest`."""
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        self.host._download(
            f'tar -cf - -C jobs/{self.id}/out .', dest=dest, label='receiving results'
        )
        return dest

    def cancel(self) -> None:
        """Stop the job and everything it started."""
        self.host._run_command(f"""
            cd jobs/{self.id}
            if [ ! -e exit_code ]; then
                kill -TERM -- "-$(cat pid)" 2>/dev/null || true
                echo cancelled >exit_code
            fi
        """)

    def delete(self) -> None:
        """Remove the job's folder, with its inputs and results, from the host."""
        if self.status() == 'running':
            raise RuntimeError(f'{self.id} is still running; cancel it first')
        self.host._run_command(f'rm -rf jobs/{self.id}')

    def _read_progress(self, seen: int) -> tuple[str, bytes]:
        """The status, and the log from byte `seen` on, in one round trip."""
        output = self.host._run_command(f"""
            {PRINT_STATUS_FUNCTION}
            print_status {self.id}
            if [ -e jobs/{self.id}/log.txt ]; then tail -c +{seen + 1} jobs/{self.id}/log.txt; fi
        """)
        code, _, log = output.partition(b'\n')
        return STATUS_NAMES.get(code.decode(), 'failed'), log


def _validate_name(name: str) -> str:
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', name):
        raise ValueError(f"{name!r} should contain only letters, digits, '_', '-' and '.'")
    return name


def _validate_data_path(path: str) -> str:
    """The path below data/, given with or without data/ in front, as push returns it."""
    parts = PurePosixPath(path).parts
    if len(parts) > 1 and parts[0] == 'data':
        parts = parts[1:]
    if not parts or parts[0] == '/' or '..' in parts:
        raise ValueError(f'{path!r} is not the name of something in data/')
    return '/'.join(parts)


def _compute_size(path: Path) -> int:
    files = path.rglob('*') if path.is_dir() else [path]
    return sum(file.stat().st_size for file in files if file.is_file())


def _validate_files(files: list[tuple[Path, str]]) -> None:
    names = set()
    for path, name in files:
        if not path.exists():
            raise FileNotFoundError(path)
        if name in names:
            raise ValueError(f'two files would both be called {name} on the host')
        names.add(name)


def _validate_result(host_name: str, returncode: int, stderr: bytes) -> None:
    if returncode == 0:
        return
    message = stderr.decode(errors='replace').strip()
    if returncode == SSH_CONNECTION_FAILED:
        if any(refusal in message for refusal in SSH_REFUSALS):
            raise AccessError(f'{host_name} refused the connection: {message}')
        raise ConnectionError(f'could not reach {host_name}: {message}')
    raise HostError(f'command on {host_name} failed ({returncode}): {message}')
