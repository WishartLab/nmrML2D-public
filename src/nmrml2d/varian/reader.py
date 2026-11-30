"""Agilent/Varian VnmrJ (.fid folder) -> lossless JSON intermediate.

Same design rules and document layout as the Bruker reader (nmrml2d.bruker.reader):

1. Nothing is lost: every file is stored byte-exactly (text when it re-encodes to the same
   bytes, otherwise base64 / external), with SHA-256, SHA-1 and MD5. restore_dataset /
   verify_folder from nmrml2d.bruker.restore rebuild and check the folder.
2. Everything parseable is parsed: procpar into typed parameters (all attributes, values,
   allowed values, line numbers), the fid into a layout descriptor with block-header summary and
   statistics, log into events, text into the title, sampling.sch into the schedule.
3. Interpretation is kept apart: the vendor-neutral 'dataset' block (model.py) records the source
   of every derived value.
4. Integrity is checked: file size against the fid header, header against procpar, block
   headers (data flag, scan counts), acquisition status, log, referencing, sampling schedule.

Private values (operator, e-mail, paths, sample names, host name, free text) are not removed;
they are listed in source['private_fields'] with file, parameter and line numbers so that a scrub
step can blank them.
"""
import datetime
import hashlib
import os
import re
import traceback

import numpy as np

from ..bruker.reader import DatasetError, _decode_text, _generator_info, _store_binary
from . import fid as vfid
from .model import build_dataset_model
from .procpar import parse_procpar
from .textformats import parse_log, parse_sampling_schedule, parse_text
from .vocab import BINARY_FORMATS, TEXT_FORMATS, classify_path

INTERMEDIATE_SCHEMA = 'nmrml2d-varian-intermediate'
INTERMEDIATE_VERSION = '0.1.0'
# Same exclusions as nmrml2d.bruker.reader.list_files, so that bruker.restore.verify_folder sees
# the same file set
JUNK_FILES = {'.DS_Store', 'Thumbs.db', 'desktop.ini'}

__all__ = ['parse_dataset', 'find_experiments', 'list_files', 'load_fid', 'load_component', 'DatasetError',
           'INTERMEDIATE_SCHEMA', 'INTERMEDIATE_VERSION']


def list_files(root):
    """Relative paths (POSIX separators) of every file under root, sorted; OS junk excluded."""
    files, excluded = [], []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, '/')
            if name in JUNK_FILES or name.startswith('._'):
                excluded.append(rel)
            else:
                files.append(rel)
    return sorted(files), sorted(excluded)


def find_experiments(root, max_depth=3):
    """Folders holding a procpar file: root itself, or folders up to max_depth levels below it
    (e.g. a deposit unpacked as <id>/<name>.fid/procpar)."""
    root = os.path.abspath(root)
    if os.path.isfile(os.path.join(root, 'procpar')):
        return [root]
    out = []
    base = root.rstrip(os.sep).count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        if dirpath.count(os.sep) - base >= max_depth:
            dirnames[:] = []
        if 'procpar' in filenames and dirpath != root:
            out.append(dirpath)
            dirnames[:] = []          # do not descend into a data folder (datdir/procpar belongs to it)
    return sorted(out)


PARSERS = {
    'vnmrj_procpar': parse_procpar,
    'vnmrj_log': parse_log,
    'text': parse_text,
    'vnmrj_sampling_schedule': parse_sampling_schedule,
}


def _parse(fmt, text):
    parser = PARSERS.get(fmt)
    if parser is None:
        return None
    if text is None:
        return {'error': 'expected a text file but the bytes are not text'}
    try:
        return parser(text)
    except Exception as e:  # a parser failure must never lose the file
        return {'error': f'{type(e).__name__}: {e}'}


