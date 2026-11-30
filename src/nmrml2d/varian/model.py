"""Vendor-neutral description of a VnmrJ dataset, derived from the parsed procpar, fid and log.

The block has the same keys as the Bruker one (nmrml2d.bruker.model) wherever the meaning is the
same, so that the nmrML writer and the RDF export can read either. Every derived value records
where it came from in a parallel 'sources' map ("procpar:sw1", "1/sw1", "fid header: S_DDR", ...).

VnmrJ conventions used here (evidence in spec/drafts/varian-mapping.md):
* A parameter marked not active (displayed as 'n') is not used by acquisition or processing:
  temp inactive = no temperature regulation; lb, gf, sb ... inactive = weighting not applied.
* np counts real + imaginary values (like Bruker TD); complex points = np/2; at = np/(2 sw).
* The indirect dimension has ni complex increments of 1/sw1 (1/(2 sw1) for TPPI, phase = 3);
  each increment holds one FID per value of the phase array, phase fastest.
* Spectral axes: the right edge (lowest frequency) of a spectrum is at rfp - rfl Hz relative to
  reffrq; the carrier sits sw/2 above it. First point (highest frequency) = rfp - rfl + sw.
"""
import datetime
import math
import re

from .vocab import (ACQSTATUS_DONE, ACQSTATUS_DONE_VERIFIED, ACQSTATUS_WARNINGS, AXIS_UNITS, DISPLAY_MODES, DMM,
                    GAMMA, HSQC_FAMILY, LABEL_ALIASES, classify_experiment, parse_nucleus)


class Params:
    """Access to the parsed procpar."""

    def __init__(self, parsed):
        self.p = (parsed or {}).get('parameters', {})

    def has(self, name):
        return name in self.p

    def entry(self, name):
        return self.p.get(name)

    def v(self, name, default=None, index=0):
        e = self.p.get(name)
        if e is None or index >= len(e['values']):
            return default
        return e['values'][index]

    def vals(self, name):
        e = self.p.get(name)
        return list(e['values']) if e else None

    def active(self, name):
        e = self.p.get(name)
        return None if e is None else e['active']

    def num(self, name, default=None):
        x = self.v(name)
        return x if isinstance(x, (int, float)) and not isinstance(x, bool) else default

    def s(self, name, default=None):
        x = self.v(name)
        return x if isinstance(x, str) else default

    def active_num(self, name):
        """Value if the parameter exists and is active, else None."""
        return self.num(name) if self.active(name) else None


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _clean(d):
    if isinstance(d, dict):
        return {k: _clean(v) for k, v in d.items() if v is not None}
    if isinstance(d, list):
        return [_clean(v) for v in d]
    return d


def _vnmr_time(s):
    """'20240523T234113' -> '2024-05-23T23:41:13' (spectrometer local time, no zone)."""
    if not isinstance(s, str) or not re.match(r'^\d{8}T\d{6}$', s.strip()):
        return None
    try:
        return datetime.datetime.strptime(s.strip(), '%Y%m%dT%H%M%S').isoformat()
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Channels and nuclei
# ---------------------------------------------------------------------------
CHANNELS = [  # name, nucleus param, frequency, offset, power, decoupler mode, modulation, sequence
    ('tn', 'tn', 'sfrq', 'tof', 'tpwr', None, None, None),
    ('dn', 'dn', 'dfrq', 'dof', 'dpwr', 'dm', 'dmm', 'dseq'),
    ('dn2', 'dn2', 'dfrq2', 'dof2', 'dpwr2', 'dm2', 'dmm2', 'dseq2'),
    ('dn3', 'dn3', 'dfrq3', 'dof3', 'dpwr3', 'dm3', 'dmm3', 'dseq3'),
]
REFSOURCE_CHANNEL = {'sfrq': 'tn', 'dfrq': 'dn', 'dfrq2': 'dn2', 'dfrq3': 'dn3'}
AXIS_CHANNEL = {'p': 'tn', 'd': 'dn', '1': 'dn', '2': 'dn2', '3': 'dn3'}


def _channels(P):
    out = []
    for idx, (ch, nuc_p, frq_p, off_p, pwr_p, dm_p, dmm_p, seq_p) in enumerate(CHANNELS, 1):
        nuc = P.s(nuc_p)
        frq = P.num(frq_p)
        if not nuc or not frq:
            continue
        off = P.num(off_p, 0)
        c = {'channel': ch, 'index': idx, 'nucleus': (parse_nucleus(nuc) or {}).get('symbol', nuc),
             'vnmrj_nucleus': nuc, 'carrier_frequency_MHz': frq, 'offset_Hz': off,
             'basic_frequency_MHz': frq - off * 1e-6, 'power_dB': P.num(pwr_p),
             'sources': {'nucleus': f'procpar:{nuc_p}', 'carrier_frequency_MHz': f'procpar:{frq_p}',
                         'offset_Hz': f'procpar:{off_p}', 'power_dB': f'procpar:{pwr_p}',
                         'basic_frequency_MHz': f'{frq_p} - {off_p}*1e-6 (frequency at zero offset)'}}
        if dm_p and P.has(dm_p):
            dm, dmm = P.s(dm_p, ''), P.s(dmm_p, '')
            c['decoupler_mode'] = dm
            c['decoupler_modulation'] = dmm
            c['decoupler_sequence'] = P.s(seq_p) or None
            c['decoupled_during_acquisition'] = bool(dm) and dm[-1].lower() == 'y'
            c['sources'].update({'decoupler_mode': f'procpar:{dm_p}', 'decoupler_modulation': f'procpar:{dmm_p}',
                                 'decoupled_during_acquisition': f'last letter of {dm_p} (the acquisition status period)'})
        out.append(_clean(c))
    return out


def _decoupling(channels):
    out = []
    for c in channels:
        if not c.get('decoupled_during_acquisition'):
            continue
        dmm = (c.get('decoupler_modulation') or '')[-1:].lower()
        out.append(_clean({'channel': c['channel'], 'nucleus': c['nucleus'],
                           'modulation': {'code': dmm, 'label': DMM.get(dmm), 'label_verified': False} if dmm else None,
                           'cpd_program': c.get('decoupler_sequence') if dmm == 'p' else None,
                           'source': f'procpar:dm{c["channel"][2:]} = {c.get("decoupler_mode")!r} (last letter = '
                                     f'acquisition), dmm{c["channel"][2:]} = {c.get("decoupler_modulation")!r}'}))
    return out


