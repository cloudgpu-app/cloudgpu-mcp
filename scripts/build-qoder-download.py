"""Wrap the published CloudGPU desktop runtime in Qoder's native plugin format."""
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

source, output = map(Path, sys.argv[1:])
expected = '2e01bf0b67df1e9f8ceafefb9a4cbddbafcf6999b35fca51d9a7665f7527d314'
if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
    raise SystemExit('Unexpected source desktop package digest')

with ZipFile(source) as runtime, ZipFile(output, 'w') as package:
    def add(path, data):
        entry = ZipInfo(path)  # Fixed timestamp for reproducible downloads.
        entry.create_system = 3
        entry.external_attr = 0o100644 << 16
        package.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=8)

    version = json.loads(runtime.read('server/package.json'))['version']
    manifest = {
        'name': 'cloudgpu',
        'displayName': 'CloudGPU',
        'version': version,
        'description': 'Compare GPU rental rates, estimate costs and run workloads with an approved budget.',
        'descriptionZh': '比较 GPU 租赁价格，估算费用，并在确认预算后运行作业。',
        'author': {'name': 'CloudGPU', 'url': 'https://cloudgpu.app'},
        'keywords': ['gpu', 'compute', 'inference', 'model-api'],
    }
    config = {'mcpServers': {'cloudgpu': {
        'command': '${QODER_NODE_RUNTIME}',
        'args': ['${QODER_PLUGIN_ROOT}/server/src/index.js'],
    }}}
    for path, value in [('.qoder-plugin/plugin.json', manifest), ('.mcp.json', config)]:
        add(path, json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    add('README.md', '''# CloudGPU for Qoder

In Qoder desktop, go to Extensions → Plugins → Add Plugins → Import Plugin and select this ZIP.
Use a Qoder client with a bundled Node.js runtime of version 18.3 or later.
The MCP server and its dependencies are included.

Ask “List the job templates I can prepare locally” to try `list_task_templates`.
Ask “Compare the hourly rates for available GPUs” to query the online catalog.
Live data requires internet access. Personal account operations require your CloudGPU account.
Starting a paid workload requires approval and sufficient balance.

Remove the plugin through Qoder's uninstall action. If you authorized an account,
you can revoke its access separately in CloudGPU.

[CloudGPU documentation](https://cloudgpu.app/docs/mcp)
''')
    for path in sorted(runtime.namelist()):
        if path.startswith('server/') or path == 'icon.png':
            add(path, runtime.read(path))
