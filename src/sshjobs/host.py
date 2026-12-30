"""Run Python scripts on another computer over SSH, each as a job in its own folder there."""

import re
import shlex
import subprocess
import sys
import tarfile
import time
from collections.abc import Sequence
from datetime import datetime
from io import BytesIO
from pathlib import Path
from uuid import uuid4

SSH_OPTIONS = ('-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=15')
SSH_CONNECTION_FAILED = 255

# An SSH command does not load the login profile, so uv has to be found explicitly.
# caffeinate keeps a Mac awake for as long as the job runs.
RUN_SCRIPT = """\
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PYTHONUNBUFFERED=1
cd "$(dirname "$0")"
awake=""
command -v caffeinate >/dev/null && awake="caffeinate -i"
$awake uv run --script {command} >log.txt 2>&1
echo $? >exit_code.tmp
mv exit_code.tmp exit_code
"""


class HostError(RuntimeError):
    """The host could not be reached, or a command on it failed."""


class JobFailed(RuntimeError):
    """The job ended without succeeding."""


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
            {'run.sh': RUN_SCRIPT.format(command=command)},
            f"""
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

    def job(self, job_id: str) -> 'Job':
        """Pick up a job that was started earlier, for example from another script."""
        return Job(self, _validate_name(job_id))

    def jobs(self) -> list['Job']:
        """All jobs still stored on the host, oldest first."""
        return [
            Job(self, line) for line in self._run_command('mkdir -p jobs; ls jobs').decode().split()
        ]

    def _build_command(self, script: str) -> list[str]:
        root = f'"$HOME"/{shlex.quote(self.root)}'
        script = f'set -e\nmkdir -p {root}\ncd {root}\n{script}'
        return ['ssh', *SSH_OPTIONS, self.name, f'bash -c {shlex.quote(script)}']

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
        try:
            with tarfile.open(fileobj=process.stdin, mode='w|', dereference=True) as tar:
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
        _, stderr = process.communicate()
        _validate_result(self.name, process.returncode, stderr)


class Job:
    def __init__(self, host: Host, job_id: str) -> None:
        self.host = host
        self.id = job_id

    def __repr__(self) -> str:
        return f'Job({self.id!r})'

    def status(self) -> str:
        """'running', 'done', 'failed', 'cancelled', or 'lost' (for example after a restart)."""
        return self._read_progress(0)[0]

    def log(self) -> str:
        """Everything the script has printed so far."""
        return self._read_progress(0)[1].decode(errors='replace')

    def wait(self, show_log: bool = True, every: float = 3) -> 'Job':
        """Wait until the job ends. Raises JobFailed unless it succeeded.

        A dropped connection does not matter: the job goes on, and so does waiting.
        """
        seen, tail = 0, b''
        while True:
            try:
                status, new = self._read_progress(seen)
            except ConnectionError as error:
                print(f'[sshjobs] {error}; trying again', file=sys.stderr)
                time.sleep(15)
                continue
            seen += len(new)
            tail = (tail + new)[-2000:]
            if show_log and new:
                sys.stdout.write(new.decode(errors='replace'))
                sys.stdout.flush()
            if status == 'done':
                return self
            if status != 'running':
                raise JobFailed(
                    f'{self.id} {status}. End of its log:\n{tail.decode(errors="replace")}'
                )
            time.sleep(every)

    def fetch(self, dest: str | Path = 'out') -> Path:
        """Copy what the job wrote to out/ into the local folder `dest`."""
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        # COPYFILE_DISABLE stops macOS from adding a ._ file next to every real one.
        process = subprocess.Popen(
            self.host._build_command(f'COPYFILE_DISABLE=1 tar -cf - -C jobs/{self.id}/out .'),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert process.stdout and process.stderr
        try:
            with tarfile.open(fileobj=process.stdout, mode='r|') as tar:
                tar.extractall(dest, filter='data')
        except tarfile.ReadError:
            pass  # Nothing or half an archive arrived; the exit code below says why.
        process.stdout.read()
        stderr = process.stderr.read()
        _validate_result(self.host.name, process.wait(), stderr)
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
        # Whether the process lives is checked before exit_code is read. The other way round,
        # a job that ends between the two checks would look lost.
        output = self.host._run_command(f"""
            cd jobs/{self.id}
            alive=no
            ps -ww -p "$(cat pid)" -o command= | grep -q {self.id} && alive=yes
            if [ -e exit_code ]; then cat exit_code; else echo "alive=$alive"; fi
            if [ -e log.txt ]; then tail -c +{seen + 1} log.txt; fi
        """)
        code, _, log = output.partition(b'\n')
        names = {
            b'alive=yes': 'running',
            b'alive=no': 'lost',
            b'0': 'done',
            b'cancelled': 'cancelled',
        }
        return names.get(code, 'failed'), log


def _validate_name(name: str) -> str:
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', name):
        raise ValueError(f"{name!r} should contain only letters, digits, '_', '-' and '.'")
    return name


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
        raise ConnectionError(f'could not reach {host_name}: {message}')
    raise HostError(f'command on {host_name} failed ({returncode}): {message}')
