# sshjobs

<p>
  <a href="https://github.com/cvandijck/sshjobs/actions/workflows/test.yaml"><img alt="CI" src="https://github.com/cvandijck/sshjobs/actions/workflows/test.yaml/badge.svg?branch=main"></a>
  <a href="https://github.com/cvandijck/sshjobs/actions/workflows/weekly.yaml"><img alt="Weekly" src="https://github.com/cvandijck/sshjobs/actions/workflows/weekly.yaml/badge.svg?branch=main"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
  <img alt="Status: alpha" src="https://img.shields.io/badge/status-alpha-orange">
</p>

Run a Python script on another computer in your network, such as a Mac with a large GPU, and get the results back as files. It uses SSH, so no server has to be kept running there. That computer, the *host*, can run macOS or Linux; you can work from Windows, macOS or Linux.

```console
sshjobs run my-mac jobs/check.py --input numbers.csv --out results
```

Or from Python:

```python
from sshjobs import Host

host = Host('my-mac')
host.run('jobs/check.py', inputs=['numbers.csv'], out='results')
```

This sends the script and its inputs, shows the log live, and copies the results into `results/`.

## Set up once

**On the host**

1. Turn on SSH.
   - macOS: open System Settings > General > Sharing, click the info button next to Remote Login, and turn it on. Under "Allow access for", choose "Only these users" and add yourself. The same window shows the address to use, such as `you@your-mac.local`.
   - Linux: install and start the OpenSSH server of your distribution.
2. Install uv, which gives every job its own Python packages: `curl -LsSf https://astral.sh/uv/install.sh | sh`

   If the host can't reach astral.sh, install it from GitHub instead: `curl -LsSf https://github.com/astral-sh/uv/releases/latest/download/uv-installer.sh | sh`

**On the computer you work from** (skip the key steps if `ssh` to the host already works without a password)

On Windows, use PowerShell for these commands, not Command Prompt.

1. Make a key if you have none: `ssh-keygen -t ed25519`. If you give it a passphrase, load it with `ssh-add` before you use sshjobs, because sshjobs cannot ask for it.
2. Put the key on the host.
   - macOS or Linux: `ssh-copy-id you@your-mac.local`
   - Windows PowerShell: `type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh you@your-mac.local "mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys"`
3. Give the host a short name in `~/.ssh/config`:

   ```
   Host my-mac
       HostName your-mac.local
       User you
   ```

4. Install the `sshjobs` command with `uv tool install sshjobs`, or add sshjobs to a project with `uv add sshjobs` (or `pip install sshjobs`) and run the command there with `uv run sshjobs`. It needs Python 3.12 or later and nothing else.

**Check it** from a clone of this repository:

```console
sshjobs run my-mac jobs/check.py --input README.md
```

The first run downloads PyTorch, so it takes longer. The report should say `device: mps` on a Mac or `device: cuda` with an NVIDIA GPU, which means that the job used the GPU.

## Write a job

A job is an ordinary script. The header lists its packages, and uv installs them on the host.

```python
# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow"]
# ///
import sys

import numpy as np
from PIL import Image

threshold = float(sys.argv[1])
image = np.asarray(Image.open('in/photo.png').convert('L'))
Image.fromarray(np.uint8(image > threshold) * 255).save('out/mask.png')
```

```console
sshjobs run my-mac jobs/threshold.py --input photo.png --out results/mask --args 128
```

Everything after `--args` goes to the script, so put it last. In Python:

```python
host.run('jobs/threshold.py', 128, inputs=['photo.png'], out='results/mask')
```

Every job starts in its own folder with three folders in it:

| Folder | What it holds |
|---|---|
| `in/` | The files you passed as `inputs` |
| `out/` | What the script writes, and what comes back to you |
| `data/` | Files that stay on the host for all jobs |

The script does not import sshjobs, so you can also run it by hand in any folder laid out this way.

If a script imports your own modules, pass them with `--code helpers.py`, or `code=['helpers.py']` in Python.

## Long jobs

`run` shows the job's id when it starts. Pressing Ctrl+C, or closing your laptop, stops only the waiting: the job goes on.

