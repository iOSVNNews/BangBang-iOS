"""BangBang iOS entry point.

Runs inside the app's embedded Python (started by PythonRunner.m on a
background thread). Steps:
  1. Copy the bundled server code + sample save into a writable folder.
  2. If the game resources (www, ~3 GB) are not installed yet, serve a small
     setup page on 127.0.0.1 and download/extract the resource packs.
  3. Start the original BangBang server (server/app.py) on 127.0.0.1.

Environment (set by the iOS app, or by hand when testing on a PC):
  BB_BUNDLE  read-only folder that holds app/ and game/
  BB_HOME    writable folder for server, data and www
  BB_DOCS    folder visible in the Files app (logs go here)
  BB_PORT    first port to try (default 19083)
"""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import shutil
import socket
import ssl
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlparse

def _real(path) -> Path:
    # iOS hands out /var/mobile/... paths, but /var is a symlink to /private/var.
    # The game server refuses key paths that pass through a symlink, so always
    # work with the fully resolved path.
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


BUNDLE = Path(os.environ.get('BB_BUNDLE', Path(__file__).resolve().parents[1])).resolve()
HOME = _real(os.environ.get('BB_HOME', Path.home() / 'BangBangHome'))
DOCS = _real(os.environ.get('BB_DOCS', HOME / 'docs'))
FIRST_PORT = int(os.environ.get('BB_PORT', '19083'))
APP_DIR = BUNDLE / 'app'
GAME = BUNDLE / 'game'
STATE = HOME / 'state'
LOGS = DOCS / 'logs'
WWW = HOME / 'www'
DL = HOME / 'download'
CHUNK = 1 << 20


# ---------------------------------------------------------------- logging
class _Tee:
    def __init__(self, stream, handle):
        self.stream, self.handle = stream, handle

    def write(self, text):
        try:
            self.handle.write(text); self.handle.flush()
        except Exception:
            pass
        try:
            if self.stream:
                self.stream.write(text)
        except Exception:
            pass
        return len(text)

    def flush(self):
        for item in (self.handle, self.stream):
            try:
                item and item.flush()
            except Exception:
                pass

    def isatty(self):
        return False


def setup_logging():
    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / 'bangbang.log'
    if log.exists():
        shutil.move(str(log), str(LOGS / 'bangbang.prev.log'))
    handle = open(log, 'a', encoding='utf-8', buffering=1)
    sys.stdout = _Tee(sys.__stdout__, handle)
    sys.stderr = _Tee(sys.__stderr__, handle)
    print(f'[ios] BangBang iOS start {time.strftime("%Y-%m-%d %H:%M:%S")} python={sys.version.split()[0]}')
    print(f'[ios] bundle={BUNDLE}\n[ios] home={HOME}')


# ---------------------------------------------------------------- status
class Status:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = {'phase': 'init'}
        self.start_event = threading.Event()

    def set(self, **values):
        with self.lock:
            if 'phase' in values and values['phase'] != self.data.get('phase'):
                keep = {k: self.data[k] for k in ('total_bytes', 'free_bytes', 'need_bytes', 'parts') if k in self.data}
                self.data = keep
            self.data.update(values)

    def get(self):
        with self.lock:
            return dict(self.data)


STATUS = Status()