def _rf_field(nucleus, pw90_us):
    g = GAMMA.get(nucleus)
    if not g or not _num(pw90_us) or pw90_us <= 0:
        return None
    nu1 = 1.0 / (4.0 * pw90_us * 1e-6)
    return {'nutation_frequency_Hz': nu1, 'B1_T': 2 * math.pi * nu1 / (abs(g) * 1e6)}


# ---------------------------------------------------------------------------
# Indirect dimensions: nucleus, quadrature detection, sampling
# ---------------------------------------------------------------------------

def _indirect_channel(P, k, integrity):
    """Which channel (tn/dn/dn2/dn3) carries indirect dimension k (1 = ni, 2 = ni2). Three pieces
    of evidence: refsource<k>, the k-th letter of axis, and apptype (homo2D / hetero2D)."""
    suffix = str(k)
    ev = {}
    rs = P.s('refsource' + suffix)
    if rs:
        ev['refsource' + suffix] = rs
    axis = P.s('axis') or ''
    if len(axis) > k:
        ev['axis'] = axis
    app = P.s('apptype')
    if app:
        ev['apptype'] = app
    votes = []
    if rs in REFSOURCE_CHANNEL:
        votes.append(('refsource' + suffix, REFSOURCE_CHANNEL[rs]))
    if len(axis) > k and axis[k] in AXIS_CHANNEL:
        votes.append(('axis', AXIS_CHANNEL[axis[k]]))
    if k == 1 and app:
        if app.lower().startswith('homo'):
            votes.append(('apptype', 'tn'))
        elif app.lower().startswith('hetero'):
            votes.append(('apptype', 'dn'))
    chosen = votes[0][1] if votes else 'tn'
    consistent = len({v for _, v in votes}) <= 1
    if votes:
        integrity['checks'].append({
            'check': f'indirect dimension {k} nucleus: refsource{k}, axis and apptype agree', 'ok': consistent,
            'detail': ', '.join(f'{a} -> {b}' for a, b in votes)})
    basis = (f'{votes[0][0]} ({", ".join(f"{a}={ev.get(a)!r}" for a, _ in votes)})' if votes
             else 'no refsource/axis/apptype: transmitter assumed')
    return chosen, basis, ev, consistent


def _coef_list(s):
    try:
        return [float(x) for x in s.split()] if isinstance(s, str) and s.strip() else None
    except ValueError:
        return None


def quadrature_detection(P, k):
    """F1 (k=1) or F2 (k=2) quadrature detection from the phase array and the f<k>coef matrix.

    Rule (VnmrJ):
      phase = 1,2 and f<k>coef combines the real parts of both FIDs into Re and the imaginary
          parts into Im (e.g. '1 0 1 0 0 -1 0 1', '1 0 -1 0 0 1 0 1'): echo-antiecho
          (gradient sign switched between the two FIDs, gHSQCAD/gHMBCAD/gH2BC: icosel = -1 for phase 2)
      phase = 1,2 otherwise (f<k>coef empty or '1 0 0 0 0 0 -1 0': Re from FID 1, Im from FID 2): States
      phase = 3: TPPI
      phase = 1 (single value) with ni > 1: one FID per increment; frequency discrimination, if any,
          comes from gradient coherence selection (magnitude mode, like Bruker's QF)
    """
    suffix = '' if k == 1 else str(k)
    phase = P.vals('phase' + suffix)
    coef_name = f'f{k}coef'
    coef = _coef_list(P.s(coef_name))
    src = f'procpar:phase{suffix} = {phase}' + (f', {coef_name} = {P.s(coef_name)!r}' if P.has(coef_name) else '')
    out = {'phase_array': phase, 'coefficients': coef, 'source': src, 'label_verified': False}
    ph = sorted(int(x) for x in phase if isinstance(x, (int, float))) if phase else []
    if ph == [1, 2]:
        if coef and len(coef) == 8:
            re_parts = coef[0] != 0 and coef[2] != 0 and coef[1] == 0 and coef[3] == 0
            im_parts = coef[5] != 0 and coef[7] != 0 and coef[4] == 0 and coef[6] == 0
            states = coef[0] != 0 and coef[6] != 0 and all(coef[i] == 0 for i in (1, 2, 3, 4, 5, 7))
            if re_parts and im_parts:
                out.update(label='Echo-Antiecho', basis='phase = 1,2 with f%dcoef combining the real parts of both '
                                                        'FIDs into Re and the imaginary parts into Im' % k)
            elif states:
                out.update(label='States', basis='phase = 1,2 (hypercomplex); f%dcoef takes Re from FID 1 and Im from '
                                                 'FID 2' % k)
            else:
                out.update(label='undefined', basis=f'phase = 1,2 with an f{k}coef pattern that is neither States nor '
                                                    'echo-antiecho')
        else:
            out.update(label='States', basis='phase = 1,2 (hypercomplex) and no f%dcoef: VnmrJ processes as States' % k)
    elif ph == [3]:
        out.update(label='TPPI', basis=f'phase{suffix} = 3')
    elif ph == [1] or not ph:
        out.update(label='QF', basis=('single phase value' if ph else f'no phase{suffix} array') +
                   ': one FID per increment, no hypercomplex pair (magnitude-mode / gradient-selected data)')
    else:
        out.update(label='undefined', basis=f'phase{suffix} array {phase} not recognised')
    if P.has('fadflg'):
        out['fad'] = {'fadflg': P.s('fadflg'),
                      'note': 'OpenVnmrJ NOESY.c, gHSQCAD.c, gHMBCAD.c and gH2BC.c add 180 degrees to the t1 pulse '
                              'and to the receiver on odd increments whatever fadflg says (States-TPPI / FAD, axial '
                              'peaks moved to the F1 edge); because the receiver is inverted too, the stored data '
                              'need no alternating-sign correction (unlike Bruker States-TPPI data)'}
    return out


