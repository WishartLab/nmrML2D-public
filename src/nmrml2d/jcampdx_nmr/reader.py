"""JCAMP-DX NMR file(s) -> lossless JSON intermediate (schema 'nmrml2d-jcampdx-intermediate').

Same design as nmrml2d.bruker.reader:
1. Every file of the dataset is stored byte-exactly (text with the charset that re-encodes to the
   same bytes, else base64), with SHA-256/SHA-1/MD5; nmrml2d.bruker.restore rebuilds the folder.
2. A JCAMP-DX file's `parsed` content is its structure: blocks (LINK hierarchy), every header label
   in order with its raw text, NTUPLES variables and pages, embedded files, and for every numeric
   table a decoded-array descriptor (points, min/max, Y-check results, abscissa check). The arrays
   themselves are not stored: load_component() decodes them again from the stored text.
3. The vendor-neutral `dataset` block (model.py) records the source of every derived value.
4. Integrity is checked: point counts, Y checks, ##FIRST/##LAST/##FACTOR consistency, page layout,
   declared vs. actual dimensionality, embedded-parameter cross-checks. Repairs (32-bit overflow,
   missing Y-check values) are made only on evidence and listed.

    from nmrml2d.jcampdx_nmr import parse_dataset, load_component
    doc = parse_dataset('data/32469')
    rr = load_component(doc, doc['dataset']['processing'][0], 'RR')     # shape [F1, F2]
"""
import datetime
import hashlib
import os
import traceback

import numpy as np

from ..bruker.reader import _decode_text, _generator_info, _store_binary, list_files
from . import asdf, layout, parser
from . import embedded as emb
from .model import build_dataset_model
from .vocab import PATH_RE, PRIVATE_LABELS, exporter_from_comment, vendor_from_text

INTERMEDIATE_SCHEMA = 'nmrml2d-jcampdx-intermediate'
INTERMEDIATE_VERSION = '0.1.0'
JCAMP_EXTENSIONS = ('.jdx', '.dx', '.jcamp', '.jcm')


class DatasetError(Exception):
    pass


def is_jcamp_bytes(data):
    head = data[:4096].lstrip(b'\xef\xbb\xbf').lstrip()
    return head.startswith(b'##')


