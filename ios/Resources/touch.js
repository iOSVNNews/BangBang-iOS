/* BangBang iOS: touch controls + small menu. Injected by the app into every
 * page of http://127.0.0.1:<port>/. The game itself is untouched except for
 * one hook (globalThis.__bbBattleView) added by ios_main.py.
 *
 * - Joystick (bottom-left) sends the game's own WASD key events.
 * - Tap / hold on the battlefield aims and fires (already supported by the game).
 * - AUTO toggles the game's built-in auto basic fire.
 * - The ☰ button opens a menu (reload, web buff, log, show/hide controls).
 */
(() => {
  if (window.__bbTouch) return;
  window.__bbTouch = true;

  // ---------------------------------------------------------------- polyfill
  // The game hashes asset files with crypto.subtle (SHA-256). It is available
  // on 127.0.0.1 in WebKit, but keep a pure-JS fallback just in case.
  if (!(window.crypto && window.crypto.subtle && window.crypto.subtle.digest)) {
    const K = new Uint32Array([0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
      0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,
      0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,
      0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,
      0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
      0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,
      0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
    const sha256 = (input) => {
      const bytes = input instanceof ArrayBuffer ? new Uint8Array(input)
        : new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
      const length = bytes.length, padded = ((length + 9 + 63) >> 6) << 6;
      const data = new Uint8Array(padded); data.set(bytes); data[length] = 0x80;
      const view = new DataView(data.buffer);
      view.setUint32(padded - 8, Math.floor(length / 0x20000000)); view.setUint32(padded - 4, (length << 3) >>> 0);
      const H = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
      const W = new Uint32Array(64);
      for (let off = 0; off < padded; off += 64) {
        for (let i = 0; i < 16; i++) W[i] = view.getUint32(off + i * 4);
        for (let i = 16; i < 64; i++) {
          const a = W[i - 15], b = W[i - 2];
          const s0 = ((a >>> 7) | (a << 25)) ^ ((a >>> 18) | (a << 14)) ^ (a >>> 3);
          const s1 = ((b >>> 17) | (b << 15)) ^ ((b >>> 19) | (b << 13)) ^ (b >>> 10);
          W[i] = (W[i - 16] + s0 + W[i - 7] + s1) >>> 0;
        }
        let [a, b, c, d, e, f, g, h] = H;
        for (let i = 0; i < 64; i++) {
          const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
          const t1 = (h + S1 + ((e & f) ^ (~e & g)) + K[i] + W[i]) >>> 0;
          const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
          const t2 = (S0 + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
          h = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
        }
        H[0] += a; H[1] += b; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
      }
      const out = new DataView(new ArrayBuffer(32));
      H.forEach((v, i) => out.setUint32(i * 4, v));
      return out.buffer;
    };
    const subtle = {digest: async (algo, data) => {
      const name = String(algo && algo.name || algo).toUpperCase();
      if (name !== 'SHA-256') throw new Error('Only SHA-256 is polyfilled');
      return sha256(data);
    }};
    try { Object.defineProperty(window.crypto, 'subtle', {value: subtle, configurable: true}); } catch (e) {}
  }

  // ---------------------------------------------------------------- style
  // --bbs = 1 / page zoom, so controls keep the same size on screen.
  const css = `
    html, body { -webkit-touch-callout: none; -webkit-user-select: none; user-select: none;
      overscroll-behavior: none; -webkit-tap-highlight-color: transparent; }
    input, textarea, [contenteditable="true"] { -webkit-user-select: text; user-select: text; }
    #bb-joy { position: fixed; z-index: 2147483000; display: none; touch-action: none;
      width: calc(150px * var(--bbs, 1)); height: calc(150px * var(--bbs, 1));
      left: calc(14px * var(--bbs, 1)); bottom: calc(10px * var(--bbs, 1)); }
    #bb-joy .base { position: absolute; inset: 12%; border-radius: 50%;
      background: radial-gradient(circle, rgba(255,255,255,.08), rgba(255,255,255,.22));
      border: calc(3px * var(--bbs, 1)) solid rgba(255,255,255,.5); box-shadow: 0 0 12px rgba(0,0,0,.45); }
    #bb-joy .knob { position: absolute; left: 50%; top: 50%; width: 38%; height: 38%; transform-origin: center;
      margin: -19% 0 0 -19%; border-radius: 50%; background: radial-gradient(circle at 35% 30%, #ffe08a, #f08a1c);
      border: calc(3px * var(--bbs, 1)) solid rgba(255,255,255,.85); box-shadow: 0 2px 8px rgba(0,0,0,.5); }
    #bb-auto { position: fixed; z-index: 2147483000; display: none; touch-action: none; padding: 0;
      left: calc(170px * var(--bbs, 1)); bottom: calc(14px * var(--bbs, 1));
      width: calc(54px * var(--bbs, 1)); height: calc(54px * var(--bbs, 1)); border-radius: 50%;
      font: 800 calc(13px * var(--bbs, 1)) -apple-system, system-ui, sans-serif;
      color: #fff; background: rgba(20,40,60,.65); border: calc(3px * var(--bbs, 1)) solid rgba(255,255,255,.55); }
    #bb-auto.on { background: rgba(240,120,20,.88); border-color: #ffe08a; }
    #bb-menu-btn { position: fixed; z-index: 2147483001; top: 50%; left: 0; padding: 0;
      width: calc(30px * var(--bbs, 1)); height: calc(52px * var(--bbs, 1)); margin-top: calc(-26px * var(--bbs, 1));
      border: 0; border-radius: 0 12px 12px 0; background: rgba(10,25,40,.6); color: #fff;
      font-size: calc(22px * var(--bbs, 1)); touch-action: manipulation; }
    #bb-menu-btn.battle { top: auto; margin: 0; left: calc(176px * var(--bbs, 1)); bottom: calc(76px * var(--bbs, 1));
      width: calc(42px * var(--bbs, 1)); height: calc(42px * var(--bbs, 1)); border-radius: 50%; }
    #bb-menu { position: fixed; z-index: 2147483002; inset: 0; display: none; align-items: center;
      justify-content: center; background: rgba(0,0,0,.55); font-family: -apple-system, system-ui, sans-serif;
      font-size: calc(18px * var(--bbs, 1)); }
    #bb-menu .box { background: #13304d; border: 2px solid #2f6ea3; border-radius: 1em; padding: .8em;
      width: min(31em, 92vw); max-height: 90vh; overflow: auto; color: #fff; }
    #bb-menu h2 { margin: .1em 0 .5em; font-size: 1.25em; text-align: center; }
    #bb-menu p { font-size: 1em; }
    #bb-menu button.item { display: block; width: 100%; margin: .45em 0; padding: .65em; font-size: 1.1em;
      font-weight: 700; border-radius: .6em; border: 0; background: #2a5f8f; color: #fff; }
    #bb-menu button.item.close { background: #6b7d8f; }
    #bb-menu pre { white-space: pre-wrap; word-break: break-all; font-size: .7em; background: #0a1726;
      padding: .5em; border-radius: .4em; max-height: 50vh; overflow: auto; -webkit-user-select: text; user-select: text; }
    #bb-update { position: fixed; z-index: 2147483003; left: 50%; top: calc(8px * var(--bbs, 1)); transform: translateX(-50%);
      display: flex; align-items: center; gap: .5em; flex-wrap: wrap; justify-content: center;
      max-width: 94vw; padding: .5em .8em; border-radius: .7em; background: rgba(12,40,70,.95);
      border: 2px solid #f7a531; color: #fff; font: 700 calc(16px * var(--bbs, 1)) -apple-system, system-ui, sans-serif; }
    #bb-update button { font: inherit; font-size: .95em; padding: .35em .7em; border: 0; border-radius: .5em;
      background: linear-gradient(#ffcf5a, #f7931e); color: #3a1a00; }
    #bb-update button.later { background: #6b7d8f; color: #fff; }
    #bb-menu .key { font-size: 1em; background: #0a1726; padding: .5em; border-radius: .4em;
      word-break: break-all; -webkit-user-select: text; user-select: text; }
  `;

  const KEYS = {up: 'KeyW', down: 'KeyS', left: 'KeyA', right: 'KeyD'};
  const KEYNAMES = {KeyW: 'w', KeyS: 's', KeyA: 'a', KeyD: 'd'};
  const LS = 'bb-ios-controls';
  let controlsOn = true;
  try { controlsOn = localStorage.getItem(LS) !== 'off'; } catch (e) {}

  const battleView = () => window.__bbBattleView || null;
  const input = () => battleView()?.input || null;

  function battleVisible() {
    const canvas = document.getElementById('battle-canvas');
    if (!canvas || !battleView()) return false;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 100 || rect.height < 100) return false;
    const style = getComputedStyle(canvas);
    if (style.visibility === 'hidden' || style.display === 'none') return false;
    for (let node = canvas; node && node !== document.body; node = node.parentElement) {
      if (node.hidden) return false;
    }
    const state = input()?.client?.combat;
    return !!state && !state.result;
  }

  function sendKey(type, code) {
    const event = new KeyboardEvent(type, {code, key: KEYNAMES[code] || code, bubbles: true, cancelable: true});
    window.dispatchEvent(event);
  }

  // The battle screen needs at least 1000x600 CSS pixels (the original Flash
  // stage). On a phone, zoom the page out so 600 CSS px fit the screen height.
  // The lobby scales itself, so the same zoom is fine there too.
  function fitViewport() {
    if (!/^\/html5(\/|$)/.test(location.pathname)) return;
    let size = null;
    try { size = JSON.parse(sessionStorage.getItem('bb-ios-size') || 'null'); } catch (e) {}
    if (!size) {
      size = [window.innerWidth, window.innerHeight];  // still at width=device-width here
      try { sessionStorage.setItem('bb-ios-size', JSON.stringify(size)); } catch (e) {}
    }
    const [w, h] = size;
    if (!(w > 0 && h > 0)) return;
    const scale = Math.min(1, w / 1000, h / 600);
    const width = Math.ceil(w / scale);
    let meta = document.querySelector('meta[name="viewport"]');
    if (!meta) { meta = document.createElement('meta'); meta.name = 'viewport'; document.head.appendChild(meta); }
    meta.content = `width=${width}, initial-scale=${scale}, minimum-scale=${scale}, maximum-scale=${scale}, user-scalable=no`;
    document.documentElement.style.setProperty('--bbs', String(1 / scale));
  }

  // ---------------------------------------------------------------- updates
  // Every push to github.com/iOSVNNews/BangBang-iOS publishes a new release
  // (v1.0.<build>, asset BangBang.ipa). Tell the player when one is newer.
  const REPO = 'iOSVNNews/BangBang-iOS';
  async function latestRelease() {
    const r = await fetch(`https://api.github.com/repos/${REPO}/releases/latest`, {cache: 'no-store'});
    if (!r.ok) throw new Error('GitHub ' + r.status);
    const data = await r.json();
    const build = Number(String(data.tag_name || '').split('.').pop()) || 0;
    const asset = (data.assets || []).find(a => a.name === 'BangBang.ipa') || (data.assets || []).find(a => /\.ipa$/.test(a.name));
    return {build, tag: data.tag_name, ipa: asset && asset.browser_download_url, page: data.html_url};
  }
  function showUpdate(rel) {
    if (document.getElementById('bb-update')) return;
    const box = document.createElement('div');
    box.id = 'bb-update';
    box.innerHTML = `<span>Có bản BangBang mới ${rel.tag}</span>
      <button data-u="troll">Cài bằng TrollStore</button><button data-u="ipa">Tải IPA</button>
      <button data-u="later" class="later">Để sau</button>`;
    box.addEventListener('pointerdown', e => e.stopPropagation());
    box.addEventListener('click', (e) => {
      e.stopPropagation();
      const act = e.target?.dataset?.u;
      if (act === 'troll' && rel.ipa) location.href = 'apple-magnifier://install?url=' + encodeURIComponent(rel.ipa);
      else if (act === 'ipa') location.href = rel.ipa || rel.page;
      if (act) box.remove();
    });
    document.body.appendChild(box);
  }
  async function checkUpdate(manual) {
    const current = Number(window.__bbAppBuild) || 0;
    try {
      if (!manual && sessionStorage.getItem('bb-upd-checked')) return null;
      sessionStorage.setItem('bb-upd-checked', '1');
    } catch (e) {}
    try {
      const rel = await latestRelease();
      if (current && rel.build > current) { showUpdate(rel); return 'new'; }
      return 'same';
    } catch (e) {
      return 'error';
    }
  }

  function setup() {
    if (document.getElementById('bb-joy')) return;
    fitViewport();
    const style = document.createElement('style');
    style.textContent = css;
    document.head.appendChild(style);

    // ---------------------------------------------------------- joystick
    const joy = document.createElement('div');
    joy.id = 'bb-joy';
    joy.innerHTML = '<div class="base"></div><div class="knob"></div>';
    document.body.appendChild(joy);
    const knob = joy.querySelector('.knob');
    let pointer = null, held = new Set(), resync = null;

    const stop = (event) => { event.stopPropagation(); if (event.cancelable) event.preventDefault(); };

    function ensureActive() {
      const it = input();
      if (it && !it.active) { try { it.activate(); } catch (e) {} }
    }

    function apply(next) {
      ensureActive();
      for (const code of held) if (!next.has(code)) sendKey('keyup', code);
      for (const code of next) if (!held.has(code)) sendKey('keydown', code);
      held = next;
    }

    function update(event) {
      const rect = joy.getBoundingClientRect();
      const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
      let dx = event.clientX - cx, dy = event.clientY - cy;
      const radius = rect.width / 2 - 20, dist = Math.hypot(dx, dy);
      if (dist > radius) { dx = dx / dist * radius; dy = dy / dist * radius; }
      knob.style.transform = `translate(${dx}px, ${dy}px)`;
      const next = new Set();
      if (dist > radius * 0.3) {
        const angle = Math.atan2(-dy, dx) * 180 / Math.PI; // 0 = right, 90 = up
        const sector = Math.round(((angle + 360) % 360) / 45) % 8;
        const map = [['right'], ['right', 'up'], ['up'], ['up', 'left'], ['left'], ['left', 'down'], ['down'], ['down', 'right']];
        for (const name of map[sector]) next.add(KEYS[name]);
      }
      apply(next);
    }

    function release() {
      pointer = null;
      knob.style.transform = '';
      apply(new Set());
      clearInterval(resync); resync = null;
    }

    joy.addEventListener('pointerdown', (event) => {
      stop(event);
      if (pointer !== null) return;
      pointer = event.pointerId;
      try { joy.setPointerCapture(pointer); } catch (e) {}
      update(event);
      // The game clears its key set when it loses focus; resend what is held.
      resync = setInterval(() => {
        const it = input();
        if (!it || pointer === null) return;
        ensureActive();
        for (const code of held) if (!it.keys.has(code)) sendKey('keydown', code);
      }, 150);
    });
    joy.addEventListener('pointermove', (event) => { stop(event); if (event.pointerId === pointer) update(event); });
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
      joy.addEventListener(type, (event) => { stop(event); if (event.pointerId === pointer) release(); });
    }
    for (const type of ['touchstart', 'touchmove', 'touchend', 'mousedown', 'click', 'contextmenu']) {
      joy.addEventListener(type, stop, {passive: false});
    }

    // ---------------------------------------------------------- auto fire
    const auto = document.createElement('button');
    auto.id = 'bb-auto';
    auto.textContent = 'AUTO';
    document.body.appendChild(auto);
    auto.addEventListener('pointerdown', (event) => {
      stop(event);
      const it = input();
      if (!it) return;
      ensureActive();
      it.autoFire = !it.autoFire;
      try { it.onMessage(it.autoFire ? 'Đã bật bắn thường tự động.' : 'Đã tắt bắn thường tự động.'); } catch (e) {}
    });
    for (const type of ['touchstart', 'mousedown', 'click']) auto.addEventListener(type, stop, {passive: false});

    // ---------------------------------------------------------- menu
    const menuBtn = document.createElement('button');
    menuBtn.id = 'bb-menu-btn';
    menuBtn.textContent = '☰';
    document.body.appendChild(menuBtn);
    const menu = document.createElement('div');
    menu.id = 'bb-menu';
    document.body.appendChild(menu);
    const close = () => { menu.style.display = 'none'; menu.innerHTML = ''; };
    const page = (title, html) => {
      menu.innerHTML = `<div class="box"><h2>${title}</h2>${html}</div>`;
      menu.style.display = 'flex';
      menu.querySelectorAll('[data-act]').forEach(btn => btn.addEventListener('click', (event) => {
        event.stopPropagation(); actions[btn.dataset.act]?.();
      }));
    };
    const actions = {
      main: () => page(`Menu · bản 1.0.${window.__bbAppBuild || '?'}`, `
        <button class="item" data-act="toggle">${controlsOn ? 'Ẩn' : 'Hiện'} nút điều khiển</button>
        <button class="item" data-act="game">Về màn hình game</button>
        <button class="item" data-act="buff">Web buff (tạo tài khoản, gửi đồ)</button>
        <button class="item" data-act="reload">Tải lại trang</button>
        <button class="item" data-act="update">Kiểm tra bản mới</button>
        <button class="item" data-act="log">Xem log (gửi khi báo lỗi)</button>
        <button class="item close" data-act="close">Đóng</button>`),
      toggle: () => {
        controlsOn = !controlsOn;
        try { localStorage.setItem(LS, controlsOn ? 'on' : 'off'); } catch (e) {}
        close(); refresh();
      },
      game: () => { location.href = '/html5/'; },
      update: async () => {
        page('Cập nhật', '<p>Đang kiểm tra…</p>');
        const result = await checkUpdate(true);
        if (result === 'new') { close(); return; }
        page('Cập nhật', `<p>${result === 'same' ? 'Bạn đang dùng bản mới nhất.' : 'Không kiểm tra được (kiểm tra mạng).'}</p>
          <button class="item close" data-act="main">Quay lại</button>`);
      },
      reload: () => { location.reload(); },
      buff: async () => {
        let key = '';
        try { key = (await (await fetch('/__ios/adminkey', {cache: 'no-store'})).json()).key || ''; } catch (e) {}
        page('Web buff', `<p style="font-size:18px">Khoá đăng nhập web buff (chạm giữ để chép):</p>
          <div class="key">${key ? key.replace(/[<>&]/g, '') : '(chưa có — chờ server chạy xong)'}</div>
          <button class="item" data-act="openbuff">Mở web buff</button>
          <button class="item close" data-act="main">Quay lại</button>`);
        actions.openbuff = () => {
          try { navigator.clipboard?.writeText(key); } catch (e) {}
          location.href = '/admin/buff/';
        };
      },
      log: async () => {
        let text = '';
        try { text = await (await fetch('/__ios/log', {cache: 'no-store'})).text(); } catch (e) { text = String(e); }
        const tail = text.split('\n').slice(-120).join('\n').replace(/[<>&]/g, c => ({'<': '&lt;', '>': '&gt;', '&': '&amp;'}[c]));
        page('Log', `<pre>${tail || '(trống)'}</pre>
          <p style="font-size:15px">File log đầy đủ: app Tệp → Trên iPhone → BangBang → logs.</p>
          <button class="item close" data-act="main">Quay lại</button>`);
      },
      close,
    };
    menuBtn.addEventListener('click', (event) => { event.stopPropagation(); actions.main(); });
    menuBtn.addEventListener('pointerdown', (event) => event.stopPropagation());
    menu.addEventListener('pointerdown', (event) => event.stopPropagation());
    menu.addEventListener('click', (event) => { if (event.target === menu) close(); });

    // ---------------------------------------------------------- visibility
    let shown = false;
    function refresh() {
      const show = controlsOn && battleVisible();
      if (show !== shown) {
        shown = show;
        joy.style.display = show ? 'block' : 'none';
        auto.style.display = show ? 'block' : 'none';
        menuBtn.classList.toggle('battle', show);
        if (!show && pointer !== null) release();
      }
      if (show) auto.classList.toggle('on', !!input()?.autoFire);
    }
    setInterval(refresh, 300);
    refresh();
    if (/^\/html5(\/|$)/.test(location.pathname)) setTimeout(() => { if (!battleVisible()) checkUpdate(false); }, 4000);
  }

  if (document.body) setup();
  else document.addEventListener('DOMContentLoaded', setup, {once: true});
})();
