"""VnmrJ file roles, code tables and experiment classification.

Experiment keys are the ones used for Bruker data (nmrml2d.bruker.vocab) so that both vendors map
to the same nmrML terms; keys added for VnmrJ sequences without a Bruker counterpart in the
reference data are listed in NEW_KEYS.
"""
import re

# ---------------------------------------------------------------------------
# File roles: (pattern on the path relative to the .fid folder) -> role, format
# ---------------------------------------------------------------------------
FILE_ROLES = [
    (r'^procpar$', 'acquisition_parameters', 'vnmrj_procpar'),
    (r'^fid$', 'raw_data', 'vnmrj_fid'),
    (r'^acqfil/fid$', 'raw_data', 'vnmrj_fid'),               # experiment (expN) layout
    (r'^log$', 'acquisition_log', 'vnmrj_log'),
    (r'^text$', 'title', 'text'),
    (r'^sampling\.sch$', 'sampling_schedule', 'vnmrj_sampling_schedule'),
    (r'^datdir/procpar$', 'processing_parameters', 'vnmrj_procpar'),
    (r'^curpar$', 'processing_parameters', 'vnmrj_procpar'),
    (r'^datdir/data$', 'processed_data', 'vnmrj_data'),
    (r'^(datdir/)?phasefile$', 'processed_data', 'vnmrj_phasefile'),
    (r'^fid\.orig$', 'raw_data_original', 'vnmrj_fid'),
    (r'\.(png|PNG)$', 'image', 'png'),
    (r'\.(pdf|PDF)$', 'report_document', 'pdf'),
]

BINARY_FORMATS = {'vnmrj_fid', 'vnmrj_data', 'vnmrj_phasefile', 'png', 'pdf'}
TEXT_FORMATS = {'vnmrj_procpar', 'vnmrj_log', 'text', 'vnmrj_sampling_schedule'}


def classify_path(rel_path):
    for pattern, role, fmt in FILE_ROLES:
        if re.search(pattern, rel_path):
            return role, fmt
    return 'unclassified', None


# ---------------------------------------------------------------------------
# Experiment classification from seqfil (and pslabel)
# ---------------------------------------------------------------------------
# key, regex on the lower-case sequence name, dimensionality (None = any), label
EXPERIMENT_RULES = [
    ('HSQC_TOCSY', r'^g?hsqc_?to[cx]sy', 2, 'HSQC-TOCSY'),
    ('HSQC', r'^(g|c)?hsqc', 2, 'HSQC'),                       # HSQC_EDITED decided from mult
    ('HMQC', r'^g?hmqc', 2, 'HMQC'),
    ('H2BC', r'^g?h2bc', 2, 'H2BC'),
    ('HMBC', r'^(g|c)?hmbc', 2, 'HMBC'),
    ('JRES', r'^(g?jres|homo2dj|hom2dj|g?2dj)', 2, 'J-resolved'),
    ('TOCSY_1D_SELECTIVE', r'^(z|g|sel)?tocsy1d|^seltocsy', 1, 'selective 1D TOCSY'),
    ('TOCSY', r'^(z|wg|g|c)?tocsy', 2, 'TOCSY'),
    ('DQF_COSY', r'^g?dq(f)?cosy', 2, 'DQF-COSY'),
    ('COSY', r'^(g|c)?cosy', 2, 'COSY'),
    ('ROESY_1D_SELECTIVE', r'^(roesy1d|selroesy)', 1, 'selective 1D ROESY'),
    ('ROESY', r'^(g|t)?roesy', 2, 'ROESY'),
    ('NOESY_1D', r'^tnnoesy', 1, '1D NOESY'),                 # 1D NOESY-presat (metabolomics)
    ('NOESY_1D_SELECTIVE', r'^(noesy1d|selnoesy|dpfgse_?noe)', 1, 'selective 1D NOESY'),
    ('NOESY', r'^g?noesy', 2, 'NOESY'),
    ('CPMG', r'^cpmg', 1, 'CPMG'),
    ('DEPT', r'^dept', 1, 'DEPT'),
    ('APT', r'^apt', 1, 'APT'),
    ('ZG', r'^(s2pul|s2pulecho|presat|wet1d|proton|carbon|onepul|zg)', 1, 'single pulse'),
]
NEW_KEYS = {'H2BC', 'DEPT', 'APT', 'TOCSY_1D_SELECTIVE', 'ROESY_1D_SELECTIVE', 'NOESY_1D_SELECTIVE'}
HSQC_FAMILY = re.compile(r'^(g|c)?hsqc', re.I)

FEATURE_RULES = [  # (regex on the sequence name, feature)
    (r'^g', 'pulsed field gradients'),
    (r'ad$', 'adiabatic pulses'),
    (r'^z(?!g)', 'zero-quantum suppression'),
    (r'^wg|wet', 'WET solvent suppression'),
    (r'^dpfgse|dpfgse', 'excitation sculpting (DPFGSE)'),
    (r'presat', 'presaturation'),
]