def sampling_model(P, k, ni, rows_per_increment, acquired_rows, schedule, integrity):
    """Uniform or non-uniform (sparse) sampling of indirect dimension k."""
    flags = {}
    for name in ('sampling', 'SPARSE', 'sparse', 'nus', 'NUS'):
        if P.has(name):
            flags[name] = {'value': P.v(name), 'active': P.active(name)}
    requested = False
    for name, f in flags.items():
        val = str(f['value']).strip().lower()
        if f['active'] and val in ('s', 'sparse', 'y', 'yes', 'nus', 'non-uniform'):
            requested = True
    density = P.num('CSdensity') if P.active('CSdensity') else None
    out = {'sparse_sampling_requested': requested, 'flags': flags or None}
    acquired_increments = acquired_rows // rows_per_increment if rows_per_increment and acquired_rows is not None else None
    expected = int(round(ni * density / 100.0)) if requested and density and ni else None
    nus = False
    reasons = []
    if schedule is not None:
        nus = schedule.get('points', 0) < (ni or 0)
        reasons.append(f'sampling.sch lists {schedule.get("points")} of {ni} increments')
    if requested and density is not None and density < 100:
        nus = True
        reasons.append(f'CSdensity = {density} %')
    if acquired_increments is not None and ni and acquired_increments < ni and requested:
        nus = True
        reasons.append(f'the fid holds {acquired_increments} of {ni} increments')
    if nus:
        out['label'] = 'non-uniform_sampling'
        out['basis'] = '; '.join(reasons)
    else:
        out['label'] = 'uniform'
        if requested:
            out['basis'] = ('sparse sampling selected (' + ', '.join(f'{n} = {f["value"]!r}' for n, f in flags.items()) +
                            f') but CSdensity = {density} % and the fid holds all {ni} increments: '
                            'every grid point was acquired, i.e. uniform sampling')
        else:
            out['basis'] = 'no sparse-sampling flag set'
    out['expected_increments'] = expected
    out['acquired_increments'] = acquired_increments
    nusd = None
    if nus or requested:
        nusd = _clean({'density_percent': density, 'seed': P.num('CSseed'), 'schedule_type': P.s('CStype'),
                       'weighting': P.s('CSshape'), 'reconstruction': P.s('CSreconmethod'),
                       'schedule_file': 'sampling.sch' if schedule is not None else None,
                       'schedule': schedule.get('schedule') if schedule else None,
                       'sources': {'density_percent': 'procpar:CSdensity', 'seed': 'procpar:CSseed',
                                   'schedule_type': 'procpar:CStype', 'weighting': 'procpar:CSshape',
                                   'reconstruction': 'procpar:CSreconmethod'}})
    if nus and schedule is None:
        integrity['warnings'].append(f'indirect dimension {k} is non-uniformly sampled but the sampling schedule '
                                     '(sampling.sch) is not in the folder: the sampled t1 values are unknown')
        integrity['checks'].append({'check': 'sampling schedule present for non-uniformly sampled data', 'ok': False,
                                    'detail': out['basis']})
    return _clean(out), nusd


# ---------------------------------------------------------------------------
# Acquisition
# ---------------------------------------------------------------------------

def _software(P):
    pv = P.s('parver')
    if pv:
        m = re.match(r'^\s*(\S+)\s+VERSION\s+(\S+)(?:\s+REVISION\s+(\S+))?', pv, re.I)
        if m:
            return {'name': m.group(1), 'version': m.group(2), 'revision': m.group(3), 'release': pv,
                    'source': 'procpar:parver'}
        return {'name': pv.split()[0], 'release': pv, 'source': 'procpar:parver'}
    return {'name': 'VnmrJ', 'name_inferred': True, 'version': None,
            'source': 'parver absent: software name assumed from the procpar format (VnmrJ or a predecessor); '
                      'version unknown'}


def _instrument(P, channels, fid_desc):
    h1 = next((c for c in channels if c['nucleus'] == '1H'), None)
    bf_h = h1['basic_frequency_MHz'] if h1 else None
    probe = P.s('probe_')
    console = P.s('console')
    ddr = ((fid_desc or {}).get('status_bits') or {}).get('S_DDR')
    out = {'vendor': 'Agilent/Varian', 'console': console, 'name': P.s('systemname_'),
           'proton_frequency_MHz': bf_h,
           'nominal_proton_frequency_MHz': P.num('h1freq'),
           'magnetic_field_T': 2 * math.pi * bf_h * 1e6 / (GAMMA['1H'] * 1e6) if bf_h else None,
           'probe_name': probe or None,
           'probe_is_cryoprobe': True if probe and re.search(r'cold|cryo', probe, re.I) else None,
           'digital_receiver': ddr,
           'rf_channels': P.num('numrfch'),
           'lock_frequency_MHz': P.num('lockfreq_'),
           'sources': {'console': 'procpar:console', 'name': 'procpar:systemname_ (host name - spectrometer)',
                       'proton_frequency_MHz': f'{h1["sources"]["basic_frequency_MHz"]} of the 1H channel' if h1 else None,
                       'nominal_proton_frequency_MHz': 'procpar:h1freq',
                       'magnetic_field_T': '2*pi*f(1H)/gamma(1H)', 'probe_name': 'procpar:probe_',
                       'probe_is_cryoprobe': "probe_ name contains 'cold' or 'cryo' (absent otherwise: unknown)",
                       'digital_receiver': 'fid file header status bit S_DDR'}}
    return _clean(out)


def _times(P, log):
    run, sub, comp = _vnmr_time(P.s('time_run')), _vnmr_time(P.s('time_submitted')), _vnmr_time(P.s('time_complete'))
    out = {'started': run, 'submitted': sub, 'completed': None,
           'sources': {'started': 'procpar:time_run (spectrometer local time, no time zone)',
                       'submitted': 'procpar:time_submitted'}}
    if log and log.get('final_state') == 'completed' and log.get('ended'):
        out['completed'] = log['ended']
        out['sources']['completed'] = "log: 'Acquisition complete' entry"
    elif comp and run and comp > run and not log:
        out['completed'] = comp
        out['sources']['completed'] = 'procpar:time_complete'
    if log and log.get('final_state') != 'completed':
        last = log.get('ended') or ((log.get('block_size_completions') or {}).get('last') or {}).get('when')
        out['ended'] = last
        out['end_state'] = log.get('final_state')
        out['sources']['ended'] = 'log: last entry (no "Acquisition complete")'
    if not run:
        d = P.s('date')
        try:
            out['started'] = datetime.datetime.strptime(' '.join(d.split()), '%b %d %Y').date().isoformat() if d else None
            out['sources']['started'] = 'procpar:date (day only)'
        except ValueError:
            out['started'] = None
    return out


