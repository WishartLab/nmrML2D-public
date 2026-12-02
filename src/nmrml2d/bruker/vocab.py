"""Bruker code tables, file roles and experiment classification.

Enumerated TopSpin parameters are stored as integers: "the first value of the list is
always stored as 0, the second value as 1 etc." (Bruker, TopSpin 2.1 Processing
Commands and Parameters, section 2.2). The lists below follow that manual's parameter
descriptions. Lists marked verified=False were not found in the manual and come from
nmrglue / common usage; the parser reports them with "label_verified": false.
"""
import re

ENUMS = {
    # processing (Bruker TopSpin 2.1 Processing Commands and Parameters)
    'WDW': (['no', 'em', 'gm', 'sine', 'qsine', 'trap', 'user', 'sinc', 'qsinc', 'traf', 'trafs'], True),
    'PH_mod': (['no', 'pk', 'mc', 'ps'], True),
    'BC_mod': (['no', 'single', 'quad', 'spol', 'qpol', 'sfil', 'qfil'], True),
    'ME_mod': (['no', 'LPfr', 'LPfc', 'LPbr', 'LPbc', 'LPmifr', 'LPmifc'], True),
    'MC2': (['QF', 'QSEQ', 'TPPI', 'States', 'States-TPPI', 'echo-antiecho'], True),
    'SYMM': (['no', 'sym', 'syma', 'symj'], True),
    # The manual's value list and its table 2.3 disagree on the order of iqc / isc (codes 7, 8)
    'FT_mod': (['no', 'fsr', 'fqr', 'fsc', 'fqc', 'isr', 'iqr', 'iqc', 'isc'], True),
    'BYTORDP': (['little', 'big'], True),
    'BYTORDA': (['little', 'big'], True),
    # acquisition (nmrglue + TopSpin usage; acquisition reference not consulted)
    'AQ_mod': (['qf', 'qsim', 'qseq', 'DQD'], False),
    'FnMODE': (['undefined', 'QF', 'QSEQ', 'TPPI', 'States', 'States-TPPI', 'Echo-Antiecho'], False),
    'FnTYPE': (['traditional(planes)', 'full(points)', 'non-uniform_sampling', 'projection-spectroscopy'], False),
    'DIGMOD': (['analog', 'digital', 'homodecoupling-digital', 'baseopt'], False),
    # data storage type: 0 = 32-bit integer, 2 = 64-bit float (Bruker Acquisition Reference 2017
    # and TopSpin 4.2.0). Code 1 appears in no Bruker manual and nmrglue rejects it.
    'DTYPA': ({0: 'int', 2: 'double'}, True),
    'DTYPP': ({0: 'int', 2: 'double'}, True),
}
FT_MOD_AMBIGUOUS_CODES = {7, 8}

# Storage types of binary data (DTYPA / DTYPP); see ENUMS above
DTYPE_NUMPY = {0: 'i4', 2: 'f8'}
DTYPE_NAME = {0: 'int32', 2: 'float64'}

# Hypercomplex component of each 2D processed data file, as (F2, F1).
# Verified on HC_rep and HH_rep: 2ir is the Hilbert partner of 2rr along F2 (r = -0.998,
# -0.970) and 2ri along F1 (r = -1.000, -0.996).
QUADRANT_FILES = {
    '2rr': ('real', 'real'), '2ri': ('real', 'imaginary'),
    '2ir': ('imaginary', 'real'), '2ii': ('imaginary', 'imaginary'),
}
ONE_D_COMPONENT_FILES = {'1r': 'real', '1i': 'imaginary'}
COMPONENT_CODE = {'real': 'R', 'imaginary': 'I'}


def enum_label(name, code):
    """{'code': c, 'label': ..., 'label_verified': bool} for an enumerated parameter."""
    values, verified = ENUMS.get(name, (None, False))
    out = {'code': code}
    if isinstance(values, dict) and code in values:
        out['label'] = values[code]
        out['label_verified'] = verified
    elif isinstance(values, list) and isinstance(code, int) and 0 <= code < len(values):
        out['label'] = values[code]
        out['label_verified'] = verified and not (name == 'FT_mod' and code in FT_MOD_AMBIGUOUS_CODES)
    return out