def parse_dataset(path, binary_mode='inline', compress=True, external_writer=None, context=None,
                  decode_binaries=True, on_error='raise'):
    """Parse one VnmrJ data folder (the folder holding procpar and fid) into a JSON-ready dict.

    Arguments as for nmrml2d.bruker.parse_dataset:
    binary_mode: 'inline' (base64, lossless), 'external' (external_writer(rel, bytes) -> href) or
                 'none' (hashes and descriptors only; not lossless, flagged as such).
    context:     optional dict about the sample / experiment (e.g. experiment_label).
    decode_binaries: decode the fid to compute statistics and find all-zero traces.
    on_error:    'raise' or 'record' (failures after the files were read are listed in doc['errors'],
                 source.complete is false, doc['dataset'] may be null; every readable file is kept).
    """
    if on_error not in ('raise', 'record'):
        raise ValueError("on_error must be 'raise' or 'record'")
    errors = []

    def attempt(stage, func, *args):
        if on_error == 'raise':
            return func(*args)
        try:
            return func(*args)
        except Exception as e:
            errors.append({'stage': stage, 'error': f'{type(e).__name__}: {e}', 'traceback': traceback.format_exc()})
            return None

    root = os.path.abspath(path)
    if not os.path.isfile(os.path.join(root, 'procpar')):
        hint = ''
        if os.path.isdir(root):
            nested = find_experiments(root)
            if nested:
                hint = '; procpar found in ' + ', '.join(os.path.relpath(n, root) for n in nested[:5])
        raise DatasetError(f'{path}: not a VnmrJ data folder (no procpar file){hint}')
    rels, excluded = list_files(root)
    files, raw_bytes = [], {}
    for rel in rels:
        try:
            with open(os.path.join(root, rel), 'rb') as f:
                data = f.read()
        except OSError as e:
            if on_error == 'raise':
                raise
            errors.append({'stage': 'read', 'file': rel, 'error': f'{type(e).__name__}: {e}'})
            files.append({'path': rel, 'size': None, 'role': classify_path(rel)[0], 'format': None,
                          'content': {'encoding': 'omitted'}, 'error': str(e)})
            continue
        raw_bytes[rel] = data
        role, fmt = classify_path(rel)
        known_fmt = fmt
        entry = {'path': rel, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                 'sha1': hashlib.sha1(data).hexdigest(), 'md5': hashlib.md5(data).hexdigest(),
                 'role': role, 'format': fmt}
        text, charset = (None, None) if fmt in BINARY_FORMATS else _decode_text(data)
        if fmt is None:
            entry['format'] = fmt = 'text' if text is not None else 'binary'
        if text is not None:
            entry['content'] = {'encoding': 'text', 'charset': charset, 'text': text}
        else:
            entry['content'] = _store_binary(data, rel, binary_mode, compress, external_writer)
        parsed = _parse(fmt, text) if known_fmt in TEXT_FORMATS else None   # unclassified text: stored, not parsed
        if parsed is not None:
            entry['parsed'] = parsed
        files.append(entry)

    by_path = {f['path']: f for f in files}
    readable = [f for f in files if f.get('sha256')]
    integrity = {'checks': [], 'warnings': []}
    procpar = (by_path.get('procpar') or {}).get('parsed')
    if not isinstance(procpar, dict) or 'parameters' not in procpar:
        msg = f'procpar could not be parsed: {(procpar or {}).get("error")}'
        if on_error == 'raise':
            raise DatasetError(f'{path}: {msg}')
        errors.append({'stage': 'procpar', 'error': msg})
        procpar = None

    fid_desc = attempt('describe_binaries', _describe_binaries, by_path, procpar, raw_bytes, integrity, decode_binaries)
    log = (by_path.get('log') or {}).get('parsed')
    log = log if isinstance(log, dict) and 'events' in log else None
    attempt('acquisition_checks', _acquisition_checks, procpar, fid_desc, log, integrity)
    schedule = (by_path.get('sampling.sch') or {}).get('parsed')
    schedule = schedule if isinstance(schedule, dict) and 'schedule' in schedule else None
    processed = {p: f for p, f in by_path.items() if f['role'] == 'processed_data'}

    for f in files:
        p = f.get('parsed')
        if isinstance(p, dict):
            for w in p.get('warnings') or []:
                integrity['warnings'].append(f'{f["path"]}: {w}')
            if p.get('error'):
                integrity['warnings'].append(f'{f["path"]}: parser error: {p["error"]}')

    lossless = binary_mode in ('inline', 'external') and len(readable) == len(files)
    doc = {
        'schema': INTERMEDIATE_SCHEMA,
        'schema_version': INTERMEDIATE_VERSION,
        'generator': {**_generator_info(), 'module': __name__},
        'created': datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        'source': {
            'vendor': 'Agilent/Varian',
            'format': 'VnmrJ .fid folder',
            'folder_name': os.path.basename(root),
            'file_count': len(files),
            'total_bytes': sum(f['size'] or 0 for f in files),
            'excluded_files': excluded,
            'manifest_sha256': hashlib.sha256('\n'.join(f'{f["sha256"]}  {f["path"]}' for f in readable).encode()).hexdigest(),
            'lossless': lossless,
            'binary_mode': binary_mode,
        },
        'context': context or {},
    }
    if procpar is not None:
        doc['dataset'] = attempt('dataset_model', build_dataset_model, by_path, procpar, fid_desc, log, schedule,
                                 processed, context or {}, integrity)
    else:
        doc['dataset'] = None
    pf = attempt('private_fields', private_fields, by_path, procpar)
    doc['source']['private_fields'] = pf if pf is not None else []
    doc['integrity'] = integrity
    if on_error == 'record':
        doc['source']['complete'] = not errors
        doc['errors'] = errors
    doc['files'] = files
    return doc


