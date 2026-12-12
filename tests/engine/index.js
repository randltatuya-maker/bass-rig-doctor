// index.js：Node 22 の `node --test tests/engine/` は、フォルダを1つのモジュールとして読む（index.js が入口になる）。
// ここから *.test.js をすべて読み込む。フォルダを渡せる版の node では、各 *.test.js が直接走る（この入口は対象外）。
import { readdirSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
for (const f of readdirSync(here).filter((n) => n.endsWith('.test.js')).sort()) {
  await import(pathToFileURL(join(here, f)).href);
}
