import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { resolve } from 'node:path';
import { readFile } from 'node:fs/promises';
import { createInterface } from 'node:readline';

const folder = resolve(process.argv[2]);
const isQoder = process.argv[3] === '--qoder';
const manifestPath = isQoder ? '.mcp.json' : 'manifest.json';
const manifest = JSON.parse(await readFile(resolve(folder, manifestPath), 'utf8'));
const config = isQoder ? manifest.mcpServers.cloudgpu : manifest.server.mcp_config;
const rootVariable = isQoder ? '${QODER_PLUGIN_ROOT}' : '${__dirname}';
assert.equal(config.command, isQoder ? '${QODER_NODE_RUNTIME}' : 'node');
const [entry] = config.args;
const child = spawn(process.execPath, [entry.replace(rootVariable, folder)], { stdio: ['pipe', 'pipe', 'inherit'] });
const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
const timeout = setTimeout(() => child.kill(), 30000);
const send = (message) => child.stdin.write(JSON.stringify({ jsonrpc: '2.0', ...message }) + '\n');
async function request(id, method, params) {
  send({ id, method, params });
  for (;;) {
    const next = await lines.next();
    assert.ok(!next.done, 'MCP server exited before responding');
    const reply = JSON.parse(next.value);
    if (reply.id === id) {
      assert.ok(reply.result, JSON.stringify(reply.error));
      return reply.result;
    }
  }
}
try {
  await request(1, 'initialize', { protocolVersion: '2025-03-26', capabilities: {}, clientInfo: { name: 'distribution-check', version: '1' } });
  send({ method: 'notifications/initialized' });
  const { tools } = await request(2, 'tools/list', {});
  assert.ok(tools.some(tool => tool.name === 'get_agent_readiness'));
  if (isQoder) {
    const sample = await request(3, 'tools/call', { name: 'list_task_templates', arguments: {} });
    assert.ok(!sample.isError && sample.content.length > 0, 'Local template lookup failed');
  }
  console.log('Packaged server initialized and exposed %d tools.', tools.length);
} finally {
  clearTimeout(timeout);
  const exited = once(child, 'exit');
  child.kill();
  if (child.exitCode === null && child.signalCode === null) await exited;
}
