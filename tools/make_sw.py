"""sw.js を作る（読み込んだ後は通信なしで動くように、アプリのファイルを端末に取っておく）。
ファイルの中身から版の名前を作るので、中身が変われば新しい版として入れ替わる。"""
import hashlib, json, os, sys
ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
KEEP = (".html", ".css", ".js", ".mjs", ".woff2", ".webmanifest", ".png", ".svg")
files = []
for base, dirs, fs in os.walk(ROOT):
    rel = os.path.relpath(base, ROOT)
    if rel.split(os.sep)[0] in ("node_modules", "ref", "tests", "tools", ".git") or os.sep + "src" in os.sep + rel:
        dirs[:] = []
        continue
    for f in fs:
        if f.endswith(KEEP) and f != "sw.js":
            files.append(os.path.normpath(os.path.join(rel, f)).replace(os.sep, "/"))
files.sort()
h = hashlib.sha256()
for f in files:
    h.update(f.encode()); h.update(open(os.path.join(ROOT, f), "rb").read())
ver = h.hexdigest()[:12]
urls = ["./"] + ["./" + f for f in files]
sw = """// sw.js：tools/make_sw.py が作る。手で書き換えない。
const VERSION = '%s';
const CACHE = 'brd-kyakuseki-' + VERSION;
const FILES = %s;
self.addEventListener('install', (e) => {
  // ブラウザーの古い控えを使わず、必ず取り直す。全部そろうまで、この版は使われない
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES.map((u) => new Request(u, { cache: 'reload' })))));
});
// 入れ替わるのは、ページから合図が来たときだけ（録音中や結果の表示中に、新旧のファイルが混ざらないように）。
// 合図がなければ、アプリを閉じて次に開いたときに入れ替わる
self.addEventListener('message', (e) => { if (e.data === 'skip-waiting') self.skipWaiting(); });
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith('brd-kyakuseki-') && k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== self.location.origin) return;
  // 取っておいたもの（この版のひとそろい）を先に出す。電波が弱い場所でも待たされない。
  // 新しい版は sw.js が変わったときに裏でひとそろい取り、ページの合図で入れ替わる
  e.respondWith(caches.open(CACHE).then((c) => c.match(req, { ignoreSearch: true })).then((hit) => {
    if (hit) return hit;
    return fetch(req).catch(() => (req.mode === 'navigate' ? caches.open(CACHE).then((c) => c.match('./index.html')) : Response.error()));
  }));
});
""" % (ver, json.dumps(urls, ensure_ascii=False, indent=2))
open(os.path.join(ROOT, "sw.js"), "w", encoding="utf-8").write(sw)
print("sw.js", ver, len(urls), "files")
