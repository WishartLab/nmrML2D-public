"""Vendor-neutral `dataset` block (acquisition + processing) from parsed JCAMP-DX NMR files.

Same shape as nmrml2d.bruker.model: every derived value has a `sources` entry pointing at the
JCAMP label it came from, written as 'jcamp:##<label as written> (line n)'; values taken from a
file the exporter embedded are written 'jcamp:##$PARAMETER FILE(acqus):NS'. A spectrum-only
source has no FID: acquisition.raw_data.present is false unless the file holds an NMR FID block.
"""
import datetime
import math
import re

from . import embedded as emb
from . import parser
from .vocab import XI_PERCENT, acquisition_scheme, classify_sequence, parse_nucleus

UNITS = {
    'Hz': {'hz': 1.0, 'khz': 1e3, 'mhz': 1e6, 'ghz': 1e9},
    's': {'s': 1.0, 'sec': 1.0, 'ms': 1e-3, 'us': 1e-6, 'ns': 1e-9, 'ks': 1e3, 'min': 60.0, 'h': 3600.0},
    'us': {'us': 1.0, 'ms': 1e3, 's': 1e6, 'ns': 1e-3},
    'ppm': {'ppm': 1.0, 'ppb': 1e-3},
    'MHz': {'mhz': 1.0, 'khz': 1e-3, 'hz': 1e-6, 'ghz': 1e3},
    'T': {'t': 1.0, 'mt': 1e-3},
}


def _clean(d):
    """Drop None values and empty dicts/lists (recursively) so the JSON stays readable."""
    if isinstance(d, dict):
        out = {}
        for k, v in d.items():
            v = _clean(v)
            if v is None or v == {} or v == []:
                continue
            out[k] = v
        return out
    if isinstance(d, list):
        return [_clean(v) for v in d]
    return d


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


class Header:
    """Label lookup over a block and its LINK ancestors (the block's own labels win)."""

    def __init__(self, blocks):
        self.blocks = [b for b in blocks if b is not None]

    def rec(self, key):
        for b in self.blocks:
            r = parser.block_label(b, key)
            if r is not None:
                return r
        return None

    def value(self, key):
        r = self.rec(key)
        return None if r is None else r.get('value')

    def number(self, key):
        return parser.to_number(self.value(key))

    def src(self, key, extra=''):
        r = self.rec(key)
        if r is None:
            return None
        return f'jcamp:##{r["label"].strip()} (line {r["line"]}){extra}'

    def quantity(self, key, unit):
        """(value in `unit`, source) for labels like '##$X_SWEEP= 9.38438 $$kHz' (JEOL writes the unit
        as a comment) or a plain number assumed to be in `unit`."""
        r = self.rec(key)
        if r is None:
            return None, None
        v = parser.to_number(r.get('value'))
        if v is None:
            return None, None
        written = (r.get('comment') or '').strip()
        conv = _convert(v, written, unit)
        if conv is None:
            return None, None
        return conv, self.src(key) + (f' [{written}]' if written else '')


def _convert(v, written, unit):
    if not written:
        return float(v)
    w = written.strip()
    if unit == 'K':
        wl = w.lower()
        if wl in ('dc', 'c', 'degc', '°c'):
            return float(v) + 273.15
        if wl == 'k':
            return float(v)
        return None
    table = UNITS.get(unit, {})
    key = w.lower()
    if w == 'mHz' and unit in ('Hz', 'MHz'):        # millihertz (JEOL), not megahertz
        return float(v) * 1e-3 * (1.0 if unit == 'Hz' else 1e-6)
    if key not in table:
        return None
    return float(v) * table[key]


# ---------------------------------------------------------------------------

def _parse_long_date(text):
    """'2020/02/ 9 16:51:30', '2021/08/18 17:04:00.000' -> ISO 8601 (no time zone is given)."""
    if not text:
        return None
    m = re.match(r'^\s*(\d{4})[/-]\s*(\d{1,2})[/-]\s*(\d{1,2})(?:[ T]+(\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?)?', text)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hh, mm, ss = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
    try:
        return datetime.datetime(y, mo, d, hh, mm, ss).isoformat()
    except ValueError:
        return None


def _shift_reference(text):
    """##.SHIFT REFERENCE= (INTERNAL, TMS, 1, 0.0) -> type, compound, data point number, shift (ppm)."""
    if not text:
        return None
    parts = [p.strip() for p in text.strip().strip('()').split(',')]
    if len(parts) < 4:
        return {'as_written': text}
    return {'type': parts[0], 'compound': parts[1], 'data_point': parser.to_number(parts[2]),
            'shift_ppm': parser.to_number(parts[3]), 'as_written': text}


