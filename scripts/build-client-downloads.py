"""Build CloudGPU desktop and configuration downloads from a locked production npm install."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
server = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
version = json.loads((server / 'package.json').read_text())['version']
name = 'cloudgpu'
endpoint = 'https://cloudgpu.app/mcp'

def encode(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + '\n'

with ZipFile(out / 'cloudgpu-workbuddy.zip', 'w', ZIP_DEFLATED) as archive:
    for path in sorted((root / 'integrations/workbuddy').iterdir()):
        archive.write(path, path.name)

entry = 'server/src/index.js'
manifest = dict(manifest_version='0.3', name=name, display_name='CloudGPU',
                version=version, description='Compare GPU rental offers and manage approved compute.',
                author=dict(name='CloudGPU', url='https://cloudgpu.app'), icon='icon.png',
                server=dict(type='node', entry_point=entry,
                            mcp_config=dict(command='node', args=['${__dirname}/' + entry])))
with ZipFile(out / 'cloudgpu-claude-desktop.mcpb', 'w', ZIP_DEFLATED) as archive:
    archive.writestr('manifest.json', encode(manifest))
    archive.write(root / 'assets/logo-400.png', 'icon.png')
    for directory in ('src', 'node_modules', 'rules', 'skills', 'examples'):
        for path in sorted((server / directory).rglob('*')):
            if path.is_file() and not path.is_symlink() and '.bin' not in path.parts:
                archive.write(path, 'server/' + path.relative_to(server).as_posix())
    for filename in ('package.json', 'LICENSE'):
        archive.write(server / filename, 'server/' + filename)

with ZipFile(out / 'cloudgpu-agent-configs.zip', 'w', ZIP_DEFLATED) as archive:
    for platform, cmd in [('mac-linux', ['npx']), ('windows', ['cmd.exe', '/d', '/c', 'npx'])]:
        command, *args = cmd + ['-y', 'cloudgpu-mcp@' + version]
        local = dict(command=command, args=args)
        configs = {
            'stdio.json': {'mcpServers': {name: local}},
            'vscode.json': {'servers': {name: dict(type='stdio', **local)}},
            'copilot-cli.json': {'mcpServers': {name: dict(type='local', tools=['*'], **local)}},
            'opencode.json': {'mcp': {name: dict(type='local', enabled=True, command=[command, *args])}},
            'zed.json': {'context_servers': {name: local}},
            'goose.yaml': {'extensions': {name: dict(name=name, type='stdio', cmd=command, args=args, enabled=True, timeout=300)}}
        }
        for filename, config in configs.items():
            archive.writestr(platform + '/' + filename, encode(config))
    archive.write(root / 'integrations/downloads/README.md', 'README.md')

with (out / 'SHA256SUMS').open('w') as sums:
    for path in sorted(out.iterdir()):
        if path.name != 'SHA256SUMS' and path.is_file():
            sums.write(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + path.name + '\n')
