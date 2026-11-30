"""Vendor-neutral description of a Bruker dataset, derived from the parsed files.

The block produced here is what the nmrML writer and the RDF/JSON-LD export read.
Every derived value records where it came from in a parallel 'sources' map
("acqus:SW_h", "pulseprogram:definitions.p3", ...), so a reader can always go back
to the vendor parameter.
"""
import datetime
import math
import re

from .jcampdx import convert_token
from .vocab import GAMMA, LABEL_ALIASES, classify_experiment, dsp_group_delay, enum_label, parse_nucleus


def convert_def(text):
    """Leading number of a pulse-program definition such as 'nd0: 2'."""
    if not isinstance(text, str):
        return None
    tok = text.strip().split()
    return convert_token(tok[0]) if tok else None


class Params:
    def __init__(self, params):
        self.params = params

    def entry(self, f, name):
        return self.params.get(f, {}).get('parameters', {}).get(name)

    def v(self, f, name, default=None):
        e = self.entry(f, name)
        return default if e is None else e['value']

    def at(self, f, name, i, default=None):
        arr = self.v(f, name)
        if isinstance(arr, list) and 0 <= i < len(arr):
            return arr[i]
        return default

    def header(self, f, name, default=None):
        e = self.params.get(f, {}).get('header', {}).get(name)
        return default if e is None else e['value']


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _clean(d):
    """Drop None values (recursively in dicts) so the JSON stays readable."""
    if isinstance(d, dict):
        return {k: _clean(v) for k, v in d.items() if v is not None}
    if isinstance(d, list):
        return [_clean(v) for v in d]
    return d


SYMBOL_ARRAYS = {  # pulse-program symbol prefix -> (acqus array, unit)
    'cnst': ('CNST', None), 'plw': ('PLW', 'W'), 'pl': ('PL', 'dB'), 'spw': ('SPW', 'W'), 'sp': ('SPW', 'W'),
    'gpz': ('GPZ', '%'), 'gpx': ('GPX', '%'), 'gpy': ('GPY', '%'), 'in': ('IN', 's'), 'inp': ('INP', 's'),
    'd': ('D', 's'), 'p': ('P', 'us'), 'l': ('L', None), 'cpdprg': ('CPDPRG', None), 'spnam': ('SPNAM', None),
    'gpnam': ('GPNAM', None), 'spoffs': ('SPOFFS', 'Hz'), 'spoal': ('SPOAL', None),
}
SYMBOL_RE = re.compile(r'^([a-z]+?)(\d+)$')


def pulse_program_parameters(pp, P):
    """Each ';symbol : description' definition in the pulse program, with its acquired value."""
    out = []
    for sym, desc in (pp or {}).get('definitions', {}).items():
        m = SYMBOL_RE.match(sym)
        item = {'symbol': sym, 'description': desc}
        if m:
            prefix, idx = m.group(1), int(m.group(2))
            for pre in (prefix,) if prefix in SYMBOL_ARRAYS else ():
                arr, unit = SYMBOL_ARRAYS[pre]
                val = P.at('acqus', arr, idx)
                if val is not None:
                    item.update({'value': val, 'unit': unit, 'source': f'acqus:{arr}[{idx}]'})
        out.append(item)
    return out


def _pulse_for_channel(pp, P, channel):
    """90-degree high-power pulse for channel fN, found from the pulse program definitions."""
    pat = re.compile(rf'\bf{channel} channel\s*-\s*90 degree high power pulse', re.I)
    for sym, desc in (pp or {}).get('definitions', {}).items():
        m = SYMBOL_RE.match(sym)
        if m and m.group(1) == 'p' and pat.search(desc):
            v = P.at('acqus', 'P', int(m.group(2)))
            if v is not None:
                return v, f'acqus:P[{m.group(2)}] (pulseprogram: {sym} = "{desc}")'
    if channel == 1 and P.at('acqus', 'P', 1) is not None:
        return P.at('acqus', 'P', 1), 'acqus:P[1] (Bruker convention for the f1 90-degree pulse)'
    return None, None