class Embedded:
    """Parameters of files embedded by the exporter (Bruker acqus/procs..., Varian procpar, JEOL source)."""

    def __init__(self, block_chain):
        self.files = {}
        for b in block_chain:
            for e in b.get('embedded_files') or []:
                n = (e.get('name') or '').lower()
                if n and n not in self.files:
                    self.files[n] = e

    def bruker(self, name):
        e = self.files.get(name)
        p = (e or {}).get('parsed') or {}
        return p if 'parameters' in p else None

    def bv(self, name, param, index=None):
        p = self.bruker(name)
        if not p:
            return None, None
        e = p['parameters'].get(param)
        if e is None:
            return None, None
        v = e['value']
        if index is not None:
            if not isinstance(v, list) or index >= len(v):
                return None, None
            v = v[index]
            return v, f'jcamp:##$PARAMETER FILE({name}):{param}[{index}]'
        return v, f'jcamp:##$PARAMETER FILE({name}):{param}'

    def procpar(self):
        e = self.files.get('procpar')
        return (e or {}).get('parsed')

    def pv(self, name, index=0):
        v = emb.procpar_value(self.procpar(), name, index)
        return (v, f'jcamp:##$PARAMETER FILE(procpar):{name}') if v is not None else (None, None)

    def jeol(self):
        e = self.files.get('footer')
        return ((e or {}).get('parsed') or {}).get('sections')


# ---------------------------------------------------------------------------
# Processing (one entry per decoded spectrum)
# ---------------------------------------------------------------------------

def _axis(values_first, values_last, n, units, freq):
    """ppm and Hz axes from first/last in the file's units and a reference frequency (MHz)."""
    out = {}
    if values_first is None or values_last is None or not isinstance(n, int) or n < 1:
        return out
    step = (values_last - values_first) / (n - 1) if n > 1 else 0.0
    u = (units or '').upper()
    rule_ppm = rule_hz = None
    if u == 'PPM':
        p0, p1, ps = values_first, values_last, step
        rule_ppm = 'ppm[i] = FIRST + i * (LAST - FIRST) / (N - 1), i = 0 .. N-1 (##FIRST/##LAST = first/last point)'
        if _num(freq):
            out['axis_Hz'] = {'first': p0 * freq, 'last': p1 * freq, 'step': ps * freq,
                              'rule': 'Hz[i] = ppm[i] * reference frequency (offset from 0 ppm)'}
        out['axis_ppm'] = {'first': p0, 'last': p1, 'step': ps, 'rule': rule_ppm}
    elif u == 'HZ':
        h0, h1, hs = values_first, values_last, step
        rule_hz = 'Hz[i] = FIRST + i * (LAST - FIRST) / (N - 1), i = 0 .. N-1 (##FIRST/##LAST = first/last point)'
        out['axis_Hz'] = {'first': h0, 'last': h1, 'step': hs, 'rule': rule_hz}
        if _num(freq) and freq > 0:
            out['axis_ppm'] = {'first': h0 / freq, 'last': h1 / freq, 'step': hs / freq,
                               'rule': 'ppm[i] = Hz[i] / reference frequency (JCAMP-DX NMR: Hz offsets from 0 ppm)'}
    elif u in ('SECONDS', 'SEC', 'S'):
        out['axis_s'] = {'first': values_first, 'last': values_last, 'step': step,
                         'rule': 't[i] = FIRST + i * (LAST - FIRST) / (N - 1)'}
    return out


def _flip(ax):
    if not ax:
        return ax
    return dict(ax, first=ax['last'], last=ax['first'], step=-ax['step'],
                rule=ax['rule'] + '; reported highest frequency first (data reversed on load)')


def processing_model(spectra, H, E, integrity):
    out = []
    for k, (rel, block, si, lay) in enumerate(spectra):
        nd = lay['dimensionality']
        dims = []
        orient = lay.get('orientation') or [{'reverse_on_load': False}] * nd
        for i_axis, ax in enumerate(lay['axes']):
            role = ax.get('role') or ('direct' if i_axis == nd - 1 else 'indirect')
            dims.append(_dimension(rel, block, lay, ax, i_axis, nd, role, orient[i_axis], H, E, integrity))
        dims = list(reversed(dims))                              # direct dimension first, as in the Bruker model
        value_type, basis = _value_type(lay, H, E)
        data = []
        for c in lay['components']:
            shape = c.get('shape')
            per_dim = {}
            letters = list(c['code'])
            for d, letter in zip(dims, letters):
                per_dim[d['label']] = 'real' if letter == 'R' else 'imaginary'
            data.append(_clean({'component': c['code'], 'component_per_dimension': per_dim, 'file': rel,
                                'block': block['index'], 'spectrum': si, 'shape': shape,
                                'reverse_axes': [o['reverse_on_load'] for o in orient],
                                'factor': c.get('factor'), 'statistics': c.get('statistics'),
                                'source': c.get('source_description')}))
        kind = {1: '1D', 2: '2D', 3: '3D'}.get(nd, f'{nd}D') + (' FID' if lay.get('kind') == 'fid' else ' spectrum')
        entry = {'index': k, 'file': rel, 'block': block['index'], 'spectrum': si,
                 'title': (block.get('title') or '').split('\n')[0].strip() or None,
                 'dimensionality': nd, 'kind': kind, 'storage': lay['storage'],
                 'value_type': value_type, 'value_type_basis': basis,
                 'intensity': {'units': lay['components'][0].get('units') if lay['components'] else None,
                               'scaling': 'value = stored integer x ##FACTOR (##YFACTOR for XYDATA)'},
                 'page_layout': lay.get('page_layout'), 'interleave': lay.get('interleave'),
                 'page_labels': lay.get('page_labels'),
                 'component_relations': lay.get('component_relations'),
                 'dimensions': dims, 'data': data}
        out.append(_clean(entry))
    return out