| Command | Python | What it does |
|---|---|---|
| `sshjobs submit my-mac jobs/train.py` | `job = host.submit('jobs/train.py')` | Starts a job and returns at once, with its id |
| `sshjobs jobs my-mac` | `host.job_statuses()` | Lists the jobs: running, done, failed, cancelled or lost |
| | `job = host.job(id)` | Picks up a job by its id, from any script |
| `sshjobs log my-mac <id>` | `job.log()` | Shows what it has printed so far |
| `sshjobs wait my-mac <id> --out results` | `job.wait()`, `job.fetch('results')` | Follows it until it ends, then copies its results back |
| `sshjobs fetch my-mac <id> --out results` | `job.fetch('results')` | Copies its results back |
| `sshjobs cancel my-mac <id>` | `job.cancel()` | Stops it |
| `sshjobs delete my-mac <id>` | `job.delete()` | Removes its inputs and results from the host |

In Python, `wait` and `run` raise `JobFailed`, with the end of the log, when the job fails. The commands exit with code 1.

## Large data

Send large data once, and every job finds it in `data/`:

| Command | Python | What it does |
|---|---|---|
| `sshjobs push my-mac datasets/photos` | `host.push('datasets/photos')` | Copies a file or folder to `data/photos` |
| `sshjobs data my-mac` | `host.data()` | Lists what is in `data/`, with sizes |
| `sshjobs data my-mac --tree 2` | `host.data(depth=2)` | Also lists what is in the folders, two levels deep. `--tree` alone, or `depth=None`, lists everything |
| `sshjobs pull my-mac photos` | `host.pull('photos')` | Copies it back into this folder, or into `--dest` |
| `sshjobs delete-data my-mac photos` | `host.delete_data('photos')` | Removes it from the host |

`pull` and `delete-data` also take a path inside a folder, such as `photos/first.png`. `push` and `pull` replace something that is already there only with `--overwrite`, or `overwrite=True`.

## Good to know

- Everything is kept in `~/sshjobs` on the host until you delete it, including the files you send. `--root other-folder`, or `Host('my-mac', root='other-folder')`, uses another folder in your home folder there.
- Files go straight to the host over SSH and pass through no other service.
- Jobs start immediately, so two jobs submitted together share the memory and the GPU. Use `run` or `wait` to do them one after another.
- The host has to be awake to receive a job. A Mac then stays awake while the job runs; turn off automatic sleep if you want to reach it at any time.
- macOS blocks remote sessions from reading Documents, Desktop and Downloads unless you turn on "Allow full disk access for remote users" in the Remote Login window. Sending files with `inputs` or `push` avoids that.

## Development

You need [uv](https://docs.astral.sh/uv/) and `make`.

```console
make install   # environment, project and pre-commit hooks
make test      # tests without the slow ones; make test-all runs them too, make test-quiet prints less
make pre-commit
make help      # every task
```

- How code is written: [CODING_STANDARDS.md](https://github.com/cvandijck/sshjobs/blob/main/CODING_STANDARDS.md)
- How issues, branches, commits and pull requests work, for people and agents: [AGENTS.md](https://github.com/cvandijck/sshjobs/blob/main/AGENTS.md)
- Versions and releases: [docs/releasing.md](https://github.com/cvandijck/sshjobs/blob/main/docs/releasing.md)
- Domain terms and decisions: [GLOSSARY.md](https://github.com/cvandijck/sshjobs/blob/main/GLOSSARY.md), [docs/adr/](https://github.com/cvandijck/sshjobs/tree/main/docs/adr/)

The agent workflow uses the [`way-of-working`](https://github.com/cvandijck/agent-skills) Claude Code plugin. Install it once per computer; it brings the `mattpocock-skills` plugin along:

```console
claude plugin marketplace add cvandijck/agent-skills
claude plugin install way-of-working@cvandijck
```

For cloud sessions, turn on `way-of-working`, `general` and `mattpocock-skills` in your claude.ai account instead. [Install](https://github.com/cvandijck/agent-skills#install) says how, and what to do when the install warns that `mattpocock-skills` is missing.

## License

Copyright 2026 Christophe Van Dijck. Apache License 2.0; see [LICENSE](https://github.com/cvandijck/sshjobs/blob/main/LICENSE). You may use, change and share sshjobs, also commercially. When you pass it on, or something made from it, include the license and the credit in [NOTICE](https://github.com/cvandijck/sshjobs/blob/main/NOTICE), and say which files you changed.
