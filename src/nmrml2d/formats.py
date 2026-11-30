"""Source formats: detect what a path holds and parse it with the matching reader.

    bruker   a TopSpin experiment folder (acqus)
    varian   an Agilent/Varian VnmrJ .fid folder (procpar)
    jcampdx  a JCAMP-DX NMR file (.jdx, .dx, .jcamp) or a folder holding one

All readers produce the same intermediate structure (source, files, dataset, integrity), which
the nmrML writer reads through nmrml/vendors.py.
"""
import os

JCAMP_EXT = ('.jdx', '.dx', '.jcamp')


class UnknownFormat(ValueError):
    pass


def _jcamp_files(folder):
    try:
        return sorted(f for f in os.listdir(folder) if f.lower().endswith(JCAMP_EXT) and not f.startswith('.'))
    except OSError:
        return []


def detect(path):
    """'bruker', 'varian', 'jcampdx' or None for a dataset path: a folder with acqus or procpar, a
    JCAMP-DX file, or a folder holding exactly one JCAMP-DX file."""
    if os.path.isfile(path):
        return 'jcampdx' if path.lower().endswith(JCAMP_EXT) else None
    if not os.path.isdir(path):
        return None
    if os.path.isfile(os.path.join(path, 'acqus')):
        return 'bruker'
    if os.path.isfile(os.path.join(path, 'procpar')):
        return 'varian'
    if len(_jcamp_files(path)) == 1:
        return 'jcampdx'
    return None


def reader(fmt):
    if fmt == 'bruker':
        from .bruker import reader as r
    elif fmt == 'varian':
        from .varian import reader as r
    elif fmt == 'jcampdx':
        from .jcampdx_nmr import reader as r
    else:
        raise UnknownFormat(f'unknown format {fmt!r}')
    return r


def parse_dataset(path, **options):
    fmt = detect(path)
    if fmt is None:
        raise UnknownFormat(f'{path}: not a recognised NMR dataset (no acqus, procpar or JCAMP-DX file)')
    return reader(fmt).parse_dataset(path, **options)


def find_experiments(root, max_depth=3):
    """Dataset paths at or below root: Bruker and Varian folders, folders holding one JCAMP-DX
    file, and the individual files of folders holding several."""
    root = os.path.abspath(root)
    if detect(root):
        return [root]
    out = []
    base = root.rstrip(os.sep).count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
        dirnames.sort()
        if dirpath.count(os.sep) - base >= max_depth:
            dirnames[:] = []
        if 'acqus' in filenames or 'procpar' in filenames:
            out.append(dirpath)
            dirnames[:] = [d for d in dirnames if d != 'pdata']
            continue
        jdx = [f for f in sorted(filenames) if f.lower().endswith(JCAMP_EXT) and not f.startswith('.')]
        if len(jdx) == 1:
            out.append(dirpath)
        else:
            out.extend(os.path.join(dirpath, f) for f in jdx)
    return out
