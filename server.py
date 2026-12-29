"""Loopback-only experiment host. No persistence or outgoing connections."""
import argparse
import base64
from binascii import Error as Base64Error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
from pathlib import Path
import secrets
import threading
import time
import traceback
import webbrowser

import numpy as np

from mesh import Simulation

WEB = Path(__file__).parent / 'web'
SITE = WEB.with_name('site').resolve()

TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css'}
MAX_POST = 5 * 1024 * 1024
MAX_DIM = 1024


def integer(body, key, low, high):
    """Validate an integer without coercing booleans or floats."""
    value = body.get(key)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{key} 应为 {low} 至 {high} 的整数')
    return value


def number(body, key, low, high):
    """Reject invalid or non-finite numeric fields."""
    value = body.get(key)
    if type(value) not in (float, int) or not low <= value <= high or not math.isfinite(value):
        raise ValueError(f'{key} 超出范围')
    return value


def decode_image(body, limit):
    """Decode the same RGB samples the browser uses for display."""
    w = integer(body, 'width', 2, limit)
    h = integer(body, 'height', 2, limit)
    if not isinstance(body.get('rgb'), str):
        raise ValueError('缺少图像数据')
    try:
        data = base64.b64decode(body['rgb'], validate=True)
    except (Base64Error, ValueError):
        raise ValueError('RGB 数据格式错误') from None
    if len(data) != w*h*3:
        raise ValueError('RGB 数据长度与尺寸不符')
    return np.frombuffer(data, np.uint8).reshape(h, w, 3)


def create_simulation(body):
    """Build a single fixed-topology simulation."""
    n = integer(body, 'count', 2, 1000)
    seed = integer(body, 'seed', 0, 2**32 - 1)
    opt = body.get('optimizer')
    if opt not in ('adam', 'sgd'):
        raise ValueError('优化器仅支持 Adam 或 SGD')
    lr = number(body, 'lr', 1e-10, 100 if opt == 'adam' else 1e9)
    image = decode_image(body, MAX_DIM) / 255.
    return Simulation(image, n, seed, opt, lr, strategy=body.get('strategy', 'group'))


def pack(frame, compact):
    """Group all float64 fields to keep live playback lossless and fast."""
    if not compact:
        return frame
    keys = ('points', 'colors', 'gradient', 'delta')
    data = b''.join(np.asarray(frame[k], dtype='<f8').tobytes() for k in keys)
    result = {k: frame[k] for k in ('event', 'pins', 'loss', 'iteration')}
    result['data'] = base64.b64encode(data).decode('ascii')
    return result