# ---------------------------------------------------------------------------
# File roles: (pattern on the path relative to the experiment folder) -> role, format
# ---------------------------------------------------------------------------

FILE_ROLES = [
    # acquisition parameters
    (r'^acqus$', 'acquisition_status_parameters', 'jcamp_parameters'),
    (r'^acqu$', 'acquisition_parameters', 'jcamp_parameters'),
    (r'^acqu(\d)s$', 'acquisition_status_parameters', 'jcamp_parameters'),
    (r'^acqu(\d)$', 'acquisition_parameters', 'jcamp_parameters'),
    (r'^acqum$', 'acquisition_method_parameters', 'jcamp_parameters'),
    # raw data
    (r'^fid$', 'raw_data_1d', 'bruker_raw_binary'),
    (r'^ser$', 'raw_data_nd', 'bruker_raw_binary'),
    # processed data
    (r'^pdata/\d+/procs$', 'processing_status_parameters', 'jcamp_parameters'),
    (r'^pdata/\d+/proc$', 'processing_parameters', 'jcamp_parameters'),
    (r'^pdata/\d+/proc(\d)s$', 'processing_status_parameters', 'jcamp_parameters'),
    (r'^pdata/\d+/proc(\d)$', 'processing_parameters', 'jcamp_parameters'),
    (r'^pdata/\d+/1[ri]$', 'processed_data_1d', 'bruker_processed_binary'),
    (r'^pdata/\d+/2(rr|ri|ir|ii)$', 'processed_data_2d', 'bruker_processed_binary'),
    (r'^pdata/\d+/3(rrr|iii|rri|rir|irr|iir|iri|rii)$', 'processed_data_3d', 'bruker_processed_binary'),
    (r'^pdata/\d+/title$', 'title', 'text'),
    (r'^pdata/\d+/auditp\.txt$', 'processing_audit_trail', 'jcamp_audit'),
    (r'^pdata/\d+/clevels$', 'contour_levels', 'jcamp_parameters'),
    (r'^pdata/\d+/outd$', 'output_device_parameters', 'jcamp_parameters'),
    (r'^pdata/\d+/eretic$', 'eretic_quantification_parameters', 'jcamp_parameters'),
    (r'^pdata/\d+/t1par$', 'relaxation_analysis_parameters', 'jcamp_parameters'),
    (r'^pdata/\d+/curdat2$', 'secondary_dataset_pointer', 'jcamp_parameters'),
    (r'^pdata/\d+/used_from$', 'derivation_record', 'jcamp_parameters'),
    (r'^pdata/\d+/parm\.txt$', 'parameter_listing', 'parm_txt'),
    (r'^pdata/\d+/portf$', 'portfolio', 'portfolio'),
    (r'^pdata/\d+/thumb\.png$', 'thumbnail_image', 'png'),
    (r'^pdata/\d+/.*\.pdf$', 'report_document', 'pdf'),
    (r'^pdata/\d+/peaklist\.xml$', 'peak_list', 'xml'),
    (r'^pdata/\d+/intrng$', 'integral_regions', 'text'),
    (r'^pdata/\d+/peaks$', 'peak_list', None),
    (r'^pdata/\d+/peakrng$', 'peak_ranges', None),
    (r'^pdata/\d+/assocs$', 'associated_datasets', None),
    # acquisition support files
    (r'^pulseprogram$', 'pulse_program', 'pulse_program'),
    # TopSpin 4.x keeps the program as sent to the console (C-preprocessed) and copies of the
    # library sources under lists/ instead of a plain 'pulseprogram' file
    (r'^pulseprogram\.precomp$', 'pulse_program_precompiled', 'pulse_program'),
    (r'^lists/pp/[^/]+\.incl$', 'pulse_program_include', 'pulse_program'),
    (r'^lists/pp/[^/]+$', 'pulse_program_source', 'pulse_program'),
    (r'^lists/cpd/[^/]+$', 'composite_pulse_decoupling_program', 'pulse_program'),
    (r'^lists/(gp|wave)/[^/]+$', 'shape_list_file', None),
    (r'^lists/form/[^/]+$', 'parameter_editor_form', None),
    (r'^lists/[^/]+/.+$', 'auxiliary_list', None),
    (r'^nuslist$', 'sampling_schedule', 'text'),
    (r'^adcInfo_[^/]+\.xml$', 'receiver_adc_information', 'xml'),
    (r'^topshimreport$', 'shim_report', None),
    (r'^stanprogram\d*$', 'auxiliary_pulse_program', 'pulse_program'),
    (r'^cpdprg\d*$', 'composite_pulse_decoupling_program', 'pulse_program'),
    (r'^spnam\d+$', 'rf_shape', 'jcamp_shape'),
    (r'^gpnam\d+$', 'gradient_shape', 'jcamp_shape'),
    (r'^EA$', 'gradient_shape', 'jcamp_shape'),
    (r'^audita\.txt$', 'acquisition_audit_trail', 'jcamp_audit'),
    (r'^fq\dlist$', 'frequency_list', 'frequency_list'),
    (r'^vd?list$|^vclist$|^vplist$|^vtlist$', 'variable_list', 'text'),
    (r'^format\.temp$', 'parameter_editor_format', 'format_temp'),
    (r'^uxnmr\.info$', 'spectrometer_configuration_summary', 'uxnmr_info'),
    (r'^uxnmr\.par$', 'spectrometer_configuration_parameters', 'jcamp_parameters'),
    (r'^specpar$', 'spectrometer_parameters', 'jcamp_parameters'),
    (r'^scon2$', 'spectrometer_constants', 'jcamp_parameters'),
    (r'^shimvalues$', 'shim_values', 'shimvalues'),
    (r'^vtc_pid_settings$', 'temperature_controller_settings', 'vtc_pid'),
    (r'^gradient_calib$', 'gradient_calibration', 'gradient_calib'),
    (r'^precom\.output$', 'pulse_program_compiler_output', 'precom_output'),
    (r'^prosol_History$', 'probe_solvent_history', 'text'),
]