def _channels(P):
    """Spectrometer channels f1..f8 from acqus: nucleus, basic and carrier frequency, offset."""
    out = []
    for k in range(1, 9):
        nuc = P.v('acqus', f'NUC{k}')
        if not isinstance(nuc, str) or nuc.lower() == 'off':
            continue
        out.append({'channel': f'f{k}', 'index': k, 'nucleus': nuc, 'basic_frequency_MHz': P.v('acqus', f'BF{k}'),
                    'carrier_frequency_MHz': P.v('acqus', f'SFO{k}'), 'offset_Hz': P.v('acqus', f'O{k}'),
                    'cpd_program': P.at('acqus', 'CPDPRG', k) or None})
    return out


def _decoupling(pp_text, P, channels):
    chans = sorted({int(c) for c in re.findall(r'cpds?\d*:f(\d)', pp_text or '')})
    out = []
    for c in chans:
        ch = next((x for x in channels if x['index'] == c), None)
        out.append({'channel': f'f{c}', 'nucleus': ch['nucleus'] if ch else P.v('acqus', f'NUC{c}'),
                    'cpd_program': P.at('acqus', 'CPDPRG', c), 'source': 'pulseprogram: cpd*:f%d statement' % c})
    return out


def _iso_from_epoch(s):
    if not isinstance(s, (int, float)) or s <= 0:
        return None
    return datetime.datetime.fromtimestamp(s, datetime.timezone.utc).isoformat()


def acquisition_dimension_files(params, by_path):
    """acqus, acqu2s, ... for the dimensions actually acquired. PARMODE (0 = 1D, 1 = 2D, ...) wins over
    leftover acquNs files: a 1D experiment created from a 2D parameter set keeps acqu2s (NP-MRD
    deposits with a fid and an acqu2s). Without PARMODE, a fid (not ser) means 1D."""
    present = ['acqus'] + [f'acqu{n}s' for n in range(2, 9) if f'acqu{n}s' in params]
    pm = (params.get('acqus', {}).get('parameters', {}).get('PARMODE') or {}).get('value')
    if isinstance(pm, int) and 0 <= pm < len(present):
        return present[:pm + 1]
    if 'fid' in by_path and 'ser' not in by_path:
        return present[:1]
    return present


def pulse_program_file(by_path, P):
    """The file holding the pulse program: 'pulseprogram' (TopSpin <= 3.x), else the library copy
    lists/pp/<PULPROG> or the C-preprocessed pulseprogram.precomp written by TopSpin 4.x."""
    name = P.v('acqus', 'PULPROG')
    for path in ('pulseprogram', f'lists/pp/{name}' if isinstance(name, str) else None, 'pulseprogram.precomp'):
        if path and path in by_path and (by_path[path].get('content') or {}).get('encoding') == 'text':
            return path
    return None


def _nus_schedule(by_path):
    """Sampled grid indices from a Bruker nuslist (one row per sampled point, one column per
    indirect dimension)."""
    f = by_path.get('nuslist')
    text = (f or {}).get('content', {}).get('text') if f else None
    if not text:
        return None
    rows = []
    for ln in text.splitlines():
        parts = ln.split()
        if parts and all(re.fullmatch(r'-?\d+', x) for x in parts):
            rows.append([int(x) for x in parts])
    return rows or None


def _software_from_title(title, release=None):
    """Acquisition software from the parameter-file title, e.g. 'Parameter file, TopSpin 3.5 pl 6',
    'Parameter file, TOPSPIN\t\tVersion 2.1' or 'Parameter file, XWIN-NMR 3.5'."""
    m = re.search(r'(TopSpin|TOPSPIN|XWIN-NMR|XWINNMR|UXNMR)\W*(?:Version\s*)?([\d.]+(?:\s*pl\s*\d+)?)?', title or '')
    if not m:
        return {'name': 'TopSpin', 'version': title, 'release': release, 'source': 'acqus:##TITLE'}
    name = 'XWIN-NMR' if 'XWIN' in m.group(1).upper() else ('UXNMR' if m.group(1).upper() == 'UXNMR' else 'TopSpin')
    return {'name': name, 'version': (m.group(2) or '').strip() or None, 'release': release, 'source': 'acqus:##TITLE'}


def _digital_filter(P):
    gd, src = dsp_group_delay(P.v('acqus', 'DSPFVS'), P.v('acqus', 'DECIM'), P.v('acqus', 'GRPDLY'))
    return {'mode': enum_label('DIGMOD', P.v('acqus', 'DIGMOD')), 'firmware_version': P.v('acqus', 'DSPFVS'),
            'decimation': P.v('acqus', 'DECIM'), 'group_delay_recorded': P.v('acqus', 'GRPDLY'),
            'group_delay_points': gd, 'group_delay_source': src}