class LabServer(ThreadingHTTPServer):
    """Own independent browser sessions with bounded idle resource use."""
    daemon_threads = True

    def __init__(self, port=0, sample=None, featured=None):
        super().__init__(('127.0.0.1', port), Handler)
        self.host = f'127.0.0.1:{self.server_port}'
        self.sample = sample
        self.featured = featured or {}
        self.sessions = {}
        self.lock = threading.Lock()

    def dispatch(self, path, body):
        """Apply commands serially so frame order matches the simulation."""
        if not isinstance(body, dict):
            raise ValueError('需要 JSON 对象')
        compact = body.get('compact') is True
        with self.lock:
            sid = body.get('id', '')
            if not isinstance(sid, str):
                raise ValueError('无效会话')
            if path == '/api/close':
                self.sessions.pop(sid, None)
                return {}
            if path in ('/api/fit/start', '/api/start', '/api/topology/start', '/api/allocation/start', '/api/growth/start',
                        '/api/repair/start', '/api/reduce/start'):
                if len(self.sessions) >= 8:
                    stale = [k for k, (_, t) in self.sessions.items() if time.monotonic()-t > 3600]
                    for k in stale:
                        del self.sessions[k]
                if len(self.sessions) >= 8:
                    raise ValueError('活动实验过多，请先关闭其他实验页面')
                sid = secrets.token_urlsafe(18)
                if path == '/api/fit/start':
                    from polyfit import Session
                    image = decode_image(body, 512)
                    session = Session(image, integer(body, 'count', 2, 500), body.get('method'),
                                      body.get('start'), integer(body, 'steps', 2, 1000),
                                      integer(body, 'seed', 0, 2**32-1), number(body, 'lr', 1e-10, 100),
                                      body.get('t1'), body.get('merge'))
                    self.sessions[sid] = (session, time.monotonic())
                    return dict(id=sid, frame=session.frame())
                if path != '/api/start':
                    from topology_view import first_frame
                    if path == '/api/reduce/start':
                        from reduce_trials import make_case
                        from reduce_view import first_frame
                    elif path == '/api/repair/start':
                        from repair_trials import make_case
                        from repair_view import first_frame
                    elif path == '/api/growth/start':
                        from growth_trials import make_case
                        from growth_view import first_frame
                    elif path == '/api/allocation/start':
                        from allocation_trials import make_case
                    else:
                        from topology_trials import make_case
                    kind = body.get('kind')
                    image = decode_image(body, 512) if kind in ('portrait', 'custom') else None
                    seed = integer(body, 'seed', 0, 2**32-1)
                    if path == '/api/reduce/start':
                        case = make_case(kind, seed, image)
                    else:
                        growing = path in ('/api/growth/start', '/api/repair/start')
                        setting = integer(body, 'start', 1, 8) if growing else integer(body, 'steps', 1, 500)
                        case = make_case(kind, integer(body, 'count', 4, 500), seed, setting, image)
                    case.kind = kind
                    case.advance_route = path.removesuffix('start')+'advance'
                    self.sessions[sid] = (case, time.monotonic())
                    return dict(id=sid, **first_frame(case))
                sim = create_simulation(body)
                self.sessions[sid] = (sim, time.monotonic())
                return dict(id=sid, faces=sim.faces, frame=pack(sim.frame(), compact))
            if sid not in self.sessions:
                raise ValueError('实验会话已失效，请保存记录后重新初始化')
            sim, _ = self.sessions[sid]
            self.sessions[sid] = (sim, time.monotonic())
            from polyfit import Session
            if isinstance(sim, Session):
                if path != '/api/fit/advance':
                    raise ValueError('Expected fit/advance')
                n = integer(body, 'steps', 1, 6)
                if sim.sim.iteration+n > sim.steps:
                    raise ValueError('Too many steps')
                return dict(frames=[sim.advance() for _ in range(n)])
            if not isinstance(sim, Simulation):
                from topology_view import frame
                if path != sim.advance_route:
                    raise ValueError('该会话不支持此推进方式')
                if path in ('/api/growth/advance', '/api/repair/advance'):
                    from growth_view import frame
                if path == '/api/reduce/advance':
                    from reduce_view import frame
                steps = integer(body, 'steps', 1, 4)
                if sim.iteration+steps > sim.steps:
                    raise ValueError('已达到设置的总步数')
                try:
                    frames = []
                    for _ in range(steps):
                        states = sim.advance()
                        if path == '/api/growth/advance' and sim.iteration <= 120:
                            states = states[:2]
                        if path == '/api/repair/advance' and sim.iteration <= 120:
                            states = states[::2]
                        frames.append(frame(states))
                    return dict(frames=frames)
                except Exception:
                    del self.sessions[sid]
                    raise
            if path != '/api/action':
                raise ValueError('此操作不适用于单实验')
            action = body.get('action')
            if action == 'step':
                steps = integer(body, 'steps', 1, 12)
                frames = [pack(sim.step(), compact) for _ in range(steps)]
            elif action in ('pin', 'move'):
                i = integer(body, 'index', 0, len(sim.frame()['points'])-1)
                if action == 'pin':
                    f = sim.pin(i)
                else:
                    f = sim.move(i, number(body, 'x', 0, MAX_DIM), number(body, 'y', 0, MAX_DIM))
                frames = [pack(f, compact)]
            else:
                raise ValueError('未知操作')
            return dict(frames=frames)


def to_json(value):
    """Convert numeric arrays and scalar metadata to JSON."""
    if isinstance(value, (np.ndarray, np.generic)):
        return value.tolist()
    raise TypeError(type(value).__name__)