# ---------------------------------------------------------------------------
# Binary files
# ---------------------------------------------------------------------------

def _pnum(procpar, name):
    e = (procpar or {}).get('parameters', {}).get(name)
    if not e or not e['values']:
        return None
    v = e['values'][0]
    return v if isinstance(v, (int, float)) else None


def _describe_binaries(by_path, procpar, raw_bytes, integrity, decode):
    fid_desc = None
    for path, f in by_path.items():
        if f['format'] not in ('vnmrj_fid', 'vnmrj_data', 'vnmrj_phasefile') or path not in raw_bytes:
            continue
        data = raw_bytes[path]
        kind = 'fid' if f['format'] == 'vnmrj_fid' else 'spectrum'
        try:
            desc, findings = vfid.fid_descriptor(len(data), data[:vfid.FILE_HEADER_BYTES], kind=kind)
        except ValueError as e:
            integrity['checks'].append({'file': path, 'check': 'file starts with a VnmrJ file header', 'ok': False,
                                        'detail': str(e)})
            continue
        for x in findings:
            integrity['checks'].append({'file': path, **x})
        if not all(x['ok'] for x in findings if x['check'].startswith('file header is self-consistent')):
            integrity['warnings'].append(f'{path}: blocks not decoded because the file header is inconsistent')
            f['binary'] = desc
            continue
        heads = vfid.block_headers(data, desc, partial=True)
        desc['block_header_summary'] = vfid.summarize_block_headers(heads, nt=_pnum(procpar, 'nt') if kind == 'fid' else None)
        if kind == 'fid' and f['role'] == 'raw_data':
            f['role'] = 'raw_data_1d' if desc['rows'] == 1 else 'raw_data_nd'
        if decode:
            try:
                arr = vfid.decode_fid(data, desc, partial=True) if kind == 'fid' else vfid.decode_traces(data, desc, partial=True)
                stats = vfid.array_stats(arr)
                desc['statistics'] = stats
                if kind == 'fid':
                    _zero_trace_checks(path, desc, stats, heads, arr, integrity)
            except Exception as e:
                integrity['warnings'].append(f'{path}: could not decode ({e})')
        f['binary'] = desc
        if path in ('fid', 'acqfil/fid') and fid_desc is None:
            fid_desc = desc
    return fid_desc


