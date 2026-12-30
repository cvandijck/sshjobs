# sshjobs Glossary

Run Python scripts on another computer over SSH

The domain terms used in code, docs, issues and conversation. Use these words; don't coin synonyms. Change an entry only when its domain meaning changes (see `docs/agents/domain.md`).

<!--
One entry per term, grouped under headings by area:

**Term**:
What it means in this domain, in one or two sentences, without implementation details.
_Avoid_: Synonyms not to use
-->

**Host**:
The computer that runs the jobs, reached over SSH.
_Avoid_: server, remote

**Job**:
One run of a Python script on the host, in a folder of its own with `in/`, `out/` and `data/`.
_Avoid_: task, process

**Push**:
Copying a file or folder to `data/` on the host, where it stays for all jobs.
_Avoid_: upload

**Fetch**:
Copying what a job wrote to `out/` back to this computer.
_Avoid_: download

**Pull**:
Copying a file or folder in `data/` on the host back to this computer. Results of a job are fetched, not pulled.
_Avoid_: download