def parse_dataset(path, binary_mode='inline', compress=True, external_writer=None, context=None,
                  decode_binaries=True, on_error='raise'):
    """Parse a folder holding one JCAMP-DX NMR dataset (or a single .jdx/.dx file).

    binary_mode:  'inline' | 'external' | 'none' for non-text files (JCAMP-DX files are text and
                  always stored as text when their bytes allow it), as in nmrml2d.bruker.
    decode_binaries: decode every numeric table to compute descriptors and run the data checks
                  (needed for the statistics, Y checks and the interleave evidence).
    on_error:     'raise' or 'record' (failures listed in doc['errors'], source.complete = false).
    """
    if on_error not in ('raise', 'record'):
        raise ValueError("on_error must be 'raise' or 'record'")
    errors = []

    def attempt(stage, func, *args, **kw):
        if on_error == 'raise':
            return func(*args, **kw)
        try:
            return func(*args, **kw)
        except Exception as e:
            errors.append({'stage': stage, 'error': f'{type(e).__name__}: {e}', 'traceback': traceback.format_exc()})
            return None

    p = os.path.abspath(path)
    if os.path.isfile(p):
        root, rels, excluded, single = os.path.dirname(p), [os.path.basename(p)], [], True
    elif os.path.isdir(p):
        root, single = p, False
        rels, excluded = list_files(root)
    else:
        raise DatasetError(f'{path}: no such file or folder')

    files, texts = [], {}
    for rel in rels:
        try:
            with open(os.path.join(root, rel), 'rb') as f:
                data = f.read()
        except OSError as e:
            if on_error == 'raise':
                raise
            errors.append({'stage': 'read', 'file': rel, 'error': f'{type(e).__name__}: {e}'})
            files.append({'path': rel, 'size': None, 'role': 'unreadable', 'format': None,
                          'content': {'encoding': 'omitted'}, 'error': str(e)})
            continue
        entry = {'path': rel, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                 'sha1': hashlib.sha1(data).hexdigest(), 'md5': hashlib.md5(data).hexdigest()}
        text, charset = _decode_text(data)
        jcamp = (rel.lower().endswith(JCAMP_EXTENSIONS) or text is not None) and is_jcamp_bytes(data)
        if jcamp:
            entry.update({'role': 'jcamp_dx_nmr', 'format': 'jcamp_dx'})
        else:
            entry.update({'role': 'unclassified', 'format': 'text' if text is not None else 'binary'})
        if text is not None:
            entry['content'] = {'encoding': 'text', 'charset': charset, 'text': text}
            if jcamp:
                texts[rel] = (text, charset)
        else:
            entry['content'] = _store_binary(data, rel, binary_mode, compress, external_writer)
            if jcamp:
                errors.append({'stage': 'read', 'file': rel, 'error': 'JCAMP-DX file is not text that round-trips; '
                                                                      'stored as base64 and not parsed'})
        files.append(entry)
    jfiles = [f for f in files if f.get('role') == 'jcamp_dx_nmr']
    if not jfiles:
        raise DatasetError(f'{path}: no JCAMP-DX file found')

    integrity = {'checks': [], 'warnings': []}
    spectra, chains = [], {}
    for f in jfiles:
        if f['path'] not in texts:
            continue
        text, charset = texts[f['path']]
        parsed = attempt(f'parse {f["path"]}', _parse_jcamp_file, f['path'], text, charset, decode_binaries, integrity)
        if parsed is None:
            continue
        f['parsed'] = parsed
        for b in parsed['blocks']:
            for si, lay in enumerate(b.get('spectra') or []):
                spectra.append((f['path'], b, si, lay))

    def chain_of(rel, block):
        blocks = next(x for x in jfiles if x['path'] == rel)['parsed']['blocks']
        out, b = [], block
        while b is not None:
            out.append(b)
            b = blocks[b['parent']] if b.get('parent') is not None else None
        return out

    info = _source_info(jfiles, spectra, chain_of)
    if len({(s[0], s[1]['index']) for s in spectra}) > 1:
        integrity['warnings'].append(f'{len(spectra)} spectra in {len(jfiles)} JCAMP-DX file(s): acquisition is '
                                     'described from the first one')
    readable = [f for f in files if f.get('sha256')]
    lossless = all(f['content'].get('encoding') in ('text', 'base64', 'external') for f in files) and \
        len(readable) == len(files)
    doc = {
        'schema': INTERMEDIATE_SCHEMA,
        'schema_version': INTERMEDIATE_VERSION,
        'generator': dict(_generator_info(), module=__name__),
        'created': datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        'source': {
            'vendor': info['vendor'],
            'vendor_basis': info['vendor_basis'],
            'format': info['format'],
            'exporter': info['exporter'],
            'folder_name': None if single else os.path.basename(root),
            'file_name': os.path.basename(p) if single else None,
            'file_count': len(files),
            'total_bytes': sum(f['size'] or 0 for f in files),
            'excluded_files': excluded,
            'manifest_sha256': hashlib.sha256('\n'.join(f'{f["sha256"]}  {f["path"]}' for f in readable).encode()).hexdigest(),
            'lossless': lossless,
            'binary_mode': binary_mode,
            'private_fields': _private_fields(jfiles),
        },
        'context': context or {},
    }
    doc['dataset'] = attempt('dataset_model', build_dataset_model, spectra, chain_of, context or {}, integrity, info)
    _mark_copies(doc)
    for f in jfiles:
        for fd in (f.get('parsed') or {}).get('findings', []):
            integrity['checks'].append(dict(fd, file=f['path']))
    doc['integrity'] = integrity
    if on_error == 'record':
        doc['source']['complete'] = not errors
        doc['errors'] = errors
    doc['files'] = files
    return doc


