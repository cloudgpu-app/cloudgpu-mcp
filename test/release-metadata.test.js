import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';
test('npm and MCP Registry metadata share the repository-owned namespace and version',()=>{
 const p=JSON.parse(fs.readFileSync('package.json')),s=JSON.parse(fs.readFileSync('server.json')),l=JSON.parse(fs.readFileSync('package-lock.json'));assert.equal(p.mcpName,s.name);assert.equal(s.name,'io.github.cloudgpu-app/cloudgpu-mcp');assert.equal(s.version,p.version);assert.equal(s.packages[0].version,p.version);assert.equal(l.version,p.version);assert.equal(l.packages[''].version,p.version);assert.equal(s.repository.url,'https://github.com/cloudgpu-app/cloudgpu-mcp');assert.ok(p.repository.url.includes(s.repository.url));assert.ok(fs.readFileSync('src/index.js','utf8').includes(`const VERSION = "${p.version}"`));
});

test('Docker installs the exact package version declared for this release',()=>{
 const p=JSON.parse(fs.readFileSync('package.json'));
 const dockerfile=fs.readFileSync('Dockerfile','utf8');
 const installs=[...dockerfile.matchAll(/^\s*RUN\s+npm\s+install\s+-g\s+(cloudgpu-mcp(?:@\S+)?)\s*$/gm)].map(match=>match[1]);
 assert.deepEqual(installs,[`${p.name}@${p.version}`],
  'Keep the Docker npm pin in sync with package.json when releasing');
});

test('the npm README preserves GitHub campaigns and attributes the package links to npm', async () => {
  const {npmReadme} = await import('../scripts/npm-readme.mjs');
  const github = fs.readFileSync('README.md', 'utf8');
  const npm = npmReadme(github);
  const targets = readme => [...readme.matchAll(/\]\((https:\/\/cloudgpu\.app\/[^)]+)\)/g)].map(match => new URL(match[1]));
  const originals = targets(github);
  assert.ok(originals.some(url => url.searchParams.get('utm_source') === 'github'));
  const expected = originals.map(url => {
    if (url.searchParams.get('utm_source') === 'github' && url.searchParams.get('utm_medium') === 'referral') {
      url.searchParams.set('utm_source', 'npm');
    }
    return url.href;
  });
  assert.deepEqual(targets(npm).map(url => url.href), expected);
  assert.equal(npmReadme(npm), npm);
});
