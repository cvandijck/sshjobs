"""The `sshjobs` command: start, follow and clean up jobs from a terminal."""

import argparse
import sys
from collections.abc import Sequence
from io import TextIOWrapper
from pathlib import Path

from sshjobs import __version__
from sshjobs.host import Host, Job, JobFailed
from sshjobs.progress import format_size

EXIT_FAILED = 1
EXIT_INTERRUPTED = 130


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='sshjobs', description='Run Python scripts on another computer over SSH.'
    )
    parser.add_argument('--version', action='version', version=f'sshjobs {__version__}')
    commands = parser.add_subparsers(dest='command', required=True, metavar='command')

    host_options = argparse.ArgumentParser(add_help=False)
    host_options.add_argument('host', help='what you type after ssh')
    host_options.add_argument(
        '--root', default='sshjobs', help='folder in your home folder there (default: %(default)s)'
    )
    script_options = argparse.ArgumentParser(add_help=False)
    script_options.add_argument('script', type=Path)
    script_options.add_argument(
        '--input',
        dest='inputs',
        action='append',
        default=[],
        type=Path,
        metavar='PATH',
        help='file or folder that the script finds in in/; repeat for more',
    )
    script_options.add_argument(
        '--code',
        action='append',
        default=[],
        type=Path,
        metavar='PATH',
        help='module or package that the script imports; repeat for more',
    )
    script_options.add_argument(
        '--args',
        dest='script_args',
        nargs=argparse.REMAINDER,
        default=[],
        help='arguments for the script: everything after --args, so put it last',
    )
    job_options = argparse.ArgumentParser(add_help=False)
    job_options.add_argument('job', help='id of the job, as run, submit and jobs show it')
    out_options = argparse.ArgumentParser(add_help=False)
    out_options.add_argument(
        '--out',
        default='out',
        type=Path,
        metavar='FOLDER',
        help='local folder for the results (default: %(default)s)',
    )

    commands.add_parser(
        'run',
        parents=[host_options, script_options, out_options],
        help='run a script, show its log and copy its results back',
    )
    commands.add_parser(
        'submit',
        parents=[host_options, script_options],
        help='start a script, print its job id and return',
    )
    commands.add_parser('jobs', parents=[host_options], help='list the jobs and their status')
    commands.add_parser('log', parents=[host_options, job_options], help='print the log of a job')
    commands.add_parser(
        'wait',
        parents=[host_options, job_options, out_options],
        help='follow a job until it ends and copy its results back',
    )
    commands.add_parser(
        'fetch',
        parents=[host_options, job_options, out_options],
        help='copy the results of a job back',
    )
    commands.add_parser('cancel', parents=[host_options, job_options], help='stop a job')
    commands.add_parser(
        'delete',
        parents=[host_options, job_options],
        help='remove a job from the host, with its inputs and results',
    )

    data = commands.add_parser('data', parents=[host_options], help='list what is in data/')
    data.add_argument(
        '--tree',
        nargs='?',
        type=int,
        const=None,
        default=1,
        metavar='DEPTH',
        help='also list what is in the folders, DEPTH levels deep (default: all levels)',
    )
    push = commands.add_parser(
        'push', parents=[host_options], help='copy a file or folder to data/, for all jobs'
    )
    push.add_argument('path', type=Path)
    push.add_argument('--name', help='name in data/ (default: its own name)')
    push.add_argument('--overwrite', action='store_true', help='replace what is there')
    pull = commands.add_parser(
        'pull', parents=[host_options], help='copy a file or folder in data/ back'
    )
    pull.add_argument('name', help='name in data/, or a path inside a folder there')
    pull.add_argument(
        '--dest',
        default='.',
        type=Path,
        metavar='FOLDER',
        help='local folder to copy it into (default: this folder)',
    )
    pull.add_argument('--overwrite', action='store_true', help='replace what is there')
    delete_data = commands.add_parser(
        'delete-data', parents=[host_options], help='remove a file or folder from data/'
    )
    delete_data.add_argument('name', help='name in data/, or a path inside a folder there')
    return parser


def run_command(args: argparse.Namespace) -> None:
    host = Host(args.host, root=args.root)
    match args.command:
        case 'run':
            host.run(
                args.script, *args.script_args, inputs=args.inputs, code=args.code, out=args.out
            )
            print_results_folder(args.out)
        case 'submit':
            job = host.submit(args.script, *args.script_args, inputs=args.inputs, code=args.code)
            print(job.id)
        case 'jobs':
            for job_id, status in host.job_statuses().items():
                print(f'{status:<9}  {job_id}')
        case 'data':
            for entry in host.data(depth=args.tree):
                *folders, name = entry.name.split('/')
                print(f'{format_size(entry.size):>8}  {"    " * len(folders)}{name}')
        case 'push':
            print(host.push(args.path, name=args.name, overwrite=args.overwrite))
        case 'pull':
            print(host.pull(args.name, dest=args.dest, overwrite=args.overwrite))
        case 'delete-data':
            host.delete_data(args.name)
        case _:
            run_job_command(command=args.command, job=host.job(args.job), args=args)


def run_job_command(command: str, job: Job, args: argparse.Namespace) -> None:
    match command:
        case 'log':
            print(job.log(), end='')
        case 'wait':
            job.wait()
            job.fetch(args.out)
            print_results_folder(args.out)
        case 'fetch':
            job.fetch(args.out)
            print_results_folder(args.out)
        case 'cancel':
            job.cancel()
        case 'delete':
            job.delete()


def print_results_folder(out: Path) -> None:
    print(f'[sshjobs] results are in {out}', file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    # A log may hold characters that a Windows terminal or file cannot show.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(errors='replace')

    try:
        run_command(args)
    except JobFailed as error:
        # Its log is on screen already.
        print(f'sshjobs: {error.job.id} {error.status}', file=sys.stderr)
        return EXIT_FAILED
    except FileNotFoundError as error:
        print(f'sshjobs: there is no {error.filename or error}', file=sys.stderr)
        return EXIT_FAILED
    except FileExistsError as error:
        message = str(error).replace('pass overwrite=True', 'add --overwrite')
        print(f'sshjobs: {message}', file=sys.stderr)
        return EXIT_FAILED
    except (OSError, RuntimeError, ValueError) as error:
        print(f'sshjobs: {error}', file=sys.stderr)
        return EXIT_FAILED
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED
    return 0


if __name__ == '__main__':
    sys.exit(main())
