"""The local viewer: file discovery, what the server will and will not serve, and the page itself."""
import json
import os
import re
import threading
import urllib.error
import urllib.request

import pytest

from nmrml2d import viewer


def _touch(path, text='<nmrML/>'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)
    return path


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / 'out'
    _touch(str(root / 'a' / 'one.nmrML'))
    _touch(str(root / 'b' / 'two.2D.nmrML'))
    _touch(str(root / 'b' / 'notes.txt'), 'not nmrML')
    _touch(str(root / '.hidden' / 'skip.nmrML'))
    _touch(str(tmp_path / 'secret.nmrML'), 'outside the root')
    return tmp_path, root


def test_list_files_finds_nmrml_only(tree):
    _, root = tree
    files = viewer.list_files([str(root)])
    assert [f['rel'] for f in files] == ['a/one.nmrML', 'b/two.2D.nmrML']
    assert all(f['id'].startswith('0/') for f in files)


def test_list_files_several_roots_and_single_file(tree):
    tmp, root = tree
    files = viewer.list_files([str(root), str(tmp / 'secret.nmrML')])
    assert [f['rel'] for f in files] == ['out/a/one.nmrML', 'out/b/two.2D.nmrML', 'secret.nmrML']
    assert files[-1]['id'] == '1/secret.nmrML'


def test_resolve_serves_listed_files_only(tree):
    tmp, root = tree
    roots = [str(root)]
    assert viewer.resolve(roots, '0/a/one.nmrML') == str(root / 'a' / 'one.nmrML')
    for bad in ('0/../secret.nmrML', '0/b/notes.txt', '0/.hidden/skip.nmrML', '1/a/one.nmrML', 'x/a/one.nmrML', '', '0/'):
        assert viewer.resolve(roots, bad) is None, bad


def test_resolve_follows_a_symlinked_file(tree, tmp_path):
    tmp, root = tree
    link = root / 'a' / 'linked.nmrML'
    os.symlink(str(tmp / 'secret.nmrML'), str(link))
    assert viewer.resolve([str(root)], '0/a/linked.nmrML') == str(link)


def test_server_endpoints(tree):
    _, root = tree
    server, url, files = viewer.make_server([str(root)], port=0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        page = urllib.request.urlopen(url).read().decode('utf-8')
        assert '<title>nmrML Viewer</title>' in page
        listing = json.loads(urllib.request.urlopen(url + 'api/files').read())
        assert [f['rel'] for f in listing['files']] == ['a/one.nmrML', 'b/two.2D.nmrML']
        body = urllib.request.urlopen(url + 'api/file?id=0/a/one.nmrML').read()
        assert body == b'<nmrML/>'
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(url + 'api/file?id=0/../secret.nmrML')
        assert e.value.code == 404
    finally:
        server.shutdown()
        server.server_close()


def test_single_file_url_preselects_it(tree):
    tmp, _ = tree
    server, url, files = viewer.make_server([str(tmp / 'secret.nmrML')], port=0)
    server.server_close()
    assert url.endswith('#file=0%2Fsecret.nmrML')


def test_page_is_self_contained():
    with open(viewer.PAGE, encoding='utf-8') as f:
        page = f.read()
    # no external scripts, styles, fonts or images: everything the page needs is inline
    assert not re.search(r'<script[^>]+src=', page)
    assert not re.search(r'<link[^>]+rel="stylesheet"', page)
    assert not re.search(r'(?:src|href)="(?:https?:)?//', page)
    assert '@import' not in page
