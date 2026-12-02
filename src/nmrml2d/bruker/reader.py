"""Bruker experiment folder -> lossless JSON intermediate.

Design rules (see spec/nmrML-2D-specification.md, section "JSON intermediate"):

1. Nothing is lost. Every file in the folder is stored byte-exactly: text files as
   text (with the charset that re-encodes to the identical bytes), everything else
   as base64 (zlib-compressed by default) or as an external file referenced by
   hash. `restore_dataset` rebuilds the folder and checks every SHA-256.
2. Everything that can be parsed is parsed: parameter files into typed values,
   shapes into numeric tables, audit trails into entries, binary data into layout
   descriptors (type, byte order, shape, padding, tiling, scaling) and statistics.
3. Interpretation is kept apart from data. The vendor-neutral `dataset` block
   (built by model.py) is derived from the parsed files and records where each value
   came from; the nmrML writer reads that block plus the binary payloads.
4. Integrity is checked, not assumed: file sizes against parameters, TopSpin audit
   trail MD5s against the binary files, and each audit file's own MD5.
"""
import base64
import datetime
import hashlib
import os
import platform
import traceback
import zlib

import numpy as np

from . import binary, jcampdx, textformats
from .model import build_dataset_model
from .vocab import classify_path

INTERMEDIATE_SCHEMA = 'nmrml2d-bruker-intermediate'
INTERMEDIATE_VERSION = '0.1.0'
JUNK_FILES = {'.DS_Store', 'Thumbs.db', 'desktop.ini'}

TEXT_FORMATS = {'jcamp_parameters', 'jcamp_shape', 'jcamp_audit', 'pulse_program', 'text', 'format_temp',
                'uxnmr_info', 'shimvalues', 'vtc_pid', 'gradient_calib', 'frequency_list', 'parm_txt',
                'portfolio', 'precom_output', 'xml'}
BINARY_FORMATS = {'bruker_raw_binary', 'bruker_processed_binary', 'png', 'pdf'}


class DatasetError(Exception):
    pass


def _generator_info():
    from .. import __version__
    return {'name': 'nmrml2d', 'version': __version__, 'module': __name__,
            'python': platform.python_version(), 'numpy': np.__version__}


def list_files(root):
    """Relative paths (POSIX separators) of every file under root, sorted; junk excluded."""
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


def _decode_text(data):
    """(text, charset) if data is text that re-encodes to the same bytes, else (None, None)."""
    if b'\x00' in data:
        return None, None
    for charset in ('utf-8', 'latin-1'):
        try:
            text = data.decode(charset)
        except UnicodeDecodeError:
            continue
        if text.encode(charset) != data:
            continue
        if charset == 'latin-1':
            printable = sum(1 for c in text if c.isprintable() or c in '\r\n\t')
            if text and printable / len(text) < 0.95:
                return None, None
        return text, charset
    return None, None


def _store_binary(data, rel, binary_mode, compress, external_writer):
    if binary_mode == 'external':
        if external_writer is None:
            raise ValueError('binary_mode="external" needs an external_writer')
        return {'encoding': 'external', 'href': external_writer(rel, data)}
    if binary_mode == 'none':
        return {'encoding': 'omitted'}
    if compress:
        packed = zlib.compress(data, 6)
        return {'encoding': 'base64', 'compression': 'zlib', 'compressed_size': len(packed),
                'data': base64.b64encode(packed).decode('ascii')}
    return {'encoding': 'base64', 'compression': None, 'data': base64.b64encode(data).decode('ascii')}


PARSERS = {
    'jcamp_parameters': lambda t, b: jcampdx.parse_parameter_file(t),
    'jcamp_shape': lambda t, b: jcampdx.parse_shape_file(t),
    'jcamp_audit': lambda t, b: jcampdx.parse_audit_trail(b),
    'pulse_program': lambda t, b: textformats.parse_pulse_program(t),
    'format_temp': lambda t, b: textformats.parse_format_temp(t),
    'uxnmr_info': lambda t, b: textformats.parse_uxnmr_info(t),
    'shimvalues': lambda t, b: textformats.parse_shimvalues(t),
    'vtc_pid': lambda t, b: textformats.parse_vtc_pid_settings(t),
    'gradient_calib': lambda t, b: textformats.parse_gradient_calib(t),
    'frequency_list': lambda t, b: textformats.parse_frequency_list(t),
    'parm_txt': lambda t, b: textformats.parse_parm_txt(t),
    'portfolio': lambda t, b: textformats.parse_portfolio(t),
    'precom_output': lambda t, b: textformats.parse_precom_output(t),
    'png': lambda t, b: textformats.parse_png(b),
    'pdf': lambda t, b: textformats.parse_pdf(b),
}


def _parse(fmt, rel, text, data):
    if rel.endswith('/title'):
        return textformats.parse_title(text or '')
    parser = PARSERS.get(fmt)
    if parser is None:
        return None
    if fmt in TEXT_FORMATS and text is None:
        return {'error': 'expected a text file but the bytes are not text'}
    if fmt in TEXT_FORMATS and fmt not in ('jcamp_audit',) and text == '':
        return {'empty': True}
    try:
        return parser(text, data)
    except Exception as e:  # a parser failure must never lose the file
        return {'error': f'{type(e).__name__}: {e}'}