def _mixing_time(P, key):
    choice = None
    if key in ('NOESY', 'NOESY_1D', 'NOESY_1D_SELECTIVE'):
        choice = ('mixN', 'NOESY mixing time')
    elif key in ('ROESY', 'ROESY_1D_SELECTIVE'):
        choice = ('mixT', 'ROESY spin-lock mixing time')
    elif key in ('TOCSY', 'TOCSY_1D_SELECTIVE', 'HSQC_TOCSY'):
        choice = ('mixT', 'TOCSY spin-lock mixing time')
    if choice and not P.has(choice[0]) and P.has('mix'):
        choice = ('mix', 'mixing time')
    if not choice or not P.has(choice[0]):
        return None
    return {'symbol': choice[0], 'description': choice[1], 'value': P.num(choice[0]), 'unit': 's',
            'source': f'procpar:{choice[0]}'}


HETERO_KEYS = {'HSQC', 'HSQC_EDITED', 'HSQC_TOCSY', 'HMQC', 'HMBC', 'H2BC'}


def _couplings(P, key):
    if key not in HETERO_KEYS:
        return None
    out = []
    if P.has('j1xh'):
        out.append({'symbol': 'j1xh', 'description': 'one-bond heteronuclear coupling constant J(XH)',
                    'value': P.num('j1xh'), 'unit': 'Hz', 'source': 'procpar:j1xh'})
    if key in ('HMBC', 'H2BC') and P.has('jnxh'):
        out.append({'symbol': 'jnxh', 'description': 'long-range heteronuclear coupling constant nJ(XH)',
                    'value': P.num('jnxh'), 'unit': 'Hz', 'source': 'procpar:jnxh'})
    return out or None


def array_groups(array):
    """'phase' -> [['phase']]; '(pw,d1),phase' -> [['pw', 'd1'], ['phase']] (parenthesised parameters are
    arrayed jointly and count once)."""
    groups, depth, cur, buf = [], 0, [], ''
    for ch in (array or ''):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if buf.strip():
                cur.append(buf.strip())
            buf = ''
            if depth == 0 and cur:
                groups.append(cur)
                cur = []
        elif ch == ',' and depth == 0:
            if buf.strip():
                groups.append([buf.strip()])
            buf = ''
        elif ch == ',':
            if buf.strip():
                cur.append(buf.strip())
            buf = ''
        else:
            buf += ch
    if buf.strip():
        groups.append([buf.strip()])
    return groups


def _check_arraydim(P, groups, ni_list, phase_counts, integrity):
    """arraydim = product of the ni of each indirect dimension x the length of every array group."""
    expected, parts = 1, []
    for k, ni in ni_list:
        expected *= ni
        parts.append(f'ni{"" if k == 1 else k} {ni}')
    for g in groups:
        n = len(P.vals(g[0]) or [])
        if n:
            expected *= n
            parts.append(f'{"/".join(g)} {n}')
    arraydim = P.num('arraydim')
    if arraydim is not None:
        integrity['checks'].append({'check': 'arraydim = product of ni and of the arrayed parameter lengths',
                                    'ok': arraydim == expected,
                                    'detail': f'arraydim {arraydim}; {" x ".join(parts) or "no arrays"} = {expected}'})