def _zero_trace_checks(path, desc, stats, heads, arr, integrity):
    nodata = [k for k, h in enumerate(heads) if not h['status'] & 0x1]
    ntr = desc['traces_per_block']
    nodata_rows = {k * ntr + t for k in nodata for t in range(ntr)}
    zero = set(np.where(~arr.any(axis=1))[0].tolist()) if arr.ndim == 2 else set()
    if stats.get('all_zero_rows'):
        unflagged = sorted(zero - nodata_rows)
        integrity['checks'].append({
            'file': path, 'check': 'every acquired FID row holds data', 'ok': False,
            'detail': f'{stats["all_zero_rows"]} of {desc["rows"]} rows are all zeros (rows '
                      f'{", ".join(f"{a}-{b}" if a != b else str(a) for a, b in stats.get("all_zero_row_ranges", []))}); '
                      + (f'{len(zero & nodata_rows)} of them are in blocks whose header says "no data" '
                         '(acquisition stopped before them)' if nodata_rows else 'no block header flags them') +
                      (f'; {len(unflagged)} all-zero rows are in blocks flagged as holding data' if unflagged else '')})
    if nodata:
        stray = sorted(nodata_rows - zero)
        integrity['checks'].append({
            'file': path, 'check': 'blocks whose header has S_DATA = 0 hold only zeros', 'ok': not stray,
            'detail': f'{len(nodata)} block(s) without data (first: block {nodata[0]}); '
                      + (f'rows {stray[:10]} nevertheless hold non-zero values (max |value| '
                         f'{float(np.abs(arr[stray]).max()):.3g}): uninitialised file contents, not signal'
                         if stray else 'all zero')})


def _acquisition_checks(procpar, fid_desc, log, integrity):
    P = (procpar or {}).get('parameters', {})

    def v(name, i=0):
        e = P.get(name)
        return e['values'][i] if e and len(e['values']) > i else None

    if fid_desc:
        h = fid_desc['file_header']
        np_ = v('np')
        if np_ is not None:
            integrity['checks'].append({'file': 'fid', 'check': 'np in procpar = np in the fid header',
                                        'ok': np_ == h['np'], 'detail': f'procpar np {np_}; header np {h["np"]}'})
        arraydim = v('arraydim')
        if arraydim is not None:
            integrity['checks'].append({'file': 'fid', 'check': 'traces in the fid (nblocks x ntraces) = arraydim',
                                        'ok': fid_desc['rows'] == arraydim,
                                        'detail': f'{fid_desc["rows"]} traces; arraydim {arraydim}'})
        s = fid_desc.get('block_header_summary') or {}
        if s.get('count'):
            nd = s.get('blocks_without_data') or {}
            integrity['checks'].append({'file': 'fid', 'check': 'every block header has the data flag (S_DATA) set',
                                        'ok': not nd.get('count'),
                                        'detail': f'{nd.get("count", 0)} of {s["count"]} blocks without data'
                                                  + (f' (first: block {nd["first"]})' if nd.get('count') else '')})
            integrity['checks'].append({'file': 'fid', 'check': 'block header index = block number (blocks holding data)',
                                        'ok': bool(s.get('index_sequential')),
                                        'detail': 'sequential' if s.get('index_sequential') else
                                        f'index values {s.get("index")}'})
            short = s.get('blocks_with_ctcount_not_nt')
            if short:
                integrity['checks'].append({'file': 'fid', 'check': 'every FID holds nt scans (block header ctcount = nt)',
                                            'ok': short['count'] == 0,
                                            'detail': f'{short["count"]} of {s["count"]} blocks have ctcount != '
                                                      f'nt = {short["nt"]}'
                                                      + (f' (first: block {short["first"]}; ctcount values '
                                                         f'{s["ctcount"].get("distinct", s["ctcount"].get("all"))})'
                                                         if short['count'] else '')})
    nt, ct = v('nt'), v('ct')
    if nt is not None and ct is not None:
        integrity['checks'].append({'check': 'ct = nt (the last FID received all requested scans)', 'ok': ct == nt,
                                    'detail': f'ct {ct}; nt {nt}'})
    celem, arraydim = v('celem'), v('arraydim')
    if celem is not None and arraydim is not None:
        integrity['checks'].append({'check': 'celem = arraydim (all array elements / increments completed)',
                                    'ok': celem == arraydim, 'detail': f'celem {celem}; arraydim {arraydim}'})
    acq = [x for x in (v('acqstatus'), v('acqstatus', 1)) if x is not None]
    if acq:
        from .vocab import ACQSTATUS_DONE
        integrity['checks'].append({'check': 'acqstatus done code = 101 (experiment complete)', 'ok': acq[0] == 101,
                                    'detail': f'acqstatus {acq}: {ACQSTATUS_DONE.get(acq[0], "unknown code")}'
                                              + (f'; {acq[1]} blocks of bs scans completed'
                                                 if acq[0] == 12 and len(acq) > 1 else '')})
    if log:
        state = log.get('final_state')
        integrity['checks'].append({'file': 'log', 'check': 'acquisition log ends with "Acquisition complete"',
                                    'ok': state == 'completed', 'detail': f'final state: {state}'
                                    + (f'; last block completed: {log["block_size_completions"]["last"]["block"]}'
                                       if log.get('block_size_completions') else '')})
    tr, tc = v('time_run'), v('time_complete')
    if isinstance(tr, str) and isinstance(tc, str) and re.match(r'^\d{8}T\d{6}$', tr) and re.match(r'^\d{8}T\d{6}$', tc):
        if tc < tr:
            integrity['warnings'].append(f'procpar: time_complete {tc} precedes time_run {tr} (time_complete not updated '
                                         'at the end of the acquisition; the log gives the end time)')