# ---------------------------------------------------------------------------

def _parse_jcamp_file(rel, text, charset, decode, integrity):
    st = parser.parse_text(text)
    lines, _ = parser.split_lines(text)
    for b in st['blocks']:
        b['embedded_files'] = [emb.describe(lines, e, charset)[0] for e in b['embedded_files']]
        if len(b['comments']) > 500:
            b['comment_count'] = len(b['comments'])
            b['comments'] = b['comments'][:500]
        if b.get('orphan_lines'):
            st['findings'].append({'check': 'every line belongs to a label or a table', 'ok': False, 'severity': 'warning',
                                   'detail': f'block {b["index"]}: {len(b["orphan_lines"])} line(s) outside any label '
                                             f'(first: line {b["orphan_lines"][0]})'})
            b['orphan_lines'] = b['orphan_lines'][:20]
        for t in b['tables']:
            if t['format']['kind'] == 'tuples':
                rows, info = asdf.decode_tuples(layout.table_lines(lines, t['data_lines']))
                t['decoded'] = dict(info, first_rows=rows[:5])
        _check_link(b, st)
        _check_class(b, st)
        lays = layout.block_layouts(b)
        for lay in lays:
            for fd in lay.pop('findings', []):
                st['findings'].append(dict(fd, block=b['index']))
            lay['orientation'] = layout.orientation(lay)
            if decode:
                _decode_layout(rel, lines, b, lay, st['findings'])
            else:
                for c in lay['components']:
                    c['shape'] = _expected_shape(lay, c)
        b['spectra'] = lays
    exp = None
    for b in st['blocks']:
        r = parser.block_label(b, 'JCAMPDX')
        if r and r.get('comment'):
            exp = exporter_from_comment(r['comment'])
            break
    return {'jcamp_version': next((b['jcamp_version'] for b in st['blocks'] if b.get('jcamp_version')), None),
            'exporter': exp, 'line_count': st['line_count'], 'line_ending': st['line_ending'],
            'blocks': st['blocks'], 'findings': st['findings'], 'preamble': st['preamble']}


def _expected_shape(lay, comp):
    n = lay['axes'][-1].get('size')
    if lay['dimensionality'] == 1:
        return [n]
    pr = comp.get('pages') or {}
    rows = len(range(pr.get('start', 0), pr.get('stop', 0), pr.get('step', 1)))
    return [rows, n]


def _check_link(b, st):
    if (b.get('data_type') or '').upper().replace(' ', '') != 'LINK':
        return
    declared = parser.to_number(parser.block_value(b, 'BLOCKS'))
    ok = declared == len(b['children'])
    st['findings'].append({'check': '##BLOCKS= equals the number of child blocks', 'ok': ok,
                           'severity': 'info' if ok else 'warning', 'block': b['index'],
                           'detail': f'##BLOCKS= {declared}, {len(b["children"])} child block(s)'})


def _check_class(b, st):
    dc = (b.get('data_class') or '').upper().replace(' ', '')
    has_nt = b.get('ntuples') is not None
    has_xy = any(t['key'] == 'XYDATA' for t in b['tables'])
    if dc == 'XYDATA' and has_nt and not has_xy:
        st['findings'].append({'check': '##DATA CLASS= describes the data in the block', 'ok': False, 'severity': 'warning',
                               'block': b['index'], 'detail': '##DATA CLASS= XYDATA, but the data are in an NTUPLES table'})
    if dc == 'NTUPLES' and not has_nt:
        st['findings'].append({'check': '##DATA CLASS= describes the data in the block', 'ok': False, 'severity': 'warning',
                               'block': b['index'], 'detail': '##DATA CLASS= NTUPLES, but there is no ##NTUPLES= table'})
    dt = (b.get('data_type') or '').upper()
    nd = parser.to_number(parser.block_value(b, 'NUMDIM'))
    if isinstance(nd, int) and nd > 1 and dt.replace(' ', '') == 'NMRSPECTRUM':
        st['findings'].append({'check': 'multidimensional data have ##DATA TYPE= nD NMR SPECTRUM (JCAMP-DX 6.00)',
                               'ok': False, 'severity': 'info', 'block': b['index'],
                               'detail': f'##DATA TYPE= {b.get("data_type")} with ##NUM DIM= {nd}'})