def acquisition_model(by_path, P, fid_desc, log, schedule, integrity):
    seqfil, pslabel = P.s('seqfil'), P.s('pslabel')
    ni_list = []
    for k, name in ((1, 'ni'), (2, 'ni2'), (3, 'ni3')):
        n = P.num(name)
        if isinstance(n, (int, float)) and n > 1:
            ni_list.append((k, int(n)))
    ndim = 1 + len(ni_list)
    channels = _channels(P)
    by_ch = {c['channel']: c for c in channels}
    key, label, features, rule = classify_experiment(seqfil, pslabel, ndim)
    mult = P.num('mult')
    if key == 'HSQC' and HSQC_FAMILY.match(seqfil or '') and mult == 2:
        key, label = 'HSQC_EDITED', 'multiplicity-edited HSQC'
        rule += "; mult = 2 (gHSQCAD.c: mult > 0.5 inserts the editing delay with a mult*pw = 180-degree 1H pulse)"
    if P.s('satmode', '').lower().startswith('y') and P.active('satmode') is not False:
        features.append('presaturation')
    if P.s('wet', '').lower().startswith('y'):
        features.append('WET solvent suppression')
    rows = (fid_desc or {}).get('rows')
    np_ = P.num('np')
    sw, sfrq, tof = P.num('sw'), P.num('sfrq'), P.num('tof', 0)
    tn = by_ch.get('tn', {})
    dims = []
    # direct dimension
    d = {'label': f'F{ndim}', 'role': 'direct', 'parameter_file': 'procpar', 'storage_axis': ndim - 1,
         'channel': 'tn', 'nucleus': parse_nucleus(P.s('tn')) or {'symbol': P.s('tn')},
         'time_domain_size': np_, 'complex_points': np_ // 2 if isinstance(np_, int) else None,
         'spectral_width_Hz': sw, 'spectral_width_ppm': sw / sfrq if _num(sw) and _num(sfrq) else None,
         'carrier_frequency_MHz': sfrq, 'basic_frequency_MHz': tn.get('basic_frequency_MHz'),
         'carrier_offset_Hz': tof}
    ddr = ((fid_desc or {}).get('status_bits') or {}).get('S_DDR')
    d['acquisition_mode'] = {'label': 'DQD' if ddr else 'qsim', 'label_verified': False,
                             'basis': 'fid header S_DDR = 1: digital direct receiver (digital quadrature detection)'
                             if ddr else 'fid header S_DDR = 0: analogue quadrature receiver (simultaneous detection)'}
    src = {'nucleus': 'procpar:tn', 'time_domain_size': 'procpar:np', 'spectral_width_Hz': 'procpar:sw',
           'spectral_width_ppm': 'sw/sfrq', 'carrier_frequency_MHz': 'procpar:sfrq',
           'basic_frequency_MHz': 'sfrq - tof*1e-6', 'carrier_offset_Hz': 'procpar:tof',
           'acquisition_mode': 'fid file header status bit S_DDR'}
    if _num(sw) and _num(np_) and sw > 0:
        d['dwell_time_s'] = 1.0 / (2.0 * sw)
        d['acquisition_time_s'] = np_ / (2.0 * sw)
        d['fid_resolution_Hz'] = sw / (np_ / 2.0)
        src.update({'dwell_time_s': '1/(2*sw) (time per stored value, as Bruker DW; complex points are 1/sw apart)',
                    'acquisition_time_s': 'np/(2*sw)', 'fid_resolution_Hz': 'sw/(np/2)'})
        at = P.num('at')
        if _num(at):
            d['acquisition_time_parameter_s'] = at
            src['acquisition_time_parameter_s'] = 'procpar:at'
            ok = abs(at - np_ / (2.0 * sw)) <= max(1e-6, 1e-5 * at)
            integrity['checks'].append({'check': 'at = np/(2 sw)', 'ok': ok,
                                        'detail': f'at = {at} s; np/(2 sw) = {np_ / (2.0 * sw):.9g} s'})
    d['decoupling'] = _decoupling(channels) or None
    pw90 = P.num('pw90')
    if _num(pw90):
        d['pulse_width_90_us'] = pw90
        src['pulse_width_90_us'] = 'procpar:pw90'
        rf = _rf_field(d['nucleus'].get('symbol'), pw90)
        if rf:
            d['rf_field'] = rf
            src['rf_field'] = 'nu1 = 1/(4*pw90); B1 = 2*pi*nu1/|gamma|'
    if _num(P.num('pw')):
        d['excitation_pulse_us'] = P.num('pw')
        src['excitation_pulse_us'] = 'procpar:pw'
    d['sources'] = src
    dims.append(_clean(d))

    # indirect dimensions, listed after the direct one as in the Bruker model (F1 last)
    phase_counts = {k: len(P.vals('phase' + ('' if k == 1 else str(k))) or [1]) for k, _ in ni_list}
    for k, ni in reversed(ni_list):
        suffix = '' if k == 1 else str(k)
        swk = P.num('sw' + str(k))
        ch_name, basis, _evidence, _ = _indirect_channel(P, k, integrity)
        ch = by_ch.get(ch_name) or {}
        nuc_name = P.s(CHANNELS[[c[0] for c in CHANNELS].index(ch_name)][1]) if ch_name in by_ch else None
        nuc = parse_nucleus(nuc_name) or {'symbol': nuc_name}
        frq = ch.get('carrier_frequency_MHz')
        nph = phase_counts[k]
        q = quadrature_detection(P, k)
        label_k = f'F{k}'
        e = {'label': label_k, 'role': 'indirect', 'parameter_file': 'procpar',
             # 2D: rows = F1. 3D (untested): ni2 (d3) is the outer loop in VnmrJ's default order
             'storage_axis': 0 if ndim == 2 or k == 2 else 1,
             'channel': ch_name, 'nucleus': nuc, 'time_domain_size': ni * nph, 'complex_points': ni,
             'increments': ni, 'fids_per_increment': nph,
             'spectral_width_Hz': swk, 'spectral_width_ppm': swk / frq if _num(swk) and _num(frq) else None,
             'carrier_frequency_MHz': frq, 'basic_frequency_MHz': ch.get('basic_frequency_MHz'),
             'carrier_offset_Hz': ch.get('offset_Hz'), 'nucleus_basis': basis, 'quadrature_detection': q}
        es = {'nucleus': f'procpar:{ch_name} ({basis})', 'time_domain_size': f'ni{"" if k == 1 else k} x len(phase{suffix})',
              'complex_points': f'procpar:ni{"" if k == 1 else k}', 'spectral_width_Hz': f'procpar:sw{k}',
              'spectral_width_ppm': f'sw{k}/{(ch.get("sources") or {}).get("carrier_frequency_MHz", "?").split(":")[-1]}',
              'carrier_frequency_MHz': (ch.get('sources') or {}).get('carrier_frequency_MHz'),
              'carrier_offset_Hz': (ch.get('sources') or {}).get('offset_Hz'),
              'quadrature_detection': q.get('source')}
        if _num(swk) and swk > 0:
            tppi = q.get('label') == 'TPPI'
            e['increment_s'] = 1.0 / (2.0 * swk) if tppi else 1.0 / swk
            es['increment_s'] = f'1/(2*sw{k}) (TPPI)' if tppi else f'1/sw{k} (VnmrJ increments d{k + 1} by 1/sw{k})'
            e['increment_consistent_with_spectral_width'] = True
            es['increment_consistent_with_spectral_width'] = 'true by construction: VnmrJ derives the increment from sw%d' % k
        acquired = None
        if rows is not None and len(ni_list) == 1:
            acquired = rows
            hd = (fid_desc or {}).get('block_header_summary') or {}
            nodata = (hd.get('blocks_without_data') or {}).get('count') or 0
            acquired = rows - nodata * ((fid_desc or {}).get('traces_per_block') or 1)
        samp, nus = sampling_model(P, k, ni, nph, acquired, schedule, integrity)
        e['sampling'] = samp
        es['sampling'] = 'procpar:sampling / SPARSE / CSdensity, sampling.sch, number of FIDs in the fid file'
        if nus:
            e['nus'] = nus
        if ch_name == 'tn' and _num(pw90):
            e['pulse_width_90_us'] = pw90
            es['pulse_width_90_us'] = 'procpar:pw90'
        elif ch_name == 'dn' and _num(P.num('pwx')):
            e['pulse_width_90_us'] = P.num('pwx')
            es['pulse_width_90_us'] = 'procpar:pwx (90-degree pulse on the dn channel, ChemPack convention)'
        rf = _rf_field(nuc.get('symbol'), e.get('pulse_width_90_us'))
        if rf:
            e['rf_field'] = rf
            es['rf_field'] = 'nu1 = 1/(4*p90); B1 = 2*pi*nu1/|gamma|'
        e['sources'] = es
        dims.append(_clean(e))

    nuclei = [x['nucleus'].get('symbol') for x in dims]
    if ndim > 1:
        display = '-'.join(n or '?' for n in nuclei) + ' ' + label
    else:
        display = f'{nuclei[0]} {label}' if nuclei and nuclei[0] else label
    log_p = log or {}
    times = _times(P, log_p)
    nt, ct = P.num('nt'), P.num('ct')
    software = _software(P)
    array = P.s('array')
    groups = array_groups(array)
    arrayed = [a for g in groups for a in g]
    _check_arraydim(P, groups, ni_list, phase_counts, integrity)
    temp = P.num('temp')
    temp_active = P.active('temp')
    acqstatus = P.vals('acqstatus')
    out = {
        'dimensionality': ndim,
        'pulse_program': seqfil,
        'pulse_program_title': pslabel,
        'experiment': {'key': key, 'label': label, 'nuclei': nuclei, 'display_name': display,
                       'pulse_sequence_features': features, 'experiment_name': pslabel,
                       'application_type': P.s('apptype'), 'classification_rule': rule,
                       'multiplicity_editing_parameter': mult if key in ('HSQC', 'HSQC_EDITED') else None},
        'started': times['started'],
        'started_timezone': 'spectrometer local time (VnmrJ records no time zone)' if times['started'] else None,
        'submitted': times['submitted'],
        'completed': times['completed'],
        'acquisition_ended': times.get('ended'),
        'acquisition_end_state': times.get('end_state'),
        'number_of_scans': ct if (ndim == 1 and rows == 1 and _num(ct) and _num(nt) and 0 < ct < nt) else nt,
        'completed_scans': ct,
        'number_of_dummy_scans': P.num('ss'),
        'block_size': P.num('bs'),
        'receiver_gain': P.num('gain'),
        'relaxation_delay_s': P.num('d1'),
        'mixing_time': _mixing_time(P, key),
        'coupling_constants': _couplings(P, key),
        'temperature_K': temp + 273.15 if _num(temp) and temp_active else None,
        'temperature_setpoint_C': temp,
        'temperature_regulated': temp_active,
        'spinning_rate_Hz': P.num('spin') if P.active('spin') is not False else None,
        'solvent': P.s('solvent'),
        'sample_position': P.v('loc_') if P.has('loc_') else P.v('loc'),
        'operator': P.s('operator_') or P.s('operator'),
        'array': {'parameters': arrayed, 'groups': groups or None, 'arraydim': P.num('arraydim'),
                  'completed_elements': P.num('celem'), 'acquisition_cycles': P.num('acqcycles')},
        'pseudo_2d': True if ndim == 1 and rows and rows > 1 else None,
        'acquisition_status': _acqstatus(acqstatus),
        'digital_filter': _clean({'dsp': P.s('dsp'), 'filter_bandwidth_Hz': P.num('fb'),
                                  'oversampling': P.num('oversamp'),
                                  'group_delay_points': None,
                                  'note': 'VnmrJ stores FIDs with the digital filter delay already removed; no group '
                                          'delay correction is recorded or needed (first-order phase from alfa/rof2 '
                                          'is in lp)'}),
        'raw_data': _raw_data_block(by_path, fid_desc, arrayed, ni_list, phase_counts),
        'channels': channels,
        'dimensions': dims,
        'instrument': _instrument(P, channels, fid_desc),
        'software': software,
        'log': _clean({'final_state': log_p.get('final_state'), 'started': log_p.get('started'),
                       'ended': log_p.get('ended'), 'warnings': log_p.get('warnings') or None}) if log else None,
        'sources': {'number_of_scans': ('procpar:ct (the single FID holds ct < nt scans: acquisition stopped early)'
                                        if (ndim == 1 and rows == 1 and _num(ct) and _num(nt) and 0 < ct < nt)
                                        else 'procpar:nt (scans requested per FID)'),
                    'completed_scans': 'procpar:ct (scans completed in the last FID acquired)',
                    'number_of_dummy_scans': 'procpar:ss (VnmrJ: ss > 0 before the first FID only, ss < 0 before '
                                             'every FID)',
                    'block_size': 'procpar:bs', 'receiver_gain': 'procpar:gain',
                    'relaxation_delay_s': 'procpar:d1',
                    'temperature_K': 'procpar:temp (deg C) + 273.15, only when temp is active (VT regulation on)',
                    'temperature_setpoint_C': 'procpar:temp', 'temperature_regulated': 'procpar:temp active flag',
                    'spinning_rate_Hz': 'procpar:spin', 'solvent': 'procpar:solvent', 'sample_position': 'procpar:loc_',
                    'operator': 'procpar:operator_ (private)', 'pulse_program': 'procpar:seqfil',
                    'pulse_program_title': 'procpar:pslabel', 'magnetic_field_T': '2*pi*f(1H)/gamma(1H)',
                    **times['sources']},
    }
    return _clean(out)