def _dimension(rel, block, lay, ax, i_axis, nd, role, orient, H, E, integrity):
    label = 'F%d' % (i_axis + 1) if nd > 1 else 'F1'
    sym = ax.get('symbol')
    pd = {k.replace(' ', '').upper(): v for k, v in (ax.get('per_dimension') or {}).items()}
    src = {}
    nt_line = (block.get('ntuples') or {}).get('line')
    where = f' [{sym}] (NTUPLES line {nt_line})' if lay['storage'] == 'NTUPLES' else ''
    lab = ax.get('labels') or {}
    # nucleus
    nuc, nsrc = None, None
    if pd.get('.NUCLEUS'):
        nuc, nsrc = parse_nucleus(pd['.NUCLEUS']), f'jcamp:##.NUCLEUS{where}'
    if nuc is None and role == 'direct' and H.value('.OBSERVENUCLEUS'):
        nuc, nsrc = parse_nucleus(H.value('.OBSERVENUCLEUS')), H.src('.OBSERVENUCLEUS')
    if nuc is None:
        jkey = '$XDOMAIN' if role == 'direct' else '$YDOMAIN'
        if H.value(jkey):
            nuc, nsrc = parse_nucleus(H.value(jkey)), H.src(jkey)
    if nuc is None:
        v, s = E.bv('procs' if role == 'direct' else 'proc2s', 'AXNUC')
        if v:
            nuc, nsrc = parse_nucleus(v), s
    src['nucleus'] = nsrc
    # reference frequency
    freq, fsrc, derived = None, None, None
    if _num(parser.to_number(pd.get('.OBSERVEFREQUENCY'))):
        freq, fsrc = parser.to_number(pd['.OBSERVEFREQUENCY']), f'jcamp:##.OBSERVE FREQUENCY{where}'
    elif role == 'direct' and _num(H.number('.OBSERVEFREQUENCY')):
        freq, fsrc = H.number('.OBSERVEFREQUENCY'), H.src('.OBSERVEFREQUENCY')
    else:
        v, s = E.bv('proc2s' if role == 'indirect' else 'procs', 'SF')
        if _num(v):
            freq, fsrc = v, s
        if freq is None and role == 'indirect':
            v, s = H.quantity('$YFREQ', 'MHz')
            if _num(v):
                freq, fsrc = v, s
        if freq is None and E.procpar() and nuc:
            for name, nucpar in (('sfrq', 'tn'), ('dfrq', 'dn'), ('dfrq2', 'dn2')):
                pn, _ = E.pv(nucpar)
                if pn and parse_nucleus(pn) and parse_nucleus(pn)['symbol'] == nuc['symbol']:
                    v, s = E.pv(name)
                    if _num(v):
                        freq, fsrc = v, f'{s} (procpar {nucpar} = {pn})'
                        break
        obs_nuc = parse_nucleus(H.value('.OBSERVENUCLEUS'))
        if freq is None and nuc and obs_nuc and obs_nuc['symbol'] == nuc['symbol'] and _num(H.number('.OBSERVEFREQUENCY')):
            freq, fsrc = H.number('.OBSERVEFREQUENCY'), H.src('.OBSERVEFREQUENCY', ' (same nucleus as the observed one)')
        if freq is None and nuc and obs_nuc and _num(H.number('.OBSERVEFREQUENCY')) \
                and nuc['symbol'] in XI_PERCENT and obs_nuc['symbol'] in XI_PERCENT:
            freq = H.number('.OBSERVEFREQUENCY') * XI_PERCENT[nuc['symbol']] / XI_PERCENT[obs_nuc['symbol']]
            fsrc = (f'derived: .OBSERVE FREQUENCY x Xi({nuc["symbol"]}) / Xi({obs_nuc["symbol"]}) '
                    '(IUPAC 2001 frequency ratios); the file gives no frequency for this dimension')
            derived = True
    src['reference_frequency_MHz'] = fsrc
    n = ax.get('size')
    axes = _axis(ax.get('first'), ax.get('last'), n, ax.get('units'), freq)
    if orient.get('reverse_on_load'):
        axes = {k: _flip(v) for k, v in axes.items()}
    d = {'label': label, 'role': role, 'storage_axis': i_axis, 'symbol': sym, 'variable': ax.get('name'),
         'nucleus': nuc, 'size': n, 'reference_frequency_MHz': freq, 'units_in_file': ax.get('units')}
    d.update(axes)
    if axes.get('axis_Hz') and isinstance(n, int) and n > 1:
        d['spectral_width_Hz'] = abs(axes['axis_Hz']['step']) * n
        src['spectral_width_Hz'] = 'N x |step| (the step between points, as Bruker SW_p = SI x step)'
        if _num(freq):
            d['spectral_width_ppm'] = d['spectral_width_Hz'] / freq
    d['storage_order'] = ('ascending in the file; reversed on load' if orient.get('reverse_on_load')
                          else 'as in the file (descending frequency)' if axes else 'as in the file')
    d['preferred_axis_unit'] = 'ppm' if axes.get('axis_ppm') else ('Hz' if axes.get('axis_Hz') else None)
    src['size'] = f'jcamp:{lab.get("size")}{where}' if lab.get('size') else None
    src['axis'] = f'jcamp:{lab.get("first")}, {lab.get("last")}, {lab.get("size")}, {lab.get("units")}{where}'
    if derived:
        d['derived'] = {'reference_frequency_MHz': fsrc}
    # .SHIFT REFERENCE (JCAMP-DX NMR: data point number counted from 1)
    sr = _shift_reference(H.value('.SHIFTREFERENCE')) if role == 'direct' else None
    if sr and _num(sr.get('data_point')) is not None and _num(sr.get('shift_ppm')) is not None and axes.get('axis_ppm') and \
            (ax.get('units') or '').upper() in ('PPM', 'HZ'):
        p = sr['data_point']
        file_first = ax['first'] if (ax.get('units') or '').upper() == 'PPM' else (ax['first'] / freq if freq else None)
        file_step = (ax['last'] - ax['first']) / (n - 1) if n and n > 1 else 0
        if (ax.get('units') or '').upper() == 'HZ' and freq:
            file_step /= freq
        one = file_first + (p - 1) * file_step if file_first is not None else None
        zero = file_first + p * file_step if file_first is not None else None
        sr['ppm_at_point_counted_from_1'] = one
        sr['ppm_at_point_counted_from_0'] = zero
        tol = abs(file_step) * 0.5
        sr['agrees_with_axis'] = ('counting from 1 (standard)' if one is not None and abs(one - sr['shift_ppm']) <= tol else
                                  'only counting from 0' if zero is not None and abs(zero - sr['shift_ppm']) <= tol else 'no')
        integrity['checks'].append({'file': rel, 'block': block['index'],
                                    'check': '.SHIFT REFERENCE data point (counted from 1) matches the axis',
                                    'ok': sr['agrees_with_axis'].startswith('counting from 1'),
                                    'severity': 'info' if sr['agrees_with_axis'].startswith('counting from 1') else 'warning',
                                    'detail': f'point {p}: axis gives {one:.6g} ppm counting from 1, {zero:.6g} ppm counting from 0; '
                                              f'declared {sr["shift_ppm"]} ppm -> {sr["agrees_with_axis"]}'})
        d['shift_reference'] = sr
        src['shift_reference'] = H.src('.SHIFTREFERENCE')
    # cross-check with the embedded Bruker processing parameters (Bruker-origin exports)
    pname = 'procs' if role == 'direct' else 'proc2s'
    if E.bruker(pname) and axes.get('axis_Hz') and isinstance(n, int) and n > 1:
        off, _ = E.bv(pname, 'OFFSET')
        sf, _ = E.bv(pname, 'SF')
        swp, _ = E.bv(pname, 'SW_p')
        si, _ = E.bv(pname, 'SI')
        if all(_num(x) is not None for x in (off, sf, swp, si)) and si > 0 and sf > 0:
            hstep = swp / si
            bfirst_hz = off * sf
            blast_hz = bfirst_hz - hstep * (si - 1)
            ah = axes['axis_Hz']
            dev_first = (ah['first'] - bfirst_hz) / hstep
            dev_last = (ah['last'] - blast_hz) / hstep
            ok = si == n and abs(dev_first) <= 0.5 and abs(dev_last) <= 0.5
            chk = {'file': pname, 'OFFSET': off, 'SF': sf, 'SW_p': swp, 'SI': si,
                   'bruker_axis_Hz': {'first': bfirst_hz, 'last': blast_hz, 'step': -hstep},
                   'deviation_first_points': round(dev_first, 4), 'deviation_last_points': round(dev_last, 4),
                   'agrees': ok}
            if _num(freq):
                chk['reference_frequency_vs_SF_ppm'] = round((freq - sf) / sf * 1e6, 4)
            diag = _axis_diagnosis(dev_first, dev_last, n, si, hstep)
            if diag:
                chk['diagnosis'] = diag
            d['embedded_parameter_check'] = chk
            integrity['checks'].append({
                'file': rel, 'block': block['index'],
                'check': f'{label} axis agrees with the embedded {pname} (OFFSET, SW_p, SF, SI)', 'ok': ok,
                'severity': 'info' if ok else 'warning',
                'detail': f'in Hz: first point {dev_first:+.3f}, last point {dev_last:+.3f} points from the Bruker axis; '
                          f'SI = {si}, N = {n}; reference frequency {freq} MHz vs SF {sf} MHz' + (f'; {diag}' if diag else '')})
    d['sources'] = src
    return _clean(d)