# ---------------------------------------------------------------------------
# Private fields
# ---------------------------------------------------------------------------
PRIVATE_PARAMETERS = {
    'operator_': ('person', 'operator name'), 'operator': ('person', 'operator name'),
    'studyowner': ('person', 'study owner'), 'user': ('person', 'user name'), 'owner': ('person', 'owner'),
    'investigator': ('person', 'investigator'), 'emailaddr': ('email', 'e-mail address'),
    'samplename': ('sample', 'sample name'), 'sample': ('sample', 'sample description'),
    'notebook': ('sample', 'notebook reference'), 'page': ('sample', 'notebook page'),
    'barcode': ('sample', 'sample barcode'), 'studyid_': ('study', 'study identifier'),
    'text_string': ('free_text', 'free text'),
    'file': ('path', 'file path of the saved data'), 'filename': ('path', 'file name'),
    'exppath': ('path', 'experiment path'), 'archivedir': ('path', 'archive directory'),
    'adirtmplt': ('path', 'archive directory template'), 'adir2tmplt': ('path', 'archive directory template'),
    'sdirtmplt': ('path', 'save directory template'), 'svfdir': ('path', 'save directory'),
    'userdir': ('path', 'user directory'), 'autodir': ('path', 'automation directory'),
    'globalauto': ('path', 'automation directory'), 'nameprefix': ('path', 'file name prefix'),
    'systemname_': ('host', 'spectrometer host name (identifies the institution)'),
}
EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+(\.[\w-]+)+')
PATH_RE = re.compile(r'^\s*(~|/|[A-Za-z]:\\)\S*[/\\]\S*')
DATASET_FIELDS = {'operator_': ['/dataset/acquisition/operator'], 'operator': ['/dataset/acquisition/operator'],
                  'systemname_': ['/dataset/acquisition/instrument/name']}


