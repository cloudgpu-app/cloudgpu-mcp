import { readFile, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';

export function npmReadme(markdown) {
  return markdown.replace(/https:\/\/cloudgpu\.app\/[^\s)]+/g, link => {
    const url = new URL(link);
    if (url.searchParams.get('utm_source') !== 'github' ||
        url.searchParams.get('utm_medium') !== 'referral') return link;
    url.searchParams.set('utm_source', 'npm');
    return url.href;
  });
}

// The publish workflow runs this in its disposable checkout before npm publish.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const file = new URL('../README.md', import.meta.url);
  await writeFile(file, npmReadme(await readFile(file, 'utf8')));
}