def _axis_diagnosis(dev_first, dev_last, n, si, hstep):
    if si != n:
        return (f'the exported spectrum has {n} points, the embedded procs SI = {si}: the exporter processed the data '
                'again, so the embedded processing parameters do not describe this spectrum')
    if abs(dev_first) <= 0.5 and abs(abs(dev_last) - 1) <= 0.05:
        return ('##LAST is one step beyond the last data point: the exporter wrote FIRST - SW instead of '
                'FIRST - SW*(N-1)/N, so (LAST - FIRST)/(N - 1) is N/(N-1) times the true step')
    if abs(dev_first) > 0.5 and abs(dev_first - dev_last) <= 0.5:
        return f'the whole axis is shifted by {dev_first * hstep:+.3f} Hz ({dev_first:+.2f} points): re-referenced by the exporter'
    return None


def _value_type(lay, H, E):
    modes = []
    for name in ('procs', 'proc2s')[:lay['dimensionality']]:
        v, _ = E.bv(name, 'PH_mod')
        if isinstance(v, int):
            modes.append(v)
    if modes:
        if 2 in modes:
            return 'magnitude', 'embedded Bruker procs/proc2s PH_mod = mc'
        if 3 in modes:
            return 'power', 'embedded Bruker procs/proc2s PH_mod = ps'
        return 'real (phase-sensitive)', 'embedded Bruker procs/proc2s PH_mod (no / pk)'
    scheme = acquisition_scheme(H.value('.ACQUISITIONSCHEME'))
    stats = [c.get('statistics') or {} for c in lay['components']]
    nonneg = stats and all(_num(s.get('min')) is not None and s['min'] >= 0 for s in stats)
    jeol_real = (H.value('$XFORMAT') or '').upper() == 'REAL' and (H.value('$YFORMAT') or 'REAL').upper() == 'REAL'
    if nonneg and scheme and scheme['phase_sensitive'] is False:
        return 'magnitude', 'all intensities are non-negative and .ACQUISITION SCHEME = NOT PHASE SENSITIVE'
    if nonneg and jeol_real and lay['dimensionality'] == 2:
        return 'magnitude', 'all intensities are non-negative and JEOL $X_FORMAT/$Y_FORMAT = REAL'
    codes = {c['code'] for c in lay['components']}
    if lay.get('kind') == 'fid':
        return 'complex time-domain data' if 'I' in codes else 'real time-domain data', 'NMR FID block'
    if ('I' in codes or 'RI' in codes) or (scheme and scheme['phase_sensitive']):
        return 'real (phase-sensitive)', ('imaginary component present' if ('I' in codes or 'RI' in codes)
                                          else '.ACQUISITION SCHEME = PHASE SENSITIVE')
    return 'real', 'real part as exported; the file does not state the phase mode'