def _acqstatus(vals):
    if not vals:
        return None
    done = vals[0] if vals else None
    err = vals[1] if len(vals) > 1 else None
    out = {'codes': vals, 'done_code': done, 'done': ACQSTATUS_DONE.get(done),
           'done_label_verified': done in ACQSTATUS_DONE_VERIFIED, 'error_code': err, 'source': 'procpar:acqstatus'}
    if done == 12:
        out['blocks_completed'] = err
    elif done == 14 and err in ACQSTATUS_WARNINGS:
        out['warning'] = ACQSTATUS_WARNINGS[err]
    return _clean(out)


def _raw_data_block(by_path, fid_desc, arrayed, ni_list, phase_counts):
    raw = 'fid' if 'fid' in by_path else ('acqfil/fid' if 'acqfil/fid' in by_path else None)
    if raw is None:
        return {'file': None}
    d = fid_desc or {}
    order = []
    if ni_list:
        for k, ni in reversed(ni_list):
            order.append(f'ni{"" if k == 1 else k} (t{k} increment, {ni})')
            if phase_counts.get(k, 1) > 1:
                order.append(f'phase{"" if k == 1 else k} ({phase_counts[k]} FIDs per increment)')
    extra = [a for a in arrayed if not a.startswith('phase')]
    if extra:
        order.append('arrayed parameters ' + ', '.join(extra) + ' (order within the array not verified)')
    return _clean({
        'file': raw, 'data_type': {'label': d.get('value_type'), 'source': 'fid file header (ebytes, S_32, S_FLOAT)'},
        'byte_order': {'label': d.get('byte_order'), 'source': d.get('byte_order_detection')},
        'rows': d.get('rows'), 'complex_points_per_row': d.get('complex_points_per_trace'),
        'row_order': order or None,
        'frequency_sign_convention': (
            'fftshift(fft(fid)) gives the spectrum with the highest frequency first (no reversal needed); '
            'Bruker fid/ser data need the opposite order (complex conjugate of the Varian convention). '
            'Measured on 13C solvent lines of 21163, 33305, 29775 against a Bruker 13C zgpg dataset.'),
    })