def _decode_layout(rel, lines, b, lay, findings):
    if not lay['components'] or not lay['axes']:
        return
    axis = lay['axes'][-1]
    n = axis.get('size')
    xf = axis.get('factor') or 1.0
    xstep = ((axis['last'] - axis['first']) / (n - 1)) if (axis.get('first') is not None and axis.get('last') is not None
                                                          and isinstance(n, int) and n > 1) else None
    arrays = {}
    for comp in lay['components']:
        arr, infos = layout.decode_component(lines, b, lay, comp, with_info=True)
        arrays[comp['code']] = arr
        comp['shape'] = list(arr.shape)
        comp['statistics'] = _stats(arr)
        parts = layout.component_parts(b, lay, comp)
        agg = {'tables': len(infos), 'points': [], 'y_checks': 0, 'passed': 0, 'passed_modulo_2_32': 0,
               'kept_as_new_point': 0, 'failed': 0, 'readings': {}, 'int32_wrap_tables': 0, 'int32_values_changed': 0,
               'x_max_deviation_points': 0.0, 'x_tolerance_points': None,
               'first_value': {'scaled': 0, 'unscaled': 0, 'factor_twice': 0, 'disagree': 0, 'absent': 0},
               'forms': {}, 'bad_characters': 0, 'details': []}
        factor = comp.get('factor') or 1.0
        for row, ((data_lines, expected, _, t), info) in enumerate(zip(parts, infos)):
            yc = info['y_check']
            agg['points'].append(info['points'])
            agg['y_checks'] += yc['checked']
            for k in ('passed', 'passed_modulo_2_32', 'kept_as_new_point', 'failed'):
                agg[k] += yc[k]
            agg['readings'][yc['reading_key']] = agg['readings'].get(yc['reading_key'], 0) + 1
            if info['int32_wrap'].get('applied'):
                agg['int32_wrap_tables'] += 1
                agg['int32_values_changed'] += info['int32_wrap']['values_changed']
            for k, v in info['counts'].items():
                agg['forms'][k] = agg['forms'].get(k, 0) + v
            agg['bad_characters'] += len(info['bad_characters'])
            xc = asdf.check_abscissas(info['line_abscissas'], axis.get('first'), xstep, xf)
            if xc:
                if abs(xc['max_deviation_points']) > abs(agg['x_max_deviation_points']):
                    agg['x_max_deviation_points'] = xc['max_deviation_points']
                agg['x_tolerance_points'] = xc['tolerance_points']
            fv = _first_value_status(b, lay, comp, row, arr, factor)
            agg['first_value'][fv] += 1
            desc = {'points': info['points'], 'form': info['form'],
                    'y_check': {k: yc[k] for k in ('checked', 'passed', 'passed_modulo_2_32', 'kept_as_new_point', 'failed')},
                    'reading': yc['reading_key'], 'x_check': xc, 'first_value': fv}
            if info['int32_wrap'].get('applied'):
                desc['int32_wrap'] = {k: v for k, v in info['int32_wrap'].items() if k != 'interpretation'}
            if yc['details']:
                desc['y_check_details'] = yc['details']
                if len(agg['details']) < 10:
                    agg['details'].extend({'line': d['line'], 'status': d['status'],
                                           'check_value': d['check_value'], 'decoded_value': d['decoded_value'],
                                           'kept': d.get('kept', False), 'previous_line_end': d['previous_line_end']}
                                          for d in yc['details'][:10 - len(agg['details'])])
            if t is not None:
                t['decoded'] = desc
        pts = agg['points']
        agg['points'] = {'min': min(pts), 'max': max(pts)} if pts else {}
        comp['decoding'] = agg
        comp['source_description'] = (f'{lay["storage"]} table' if 'table' in comp else
                                      f'NTUPLES pages {comp["pages"]["start"]}..{comp["pages"]["stop"] - 1} '
                                      f'step {comp["pages"]["step"]}')
        _component_checks(rel, b, lay, comp, agg, n, findings)
        fvs = agg['first_value']
        if fvs['scaled'] + fvs['unscaled'] + fvs['factor_twice'] + fvs['disagree']:
            ok = fvs['unscaled'] == 0 and fvs['disagree'] == 0 and fvs['factor_twice'] == 0
            findings.append({'check': '##FIRST= of the dependent variable equals the first value x ##FACTOR', 'ok': ok,
                             'block': b['index'], 'component': comp['code'],
                             'severity': 'info' if ok else ('warning' if fvs['disagree'] else 'info'),
                             'detail': f'{fvs["scaled"]} table(s) as the standard says (stored x FACTOR), '
                                       f'{fvs["unscaled"]} give the stored number (FACTOR not applied), '
                                       f'{fvs["factor_twice"]} give stored x FACTOR^2 (FACTOR applied twice), '
                                       f'{fvs["disagree"]} disagree; the data are scaled once by FACTOR either way'})
    if lay['dimensionality'] == 1:
        _xydata_checks(rel, b, lay, arrays, findings)
    # interleaved real/imaginary pages: evidence from the Hilbert transform along F1
    if lay.get('page_layout') == 'interleaved' and 'RR' in arrays and 'RI' in arrays:
        rr, ri = arrays['RR'], arrays['RI']
        r = layout.correlation(ri, layout.hilbert_imag(np.nan_to_num(rr), axis=0))
        conf = r is not None and abs(r) > 0.9
        lay['interleave']['evidence'] = {
            'correlation_RI_with_hilbert_F1_of_RR': None if r is None else round(r, 6),
            'confirmed': conf, 'sign': None if r is None else ('negative (as Bruker 2ri vs 2rr)' if r < 0 else 'positive'),
            'method': 'Pearson correlation of the odd pages with Im(analytic signal of the even pages along F1)'}
        findings.append({'check': 'interleaved pages are the F1 real/imaginary pair', 'ok': conf, 'block': b['index'],
                         'severity': 'info' if conf else 'warning',
                         'detail': f'r(RI, H_F1[RR]) = {r:.4f}' + ('' if conf else '; NOT confirmed, reading kept')})
    # 1D real/imaginary pair: record the Hilbert relation
    if lay['dimensionality'] == 1 and 'R' in arrays and 'I' in arrays and arrays['R'].size == arrays['I'].size:
        r = layout.correlation(arrays['I'], layout.hilbert_imag(np.nan_to_num(arrays['R']), axis=0))
        lay['component_relations'] = [{'pair': ['R', 'I'], 'correlation_I_with_hilbert_of_R': None if r is None else round(r, 6),
                                       'note': 'Pearson correlation of I with Im(analytic signal of R)'}]


