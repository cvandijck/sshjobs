# sshjobs

<p>
  <a href="https://github.com/cvandijck/sshjobs/actions/workflows/test.yaml"><img alt="CI" src="https://github.com/cvandijck/sshjobs/actions/workflows/test.yaml/badge.svg?branch=main"></a>
  <a href="https://github.com/cvandijck/sshjobs/actions/workflows/weekly.yaml"><img alt="Weekly" src="https://github.com/cvandijck/sshjobs/actions/workflows/weekly.yaml/badge.svg?branch=main"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
  <img alt="Status: alpha" src="https://img.shields.io/badge/status-alpha-orange">
</p>

Run a Python script on another computer in your network, such as a Mac with a large GPU, and get the results back as files. It uses SSH, so no server has to be kept running there. That computer, the *host*, can run macOS or Linux; you can work from Windows, macOS or Linux.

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

4. Add sshjobs to your project: `uv add sshjobs` (or `pip install sshjobs`). It needs Python 3.12 or later and nothing else.

**Check it** from a clone of this repository:

```console
uv run --no-dev python -c "from sshjobs import Host; Host('my-mac').run('jobs/check.py', inputs=['README.md'])"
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

## Long jobs and large data

```python
host.push('datasets/photos')  # send once; jobs read data/photos

job = host.submit('jobs/train.py')  # returns at once
print(job.id)  # you can now close your laptop

job = host.job('20260102-170000-train-1a2b')  # later, from any script
job.status()  # running, done, failed, cancelled or lost
job.log()
job.wait()  # raises JobFailed, with the log, if it failed
job.fetch('results')
job.delete()  # removes its inputs and results from the host
```

`job.cancel()` stops a job, and `host.jobs()` lists the ones stored on the host. If a script imports your own modules, pass them with `code=['helpers.py']`.

## Good to know

- Everything is kept in `~/sshjobs` on the host until you delete it, including the files you send. `Host('my-mac', root='other-folder')` uses another folder in your home folder there.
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