def classify_path(rel_path):
    for pattern, role, fmt in FILE_ROLES:
        if re.match(pattern, rel_path):
            return role, fmt
    return 'unclassified', None


# ---------------------------------------------------------------------------
# Experiment classification from the pulse program name
# ---------------------------------------------------------------------------
# key -> (regex on lower-case PULPROG, dimensionality or None, label)
EXPERIMENT_RULES = [
    # 2D (order matters: specific names first). Patterns cover the Bruker library and the
    # variants seen in 26,963 NP-MRD Bruker deposits (section 15.4 of the specification).
    ('NOAH', r'^noah', 2, 'NOAH supersequence'),
    # arrayed 1D experiments stored as a 2D ser file (relaxation, kinetics or titration series)
    ('PSEUDO_2D', r'^(zg|dept|s1pul)', 2, 'arrayed 1D series (pseudo-2D)'),
    ('HSQC_TOCSY', r'^s?hsqc.*(dipsi|mlev|tocsy)', 2, 'HSQC-TOCSY'),
    ('HSQMBC', r'^.*hsqmbc', 2, 'HSQMBC'),
    ('HSQC_EDITED', r'^(s?hsqc_?ed|multhsqc)', 2, 'multiplicity-edited HSQC'),
    ('HSQC', r'^s?hsqc', 2, 'HSQC'),
    ('HMQC', r'^hmqc', 2, 'HMQC'),
    ('H2BC', r'^h2bc', 2, 'H2BC'),
    ('HMBC', r'^((s|impact_?|i|cl(ip)?)?hmbc|inv4g?s?lplrnd)', 2, 'HMBC'),
    ('ADEQUATE', r'^adeq', 2, 'ADEQUATE'),
    ('INADEQUATE', r'^inad', 2, 'INADEQUATE'),
    ('HETLOC', r'^hetloc', 2, 'HETLOC'),
    ('JRES', r'^jres', 2, 'J-resolved'),
    ('TOCSY', r'^(dipsi|mlev|clmlev|tocsy)', 2, 'TOCSY'),
    ('DQF_COSY', r'^(cosydq|dqfcosy)', 2, 'DQF-COSY'),
    ('COSY', r'^(cosy|clipcosy|ecosy)', 2, 'COSY'),
    ('ROESY', r'^(c|easy)?roesy', 2, 'ROESY'),
    ('NOESY_1D', r'^noesy.*1d', 1, '1D NOESY'),
    ('NOESY', r'^noesy', 2, 'NOESY'),
    # 1D
    ('NOESY_1D_SELECTIVE', r'^sel(no|nogp)', 1, 'selective 1D NOESY'),
    ('ROESY_1D_SELECTIVE', r'^selro', 1, 'selective 1D ROESY'),
    ('TOCSY_1D_SELECTIVE', r'^sel(ml|di|tocsy)', 1, 'selective 1D TOCSY'),
    ('DEPT', r'^dept', 1, 'DEPT'),
    ('APT', r'^(jmod|apt)', 1, 'APT (J-modulated spin echo)'),
    ('CPMG', r'^cpmg', 1, 'CPMG'),
    ('ZG', r'^(zg|s1pul|udeft|wet|1h zg|13c zg)', 1, 'single pulse'),
]