def classify_experiment(seqfil, pslabel, ndim):
    """(key, label, features, rule) for a VnmrJ sequence. seqfil is tried first, then pslabel."""
    key = label = rule = None
    for name, src in ((seqfil, 'seqfil'), (pslabel, 'pslabel')):
        s = (name or '').lower()
        if not s:
            continue
        for k, pattern, dims, lab in EXPERIMENT_RULES:
            if re.match(pattern, s) and (dims is None or dims == ndim):
                key, label, rule = k, lab, f'{src} {name!r} matches /{pattern}/'
                break
        if key:
            break
    if key is None:
        key, label = f'UNKNOWN_{ndim}D', f'{ndim}D (sequence {seqfil or "?"})'
        rule = 'no rule matched seqfil or pslabel'
    s = (seqfil or '').lower()
    features = [f for pattern, f in FEATURE_RULES if re.search(pattern, s)]
    return key, label, features, rule


# Labels from dataset dictionaries (the --dictionary CSV) -> experiment keys
LABEL_ALIASES = {
    '1D': {'NOESY_1D', 'CPMG', 'ZG', 'DEPT', 'APT'}, 'JRES': {'JRES'}, 'TOCSY': {'TOCSY'},
    'HSQC': {'HSQC', 'HSQC_EDITED'}, 'COSY': {'COSY', 'DQF_COSY'}, 'HMBC': {'HMBC'}, 'NOESY': {'NOESY'},
    'HMQC': {'HMQC'}, 'ROESY': {'ROESY'}, 'H2BC': {'H2BC'},
}

# ---------------------------------------------------------------------------
# Nuclei: VnmrJ writes 'H1', 'C13', 'N15'
# ---------------------------------------------------------------------------
VNMR_NUCLEUS_RE = re.compile(r'^([A-Z][a-z]?)(\d+)$')


def parse_nucleus(s):
    """'C13' -> {'symbol': '13C', 'mass_number': 13, 'element': 'C', 'vnmrj_name': 'C13'}."""
    if not isinstance(s, str):
        return None
    m = VNMR_NUCLEUS_RE.match(s.strip())
    if not m:
        return None
    return {'symbol': f'{m.group(2)}{m.group(1)}', 'mass_number': int(m.group(2)), 'element': m.group(1),
            'vnmrj_name': s.strip()}


# Gyromagnetic ratios (10^6 rad s^-1 T^-1); same table as nmrml2d.bruker.vocab.GAMMA
GAMMA = {'1H': 267.5221877, '2H': 41.065, '13C': 67.2828, '15N': -27.116, '19F': 251.815, '31P': 108.394}

# ---------------------------------------------------------------------------
# Code tables (VnmrJ Command and Parameter Reference; not checked against source code unless noted)
# ---------------------------------------------------------------------------
# dmm: decoupler modulation mode, one letter per status period
DMM = {'c': 'continuous wave', 'f': 'fm-fm (swept square wave)', 'g': 'GARP', 'm': 'MLEV-16', 'n': 'noise',
       'p': 'programmable (waveform from dseq)', 'r': 'square wave', 'u': 'user-supplied (external)',
       'w': 'WALTZ-16', 'x': 'XY-32'}
# dmg / dmg1: display mode of the spectrum
DISPLAY_MODES = {'ph': 'phased', 'av': 'absolute value', 'pwr': 'power', 'pa': 'phase angle'}
# axis: one letter per dimension
AXIS_UNITS = {'p': 'ppm (relative to the transmitter nucleus, sfrq)', 'd': 'ppm (relative to the first decoupler, dfrq)',
              '1': 'ppm (relative to the first decoupler, dfrq)', '2': 'ppm (relative to the second decoupler, dfrq2)',
              '3': 'ppm (relative to the third decoupler, dfrq3)', 'h': 'Hz', 'k': 'kHz', 'n': 'none (points)',
              's': 'seconds', 'm': 'milliseconds', 'u': 'microseconds', 'c': 'cm'}
# acqstatus[1] ("done code"). 12, 16 and 101 are confirmed by the log files of the reference data
# (12: log ends after 'BS n completed' with acqstatus[2] = n; 16: 'Acquisition aborted';
# 101: 'Acquisition complete'). OpenVnmrJ errorcodes.h: ABORTERROR = 16.
ACQSTATUS_DONE = {11: 'FID complete', 12: 'block size complete', 13: 'soft error', 14: 'warning',
                  15: 'hard error', 16: 'acquisition aborted', 17: 'setup complete', 101: 'experiment complete',
                  102: 'experiment started'}
ACQSTATUS_DONE_VERIFIED = {12, 16, 101}
# acqstatus[2] for warnings = WARNINGS (100) + n (OpenVnmrJ errorcodes.h / acqerrmsges.h)
ACQSTATUS_WARNINGS = {101: 'low noise in acquisition', 102: 'high noise - reduce gain', 103: 'ADC overflow',
                      104: 'Receiver overflow'}