def parse_dataset(path, binary_mode='inline', compress=True, external_writer=None, context=None,
                  decode_binaries=True, on_error='raise'):
    """Parse one Bruker experiment folder (the folder holding acqus) into a JSON-ready dict.

    binary_mode: 'inline' (base64 in the JSON, lossless), 'external' (external_writer(rel, bytes)
                 stores the bytes and returns an href; lossless with the side files),
                 or 'none' (hashes and descriptors only; NOT lossless, flagged as such).
    context:     optional dict about the sample/experiment (e.g. from load_dictionary).
    decode_binaries: decode NMR binary files to compute statistics and check layouts.
    on_error:    'raise' (default) or 'record'. With 'record', a failure after the files have been
                 read (an unreadable file, binary description, audit checks, the dataset model)
                 does not abort: it is listed in doc['errors'] with its stage and traceback,
                 source.complete is false and doc['dataset'] may be null. Every file that could be
                 read is still stored, so the intermediate can be inspected or repaired.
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
            errors.append({'stage': stage, 'error': f'{type(e).__name__}: {e}',
                           'traceback': traceback.format_exc()})
            return None

    root = os.path.abspath(path)
    if not os.path.isfile(os.path.join(root, 'acqus')):
        raise DatasetError(f'{path}: not a Bruker experiment folder (no acqus file)')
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
        entry = {'path': rel, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                 'sha1': hashlib.sha1(data).hexdigest(), 'md5': hashlib.md5(data).hexdigest(),
                 'role': role, 'format': fmt}
        text, charset = (None, None) if fmt in BINARY_FORMATS else _decode_text(data)
        if fmt is None:
            entry['format'] = 'text' if text is not None else 'binary'
            fmt = entry['format']
        if text is not None:
            entry['content'] = {'encoding': 'text', 'charset': charset, 'text': text}
        else:
            entry['content'] = _store_binary(data, rel, binary_mode, compress, external_writer)
        parsed = _parse(fmt, rel, text, data)
        if parsed is not None:
            entry['parsed'] = parsed
        files.append(entry)

    by_path = {f['path']: f for f in files}
    params = {p: f['parsed'] for p, f in by_path.items()
              if f['format'] == 'jcamp_parameters' and isinstance(f.get('parsed'), dict) and 'parameters' in f['parsed']}
    readable = [f for f in files if f.get('sha256')]
    integrity = {'checks': [], 'audit_hashes': [], 'audit_self_hashes': [], 'warnings': []}

    # Binary layouts (raw + processed) and decoded statistics
    attempt('describe_binaries', _describe_binaries, by_path, params, raw_bytes, integrity, decode_binaries)

    # TopSpin audit trails: data hashes against files, and the files' own hashes
    attempt('audit_trails', _check_audit_trails, by_path, integrity)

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
        'generator': _generator_info(),
        'created': datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        'source': {
            'vendor': 'Bruker BioSpin',
            'format': 'TopSpin experiment folder',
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
    doc['dataset'] = attempt('dataset_model', build_dataset_model, by_path, params, context or {}, integrity)
    doc['integrity'] = integrity
    if on_error == 'record':
        doc['source']['complete'] = not errors
        doc['errors'] = errors
    doc['files'] = files
    return doc


def _describe_binaries(by_path, params, raw_bytes, integrity, decode):
    acqus = params.get('acqus', {}).get('parameters', {})

    def val(pfile, name, default=None):
        e = params.get(pfile, {}).get('parameters', {}).get(name)
        return e['value'] if e else default

    from .model import acquisition_dimension_files
    dims = acquisition_dimension_files(params, by_path)
    for raw in ('fid', 'ser'):
        f = by_path.get(raw)
        if not f:
            continue
        td_direct = val('acqus', 'TD')
        td_ind = [val(d, 'TD') for d in reversed(dims[1:])]  # outermost (F1) first
        allocated = grid = None
        if raw == 'ser' and val('acqus', 'FnTYPE') == 2 and len(dims) == 2:
            nus_td, amount = val('acqu2s', 'NusTD'), val('acqus', 'NusAMOUNT')
            if isinstance(nus_td, (int, float)) and isinstance(amount, (int, float)) and nus_td > 0 and amount > 0:
                # the schedule is drawn in complex points: round(NusTD/2 * amount) points, 2 rows each
                allocated = 2 * int(round(nus_td / 2.0 * amount / 100.0))
                grid = int(nus_td)
        desc, findings = binary.raw_descriptor(f['size'], val('acqus', 'DTYPA', 0), val('acqus', 'BYTORDA', 0),
                                               td_direct, td_ind if raw == 'ser' else (), nc=val('acqus', 'NC', 0),
                                               allocated_rows=allocated, grid_rows=grid)
        f['binary'] = desc
        for x in findings:
            integrity['checks'].append({'file': raw, **x})
        if decode:
            try:
                stats = binary.array_stats(binary.decode_raw(raw_bytes[raw], desc))
                f['binary']['statistics'] = stats
                if stats.get('all_zero_rows'):
                    acquired = desc.get('acquired_rows', desc['rows'])
                    beyond = desc['rows'] > acquired and stats['first_all_zero_row'] >= acquired - 1 \
                        and stats['all_zero_rows'] <= desc['rows'] - acquired + 1
                    integrity['checks'].append({
                        'file': raw, 'check': 'every acquired FID row holds data', 'ok': bool(beyond),
                        'detail': (f'{stats["all_zero_rows"]} of {desc["rows"]} rows are all zeros, all after the '
                                   f'{acquired} acquired rows: allocated but not acquired (stopped acquisition)')
                        if beyond else
                        (f'{stats["all_zero_rows"]} of {desc["rows"]} rows are all zeros '
                         f'(first: row {stats["first_all_zero_row"]}); the acquisition may have been '
                         'stopped early or the file was damaged after acquisition')})
            except Exception as e:
                integrity['warnings'].append(f'{raw}: could not decode ({e})')

    procnos = sorted({p.split('/')[1] for p in by_path if p.startswith('pdata/') and p.count('/') == 2},
                     key=lambda s: int(s) if s.isdigit() else s)
    for pn in procnos:
        base = f'pdata/{pn}'
        procs = f'{base}/procs'
        if procs not in params:
            continue
        pdims = [procs] + [f'{base}/proc{n}s' for n in range(2, 9) if f'{base}/proc{n}s' in params]
        for path, f in by_path.items():
            if not path.startswith(base + '/') or f['role'] not in ('processed_data_1d', 'processed_data_2d', 'processed_data_3d'):
                continue
            nd = 1 if f['role'] == 'processed_data_1d' else len(pdims)
            use = pdims[:nd]
            si = [val(p, 'SI') for p in reversed(use)]          # slowest (F1) first
            xdim = [val(p, 'XDIM') for p in reversed(use)] if nd > 1 else None
            desc, findings = binary.processed_descriptor(f['size'], val(procs, 'DTYPP', 0), val(procs, 'BYTORDP', 0),
                                                         val(procs, 'NC_proc', 0), si, xdim)
            name = path.rsplit('/', 1)[1]
            from .vocab import QUADRANT_FILES, ONE_D_COMPONENT_FILES
            if name in QUADRANT_FILES:
                f2, f1 = QUADRANT_FILES[name]
                desc['component'] = {'F2': f2, 'F1': f1, 'code': name[1:].upper()}
            elif name in ONE_D_COMPONENT_FILES:
                desc['component'] = {'F' + ('2' if len(pdims) > 1 else '1'): ONE_D_COMPONENT_FILES[name],
                                     'code': name[1:].upper()}
            f['binary'] = desc
            for x in findings:
                integrity['checks'].append({'file': path, **x})
            if decode:
                try:
                    f['binary']['statistics'] = binary.array_stats(binary.decode_processed(raw_bytes[path], desc))
                except Exception as e:
                    integrity['warnings'].append(f'{path}: could not decode ({e})')


def _check_audit_trails(by_path, integrity):
    md5_by_path = {p: f['md5'] for p, f in by_path.items()}
    for path, f in by_path.items():
        if f['format'] != 'jcamp_audit' or not isinstance(f.get('parsed'), dict):
            continue
        a = f['parsed']
        if a.get('self_hash'):
            integrity['audit_self_hashes'].append({'file': path, **a['self_hash']})
        folder = path.rsplit('/', 1)[0] + '/' if '/' in path else ''
        if path == 'audita.txt':
            candidates = [p for p in ('fid', 'ser') if p in by_path]
        else:
            candidates = [p for p in by_path if p.startswith(folder) and by_path[p]['role'].startswith('processed_data')]
        hashed = [(e['number'], h) for e in a.get('entries', []) for h in e.get('data_hashes', [])]
        for i, (num, h) in enumerate(hashed):
            matches = [p for p in candidates if md5_by_path[p] == h['md5']]
            integrity['audit_hashes'].append({
                'audit_file': path, 'entry': num, 'dimensions': h['dimensions'], 'md5': h['md5'],
                'latest': i == len(hashed) - 1, 'matches_files': matches})
        if hashed and not candidates:
            # e.g. a deposit that kept pdata/N parameters and audit trail but not the 1r/2rr files
            kind = 'raw data file (fid/ser)' if path == 'audita.txt' else f'processed data file in {folder or "./"}'
            integrity.setdefault('not_checkable', []).append({
                'file': path, 'check': 'latest audit-trail data hash matches a current data file',
                'detail': f'no {kind} in the source; MD5 {hashed[-1][1]["md5"]} cannot be compared'})
        elif hashed:
            last_md5 = hashed[-1][1]['md5']
            ok = any(md5_by_path[p] == last_md5 for p in candidates)
            integrity['checks'].append({'file': path, 'check': 'latest audit-trail data hash matches a current data file',
                                        'ok': ok, 'detail': f'MD5 {last_md5}; candidates {candidates}'})
