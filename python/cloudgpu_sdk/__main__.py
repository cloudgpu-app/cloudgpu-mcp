import argparse
import json
import os
import pathlib
import re
import sys
import time

from . import CloudGPU, CloudGPUError, __version__, private_text, read_private

def hermes_env(client):
    # Only on explicit --hermes. Store locally; never echo the key.
    home=pathlib.Path(os.environ.get('HERMES_HOME',str(pathlib.Path.home()/'.hermes'))).expanduser()
    path=home/'.env'
    path.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    if path.is_symlink():raise CloudGPUError('hermes_env_symlink_refused')
    value=client._key
    if not re.fullmatch(r'[A-Za-z0-9_.-]{10,512}',value or ''):raise CloudGPUError('invalid_credential_response')
    original=path.read_text() if path.exists() else ''
    if len(original)>1024*1024:raise CloudGPUError('hermes_env_too_large')
    content='\n'.join(line for line in original.splitlines() if not re.match(r'\s*(?:export\s+)?CLOUDGPU_(?:API_KEY|BASE_URL)\s*=',line))
    content+='\nCLOUDGPU_API_KEY='+value+'\nCLOUDGPU_BASE_URL='+client.base_url+'/v1\n'
    private_text(path,content)


def connect(client, args):
    pending = read_private(client.config_dir / 'pending-connect.json') or {}
    if pending.get('base_url') == client.base_url and time.time() * 1000 < pending.get('until', 0) <= time.time() * 1000 + 1801000:
        print('Resuming pending approval; reopen your previous CloudGPU connect link.', flush=True)
    else:
        result = client.connect_account(args.name, args.spend_limit)
        print('Open this link to sign in, review the limit and approve:', flush=True)
        print(result.get('google_link') or result['verification_uri_complete'], flush=True)
    while client.finish_connect().get('pending'):
        pass
    if args.hermes:
        hermes_env(client)
    print('Connected. Your agent can continue now. No key was printed.', flush=True)


def progress(done, total):
    if sys.stderr.isatty():
        print('\r%d%%' % (100 * done // max(1, total)), end='\n' if done >= total else '', file=sys.stderr, flush=True)


def build_parser():
    parser = argparse.ArgumentParser(prog='cloudgpu-sdk', description='CloudGPU connection, Job status and files. Never prints keys and never starts paid work.')
    parser.add_argument('--version', action='version', version=__version__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check', help='public self-check, no account needed')
    c = commands.add_parser('connect', help='ask the owner to approve this computer in the browser')
    c.add_argument('--name', default='Python/Hermes agent')
    c.add_argument('--spend-limit', type=float, required=True)
    c.add_argument('--hermes', action='store_true')
    commands.add_parser('account', help='balance and limits')
    commands.add_parser('jobs', help='recent Jobs')
    commands.add_parser('job', help='one Job').add_argument('job_id')
    commands.add_parser('logs', help="the last part of a Job's output").add_argument('job_id')
    commands.add_parser('instances', help='instances without their SSH passwords')
    commands.add_parser('files', help='persistent files')
    u = commands.add_parser('upload', help='upload one file to persistent storage')
    u.add_argument('path')
    u.add_argument('--purpose', default='artifact', choices=['artifact', 'workspace', 'model', 'dataset'])
    u.add_argument('--accept-storage-charges', action='store_true')
    d = commands.add_parser('download', help='download one persistent file')
    d.add_argument('file_id')
    d.add_argument('path')
    return parser


def run(client, args):
    if args.command == 'connect':
        return connect(client, args)
    if args.command == 'logs':
        return print(client.job_logs(args.job_id))
    if args.command == 'instances':
        rows = client.list_instances()
        for row in rows:
            if isinstance(row.get('ssh'), dict):
                row['ssh'].pop('password', None)
        return print(json.dumps(rows, indent=2))
    call = {
        'check': client.readiness,
        'account': client.account,
        'jobs': client.list_jobs,
        'job': lambda: client.get_job(args.job_id),
        'files': client.list_files,
        'upload': lambda: client.upload_file(args.path, args.purpose, accept_storage_charges=args.accept_storage_charges, on_progress=progress),
        'download': lambda: client.download_file(args.file_id, args.path, on_progress=progress),
    }[args.command]
    print(json.dumps(call(), indent=2))


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        run(CloudGPU(), args)
    except CloudGPUError as error:
        parser.exit(1, 'CloudGPU: ' + error.code + (' - ' + error.message if error.message else '') + '\n')
    except OSError as error:
        parser.exit(1, 'CloudGPU: ' + (error.strerror or 'file error') + '\n')


if __name__ == '__main__':
    main()