# ---------------------------------------------------------------------------
# Processing parameters (procpar) and processed data (datdir/data, phasefile)
# ---------------------------------------------------------------------------
def _weighting(P, sfx):
    names = {'lb': 'lb' + sfx, 'gf': 'gf' + sfx, 'gfs': 'gfs' + sfx, 'sb': 'sb' + sfx, 'sbs': 'sbs' + sfx,
             'awc': 'awc' + sfx}
    funcs = []
    if P.active(names['lb']) and _num(P.num(names['lb'])):
        funcs.append({'type': 'exponential', 'line_broadening_Hz': P.num(names['lb']), 'source': f'procpar:{names["lb"]}'})
    if P.active(names['gf']) and _num(P.num(names['gf'])):
        f = {'type': 'gaussian', 'time_constant_s': P.num(names['gf']), 'source': f'procpar:{names["gf"]}'}
        if P.active(names['gfs']):
            f['shift_s'] = P.num(names['gfs'])
        funcs.append(f)
    if P.active(names['sb']) and _num(P.num(names['sb'])):
        sb = P.num(names['sb'])
        f = {'type': 'squared sinebell' if sb < 0 else 'sinebell', 'length_s': abs(sb), 'source': f'procpar:{names["sb"]}'}
        if P.active(names['sbs']):
            f['shift_s'] = P.num(names['sbs'])
        funcs.append(f)
    if P.active(names['awc']) and _num(P.num(names['awc'])):
        funcs.append({'type': 'additive weighting constant', 'value': P.num(names['awc']), 'source': f'procpar:{names["awc"]}'})
    types = [f['type'] for f in funcs if f['type'] != 'additive weighting constant']
    nearest = {(): 'no', ('exponential',): 'em', ('gaussian',): 'gm', ('sinebell',): 'sine',
               ('squared sinebell',): 'qsine'}.get(tuple(types), 'combined')
    out = {'type': {'label': nearest, 'label_verified': False,
                    'mapping': 'active VnmrJ weighting functions -> nearest TopSpin WDW name (definitions differ: '
                               'VnmrJ sb/gf are times in s, not TopSpin SSB/GB)'},
           'functions': funcs}
    em = next((f for f in funcs if f['type'] == 'exponential'), None)
    if em:
        out['line_broadening_Hz'] = em['line_broadening_Hz']
    return out


def _lp(P, sfx):
    proc = P.s('proc' + sfx)
    if proc != 'lp':
        return {'mode': {'label': 'no'}, 'source': f'procpar:proc{sfx} = {proc!r}'}
    opt = P.s('lpopt' + sfx)
    return _clean({'mode': {'label': {'b': 'backward', 'f': 'forward'}.get(opt, opt)},
                   'coefficients': P.num('lpfilt' + sfx), 'points_used': P.num('lpnupts' + sfx),
                   'start': P.num('strtlp' + sfx), 'extension': P.num('lpext' + sfx),
                   'extension_start': P.num('strtext' + sfx),
                   'source': f'procpar:proc{sfx} = lp; lpopt{sfx}, lpfilt{sfx}, lpnupts{sfx}, strtlp{sfx}, '
                             f'lpext{sfx}, strtext{sfx}'})