# ---------------------------------------------------------------------------
# Acquisition
# ---------------------------------------------------------------------------

def _bruker_acquisition(E):
    """The Bruker acquisition block for embedded acqus/acqu2s (+ pulseprogram), via nmrml2d.bruker.model."""
    if not E.bruker('acqus'):
        return None
    from ..bruker.model import Params, acquisition_model
    params = {'acqus': E.bruker('acqus')}
    for n in range(2, 9):
        if E.bruker(f'acqu{n}s'):
            params[f'acqu{n}s'] = E.bruker(f'acqu{n}s')
    by_path = {}
    pp = E.files.get('pulseprogram')
    if pp and pp.get('parsed'):
        by_path['pulseprogram'] = {'parsed': pp['parsed'], 'content': {'text': ''}}
    acq = acquisition_model(by_path, params, Params(params))
    acq['sources_note'] = ('values from the Bruker parameter files the exporter embedded in the JCAMP-DX header '
                           '(##$PARAMETER FILE=); "acqus:NS" means the embedded copy of acqus')
    return acq


def acquisition_model(spectra, processing, H, E, integrity, files_info):
    content_nd = max((s[3]['dimensionality'] for s in spectra), default=0)
    src = {}
    out = {}
    # declared dimensionality (what the experiment is), and what the file holds
    decl = []
    for key, how in (('NUMDIM', None), ('$DIMENSIONS', None)):
        v = H.number(key)
        if isinstance(v, int):
            decl.append((v, H.src(key)))
    nb = sum(1 for n in ('acqus', 'acqu2s', 'acqu3s') if E.bruker(n))
    if nb:
        decl.append((nb, f'jcamp:##$PARAMETER FILE: {nb} embedded acqu*s file(s)'))
    declared_nd = decl[0][0] if decl else content_nd
    out['dimensionality'] = content_nd
    src['dimensionality'] = 'number of dimensions of the decoded spectrum (content)'
    if decl:
        out['dimensionality_declared'] = declared_nd
        src['dimensionality_declared'] = decl[0][1]
        disagree = [d for d in decl if d[0] != content_nd]
        integrity['checks'].append({'check': 'declared dimensionality matches the data in the file', 'ok': not disagree,
                                    'severity': 'info' if not disagree else 'warning',
                                    'detail': '; '.join(f'{s} = {v}' for v, s in decl) + f'; data: {content_nd}D'
                                              + ('' if not disagree else ' (the file holds less than the experiment)')})
    # pulse sequence
    seq, ssrc = H.value('.PULSESEQUENCE'), H.src('.PULSESEQUENCE')
    if seq and '\n' in seq:
        first_line, rest = seq.split('\n', 1)
        out['pulse_sequence_text'] = rest.strip() or None
        src['pulse_sequence_text'] = ssrc + ' (continuation lines)'
        seq = first_line.strip()
    if not seq:
        for k in ('$EXPERIMENT',):
            if H.value(k):
                seq, ssrc = H.value(k), H.src(k)
    if not seq:
        v, s = E.bv('acqus', 'PULPROG')
        if v:
            seq, ssrc = v, s
    if not seq:
        for name in ('pslabel', 'seqfil'):
            v, s = E.pv(name)
            if v:
                seq, ssrc = v, s
                break
    out['pulse_program'] = seq
    src['pulse_program'] = ssrc
    key, label, features, rule = classify_sequence(seq, declared_nd or content_nd or 1)
    nuclei = []
    if processing:
        dims = sorted(processing[0].get('dimensions', []), key=lambda d: d.get('storage_axis', 0), reverse=True)
        nuclei = [(d.get('nucleus') or {}).get('symbol') for d in dims]
    if not nuclei and H.value('.OBSERVENUCLEUS'):
        nuclei = [(parse_nucleus(H.value('.OBSERVENUCLEUS')) or {}).get('symbol')]
    display = (('-'.join(n or '?' for n in nuclei) + ' ') if len(nuclei) > 1 else
               ((nuclei[0] + ' ') if nuclei and nuclei[0] else '')) + label
    out['experiment'] = {'key': key, 'label': label, 'nuclei': nuclei, 'display_name': display,
                         'pulse_sequence_features': features, 'classification_rule': rule,
                         'experiment_name': H.value('$CONTENT') or None}
    # pulse sequence name vs experiment of the embedded Bruker files
    vb, sb = E.bv('acqus', 'PULPROG')
    if vb and seq and vb != seq:
        integrity['checks'].append({'check': '.PULSE SEQUENCE matches the embedded acqus PULPROG', 'ok': False,
                                    'severity': 'warning', 'detail': f'{seq!r} vs {vb!r}'})
    # time
    ld = H.value('LONGDATE')
    out['started'] = _parse_long_date(ld)
    src['started'] = (H.src('LONGDATE') + ' (local time; no time zone in the file)') if out['started'] else None
    if not out['started']:
        v, s = E.bv('acqus', 'DATE')
        if isinstance(v, (int, float)) and v > 0:
            out['started'] = datetime.datetime.fromtimestamp(v, datetime.timezone.utc).isoformat()
            src['started'] = s + ' (seconds since 1970, UTC)'
    # observe channel
    out['observe_frequency_MHz'] = H.number('.OBSERVEFREQUENCY')
    src['observe_frequency_MHz'] = H.src('.OBSERVEFREQUENCY')
    obs = parse_nucleus(H.value('.OBSERVENUCLEUS'))
    out['observe_nucleus'] = obs
    src['observe_nucleus'] = H.src('.OBSERVENUCLEUS')
    sfo1, s1 = E.bv('acqus', 'SFO1')
    sf, s2 = E.bv('procs', 'SF')
    if _num(out['observe_frequency_MHz']) and (_num(sfo1) or _num(sf)):
        eq = []
        if _num(sfo1) and abs(out['observe_frequency_MHz'] - sfo1) < 1e-6:
            eq.append('acqus SFO1 (carrier)')
        if _num(sf) and abs(out['observe_frequency_MHz'] - sf) < 1e-6:
            eq.append('procs SF (reference)')
        out['observe_frequency_equals'] = eq or ['neither acqus SFO1 nor procs SF']
        src['observe_frequency_equals'] = 'comparison with the embedded Bruker acqus/procs'
    # standard NMR labels
    for field, key_, conv in (('solvent', '.SOLVENTNAME', None), ('acquisition_mode', '.ACQUISITIONMODE', None)):
        if H.value(key_):
            out[field] = H.value(key_)
            src[field] = H.src(key_)
    if not out.get('solvent'):
        for k in ('$SOLVENT',):
            if H.value(k):
                out['solvent'], src['solvent'] = H.value(k), H.src(k)
        if not out.get('solvent'):
            v, s = E.bv('acqus', 'SOLVENT')
            if v:
                out['solvent'], src['solvent'] = v, s
    scheme = acquisition_scheme(H.value('.ACQUISITIONSCHEME'))
    if scheme:
        out['acquisition_scheme'] = scheme
        src['acquisition_scheme'] = H.src('.ACQUISITIONSCHEME')
    sr, srs = H.number('.SPINNINGRATE'), H.src('.SPINNINGRATE')
    if sr is None:
        sr, srs = H.quantity('$SPINGET', 'Hz')
    out['spinning_rate_Hz'] = sr
    src['spinning_rate_Hz'] = srs
    fld = H.number('.FIELD')
    out['magnetic_field_T'], src['magnetic_field_T'] = (fld, H.src('.FIELD')) if _num(fld) else H.quantity('$FIELDSTRENGTH', 'T')
    # JEOL Delta / embedded Bruker / Varian parameters, in that order
    def pick(field, candidates):
        for c in candidates:
            v, s = c()
            if v is not None:
                out[field], src[field] = v, s
                return

    def jeol_src(section, name, unit=None):
        def f():
            js = E.jeol() or {}
            v = (js.get(section) or {}).get(name)
            if not v:
                return None, None
            m = re.match(r'^\s*([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)\s*(?:\[(\w+)\])?', v['value'])
            if not m:
                return None, None
            val = parser.to_number(m.group(1))
            if unit and m.group(2):
                val = _convert(val, m.group(2), unit)
            return val, f'jcamp:##$PARAMETER FILE(footer): JEOL experiment source, {section}.{name} = {v["value"]}'
        return f

    def as_int(c):
        def f():
            v, s_ = c()
            return (int(v) if isinstance(v, float) and v.is_integer() else v), s_
        return f

    pick('number_of_scans', [lambda: (H.number('$SCANS'), H.src('$SCANS')), lambda: E.bv('acqus', 'NS'),
                             as_int(lambda: E.pv('nt')), lambda: (H.number('.AVERAGES'), H.src('.AVERAGES')),
                             as_int(jeol_src('acquisition', 'scans'))])
    pick('number_of_dummy_scans', [lambda: (H.number('$XPRESCANS'), H.src('$XPRESCANS')), lambda: E.bv('acqus', 'DS'),
                                   as_int(lambda: E.pv('ss')), as_int(jeol_src('acquisition', 'x_prescans'))])
    pick('receiver_gain', [lambda: (H.number('$RECVRGAIN'), H.src('$RECVRGAIN')), lambda: E.bv('acqus', 'RG'),
                           lambda: E.pv('gain')])
    pick('relaxation_delay_s', [lambda: H.quantity('$RELAXATIONDELAY', 's'), lambda: E.bv('acqus', 'D', 1),
                                lambda: E.pv('d1'), jeol_src('pulse', 'relaxation_delay', 's')])
    pick('mixing_time_s', [lambda: H.quantity('$MIXTIME', 's'), lambda: E.pv('mixT')])

    def te_k():
        v, s = H.quantity('$TEMPGET', 'K')
        if v is not None:
            return v, s
        v, s = E.bv('acqus', 'TE')
        if v is not None:
            return v, s
        v, s = E.pv('temp')
        return (v + 273.15, s + ' (degrees C)') if _num(v) else (None, None)
    pick('temperature_K', [te_k, lambda: (H.number('.TEMPERATURE'), H.src('.TEMPERATURE'))])
    # instrument and software
    inst = {'vendor': files_info.get('vendor'),
            'name': H.value('$INSTRUMENT') or H.value('SPECTROMETERDATASYSTEM'),
            'model': H.value('$INSTMODELNUMBER') or H.value('$INSTRUMENTMODELNUMBER'),
            'site': None, 'probe_id': H.value('$PROBEID'),
            'proton_frequency_MHz': None, 'magnetic_field_T': out.get('magnetic_field_T')}
    src['instrument'] = {'name': H.src('$INSTRUMENT') or H.src('SPECTROMETERDATASYSTEM'),
                         'model': H.src('$INSTMODELNUMBER') or H.src('$INSTRUMENTMODELNUMBER'),
                         'probe_id': H.src('$PROBEID')}
    if obs and obs['symbol'] == '1H':
        inst['proton_frequency_MHz'] = out['observe_frequency_MHz']
    out['instrument'] = inst
    sw = {'acquisition': None, 'version': None}
    if H.value('$VERSION'):
        sw = {'acquisition': 'JEOL Delta', 'version': H.value('$VERSION')}
        src['software'] = H.src('$VERSION')
    elif E.bruker('acqus'):
        t, s = (E.bruker('acqus').get('header') or {}).get('TITLE', {}).get('value'), 'jcamp:##$PARAMETER FILE(acqus):TITLE'
        if isinstance(t, str) and 'TopSpin' in t:
            sw = {'acquisition': 'TopSpin', 'version': t.split('TopSpin', 1)[1].strip().lstrip('Version').strip()}
            src['software'] = s
    sw['original_format'] = H.value('$ORIGINALFORMAT')
    sw['exporter'] = files_info.get('exporter')
    out['software'] = sw
    for k in ('OWNER', '$AUTHOR'):
        if (H.value(k) or '').strip():
            out['operator'] = H.value(k).strip()
            src['operator'] = H.src(k) + ' (private: see source.private_fields)'
            break
    # raw data: only an NMR FID block holds it
    fids = [s for s in spectra if s[3].get('kind') == 'fid']
    if fids:
        rel, block, si, lay = fids[0]
        out['raw_data'] = {'present': True, 'file': rel, 'block': block['index'], 'spectrum': si,
                           'data_type': block.get('data_type'), 'storage': lay['storage']}
    else:
        out['raw_data'] = {'present': False, 'file': None,
                           'reason': 'the JCAMP-DX file holds processed spectra only (no NMR FID block)'}
        hdr = E.files.get('header')
        if hdr and (hdr.get('kind') or '').startswith('Varian'):
            out['raw_data']['note'] = 'only the 32-byte header of the Varian fid file is embedded, not the FID'
    # quadrature detection of the indirect dimension(s)
    dims = []
    for i, d in enumerate(sorted((processing[0].get('dimensions', []) if processing else []),
                                 key=lambda x: x.get('storage_axis', 0), reverse=True)):
        dims.append(_acq_dimension(d, i, H, E, scheme, integrity))
    out['dimensions'] = dims
    bacq = _bruker_acquisition(E)
    if bacq:
        out['source_acquisition'] = bacq
        for f, bf in (('number_of_scans', 'number_of_scans'), ('number_of_dummy_scans', 'number_of_dummy_scans'),
                      ('receiver_gain', 'receiver_gain'), ('relaxation_delay_s', 'relaxation_delay_s'),
                      ('temperature_K', 'temperature_K')):
            if out.get(f) is None and bacq.get(bf) is not None:
                out[f] = bacq[bf]
                src[f] = f'jcamp:##$PARAMETER FILE(acqus) via the Bruker model ({bacq.get("sources", {}).get(bf)})'
    js = E.jeol()
    if js:
        out['jeol_experiment_source'] = {sec: {k: v['value'] for k, v in vals.items()}
                                         for sec, vals in js.items() if sec in ('header', 'instrument', 'acquisition')}
    out['sources'] = src
    return _clean(out)


