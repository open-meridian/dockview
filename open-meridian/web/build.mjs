// The desk's front end, bundled into ../plugin/web: index.html and
// popout.html (the page Dockview opens a popped-out group in), and one
// script and one stylesheet under assets/. No inline script, so the page's
// Content-Security-Policy needs none. bundled.json lists every file bundled.
//
// Each file under assets/ is named by a hash of its content (desk-<hash>.js),
// and the pages are written naming those files, so a browser that kept an
// older bundle for a year is sent the new one by its new name after an
// upgrade; the wrapper keeps only such names for a year (pages.py).
import { build } from 'esbuild';
import fs from 'node:fs';
import path from 'node:path';

const here = path.dirname(new URL(import.meta.url).pathname);
const out = path.resolve(here, '../plugin/web');
fs.rmSync(out, { recursive: true, force: true });
fs.mkdirSync(path.join(out, 'assets'), { recursive: true });
const built = await build({
  entryPoints: { desk: path.join(here, 'src/main.tsx') },
  outdir: path.join(out, 'assets'),
  entryNames: '[name]-[hash]',
  bundle: true,
  format: 'esm',
  minify: true,
  sourcemap: false,
  target: ['chrome120', 'firefox120', 'safari17'],
  jsx: 'automatic',
  define: { 'process.env.NODE_ENV': '"production"' },
  legalComments: 'none',
  logLevel: 'info',
  metafile: true,
});
// What went into the bundle, for the licence scan (ci/frontend.sh).
fs.writeFileSync(path.join(here, 'bundled.json'), JSON.stringify(Object.keys(built.metafile.inputs).sort(), null, 1));
// The pages name assets/desk.js and assets/desk.css; each is written naming
// the file its build was given, and a page naming none of them is refused.
const named = {};
for (const file of Object.keys(built.metafile.outputs)) {
  const name = path.basename(file);
  if (/^desk-\w+\.(js|css)$/.test(name)) named[`/assets/desk${path.extname(name)}`] = `/assets/${name}`;
}
for (const page of ['index.html', 'popout.html']) {
  let html = fs.readFileSync(path.join(here, page), 'utf8');
  const before = html;
  for (const [fixed, hashed] of Object.entries(named)) html = html.replaceAll(`"${fixed}"`, `"${hashed}"`);
  if (html === before || /"\/assets\/desk\.(js|css)"/.test(html)) throw new Error(`${page}: a bundled file is not named by its content`);
  fs.writeFileSync(path.join(out, page), html);
}
