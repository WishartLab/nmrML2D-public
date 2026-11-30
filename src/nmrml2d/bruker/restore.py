"""Get file bytes back out of a JSON intermediate, and rebuild the experiment folder."""
import base64
import hashlib
import os
import zlib


class RestoreError(Exception):
    pass


def file_bytes(entry, base_dir=None):
    """Original bytes of one file entry of the intermediate (verified against its SHA-256)."""
    c = entry.get('content') or {}
    enc = c.get('encoding')
    if enc == 'text':
        data = c['text'].encode(c.get('charset') or 'utf-8')
    elif enc == 'base64':
        data = base64.b64decode(c['data'])
        if c.get('compression') == 'zlib':
            data = zlib.decompress(data)
        elif c.get('compression') not in (None, ''):
            raise RestoreError(f'{entry["path"]}: unknown compression {c.get("compression")}')
    elif enc == 'external':
        href = c['href']
        p = href if os.path.isabs(href) or base_dir is None else os.path.join(base_dir, href)
        with open(p, 'rb') as f:
            data = f.read()
    elif enc == 'omitted':
        raise RestoreError(f'{entry["path"]}: content was omitted when the intermediate was written (binary_mode="none")')
    else:
        raise RestoreError(f'{entry["path"]}: unknown content encoding {enc!r}')
    if hashlib.sha256(data).hexdigest() != entry['sha256']:
        raise RestoreError(f'{entry["path"]}: SHA-256 mismatch after decoding')
    return data


def get_file(doc, rel_path, base_dir=None):
    for e in doc['files']:
        if e['path'] == rel_path:
            return file_bytes(e, base_dir)
    raise KeyError(rel_path)


def restore_dataset(doc, out_dir, base_dir=None, overwrite=False):
    """Write every file of the intermediate under out_dir; returns the list of paths written.
    Each file is checked against its SHA-256 before it is written."""
    if os.path.exists(out_dir) and os.listdir(out_dir) and not overwrite:
        raise RestoreError(f'{out_dir} exists and is not empty')
    written = []
    root = os.path.abspath(out_dir)
    for e in doc['files']:
        target = os.path.abspath(os.path.join(root, e['path']))
        if not target.startswith(root + os.sep):
            raise RestoreError(f'refusing to write outside {out_dir}: {e["path"]}')
        data = file_bytes(e, base_dir)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, 'wb') as f:
            f.write(data)
        written.append(e['path'])
    return written


def verify_folder(doc, folder):
    """Compare a folder with the intermediate's manifest: (missing, changed, extra) relative paths."""
    from .reader import list_files
    present, _ = list_files(folder)
    expected = {e['path']: e['sha256'] for e in doc['files']}
    missing = sorted(set(expected) - set(present))
    extra = sorted(set(present) - set(expected))
    changed = []
    for p in sorted(set(expected) & set(present)):
        with open(os.path.join(folder, p), 'rb') as f:
            if hashlib.sha256(f.read()).hexdigest() != expected[p]:
                changed.append(p)
    return missing, changed, extra
