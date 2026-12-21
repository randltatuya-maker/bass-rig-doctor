// sw.js：tools/make_sw.py が作る。手で書き換えない。
const VERSION = 'cfaeaadb6570';
const CACHE = 'brd-kyakuseki-' + VERSION;
const FILES = [
  "./",
  "./css/app.css",
  "./fonts/big-shoulders-latin-wght-normal.woff2",
  "./fonts/zen-kaku-gothic-new-japanese-500-normal.woff2",
  "./fonts/zen-kaku-gothic-new-japanese-900-normal.woff2",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
  "./icons/icon-maskable-512.png",
  "./icons/icon.svg",
  "./index.html",
  "./js/analysis.js",
  "./js/capture-worklet.js",
  "./js/engine.js",
  "./js/illust.js",
  "./js/main.js",
  "./js/mock-engine.js",
  "./js/motion.js",
  "./js/share.js",
  "./js/store.js",
  "./js/ui.js",
  "./js/vendor/qrcode.mjs",
  "./js/wav.js",
  "./manifest.webmanifest"
];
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
