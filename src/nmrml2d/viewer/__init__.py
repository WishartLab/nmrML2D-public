"""Local nmrML viewer.

``nmrml2d view [files or folders]`` serves one self-contained page (``nmrml-viewer.html``: no external
scripts, styles or fonts) together with the nmrML files found under the given paths, on 127.0.0.1 only,
and opens it in the default browser. The page decodes the binary arrays itself (base64, zlib,
little-endian numbers) and draws raw FIDs, 1D spectra and 2D contour plots, and lists the metadata,
the vendor parameters and the XML tree. Only the Python standard library is used.

The page also works without the server: open ``nmrml-viewer.html`` in a browser and drop a file on it.
"""
import json
import os
import shutil
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nmrml-viewer.html')
SUFFIXES = ('.nmrml', '.nmrml.xml')


def is_nmrml(name):
    return name.lower().endswith(SUFFIXES)


def list_files(roots):
    """Every nmrML file under the roots, as dicts with 'id' ('<root index>/<relative path>'), 'path' and 'rel'.

    'rel' is the path shown to the user: relative to its root, prefixed with the root's name when several
    roots are given."""
    out = []
    many = len(roots) > 1
    for k, root in enumerate(roots):
        label = os.path.basename(os.path.normpath(root))
        if os.path.isfile(root):
            name = os.path.basename(root)
            out.append({'id': f'{k}/{name}', 'path': root, 'rel': name})
            continue
        for d, dirs, files in os.walk(root):
            dirs[:] = sorted(x for x in dirs if not x.startswith('.'))
            for f in sorted(files):
                if is_nmrml(f):
                    p = os.path.join(d, f)
                    rel = os.path.relpath(p, root).replace(os.sep, '/')
                    out.append({'id': f'{k}/{rel}', 'path': p, 'rel': f'{label}/{rel}' if many else rel})
    return out


def resolve(roots, ident, listing=None):
    """The path of the listed nmrML file with this id, or None: only files that list_files() reports can be served.

    `listing` is a recent list_files() result to look in first; the roots are walked again when the id is not in it."""
    if listing:
        hit = next((f['path'] for f in listing if f['id'] == ident), None)
        if hit and os.path.isfile(hit):
            return hit
    return next((f['path'] for f in list_files(roots) if f['id'] == ident), None)


def make_handler(roots):
    state = {'files': list_files(roots)}

    class Handler(BaseHTTPRequestHandler):
        server_version = 'nmrml2d-viewer'

        def log_message(self, fmt, *args):      # keep the terminal quiet
            pass

        def do_GET(self):
            u = urlsplit(self.path)
            if u.path in ('/', '/index.html'):
                return self._send_file(PAGE, 'text/html; charset=utf-8')
            if u.path == '/api/files':
                state['files'] = list_files(roots)
                files = []
                for f in state['files']:
                    try:
                        size = os.path.getsize(f['path'])
                    except OSError:
                        continue
                    files.append({'id': f['id'], 'rel': f['rel'], 'size': size})
                return self._send_json({'files': files})
            if u.path == '/api/file':
                path = resolve(roots, parse_qs(u.query).get('id', [''])[0], state['files'])
                if path is None:
                    return self.send_error(404, 'no such nmrML file')
                return self._send_file(path, 'application/xml; charset=utf-8')
            self.send_error(404)

        def _send_json(self, obj):
            body = json.dumps(obj).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path, ctype):
            try:
                f = open(path, 'rb')
            except OSError:
                return self.send_error(404)
            with f:
                self.send_response(200)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(os.fstat(f.fileno()).st_size))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                try:
                    shutil.copyfileobj(f, self.wfile, 1 << 20)
                except (BrokenPipeError, ConnectionResetError):
                    pass                                 # the browser moved on to another file

    return Handler


def make_server(paths, port=0):
    """(server, url, files) for the given files/folders, listening on 127.0.0.1."""
    roots = [os.path.abspath(p) for p in paths]
    files = list_files(roots)
    server = ThreadingHTTPServer(('127.0.0.1', port), make_handler(roots))
    server.daemon_threads = True
    url = f'http://127.0.0.1:{server.server_address[1]}/'
    if len(files) == 1:
        url += '#file=' + quote(files[0]['id'], safe='')
    return server, url, files


def serve(paths, port=0, open_browser=True):
    missing = [p for p in paths if not os.path.exists(p)]
    if missing:
        print(f'error: not found: {", ".join(missing)}', file=sys.stderr)
        return 2
    server, url, files = make_server(paths, port)
    print(f'nmrML viewer at {url}  ({len(files)} nmrML file{"" if len(files) == 1 else "s"}; Ctrl-C to stop)')
    if not files:
        print('  no .nmrML files found under the given paths; you can still drop a file on the page')
    if open_browser:
        threading.Timer(0.3, webbrowser.open, (url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    return 0