def _stats(arr):
    a = np.asarray(arr, dtype=float)
    fin = np.isfinite(a)
    out = {'count': int(a.size), 'non_finite': int(a.size - fin.sum())}
    if fin.any():
        v = a[fin]
        out.update({'min': float(v.min()), 'max': float(v.max()), 'mean': float(v.mean())})
    return out


def _first_value_status(b, lay, comp, row, arr, factor):
    """Does the declared first ordinate (page ##FIRST= entry of the dependent variable, or the NTUPLES
    ##FIRST= for 1D pages) agree with the decoded first value? 'scaled' = as the standard says
    (value = stored x FACTOR), 'unscaled' = the writer gave the stored number (JEOL 2D pages)."""
    if lay['storage'] != 'NTUPLES':
        return 'absent'
    nt = b['ntuples']
    declared = None
    if 'pages' in comp:
        pi = comp['pages']['start'] + row * comp['pages']['step']
        page = nt['pages'][pi]
        fr = next((r for r in page.get('labels', []) if r['key'] == 'FIRST'), None)
        if fr is not None:
            ordsym = (page['table']['format'].get('ordinate') or '').upper() if page.get('table') else ''
            idx = next((i for i, v in enumerate(nt['variables']) if (v.get('symbol') or '').upper() == ordsym), None)
            items = parser.split_list(fr.get('value'))
            if idx is not None and idx < len(items):
                declared = parser.to_number(items[idx])
    if declared is None and lay['dimensionality'] == 1:
        declared = comp.get('declared_first')
    if declared is None:
        return 'absent'
    v0 = arr[row, 0] if arr.ndim == 2 else arr[0]
    if not np.isfinite(v0):
        return 'disagree'
    f = factor or 1.0
    # one FACTOR step: MestReNova and the NMR Plug-in truncate instead of rounding; 6 significant
    # digits: MestReNova 14 writes header numbers with %g
    if abs(v0 - declared) <= abs(f) + 5e-6 * abs(declared):
        return 'scaled'
    if abs(declared) >= 1 and abs(v0 / f - declared) <= 1.0 + 1e-9 * abs(declared):
        return 'unscaled'
    if abs(f) < 1e-3 and declared != 0 and abs(v0 * f - declared) <= 1e-5 * abs(declared) + abs(f) ** 2:
        return 'factor_twice'
    return 'disagree'


