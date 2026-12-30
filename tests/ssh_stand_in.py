"""Takes the place of `ssh` in the tests: runs the command on this computer, in SSH_HOME."""

import os
import subprocess
import sys

BASH = r'C:\Program Files\Git\bin\bash.exe' if sys.platform == 'win32' else 'bash'
FAILURES = {
    'unreachable': 'ssh: connect to host unreachable port 22: No route to host',
    'refused': 'you@refused: Permission denied (publickey,password).',
}

name, command = sys.argv[1:]
if name in FAILURES:
    print(FAILURES[name], file=sys.stderr)
    sys.exit(255)

home = os.environ['SSH_HOME']
env = {**os.environ, 'HOME': home}
if sys.platform == 'win32':
    # Git Bash plays the host here, but its ps knows no -o, and its ln copies unless told not to.
    command = f"ps() {{ tr '\\0' ' ' </proc/$3/cmdline; }}; export -f ps; {command}"
    env['MSYS'] = 'winsymlinks:nativestrict'
# Like sshd, hands the command to a shell in the home folder of the host.
result = subprocess.run([BASH, '-c', command], cwd=home, env=env)
sys.exit(result.returncode)