def _acq_dimension(d, i, H, E, scheme, integrity):
    """Acquisition-side description of a dimension: what the header says about how it was acquired."""
    role = d.get('role')
    pre = '$X' if role == 'direct' else '$Y'
    out = {'label': d.get('label'), 'role': role, 'nucleus': d.get('nucleus')}
    src = {}
    v, s = H.quantity(pre + 'SWEEP', 'Hz')
    if v is not None:
        out['spectral_width_Hz'], src['spectral_width_Hz'] = v, s
    v, s = H.quantity(pre + 'FREQ', 'MHz')
    if v is not None:
        out['carrier_frequency_MHz'], src['carrier_frequency_MHz'] = v, s
    v, s = H.quantity(pre + 'OFFSET', 'ppm')
    if v is not None:
        out['carrier_offset_ppm'], src['carrier_offset_ppm'] = v, s
    if H.number(pre + 'POINTS') is not None:
        out['points_acquired'] = H.number(pre + 'POINTS')
        src['points_acquired'] = H.src(pre + 'POINTS') + ' (JEOL x_points/y_points: complex points or increments)'
    v, s = H.quantity(pre + 'ACQTIME', 's')
    if v is not None:
        out['acquisition_time_s'], src['acquisition_time_s'] = v, s
    if role == 'direct':
        v, s = H.quantity('$X90', 'us')
        if v is not None:
            out['pulse_width_90_us'], src['pulse_width_90_us'] = v, s
    bfile = 'acqus' if role == 'direct' else 'acqu2s'
    if E.bruker(bfile):
        for field, par in (('time_domain_size', 'TD'), ('spectral_width_Hz', 'SW_h'), ('carrier_frequency_MHz', 'SFO1'),
                           ('basic_frequency_MHz', 'BF1'), ('carrier_offset_Hz', 'O1')):
            if out.get(field) is None:
                val, ss = E.bv(bfile, par)
                if val is not None:
                    out[field], src[field] = val, ss
    if role == 'indirect':
        q = None
        if scheme:
            q = {'label': scheme['label'], 'source': 'jcamp:##.ACQUISITION SCHEME'}
        fn, fs = E.bv(bfile, 'FnMODE')
        if isinstance(fn, int):
            from ..bruker.vocab import enum_label
            lab = enum_label('FnMODE', fn)
            out['quadrature_detection_embedded'] = dict(lab, source=fs)
            if scheme:
                consistent = _scheme_matches_fnmode(scheme['label'], lab.get('label'))
                integrity['checks'].append({
                    'check': '.ACQUISITION SCHEME agrees with the embedded acqu2s FnMODE', 'ok': consistent,
                    'severity': 'info' if consistent else 'warning',
                    'detail': f'{scheme["as_written"]!r} vs FnMODE {fn} ({lab.get("label")})'})
        out['quadrature_detection'] = q
    out['sources'] = src
    return _clean(out)