def acquisition_model(by_path, params, P):
    dim_files = acquisition_dimension_files(params, by_path)
    ndim = len(dim_files)
    pp_path = pulse_program_file(by_path, P)
    pp = (by_path.get(pp_path) or {}).get('parsed') or {} if pp_path else {}
    pp_text = (by_path.get(pp_path) or {}).get('content', {}).get('text', '') if pp_path else ''
    nus_rows = _nus_schedule(by_path)
    channels = _channels(P)
    decoupling = _decoupling(pp_text, P, channels)
    dims = []
    for i, f in enumerate(dim_files):
        label = f'F{ndim - i}'
        nuc = P.v(f, 'NUC1')
        td = P.v(f, 'TD')
        sw_h = P.v(f, 'SW_h')
        d = {'label': label, 'role': 'direct' if i == 0 else 'indirect', 'parameter_file': f,
             'storage_axis': ndim - 1 - i, 'nucleus': parse_nucleus(nuc) or {'symbol': nuc},
             'time_domain_size': td, 'spectral_width_Hz': sw_h, 'spectral_width_ppm': P.v(f, 'SW'),
             'carrier_frequency_MHz': P.v(f, 'SFO1'), 'basic_frequency_MHz': P.v(f, 'BF1'),
             'carrier_offset_Hz': P.v(f, 'O1')}
        src = {'nucleus': f'{f}:NUC1', 'time_domain_size': f'{f}:TD', 'spectral_width_Hz': f'{f}:SW_h',
               'spectral_width_ppm': f'{f}:SW', 'carrier_frequency_MHz': f'{f}:SFO1',
               'basic_frequency_MHz': f'{f}:BF1', 'carrier_offset_Hz': f'{f}:O1'}
        if i == 0:
            d['complex_points'] = td // 2 if isinstance(td, int) else None
            d['acquisition_mode'] = enum_label('AQ_mod', P.v('acqus', 'AQ_mod'))
            if _num(sw_h) and _num(td):
                d['dwell_time_s'] = 1.0 / (2.0 * sw_h)
                d['acquisition_time_s'] = td / (2.0 * sw_h)
                d['fid_resolution_Hz'] = sw_h / (td / 2.0)
                src.update({'dwell_time_s': '1/(2*SW_h)', 'acquisition_time_s': 'TD/(2*SW_h)',
                            'fid_resolution_Hz': 'SW_h/(TD/2)'})
            d['decoupling'] = decoupling or None
        else:
            d['quadrature_detection'] = enum_label('FnMODE', P.v(f, 'FnMODE'))
            src['quadrature_detection'] = f'{f}:FnMODE'
            k = 0 if (ndim == 2 or i == ndim - 1) else 10          # in0/nd0 for F1, in10/nd10 for F2 of 3D
            in_k = P.at('acqus', 'IN', k)
            nd_k = _num(convert_def((pp or {}).get('definitions', {}).get(f'nd{k}')))
            d['increment_parameter_s'] = in_k
            d['increment_multiplier'] = nd_k
            sw_ok = _num(sw_h) and sw_h > 0
            if _num(in_k) and nd_k:
                d['increment_s'] = in_k * nd_k
                src['increment_s'] = f'acqus:IN[{k}] x nd{k} (pulse program definition in {pp_path})'
            elif sw_ok:
                # No pulse program (NP-MRD deposits, filtered uploads): the spectral width fixes the
                # increment; IN alone is wrong whenever nd > 1 (e.g. HSQC/HMBC with nd0 = 2).
                d['increment_s'] = 1.0 / sw_h
                src['increment_s'] = f'1/{f}:SW_h (pulse program not available)'
                if _num(in_k) and in_k > 0:
                    ratio = 1.0 / (in_k * sw_h)
                    if abs(ratio - round(ratio)) < 5e-3 and round(ratio) >= 1:
                        d['increment_multiplier'] = int(round(ratio))
                        src['increment_multiplier'] = f'inferred: 1/(acqus:IN[{k}] x {f}:SW_h) = {ratio:.4f}'
            elif _num(in_k):
                d['increment_s'] = in_k
                src['increment_s'] = f'acqus:IN[{k}] (nd{k} unknown, no spectral width)'
            if 'increment_s' in d and sw_ok:
                # IN is rounded to the console timing resolution, so allow 0.5 %
                d['increment_consistent_with_spectral_width'] = abs(d['increment_s'] * sw_h - 1) < 5e-3
            d['sampling'] = enum_label('FnTYPE', P.v('acqus', 'FnTYPE'))
            d['nus_time_domain_size'] = P.v(f, 'NusTD')
            if isinstance(P.v('acqus', 'FnTYPE'), int) and P.v('acqus', 'FnTYPE') == 2:
                nus = {'amount_percent': P.v('acqus', 'NusAMOUNT'), 'seed': P.v('acqus', 'NusSEED'),
                       'points': P.v('acqus', 'NusPOINTS'), 'list': P.v('acqus', 'NUSLIST'),
                       'grid_size': P.v(f, 'NusTD'), 'jitter': P.v('acqus', 'NusJSP'),
                       't2_sensitivity': P.v('acqus', 'NusT2')}
                if nus_rows and ndim == 2 and all(len(r) >= 1 for r in nus_rows):
                    nus['schedule'] = [r[0] for r in nus_rows]
                    nus['schedule_points'] = len(nus_rows)
                    nus['schedule_source'] = 'nuslist'
                elif nus_rows:      # nD: column order per indirect dimension not yet established
                    nus['schedule_rows'] = nus_rows
                    nus['schedule_source'] = 'nuslist (columns not assigned to dimensions)'
                nus['schedule_available'] = bool(nus_rows)
                if _num(td) and _num(P.v(f, 'NusTD')) and td >= P.v(f, 'NusTD'):
                    nus['full_grid_acquired'] = True      # FnTYPE says NUS, but every grid point was acquired
                d['nus'] = nus
                src['nus'] = 'acqus:NusAMOUNT, NusSEED, NusPOINTS, NUSLIST, NusJSP, NusT2; ' + f'{f}:NusTD; nuslist'
        # 90-degree pulse on the channel that carries this dimension's nucleus
        ch = next((c for c in channels if c['nucleus'] == nuc), None)
        if ch:
            d['channel'] = ch['channel']
            pw, psrc = _pulse_for_channel(pp, P, ch['index'])
            if pw is not None:
                d['pulse_width_90_us'] = pw
                src['pulse_width_90_us'] = psrc
                g = GAMMA.get(nuc)
                if g and pw > 0:
                    nu1 = 1.0 / (4.0 * pw * 1e-6)          # nutation frequency of a 90-degree pulse
                    d['rf_field'] = {'nutation_frequency_Hz': nu1, 'B1_T': 2 * math.pi * nu1 / (abs(g) * 1e6)}
                    src['rf_field'] = 'nu1 = 1/(4*p90); B1 = 2*pi*nu1/|gamma|'
        d['sources'] = src
        dims.append(_clean(d))

    pulprog = P.v('acqus', 'PULPROG')
    key, label, features = classify_experiment(pulprog, ndim)
    nuclei = [d['nucleus'].get('symbol') for d in dims]
    bf_h = next((c['basic_frequency_MHz'] for c in channels if c['nucleus'] == '1H'), None)
    b0 = 2 * math.pi * bf_h * 1e6 / (GAMMA['1H'] * 1e6) if _num(bf_h) else None
    probe = P.v('acqus', 'PROBHD')
    probe_id, probe_name = None, None
    if isinstance(probe, str):
        m = re.match(r'^\s*(\S+)\s*\((.*)\)\s*$', probe)
        probe_id, probe_name = (m.group(1), m.group(2)) if m else (None, probe)
    info = ((by_path.get('uxnmr.info') or {}).get('parsed') or {}).get('fields', {})
    version = P.header('acqus', 'TITLE')
    mixing = next((it for it in pulse_program_parameters(pp, P) if 'mixing' in it['description'].lower()), None)
    coupling = [it for it in pulse_program_parameters(pp, P)
                if re.search(r'J\(|coupling', it['description']) and it['symbol'].startswith('cnst')]
    out = {
        'dimensionality': ndim,
        'parameter_mode': P.v('acqus', 'PARMODE'),
        'pulse_program': pulprog,
        'pulse_program_title': pp.get('name'),
        'pulse_program_directives': pp.get('directives') or None,
        'pulse_program_references': pp.get('references') or None,
        'pulse_program_parameters': pulse_program_parameters(pp, P) or None,
        'experiment': {'key': key, 'label': label, 'nuclei': nuclei,
                       'display_name': (('-'.join(nuclei) + ' ') if ndim > 1 else (nuclei[0] + ' ' if nuclei and nuclei[0] else '')) + label,
                       'pulse_sequence_features': features, 'experiment_name': P.v('acqus', 'EXP')},
        'started': _iso_from_epoch(P.v('acqus', 'DATE')),
        'number_of_scans': P.v('acqus', 'NS'),
        'number_of_dummy_scans': P.v('acqus', 'DS'),
        'receiver_gain': P.v('acqus', 'RG'),
        'relaxation_delay_s': P.at('acqus', 'D', 1),
        'mixing_time': mixing,
        'coupling_constants': coupling or None,
        'temperature_K': P.v('acqus', 'TE'),
        'spinning_rate_Hz': P.v('acqus', 'RO'),
        'solvent': P.v('acqus', 'SOLVENT'),
        'sample_position': P.v('acqus', 'AUTOPOS'),
        'automation_program': P.v('acqus', 'AUNM'),
        'operator': P.header('acqus', 'OWNER'),
        'digital_filter': _digital_filter(P),
        'pulse_program_source': pp_path,
        'raw_data': {'file': 'ser' if 'ser' in by_path else ('fid' if 'fid' in by_path else None),
                     'data_type': enum_label('DTYPA', P.v('acqus', 'DTYPA')),
                     'byte_order': enum_label('BYTORDA', P.v('acqus', 'BYTORDA'))},
        'channels': channels,
        'dimensions': dims,
        'instrument': {'vendor': 'Bruker BioSpin', 'name': P.v('acqus', 'INSTRUM'),
                       'system': info.get('System'), 'description': info.get('Description'),
                       'proton_frequency_MHz': bf_h, 'magnetic_field_T': b0,
                       'probe_id': probe_id, 'probe_name': probe_name,
                       'probe_is_cryoprobe': bool(probe_name and re.match(r'^(CP|Cryo|Prodigy)', probe_name, re.I)) if probe_name else None,
                       'probe_is_inverse': bool(probe_name and re.search(r'\b(TCI|TXI|BBI|QCI|TXO)\b', probe_name)) if probe_name else None,
                       'location': info.get('Location')},
        'software': _software_from_title(version, info.get('Release')),
        'sources': {'number_of_scans': 'acqus:NS', 'number_of_dummy_scans': 'acqus:DS', 'receiver_gain': 'acqus:RG',
                    'relaxation_delay_s': 'acqus:D[1]', 'temperature_K': 'acqus:TE', 'spinning_rate_Hz': 'acqus:RO (MASR, the magic-angle spinning rate, is not used for liquids probes)',
                    'solvent': 'acqus:SOLVENT', 'started': 'acqus:DATE (seconds since 1970, UTC)',
                    'magnetic_field_T': '2*pi*BF(1H)/gamma(1H)', 'pulse_program': 'acqus:PULPROG'},
    }
    return _clean(out)