def processing_dimension(P, sfx, label, role, storage_axis, nucleus, sw_name, integrity, carrier_MHz=None):
    sw = P.num(sw_name)
    reffrq, rfl, rfp = P.num('reffrq' + sfx), P.num('rfl' + sfx), P.num('rfp' + sfx)
    fn = P.num('fn' + sfx)
    fn_active = P.active('fn' + sfx)
    d = {'label': label, 'role': role, 'parameter_file': 'procpar', 'storage_axis': storage_axis, 'nucleus': nucleus,
         'reference_frequency_MHz': reffrq, 'spectral_width_Hz': sw}
    src = {'reference_frequency_MHz': f'procpar:reffrq{sfx}', 'spectral_width_Hz': f'procpar:{sw_name}',
           'reference_line_position_Hz': f'procpar:rfl{sfx}', 'reference_line_frequency_Hz': f'procpar:rfp{sfx}'}
    d['reference_line_position_Hz'], d['reference_line_frequency_Hz'] = rfl, rfp
    if _num(fn) and fn_active is not False:
        d['size'] = int(fn) // 2
        src['size'] = f'procpar:fn{sfx} / 2 (fn counts real + imaginary values)'
    else:
        d['size_note'] = f'fn{sfx} not active: VnmrJ would use the next power of two >= the time-domain size'
    if all(_num(x) is not None for x in (sw, reffrq, rfl, rfp)) and reffrq > 0:
        right_hz = rfp - rfl
        left_hz = right_hz + sw
        d['spectral_width_ppm'] = sw / reffrq
        d['offset_ppm'] = left_hz / reffrq
        src['offset_ppm'] = f'(rfp{sfx} - rfl{sfx} + {sw_name}) / reffrq{sfx}: ppm of the first (highest-frequency) point'
        if d.get('size'):
            n = d['size']
            step = sw / n
            d['axis_ppm'] = {'first': left_hz / reffrq, 'last': (left_hz - step * (n - 1)) / reffrq, 'step': -step / reffrq,
                             'rule': f'ppm[i] = (rfp{sfx} - rfl{sfx} + {sw_name} - i*{sw_name}/N) / reffrq{sfx}, '
                                     f'N = fn{sfx}/2, i = 0 .. N-1'}
            d['axis_Hz'] = {'first': left_hz, 'last': left_hz - step * (n - 1), 'step': -step,
                            'rule': 'Hz[i] = ppm[i] * reffrq (offset from the reference frequency reffrq)'}
        if _num(carrier_MHz) is not None:
            expected = (carrier_MHz - reffrq) * 1e6 - sw / 2
            ok = abs(expected - right_hz) <= max(0.05, 1e-6 * sw)
            integrity['checks'].append({
                'check': f'referencing consistent: rfp{sfx} - rfl{sfx} = (carrier - reffrq{sfx}) * 1e6 - {sw_name}/2',
                'ok': ok, 'detail': f'rfp-rfl = {right_hz:.4f} Hz; from the frequencies {expected:.4f} Hz'})
    d['phase_correction'] = {'mode': {'label': 'manual'}, 'zero_order_deg': P.num('rp' + sfx),
                             'first_order_deg': P.num('lp' + sfx),
                             'convention': 'VnmrJ rp/lp as stored (not converted to TopSpin PHC0/PHC1)'}
    src['phase_correction'] = f'procpar:rp{sfx}, lp{sfx}'
    d['window_function'] = _weighting(P, sfx)
    src['window_function'] = f'procpar:lb{sfx}, gf{sfx}, gfs{sfx}, sb{sfx}, sbs{sfx}, awc{sfx} (active ones only)'
    src['fourier_transform'] = f'procpar:fn{sfx}, fpmult{sfx}'
    src['linear_prediction'] = f'procpar:proc{sfx}, lpopt{sfx}, lpfilt{sfx}, lpnupts{sfx}, strtlp{sfx}, lpext{sfx}'
    d['fourier_transform'] = _clean({'size': d.get('size'), 'first_point_factor': P.num('fpmult' + sfx)
                                     if P.active('fpmult' + sfx) else None})
    d['linear_prediction'] = _lp(P, sfx)
    disp = P.s('dmg' + sfx)
    if disp is not None:
        base = disp[:-1] if sfx and disp.endswith(sfx) else disp
        d['display_mode'] = {'code': disp, 'label': DISPLAY_MODES.get(base)}
        src['display_mode'] = f'procpar:dmg{sfx}'
    axis = P.s('axis') or ''
    pos = 0 if not sfx else int(sfx)
    if len(axis) > pos:
        d['axis_unit_code'] = {'code': axis[pos], 'label': AXIS_UNITS.get(axis[pos])}
        src['axis_unit_code'] = f'procpar:axis letter {pos + 1}'
        d['preferred_axis_unit'] = 'Hz' if axis[pos] in 'hk' else 'ppm'
    else:
        d['preferred_axis_unit'] = 'ppm'
    d['sources'] = src
    return _clean(d)


def processing_model(by_path, P, acq, processed, integrity):
    """One processing entry: the processing parameters of procpar, plus any processed data files."""
    ndim = acq.get('dimensionality', 1)
    adims = acq.get('dimensions', [])
    dims = []
    direct = adims[0] if adims else {}
    dims.append(processing_dimension(P, '', direct.get('label', 'F1'), 'direct', ndim - 1, direct.get('nucleus'),
                                     'sw', integrity, carrier_MHz=direct.get('carrier_frequency_MHz')))
    for a in adims[1:]:
        k = int(a['label'][1:]) if a['label'][1:].isdigit() else 1
        dims.append(processing_dimension(P, str(k), a['label'], 'indirect', a.get('storage_axis', 0), a.get('nucleus'),
                                         f'sw{k}', integrity, carrier_MHz=a.get('carrier_frequency_MHz')))
    modes = [str(P.s('dmg') or ''), str(P.s('dmg1') or '')] if ndim > 1 else [str(P.s('dmg') or '')]
    if any(m.startswith('av') for m in modes):
        value_type = 'magnitude'
    elif any(m.startswith('pwr') for m in modes):
        value_type = 'power'
    else:
        value_type = 'real (phase-sensitive)'
    title = ((by_path.get('text') or {}).get('parsed') or {}).get('title')
    data = []
    for path, f in sorted(processed.items()):
        b = f.get('binary') or {}
        data.append(_clean({'file': path, 'component': 'R' if f['format'] == 'vnmrj_phasefile' else None,
                            'kind': 'phased spectrum (phasefile)' if f['format'] == 'vnmrj_phasefile'
                            else 'transformed data (datdir/data)',
                            'shape': b.get('shape'), 'sha256': f.get('sha256'),
                            'orientation_verified': False}))
    entry = {'procno': None, 'path': 'procpar', 'title': title, 'dimensionality': ndim,
             'kind': ({1: '1D spectrum', 2: '2D spectrum'}.get(ndim, f'{ndim}D spectrum') if data
                      else 'processing parameters only (no processed data in the folder)'),
             'value_type': value_type,
             'value_type_source': f'procpar:dmg{"/dmg1" if ndim > 1 else ""} = {modes}',
             'f1_coefficients': P.s('f1coef') if ndim > 1 else None,
             'dimensions': dims, 'data': data}
    return _clean(entry)


def build_dataset_model(by_path, procpar, fid_desc, log, schedule, processed, context, integrity):
    P = Params(procpar)
    acq = acquisition_model(by_path, P, fid_desc, log, schedule, integrity)
    proc = processing_model(by_path, P, acq, processed, integrity)
    model = {'acquisition': acq, 'processing': [proc]}
    if context.get('experiment_label'):
        allowed = LABEL_ALIASES.get(str(context['experiment_label']).upper(), set())
        ok = acq['experiment']['key'] in allowed
        model['context_check'] = {'experiment_label': context['experiment_label'],
                                  'inferred_experiment': acq['experiment']['key'], 'consistent': ok}
        integrity['checks'].append({'check': 'experiment label from the dataset dictionary matches seqfil',
                                    'ok': ok, 'detail': f'{context["experiment_label"]} vs {acq["experiment"]["key"]} '
                                                         f'({acq.get("pulse_program")})'})
    return model