def _scheme_matches_fnmode(scheme, fn):
    fn = (fn or '').upper()
    table = {'NOT PHASE SENSITIVE': {'QF', 'UNDEFINED'}, 'ECHO-ANTIECHO': {'ECHO-ANTIECHO'}, 'STATES': {'STATES'},
             'TPPI': {'TPPI'}, 'STATES-TPPI': {'STATES-TPPI'},
             'PHASE SENSITIVE': {'TPPI', 'STATES', 'STATES-TPPI', 'ECHO-ANTIECHO', 'QSEQ'}}
    return fn in table.get(scheme, {fn})


def build_dataset_model(spectra, block_chain_of, context, integrity, files_info):
    """spectra: [(rel, block, spectrum_index, layout)]; block_chain_of(rel, block) -> [block, parent, ...]."""
    if spectra:
        rel, block, _, _ = spectra[0]
        chain = block_chain_of(rel, block)
    else:
        chain = files_info.get('first_chain') or []
    H = Header(chain)
    E = Embedded(chain)
    processing = processing_model(spectra, H, E, integrity)
    acquisition = acquisition_model(spectra, processing, H, E, integrity, files_info)
    model = {'acquisition': acquisition, 'processing': processing}
    if context.get('experiment_label'):
        from ..bruker.vocab import LABEL_ALIASES
        allowed = LABEL_ALIASES.get(str(context['experiment_label']).upper(), set())
        ok = acquisition['experiment']['key'] in allowed
        model['context_check'] = {'experiment_label': context['experiment_label'],
                                  'inferred_experiment': acquisition['experiment']['key'], 'consistent': ok}
        integrity['checks'].append({'check': 'experiment label from the dataset dictionary matches the pulse sequence',
                                    'ok': ok, 'detail': f'{context["experiment_label"]} vs {acquisition["experiment"]["key"]}'})
    return model