def _component_checks(rel, b, lay, comp, agg, n, findings):
    pts = agg['points']
    expected = comp.get('expected')
    if expected is not None and pts:
        ok = pts['min'] == pts['max'] == expected
        findings.append({'check': 'every table has the declared number of points', 'ok': ok, 'block': b['index'],
                         'severity': 'info' if ok else 'error', 'component': comp['code'],
                         'detail': f'{agg["tables"]} table(s), {pts["min"]}..{pts["max"]} points, declared {expected}'})
    if agg['y_checks']:
        bad = agg['failed']
        findings.append({'check': 'DIF Y checks', 'ok': bad == 0 and not agg['kept_as_new_point'] and not agg['passed_modulo_2_32'],
                         'block': b['index'], 'component': comp['code'],
                         'severity': 'error' if bad else ('warning' if agg['kept_as_new_point'] or agg['passed_modulo_2_32'] else 'info'),
                         'detail': f'{agg["y_checks"]} checks: {agg["passed"]} passed, {agg["passed_modulo_2_32"]} only modulo 2^32, '
                                   f'{agg["kept_as_new_point"]} not a check value (kept as a new point), {bad} failed; '
                                   f'readings {agg["readings"]}'})
    if agg['int32_wrap_tables']:
        findings.append({'check': 'DIF sums stay within the writer\'s integer range', 'ok': False, 'block': b['index'],
                         'severity': 'warning', 'component': comp['code'],
                         'detail': f'{agg["int32_values_changed"]} value(s) in {agg["int32_wrap_tables"]} table(s) were outside '
                                   'the 32-bit range because the writer\'s DIF sums overflowed; repaired by wrapping into int32 '
                                   '(the Y checks then pass)'})
    if agg['x_tolerance_points'] is not None:
        ok = abs(agg['x_max_deviation_points']) <= agg['x_tolerance_points'] + 1e-9
        findings.append({'check': 'line abscissas agree with the point index', 'ok': ok, 'block': b['index'],
                         'severity': 'info' if ok else 'warning', 'component': comp['code'],
                         'detail': f'largest deviation {agg["x_max_deviation_points"]} points (tolerance '
                                   f'{agg["x_tolerance_points"]}, from the rounding of the abscissa to the X factor)'})
    if agg['bad_characters']:
        findings.append({'check': 'data lines hold only ASDF/AFFN characters', 'ok': False, 'block': b['index'],
                         'severity': 'error', 'component': comp['code'],
                         'detail': f'{agg["bad_characters"]} line(s) with unexpected characters'})
    st = comp.get('statistics') or {}
    f = comp.get('factor') or 1.0
    for key, label in (('declared_min', 'min'), ('declared_max', 'max')):
        d = comp.get(key)
        if d is not None and st.get(label) is not None and lay['dimensionality'] == 2:
            tol = abs(f) + 5e-6 * abs(d)
            ok = abs(st[label] - d) <= tol
            findings.append({'check': f'##{label.upper()} of the dependent variable matches the data', 'ok': ok,
                             'block': b['index'], 'component': comp['code'], 'severity': 'info' if ok else 'warning',
                             'detail': f'declared {d}, decoded {st[label]}'})