class Handler(BaseHTTPRequestHandler):
    """Serve only lab pages, their local assets and loopback RPC endpoints."""
    def log_message(self, *args):
        pass

    def send_bytes(self, data, mime, status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionError, OSError):
            pass

    def send_json(self, data, status=200):
        encoded = json.dumps(data, default=to_json, allow_nan=False, separators=(',', ':')).encode()
        self.send_bytes(encoded, 'application/json', status)

    def do_GET(self):
        if self.headers.get('Host') != self.server.host:
            return self.send_json({'error': '仅限本机'}, 403)
        path = self.path.split('?', 1)[0]
        if path == '/api/sample' and self.server.sample:
            return self.send_bytes(self.server.sample.read_bytes(), 'image/jpeg')
        if path.startswith('/site/'):
            relative = path[6:] or 'index.html'
            if any(part in ('', '.', '..') for part in relative.split('/')) or any(c in relative for c in ('\\', ':', '%')):
                return self.send_json({'error':'Missing asset'}, 404)
            if relative in self.server.featured:
                entry = self.server.featured[relative]
                if isinstance(entry, bytes):
                    return self.send_bytes(entry, 'application/json')
                mime = 'image/png' if entry.suffix == '.png' else 'application/octet-stream'
                return self.send_bytes(entry.read_bytes(), mime)
            asset = (SITE / relative).resolve()
            if not asset.is_relative_to(SITE) or not asset.is_file() or asset.suffix not in {
                '.js', '.css', '.html', '.json', '.png', '.svg', '.csv', '.pf', '.md', '.woff2', '.webp'}:
                return self.send_json({'error':'Missing asset'}, 404)
            mime = TYPES.get(asset.suffix) or mimetypes.guess_type(asset.name)[0] or 'application/octet-stream'
            return self.send_bytes(asset.read_bytes(), mime)
        name = 'index.html' if path == '/' else path[1:]
        allowed = ('studio.html', 'studio.css', 'studio.js', 'library.js', 'standalone.html', 'index.html', 'lab.css', 'app.js', 'views.js', 'record.js',
                   'pair.html', 'pair.js', 'pair.css', 'topology.html', 'topology.js', 'topology.css',
                   'allocation.html', 'allocation.js', 'allocation.css',
                   'growth.html', 'growth.js', 'growth.css', 'inspect.js',
                   'repair.html', 'repair.js', 'repair.css', 'lineage.js',
                   'reduce.html', 'reduce.css', 'reduce.js', 'merge.js')
        if name not in allowed or not (WEB / name).is_file():
            return self.send_json({'error': '没有该资源'}, 404)
        file = WEB / name
        body = file.read_bytes()
        if file.suffix == '.html' and name not in ('studio.html','standalone.html'):
            header = ('<div id="labNav" style="background:#22231e;color:white;text-align:center;'
                      'padding:7px;font:13px system-ui"><a href="/studio.html" style="color:white;'
                      'text-decoration:none">&larr; poly-fit lab</a> &nbsp; / &nbsp; '
                      '<a style="color:white" href="/site/?local=1">Gallery</a></div>'
                      '<script type="module" src="library.js"></script>').encode()
            at = body.index(b'>', body.index(b'<body')) + 1
            body = body[:at]+header+body[at:]
        self.send_bytes(body, TYPES[file.suffix]+'; charset=utf-8')

    def do_POST(self):
        host = self.server.host
        origin = self.headers.get('Origin')
        if self.headers.get('Host') != host or origin not in (None, 'http://'+host):
            return self.send_json({'error': '只接受本机同源请求'}, 403)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if self.headers.get_content_type() != 'application/json' or not 0 < size <= MAX_POST:
                raise ValueError('请求过大或格式不正确')
            result = self.server.dispatch(self.path, json.loads(self.rfile.read(size)))
            self.send_json(result)
        except (ValueError, OverflowError) as exc:
            self.send_json({'error': str(exc)}, 400)
        except RuntimeError as exc:
            traceback.print_exc()
            self.send_json({'error': str(exc).splitlines()[0]}, 500)
        except Exception:
            traceback.print_exc()
            self.send_json({'error': '计算失败，请检查启动窗口的详细信息'}, 500)


def main():
    """Run on a free local port and optionally open the default browser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preview', action='store_true', help='Open the public showcase with local tools')
    parser.add_argument('--studio', action='store_true', help='Open the unified fit lab')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--sample', type=Path, help='Local JPEG test portrait')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--pair', action='store_true', help='Open the synchronized comparison')
    parser.add_argument('--topology', action='store_true', help='Open the four-way topology experiment')
    parser.add_argument('--allocation', action='store_true', help='Open the merge and split experiment')
    parser.add_argument('--growth', action='store_true', help='Open progressive growth comparison')
    parser.add_argument('--repair', action='store_true', help='Open correction timing experiment')
    parser.add_argument('--reduce', action='store_true', help='Open six-way progressive merge experiment')
    args = parser.parse_args()
    sample = args.sample if args.sample and args.sample.is_file() else None
    from featured import preview_assets
    extras = preview_assets() if args.preview or args.studio else None
    with LabServer(args.port, sample, extras) as server:
        page = 'topology.html' if args.topology else ('pair.html' if args.pair else '')
        if args.allocation:
            page = 'allocation.html'
        if args.growth:
            page = 'growth.html'
        if args.repair:
            page = 'repair.html'
        if args.reduce:
            page = 'reduce.html'
        if args.preview:
            page = 'site/?local=1'
        elif args.studio:
            page = 'studio.html'
        url = f'http://{server.host}/' + page + ('?portrait' if sample else '')
        print(f'poly-fit  {url}   [Ctrl+C to stop]', flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