# Short labels used in dataset dictionaries (the --dictionary CSV) -> experiment keys
LABEL_ALIASES = {
    '1D': {'NOESY_1D', 'CPMG', 'ZG'}, 'JRES': {'JRES'}, 'TOCSY': {'TOCSY'}, 'HSQC': {'HSQC', 'HSQC_EDITED'},
    'COSY': {'COSY', 'DQF_COSY'}, 'HMBC': {'HMBC'}, 'NOESY': {'NOESY'}, 'HMQC': {'HMQC'}, 'ROESY': {'ROESY'},
    'H2BC': {'H2BC'}, 'ADEQUATE': {'ADEQUATE'}, 'INADEQUATE': {'INADEQUATE'}, 'HETLOC': {'HETLOC'},
    'LRHSQMBC': {'HSQMBC'}, 'HSQMBC': {'HSQMBC'}, 'HSQCTOCSY': {'HSQC_TOCSY'}, 'MLEV': {'TOCSY'},
    'DQFCOSY': {'DQF_COSY'}, 'DEPT': {'DEPT'}, '1D_DEPT': {'DEPT'}, 'APT': {'APT'},
    '1D_TOCSY': {'TOCSY_1D_SELECTIVE'}, '1D_NOESY': {'NOESY_1D_SELECTIVE', 'NOESY_1D'}, '1D_ROESY': {'ROESY_1D_SELECTIVE'},
}


def classify_experiment(pulprog, ndim):
    """(key, label, features) for a pulse program name. features lists sequence elements
    decoded from Bruker's naming conventions (gp = gradients, pr = presaturation, ...)."""
    p = (pulprog or '').lower()
    key, label = None, None
    for k, pattern, dims, lab in EXPERIMENT_RULES:
        if re.match(pattern, p) and (dims is None or dims == ndim):
            key, label = k, lab
            break
    if key is None:
        key, label = ('UNKNOWN_%dD' % ndim), ('%dD (pulse program %s)' % (ndim, pulprog or '?'))
    features = []
    for token, meaning in (('gp', 'pulsed field gradients'), ('pr', 'presaturation'), ('es', 'excitation sculpting'),
                           ('et', 'echo-antiecho gradient selection'), ('si', 'sensitivity improvement'),
                           ('sp', 'shaped pulses'), ('ph', 'phase sensitive'), ('qf', 'magnitude mode (QF)'),
                           ('ml', 'MLEV mixing'), ('dipsi2', 'DIPSI-2 mixing'), ('ed', 'multiplicity editing'),
                           ('zs', 'zero-quantum suppression'), ('wet', 'WET solvent suppression')):
        if token in re.sub(r'^(cosy|noesy|hsqc|hmbc|hmqc|jres|tocsy|roesy|cpmg|dipsi2|mlev)', '', p) \
                or (token == 'dipsi2' and p.startswith('dipsi2')):
            features.append(meaning)
    return key, label, features


NUCLEUS_RE = re.compile(r'^(\d+)([A-Z][a-z]?)$')