def write_atomic(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def read_text(path: Path, default=''):
    try:
        return path.read_text(encoding='utf-8').strip()
    except OSError:
        return default


# ---------------------------------------------------------------- core files
def sync_core():
    """Server code follows the app version; the save (data/*.sqlite3) is kept."""
    version = read_text(GAME / 'VERSION', 'dev')
    stamp = HOME / '.bb_core_version'
    server_dst = HOME / 'server'
    data_dst = HOME / 'data'
    if read_text(stamp) != version or not (server_dst / 'app.py').exists():
        print(f'[ios] installing server code {version}')
        if server_dst.exists():
            shutil.rmtree(server_dst)
        shutil.copytree(GAME / 'server', server_dst,
                        ignore=shutil.ignore_patterns('__pycache__', '*.so', '*.pyd', '*.dll'))
        data_dst.mkdir(parents=True, exist_ok=True)
        has_save = (data_dst / 'bangbang.sqlite3').exists()
        for src in (GAME / 'data').rglob('*'):
            rel = src.relative_to(GAME / 'data')
            dst = data_dst / rel
            if src.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
                continue
            if rel.name.startswith('bangbang.sqlite3') and has_save:
                continue  # never overwrite the player's save
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        write_atomic(stamp, version)
    (data_dst / 'packet_log').mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- resources
def load_manifest():
    return json.loads((GAME / 'packs.json').read_text(encoding='utf-8'))


def www_ready(manifest) -> bool:
    return read_text(WWW / '.bb_pack_version') == manifest['version']


def free_bytes(path: Path) -> int:
    path.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(path).free


def ssl_context():
    cafile = APP_DIR / 'cacert.pem'
    if cafile.exists():
        return ssl.create_default_context(cafile=str(cafile))
    return ssl.create_default_context()


def sha256_file(path: Path, limit=None) -> 'hashlib._Hash':
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        remaining = limit
        while True:
            size = CHUNK if remaining is None else min(CHUNK, remaining)
            if size <= 0:
                break
            block = handle.read(size)
            if not block:
                break
            digest.update(block)
            if remaining is not None:
                remaining -= len(block)
    return digest


class Progress:
    def __init__(self, total, done):
        self.total, self.done = total, done
        self.lock = threading.Lock()
        self.window = [(time.monotonic(), done)]

    def add(self, count):
        with self.lock:
            self.done += count
            now = time.monotonic()
            self.window.append((now, self.done))
            while len(self.window) > 2 and now - self.window[0][0] > 5:
                self.window.pop(0)

    def speed(self):
        with self.lock:
            (t0, b0), (t1, b1) = self.window[0], self.window[-1]
            if time.monotonic() - t1 > 3:
                return 0.0
            return (b1 - b0) / (t1 - t0) if t1 > t0 else 0.0


SEGMENT = 8 << 20          # each request fetches 8 MB (a fresh connection each time)
WORKERS = 6                # parallel connections
STALL_WINDOW = 10          # seconds
STALL_MIN_BPS = 96 << 10   # below this, drop the connection and reconnect
SEGMENT_TRIES = 12


class Stalled(Exception):
    pass


def _state_load(path: Path):
    try:
        return set(json.loads(path.read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return None


def download_part(part, index, count, progress: Progress, ctx):
    """Download one pack with several parallel Range requests.

    Slow or throttled connections are dropped and retried (a fresh request
    also gets a fresh GitHub CDN redirect). Progress survives app restarts:
    finished 8 MB segments are listed in <name>.state.
    """
    url = part['url']
    final = DL / part['name']
    tmp = DL / (part['name'] + '.part')
    state_file = DL / (part['name'] + '.state')
    size, expected = int(part['size']), part['sha256']
    if final.exists() and final.stat().st_size == size:
        return final
    segments = (size + SEGMENT - 1) // SEGMENT
    done = _state_load(state_file) if tmp.exists() else None
    if done is None:
        # No state: either a new download or a .part left by the old
        # single-connection downloader (a contiguous prefix). Keep the prefix.
        prefix = tmp.stat().st_size if tmp.exists() else 0
        prefix = min(prefix, size)
        done = {i for i in range(segments) if min(size, (i + 1) * SEGMENT) <= prefix}
    with open(tmp, 'ab') as handle:
        pass
    with open(tmp, 'r+b') as handle:
        handle.truncate(size)
    done = {i for i in done if 0 <= i < segments}
    state_lock = threading.Lock()

    def save_state():
        write_atomic(state_file, json.dumps(sorted(done)))

    save_state()
    progress.add(sum(min(size, (i + 1) * SEGMENT) - i * SEGMENT for i in done))
    queue = [i for i in range(segments) if i not in done]
    queue_lock = threading.Lock()
    failure = []
    notes = {'retries': 0}

    def fetch(i):
        start, stop = i * SEGMENT, min(size, (i + 1) * SEGMENT)
        pos = start
        tries = 0
        while pos < stop:
            if failure:
                return
            request = urllib.request.Request(url, headers={'Range': f'bytes={pos}-{stop - 1}',
                                                           'User-Agent': 'BangBang-iOS/1.1'})
            try:
                with urllib.request.urlopen(request, context=ctx, timeout=20) as response:
                    if response.status != 206:
                        raise OSError(f'HTTP {response.status} (no Range support)')
                    with open(tmp, 'r+b') as handle:
                        handle.seek(pos)
                        window_t, window_b = time.monotonic(), 0
                        while pos < stop:
                            block = response.read(min(256 << 10, stop - pos))
                            if not block:
                                break
                            handle.write(block)
                            pos += len(block); window_b += len(block)
                            progress.add(len(block))
                            now = time.monotonic()
                            if now - window_t >= STALL_WINDOW:
                                if window_b / (now - window_t) < STALL_MIN_BPS:
                                    raise Stalled(f'{window_b / (now - window_t) / 1024:.0f} KB/s')
                                window_t, window_b = now, 0
            except (urllib.error.URLError, OSError, TimeoutError, ssl.SSLError, Stalled) as exc:
                tries += 1
                with state_lock:
                    notes['retries'] += 1
                print(f'[dl] {part["name"]} seg {i} at {pos - start}/{stop - start}: {exc!r} (try {tries})')
                if tries >= SEGMENT_TRIES:
                    failure.append(f'Không tải được {part["name"]}: {exc}')
                    return
                time.sleep(0.5 if isinstance(exc, Stalled) else min(20, 2 * tries))
        with state_lock:
            done.add(i)
            save_state()

    def worker():
        while not failure:
            with queue_lock:
                if not queue:
                    return
                i = queue.pop(0)
            fetch(i)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(WORKERS, len(queue)))]
    for thread in threads:
        thread.start()
    while any(thread.is_alive() for thread in threads):
        STATUS.set(phase='downloading', part=index + 1, part_count=count,
                   done_bytes=progress.done, speed=progress.speed(),
                   connections=sum(t.is_alive() for t in threads))
        time.sleep(0.4)
    if failure:
        raise RuntimeError(failure[0] + ' — bấm Thử lại, app sẽ tải tiếp.')
    STATUS.set(phase='verifying', part=index + 1, part_count=count)
    if sha256_file(tmp).hexdigest() != expected:
        tmp.unlink(missing_ok=True); state_file.unlink(missing_ok=True)
        raise RuntimeError(f'File {part["name"]} bị lỗi khi tải (sai mã kiểm tra). Bấm Thử lại.')
    os.replace(tmp, final)
    state_file.unlink(missing_ok=True)
    print(f'[dl] {part["name"]} ok ({notes["retries"]} reconnects)')
    return final


def extract_part(path: Path, part, index, count):
    done_marker = WWW / '.parts' / (part['name'] + '.done')
    with zipfile.ZipFile(path) as archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        total = len(infos)
        for number, info in enumerate(infos, 1):
            archive.extract(info, WWW)
            if number % 200 == 0 or number == total:
                STATUS.set(phase='extracting', part=index + 1, part_count=count,
                           files_done=number, files_total=total)
    done_marker.parent.mkdir(parents=True, exist_ok=True)
    done_marker.write_text('ok', encoding='utf-8')
    path.unlink(missing_ok=True)


def install_resources(manifest):
    parts = manifest['parts']
    total = sum(int(p['size']) for p in parts)
    old = read_text(WWW / '.bb_pack_version')
    if old and old != manifest['version']:
        print(f'[ios] resource version {old} -> {manifest["version"]}, removing old www')
        shutil.rmtree(WWW, ignore_errors=True)
        shutil.rmtree(DL, ignore_errors=True)
    WWW.mkdir(parents=True, exist_ok=True)
    DL.mkdir(parents=True, exist_ok=True)
    todo = [p for p in parts if not (WWW / '.parts' / (p['name'] + '.done')).exists()]
    def downloaded(p):
        if (DL / p['name']).exists():
            return (DL / p['name']).stat().st_size
        tmp = DL / (p['name'] + '.part')
        if not tmp.exists():
            return 0
        state = _state_load(DL / (p['name'] + '.state'))
        if state is None:
            return tmp.stat().st_size  # old single-connection prefix
        return min(int(p['size']), len(state) * SEGMENT)
    have_dl = sum(downloaded(p) for p in todo)
    need = sum(int(p['unpacked']) for p in todo) + max([int(p['size']) for p in todo] or [0]) - have_dl
    STATUS.set(phase='need_download', total_bytes=total, need_bytes=max(0, need),
               free_bytes=free_bytes(HOME), parts=len(parts),
               remaining_bytes=sum(int(p['size']) for p in todo),
               resumed=bool(have_dl or len(todo) < len(parts)))
    if todo:
        if not STATUS.start_event.is_set():
            print('[ios] waiting for the player to start the download')
        STATUS.start_event.wait()
        ctx = ssl_context()
        done_before = sum(int(p['size']) for p in parts if p not in todo)
        progress = Progress(total, done_before)
        for index, part in enumerate(parts):
            if part not in todo:
                continue
            path = download_part(part, index, len(parts), progress, ctx)
            extract_part(path, part, index, len(parts))
    write_atomic(WWW / '.bb_pack_version', manifest['version'])
    shutil.rmtree(DL, ignore_errors=True)
    print('[ios] resources installed')


# ---------------------------------------------------------------- patches
def apply_patches():
    """Small, idempotent hooks for the touch controls. Every anchor is checked."""
    patches = [
        ('html5/battle_view.js',
         "      onMessage: text => this.message(text)});\n",
         "      onMessage: text => this.message(text)});\n    globalThis.__bbBattleView = this; /* bb-ios */\n"),
    ]
    for rel, anchor, replacement in patches:
        path = WWW / rel
        try:
            text = path.read_text(encoding='utf-8')
        except OSError as exc:
            print(f'[patch] skip {rel}: {exc}')
            continue
        if replacement in text:
            continue
        if text.count(anchor) != 1:
            print(f'[patch] anchor not found in {rel}; touch hook disabled')
            continue
        path.write_text(text.replace(anchor, replacement), encoding='utf-8')
        print(f'[patch] applied {rel}')


# ---------------------------------------------------------------- http helpers
SETUP_PAGE = APP_DIR / 'setup.html'


def admin_key():
    return read_text(HOME / 'data' / 'admin_buff.key')


def log_tail(limit=60000):
    try:
        data = (LOGS / 'bangbang.log').read_bytes()[-limit:]
        return data.decode('utf-8', 'replace')
    except OSError:
        return ''


def handle_ios(handler, phase_override=None):
    """Shared /__ios/* routes for the setup server and the game server."""
    path = urlparse(handler.path).path
    def send(code, body, ctype='application/json; charset=utf-8'):
        if isinstance(body, str):
            body = body.encode('utf-8')
        handler.send_response(code)
        handler.send_header('Content-Type', ctype)
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        if handler.command != 'HEAD':
            handler.wfile.write(body)
    if path in ('/__ios', '/__ios/'):
        if phase_override == 'ready':
            handler.send_response(302)
            handler.send_header('Location', '/html5/')
            handler.send_header('Content-Length', '0')
            handler.end_headers()
            return True
        return send(200, SETUP_PAGE.read_bytes(), 'text/html; charset=utf-8') or True
    if path == '/__ios/ping':
        return send(200, '{"ok":true}') or True
    if path == '/__ios/status':
        data = STATUS.get()
        if phase_override:
            data = {'phase': phase_override}
        return send(200, json.dumps(data, ensure_ascii=False)) or True
    if path == '/__ios/start' and handler.command == 'POST':
        STATUS.start_event.set()
        return send(200, '{"ok":true}') or True
    if path == '/__ios/adminkey':
        return send(200, json.dumps({'key': admin_key()})) or True
    if path == '/__ios/log':
        return send(200, log_tail(), 'text/plain; charset=utf-8') or True
    return False


class SetupHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if handle_ios(self):
            return
        self.send_response(302)
        self.send_header('Location', '/__ios/')
        self.send_header('Content-Length', '0')
        self.end_headers()

    do_HEAD = do_GET

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        if length:
            self.rfile.read(length)
        if not handle_ios(self):
            self.send_error(404)


class SetupServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def pick_port(start):
    for port in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(('127.0.0.1', port))
            except OSError:
                continue
            return port
    raise RuntimeError('Không tìm được cổng trống trên máy.')


def publish_url(port):
    write_atomic(STATE / 'url.txt', f'http://127.0.0.1:{port}')


# ---------------------------------------------------------------- game server
def run_game(port, native_port):
    os.chdir(HOME)
    sys.path.insert(0, str(HOME / 'server'))
    os.environ['BB_DATABASE'] = str(HOME / 'data' / 'bangbang.sqlite3')
    os.environ['BB_ACCELERATION'] = 'python'
    os.environ['BB_LAUNCH_ID'] = uuid.uuid4().hex
    import app  # noqa: E402  (server/app.py of the original game)

    base = app.Handler

    class IOSHandler(base):
        def do_GET(self):
            if self.path.startswith('/__ios'):
                if handle_ios(self, phase_override='ready'):
                    return
            return base.do_GET(self)

        def do_POST(self):
            if self.path.startswith('/__ios'):
                if handle_ios(self, phase_override='ready'):
                    return
            return base.do_POST(self)

    app.Handler = IOSHandler
    STATUS.set(phase='ready')
    sys.argv = [str(HOME / 'server' / 'app.py'), '--bind', '127.0.0.1', '--port', str(port),
                '--html5-local', '--native-port', str(native_port), '--enable-admin-buff',
                '--admin-key-file', str(HOME / 'data' / 'admin_buff.key'), '--log-level', 'WARNING']
    print(f'[ios] starting game server on 127.0.0.1:{port} (native {native_port})')
    app.main()
    print('[ios] game server stopped')


def main():
    setup_logging()
    for folder in (HOME, STATE, DOCS):
        folder.mkdir(parents=True, exist_ok=True)
    (STATE / 'url.txt').unlink(missing_ok=True)
    port = pick_port(FIRST_PORT)
    setup = None
    try:
        sync_core()
        manifest = load_manifest()
        if not www_ready(manifest):
            setup = SetupServer(('127.0.0.1', port), SetupHandler)
            threading.Thread(target=setup.serve_forever, daemon=True).start()
            publish_url(port)
            while True:
                try:
                    install_resources(manifest)
                    break
                except Exception as exc:
                    traceback.print_exc()
                    STATUS.start_event.clear()
                    STATUS.set(phase='error', message=str(exc))
                    STATUS.start_event.wait()  # "Thử lại" button
        apply_patches()
        STATUS.set(phase='starting')
        native_port = pick_port(49119)
        if setup is not None:
            time.sleep(1.5)  # let the setup page see 'starting'
            setup.shutdown(); setup.server_close()
        publish_url(port)
        run_game(port, native_port)
    except BaseException as exc:
        traceback.print_exc()
        STATUS.set(phase='error', message=f'{type(exc).__name__}: {exc}')
        write_atomic(STATE / 'error.txt', f'{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}')
        raise


if __name__ == '__main__':
    main()