def _xydata_checks(rel, b, lay, arrays, findings):
    ax = lay['axes'][0]
    n, f, l = ax.get('size'), ax.get('first'), ax.get('last')
    if lay['storage'] == 'XYDATA':
        ds = ax.get('declared_step')
        if ds is not None and f is not None and l is not None and isinstance(n, int) and n > 1:
            step = (l - f) / (n - 1)
            ok = abs(ds - step) <= 1e-6 * abs(step)
            findings.append({'check': '##DELTAX = (##LASTX - ##FIRSTX) / (##NPOINTS - 1)', 'ok': ok, 'block': b['index'],
                             'severity': 'info' if ok else 'warning', 'detail': f'DELTAX {ds}, computed {step}'})
        y = lay.get('dependent') or {}
        r = arrays.get('R')
        if r is not None and r.size:
            fy = y.get('first')
            if fy is not None:
                tol = abs(y.get('factor') or 1) + 5e-6 * abs(fy)
                ok = bool(abs(float(r[0]) - fy) <= tol)
                findings.append({'check': '##FIRSTY = first ordinate x ##YFACTOR', 'ok': ok, 'block': b['index'],
                                 'severity': 'info' if ok else 'warning', 'detail': f'FIRSTY {fy}, decoded {float(r[0])}'})
            for key, fn in (('min', np.nanmin), ('max', np.nanmax)):
                dv = y.get(key)
                if dv is not None:
                    tol = abs(y.get('factor') or 1) + 5e-6 * abs(dv)
                    ok = bool(abs(float(fn(r)) - dv) <= tol)
                    findings.append({'check': f'##{key.upper()}Y matches the data', 'ok': ok, 'block': b['index'],
                                     'severity': 'info' if ok else 'warning', 'detail': f'declared {dv}, decoded {float(fn(r))}'})


def _source_info(jfiles, spectra, chain_of):
    """Vendor, format and exporter for source{}."""
    first = jfiles[0].get('parsed') or {}
    blocks = first.get('blocks') or []
    data_block = spectra[0][1] if spectra else (blocks[0] if blocks else None)
    chain = chain_of(spectra[0][0], data_block) if spectra else ([data_block] if data_block else [])
    origin = next((parser.block_value(b, 'ORIGIN') for b in chain if parser.block_value(b, 'ORIGIN')), None)
    orig_fmt = next((parser.block_value(b, '$ORIGINALFORMAT') for b in chain if parser.block_value(b, '$ORIGINALFORMAT')), None)
    exporter = first.get('exporter')
    vendor = vendor_from_text(origin)
    basis = f'##ORIGIN= {origin}' if vendor else None
    if (vendor in (None, 'Mestrelab Research')) and orig_fmt and vendor_from_text(orig_fmt):
        vendor, basis = vendor_from_text(orig_fmt), f'##$ORIGINAL FORMAT= {orig_fmt}'
    if vendor is None and exporter and exporter.get('name') == 'JEOL Delta NMR':
        vendor, basis = 'JEOL', 'exporter JEOL Delta NMR'
    ver = first.get('jcamp_version')
    return {'vendor': vendor, 'vendor_basis': basis, 'origin': origin, 'original_format': orig_fmt,
            'format': f'JCAMP-DX {ver}' if ver else 'JCAMP-DX', 'exporter': exporter,
            'first_chain': chain}