def parse_nucleus(s):
    """'13C' -> {'symbol': '13C', 'mass_number': 13, 'element': 'C'}; 'off' -> None."""
    if not isinstance(s, str):
        return None
    m = NUCLEUS_RE.match(s.strip())
    if not m:
        return None
    return {'symbol': s.strip(), 'mass_number': int(m.group(1)), 'element': m.group(2)}


# Gyromagnetic ratios (10^6 rad s^-1 T^-1), CODATA 2018 / IUPAC 2008 (Harris et al., Pure Appl. Chem. 80, 59)
GAMMA = {'1H': 267.5221877, '2H': 41.065, '13C': 67.2828, '15N': -27.116, '19F': 251.815, '31P': 108.394}


# Group delay (in data points) of the Bruker digital filter for consoles with DSP firmware
# DSPFVS 10-13, which do not record GRPDLY (GRPDLY = -1 or absent). Indexed by DSPFVS, then
# DECIM. Values from the table by W. M. Westler and F. Abildgaard (sbtools.uchc.edu,
# "bruker_dsp_table"), as distributed with nmrglue (BSD-3-Clause, fileio/bruker.py).
DSP_GROUP_DELAY = {
    10: {2: 44.75, 3: 33.5, 4: 66.625, 6: 59.083333333333336, 8: 68.5625, 12: 60.375, 16: 69.53125, 24: 61.020833333333336, 32: 70.015625, 48: 61.34375, 64: 70.2578125, 96: 61.505208333333336, 128: 70.37890625, 192: 61.5859375, 256: 70.439453125, 384: 61.626302083333336, 512: 70.4697265625, 768: 61.646484375, 1024: 70.48486328125, 1536: 61.656575520833336, 2048: 70.492431640625},
    11: {2: 46.0, 3: 36.5, 4: 48.0, 6: 50.166666666666664, 8: 53.25, 12: 69.5, 16: 72.25, 24: 70.16666666666667, 32: 72.75, 48: 70.5, 64: 73.0, 96: 70.66666666666667, 128: 72.5, 192: 71.33333333333333, 256: 72.25, 384: 71.66666666666667, 512: 72.125, 768: 71.83333333333333, 1024: 72.0625, 1536: 71.91666666666667, 2048: 72.03125},
    12: {2: 46.0, 3: 36.5, 4: 48.0, 6: 50.166666666666664, 8: 53.25, 12: 69.5, 16: 71.625, 24: 70.16666666666667, 32: 72.125, 48: 70.5, 64: 72.375, 96: 70.66666666666667, 128: 72.5, 192: 71.33333333333333, 256: 72.25, 384: 71.66666666666667, 512: 72.125, 768: 71.83333333333333, 1024: 72.0625, 1536: 71.91666666666667, 2048: 72.03125},
    13: {2: 2.75, 3: 2.8333333333333335, 4: 2.875, 6: 2.9166666666666665, 8: 2.9375, 12: 2.9583333333333335, 16: 2.96875, 24: 2.9791666666666665, 32: 2.984375, 48: 2.9895833333333335, 64: 2.9921875, 96: 2.9947916666666665},
}


def dsp_group_delay(dspfvs, decim, grpdly=None):
    """(group delay in points, source) for the digital filter, or (None, reason)."""
    if isinstance(grpdly, (int, float)) and grpdly >= 0 and (dspfvs is None or dspfvs >= 20):
        return grpdly, 'acqus:GRPDLY'
    if isinstance(dspfvs, int) and dspfvs in DSP_GROUP_DELAY:
        d = DSP_GROUP_DELAY[dspfvs].get(int(decim)) if isinstance(decim, (int, float)) else None
        if d is not None:
            return d, f'DSP firmware table (DSPFVS {dspfvs}, DECIM {int(decim)}; GRPDLY not recorded)'
        return None, f'DECIM {decim} not in the DSP firmware table for DSPFVS {dspfvs}'
    if isinstance(grpdly, (int, float)) and grpdly >= 0:
        return grpdly, 'acqus:GRPDLY'
    return None, f'no group delay: GRPDLY {grpdly!r}, DSPFVS {dspfvs!r} (analogue filter or unknown firmware)'