def private_fields(by_path, procpar):
    """Values a scrub step should consider removing: [{file, parameter, lines, category, reason,
    dataset_fields}]. Values themselves are not repeated here."""
    out = []
    params = (procpar or {}).get('parameters', {})
    for name in (procpar or {}).get('order', []):
        e = params[name]
        if e['basictype']['code'] != 2:
            continue
        vals = [x for x in e['values'] if isinstance(x, str)]
        if not any(x.strip() for x in vals):
            continue
        cat = PRIVATE_PARAMETERS.get(name)
        if cat is None:
            if any(EMAIL_RE.search(x) for x in vals):
                cat = ('email', 'value contains an e-mail address')
            elif any(PATH_RE.match(x) for x in vals):
                cat = ('path', 'value is a file path (may contain a user name)')
        elif cat[0] != 'email' and any(EMAIL_RE.search(x) for x in vals):
            cat = (cat[0], cat[1] + '; contains an e-mail address')
        if cat:
            item = {'file': 'procpar', 'parameter': name, 'lines': e['lines'], 'category': cat[0], 'reason': cat[1]}
            if name in DATASET_FIELDS:
                item['dataset_fields'] = DATASET_FIELDS[name]
            out.append(item)
    t = by_path.get('text')
    if t and isinstance(t.get('parsed'), dict) and not t['parsed'].get('empty'):
        out.append({'file': 'text', 'category': 'free_text', 'reason': 'experiment title typed by the operator '
                    '(often holds sample codes, names or dates)', 'dataset_fields': ['/dataset/processing/0/title']})
    return out


# ---------------------------------------------------------------------------
# Arrays out of an intermediate (for the nmrML writer)
# ---------------------------------------------------------------------------

def _raw_entry(doc):
    name = (((doc.get('dataset') or {}).get('acquisition') or {}).get('raw_data') or {}).get('file')
    for e in doc['files']:
        if (name and e['path'] == name) or (not name and e.get('format') == 'vnmrj_fid' and e['path'] in ('fid', 'acqfil/fid')):
            return e
    raise KeyError('no fid file in the intermediate')


def load_fid(doc, base_dir=None, convention='native', partial=True):
    """Complex FID array from an intermediate: shape [np/2] for a single FID, [rows, np/2] otherwise
    (rows in acquisition order), i.e. the shapes nmrml2d.bruker.binary.decode_raw returns.

    convention: 'native' (values as stored) or 'bruker' (complex conjugate, so that a Fourier
    transform orders frequencies the same way as for Bruker fid/ser data; see raw_data.
    frequency_sign_convention). partial: blocks missing from a truncated file come back as zeros."""
    from ..bruker.restore import file_bytes
    e = _raw_entry(doc)
    desc = e.get('binary')
    data = file_bytes(e, base_dir)
    if desc is None:
        desc, _ = vfid.fid_descriptor(len(data), data[:vfid.FILE_HEADER_BYTES])
    a = vfid.decode_fid(data, desc, partial=partial).reshape(desc['shape_complex'])
    if convention == 'bruker':
        a = np.conj(a)
    elif convention != 'native':
        raise ValueError("convention must be 'native' or 'bruker'")
    return a


def load_component(doc, processing_entry, code, base_dir=None, allow_unverified=False):
    """Processed data array (float64) of a processing entry, or None if the entry has no file with
    that component code. VnmrJ processed files (datdir/data, phasefile) are returned in storage
    order, [traces, points]; their orientation (which end is the highest frequency, whether a 2D
    file is transposed) was not verified on reference data, so allow_unverified=True is required."""
    from ..bruker.restore import get_file
    entry = next((x for x in processing_entry.get('data', []) if x.get('component') == code), None)
    if entry is None:
        return None
    if not allow_unverified and not entry.get('orientation_verified'):
        raise ValueError(f'{entry["file"]}: orientation of VnmrJ processed data not verified; '
                         'pass allow_unverified=True to read it in storage order')
    f = next(x for x in doc['files'] if x['path'] == entry['file'])
    data = get_file(doc, entry['file'], base_dir)
    desc = f.get('binary') or vfid.fid_descriptor(len(data), data[:vfid.FILE_HEADER_BYTES], kind='spectrum')[0]
    a = vfid.decode_traces(data, desc)
    return a.reshape(desc['shape']) if 'shape' in desc else a