def _private_fields(jfiles):
    """Pointers (never values) to header fields holding names, user paths or host names."""
    out = []
    for f in jfiles:
        for b in (f.get('parsed') or {}).get('blocks', []):
            for r in b['labels']:
                reason = None
                if r['key'] in PRIVATE_LABELS:
                    reason = {'OWNER': 'person or account name', '$AUTHOR': 'person or account name',
                              '$FILENAME': 'file path on the user\'s computer', '$NODENAME': 'computer name',
                              '$PARAMETERFILE': 'file path on the user\'s computer', '$SITE': 'site name'}.get(r['key'], 'identifying')
                    if not (r.get('value') or '').strip():
                        continue
                elif PATH_RE.search(r.get('raw') or ''):
                    reason = 'contains a file path'
                if reason:
                    out.append({'file': f['path'], 'block': b['index'], 'label': '##' + r['label'].strip(),
                                'line': r['line'], 'reason': reason})
            for e in b.get('embedded_files') or []:
                prov = ((e.get('parsed') or {}).get('provenance') or {})
                if prov.get('user_host') or prov.get('original_path'):
                    out.append({'file': f['path'], 'block': b['index'],
                                'label': f'##$PARAMETER FILE({e.get("name")}) content', 'line': e.get('label_line'),
                                'reason': 'embedded TopSpin provenance: user@host and original path'})
    return out


def _mark_copies(doc):
    """Record which dataset fields copy a private header value (for a scrub step)."""
    acq = (doc.get('dataset') or {}).get('acquisition') or {}
    src = (acq.get('sources') or {}).get('operator') or ''
    for pf in doc['source']['private_fields']:
        if acq.get('operator') and src.startswith(f'jcamp:{pf["label"]} (line {pf["line"]})'):
            pf['copied_to'] = ['/dataset/acquisition/operator']


# ---------------------------------------------------------------------------
# On-demand decoding
# ---------------------------------------------------------------------------

def load_component(doc, processing_entry, code, base_dir=None):
    """Decode one component of a processing entry from the stored JCAMP text.

    Returns a float64 array in the Bruker orientation: 1D index 0 = axis 'first' value; 2D shape
    [F1, F2] with row 0 = F1 'first', column 0 = F2 'first'. Axes are reported highest frequency
    first; data stored ascending are reversed here (data item 'reverse_axes').
    Codes: 'R', 'I' (1D); 'RR', 'RI', 'IR', 'II' (2D), as available in processing_entry['data']."""
    from ..bruker.restore import file_bytes
    item = next((d for d in processing_entry.get('data', []) if d.get('component') == code), None)
    if item is None:
        raise KeyError(f'component {code!r} not available; have {[d.get("component") for d in processing_entry.get("data", [])]}')
    fe = next((f for f in doc['files'] if f['path'] == item['file']), None)
    if fe is None or not fe.get('parsed'):
        raise KeyError(f'{item["file"]}: no parsed JCAMP-DX file in the intermediate')
    data = file_bytes(fe, base_dir)
    charset = (fe.get('content') or {}).get('charset') or 'utf-8'
    try:
        text = data.decode(charset)
    except UnicodeDecodeError:
        text = data.decode('latin-1')
    lines, _ = parser.split_lines(text)
    block = fe['parsed']['blocks'][item['block']]
    lay = block['spectra'][item['spectrum']]
    comp = next(c for c in lay['components'] if c['code'] == code)
    arr = layout.decode_component(lines, block, lay, comp)
    for axis, rev in enumerate(item.get('reverse_axes') or []):
        if rev:
            arr = np.flip(arr, axis=axis)
    if item.get('shape') and list(arr.shape) != list(item['shape']):
        raise ValueError(f'decoded shape {list(arr.shape)} differs from the recorded {item["shape"]}')
    return np.ascontiguousarray(arr)