def processing_model(by_path, params, P, acq):
    out = []
    procnos = sorted({p.split('/')[1] for p in by_path if p.startswith('pdata/') and p.count('/') == 2},
                     key=lambda s: int(s) if s.isdigit() else 0)
    jres = acq.get('experiment', {}).get('key') == 'JRES'
    for pn in procnos:
        base = f'pdata/{pn}'
        procs = f'{base}/procs'
        if procs not in params:
            continue
        data_files = [p for p in by_path if p.startswith(base + '/') and by_path[p]['role'].startswith('processed_data')]
        nd = max((2 if by_path[p]['role'] == 'processed_data_2d' else 3 if by_path[p]['role'] == 'processed_data_3d' else 1)
                 for p in data_files) if data_files else 0
        pfiles = [procs] + [f'{base}/proc{n}s' for n in range(2, nd + 1)]
        used_from = ((by_path.get(f'{base}/used_from') or {}).get('parsed') or {}).get('parameters', {})
        derived = {k: v['value'] for k, v in used_from.items()} if used_from else None
        dims = []
        for i, f in enumerate(pfiles):
            si, sf, swp, off = P.v(f, 'SI'), P.v(f, 'SF'), P.v(f, 'SW_p'), P.v(f, 'OFFSET')
            label = P.v(f, 'AXNAME') or f'F{nd - i}'
            d = {'label': label, 'role': 'direct' if i == 0 else 'indirect', 'parameter_file': f,
                 'storage_axis': nd - 1 - i, 'nucleus': parse_nucleus(P.v(f, 'AXNUC')) or {'symbol': P.v(f, 'AXNUC')},
                 'size': si, 'reference_frequency_MHz': sf, 'spectral_width_Hz': swp, 'offset_ppm': off}
            if all(_num(x) for x in (si, sf, swp, off)) and si > 0 and sf > 0:
                step = swp / sf / si
                d['spectral_width_ppm'] = swp / sf
                d['axis_ppm'] = {'first': off, 'last': off - step * (si - 1), 'step': -step,
                                 'rule': 'ppm[i] = OFFSET - i * SW_p / (SF * SI), i = 0 .. SI-1'}
                d['axis_Hz'] = {'first': off * sf, 'last': (off - step * (si - 1)) * sf, 'step': -step * sf,
                                'rule': 'Hz[i] = ppm[i] * SF (offset from the reference frequency SF)'}
            d['preferred_axis_unit'] = 'Hz' if (jres and i == 1) else 'ppm'
            acq_file = 'acqus' if i == 0 else f'acqu{i + 1}s'
            bf = P.v(acq_file, 'BF1')
            if P.v(f, 'SR') is not None:
                d['reference_shift_Hz'] = P.v(f, 'SR')
            elif _num(sf) and _num(bf) and not (jres and i == 1):
                d['reference_shift_Hz'] = (sf - bf) * 1e6
                d.setdefault('derived', {})['reference_shift_Hz'] = f'SR = (SF - BF1) * 1e6 with BF1 from {acq_file}'
            d['phase_correction'] = {'mode': enum_label('PH_mod', P.v(f, 'PH_mod')),
                                     'zero_order_deg': P.v(f, 'PHC0'), 'first_order_deg': P.v(f, 'PHC1')}
            wdw = P.v(f, 'WDW')
            d['window_function'] = {'type': enum_label('WDW', wdw), 'line_broadening_Hz': P.v(f, 'LB'),
                                    'gaussian_broadening': P.v(f, 'GB'), 'sine_bell_shift': P.v(f, 'SSB'),
                                    'trapezoid_TM1': P.v(f, 'TM1'), 'trapezoid_TM2': P.v(f, 'TM2')}
            d['fourier_transform'] = {'mode': enum_label('FT_mod', P.v(f, 'FT_mod')),
                                      'size': P.v(f, 'FTSIZE'), 'reverse': P.v(f, 'REVERSE'),
                                      'first_point_factor': P.v(f, 'FCOR')}
            if i > 0:
                d['fourier_transform']['indirect_mode'] = enum_label('MC2', P.v(f, 'MC2'))
            d['baseline_correction'] = {'fid_mode': enum_label('BC_mod', P.v(f, 'BC_mod')),
                                        'spectrum_abs_order': P.v(f, 'ABSG'),
                                        'abs_region_ppm': [P.v(f, 'ABSF1'), P.v(f, 'ABSF2')]}
            d['linear_prediction'] = {'mode': enum_label('ME_mod', P.v(f, 'ME_mod')), 'coefficients': P.v(f, 'NCOEF'),
                                      'points': P.v(f, 'LPBIN'), 'TDoff': P.v(f, 'TDoff')}
            d['time_domain_used'] = P.v(f, 'TDeff')
            d['strip'] = {'start': P.v(f, 'STSR'), 'size': P.v(f, 'STSI')}
            d['group_delay_compensation'] = P.v(f, 'PKNL')
            d['sources'] = {'size': f'{f}:SI', 'reference_frequency_MHz': f'{f}:SF', 'spectral_width_Hz': f'{f}:SW_p',
                            'offset_ppm': f'{f}:OFFSET', 'reference_shift_Hz': f'{f}:SR', 'nucleus': f'{f}:AXNUC'}
            dims.append(_clean(d))
        ph_modes = [d.get('phase_correction', {}).get('mode', {}).get('label') for d in dims]
        if 'mc' in ph_modes or 'ps' in ph_modes:
            value_type = 'magnitude' if 'mc' in ph_modes else 'power'
        else:
            value_type = 'real (phase-sensitive)'
        kind = {1: '1D spectrum', 2: '2D spectrum', 3: '3D spectrum'}.get(nd, 'no processed data')
        projection = None
        if derived and nd == 1 and acq.get('dimensionality', 1) > 1:
            details = str(derived.get('DETAILS', ''))
            kind = '1D projection' if 'projection' in details.lower() else '1D row/column'
            projection = {'details': details, 'axis': P.v(procs, 'AXNAME'),
                          'method': 'positive projection' if 'positive projection' in details.lower()
                          else 'negative projection' if 'negative projection' in details.lower()
                          else 'sum projection' if 'sum' in details.lower() else details,
                          'source_procno': derived.get('PROCNO')}
        audit = ((by_path.get(f'{base}/auditp.txt') or {}).get('parsed') or {}).get('entries', [])
        history = [_clean({'number': e['number'], 'when': e['when'], 'process': e['process'], 'version': e['version'],
                           'action': e.get('action'), 'details': _details(e.get('what')),
                           'data_md5': (e.get('data_hashes') or [{}])[-1].get('md5')})
                   for e in audit]
        data = []
        for p in sorted(data_files):
            b = by_path[p].get('binary') or {}
            data.append(_clean({'file': p, 'component': (b.get('component') or {}).get('code'),
                                'component_per_dimension': {k: v for k, v in (b.get('component') or {}).items() if k != 'code'} or None,
                                'shape': b.get('shape'), 'sha256': by_path[p]['sha256']}))
        title = ((by_path.get(f'{base}/title') or {}).get('parsed') or {}).get('title')
        ptitle = P.header(procs, 'TITLE')
        m = re.search(r'(TopSpin|TOPSPIN|XWIN-NMR|XWINNMR)\W*(?:Version\s*)?([\d.]+(?:\s*pl\s*\d+)?)', ptitle or '')
        software = ({'name': 'XWIN-NMR' if 'XWIN' in m.group(1).upper() else 'TopSpin', 'version': m.group(2).strip(),
                     'source': f'{procs}:##TITLE'} if m else None)
        out.append(_clean({
            'procno': int(pn) if pn.isdigit() else pn, 'path': base, 'title': title, 'dimensionality': nd,
            'software': software,
            'kind': kind, 'value_type': value_type,
            'tilted': P.v(procs, 'TILT') if nd > 1 else None,
            'symmetrization': enum_label('SYMM', P.v(procs, 'SYMM')) if nd > 1 else None,
            'intensity_scaling_exponent': P.v(procs, 'NC_proc'),
            'projection': projection, 'derived_from': derived,
            'dimensions': dims, 'data': data, 'history': history or None}))
    return out


def _details(what):
    """Audit 'what' text without the first line and without hash lines."""
    if not what:
        return None
    lines = [ln.strip() for ln in what.strip().splitlines()[1:]]
    keep = [ln for ln in lines if ln and 'hash MD5' not in ln and not re.match(r'^([0-9A-F]{2} ){15}[0-9A-F]{2}$', ln)]
    return ' '.join(keep) or None


def build_dataset_model(by_path, params, context, integrity):
    P = Params(params)
    acq = acquisition_model(by_path, params, P)
    proc = processing_model(by_path, params, P, acq)
    model = {'acquisition': acq, 'processing': proc}
    if context.get('experiment_label'):
        allowed = LABEL_ALIASES.get(str(context['experiment_label']).upper(), set())
        ok = acq['experiment']['key'] in allowed
        model['context_check'] = {'experiment_label': context['experiment_label'],
                                  'inferred_experiment': acq['experiment']['key'], 'consistent': ok}
        integrity['checks'].append({'check': 'experiment label from the dataset dictionary matches the pulse program',
                                    'ok': ok, 'detail': f'{context["experiment_label"]} vs {acq["experiment"]["key"]} '
                                                         f'({acq.get("pulse_program")})'})
    return model
