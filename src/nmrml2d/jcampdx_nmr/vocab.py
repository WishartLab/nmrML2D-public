"""Vocabulary for JCAMP-DX NMR files: nuclei, vendors/exporters, experiment classes, frequency ratios.

Experiment keys are those of nmrml2d.bruker.vocab (HSQC, HSQC_EDITED, HMBC, COSY, NOESY, ...); the
JCAMP reader adds NOESY_1D_SELECTIVE (a selective 1D NOE such as JEOL noe_1d_dpfgse or Bruker selnogp,
which is not the presaturation 1D NOESY that NOESY_1D denotes) and the other keys of NEW_EXPERIMENT_KEYS,
named as in the Varian reader draft.
"""
import re

from ..bruker.vocab import classify_experiment as bruker_classify

# Element names used by JEOL Delta (.NUCLEUS= Proton, Carbon13) and others -> isotope symbol
NUCLEUS_NAMES = {
    'PROTON': '1H', 'HYDROGEN': '1H', 'H': '1H', 'DEUTERIUM': '2H', 'DEUTERON': '2H', 'D': '2H', 'TRITIUM': '3H',
    'CARBON': '13C', 'C': '13C', 'NITROGEN': '15N', 'N': '15N', 'FLUORINE': '19F', 'F': '19F',
    'PHOSPHORUS': '31P', 'P': '31P', 'SILICON': '29Si', 'BORON': '11B', 'OXYGEN': '17O',
    'LITHIUM': '7Li', 'SODIUM': '23Na', 'ALUMINIUM': '27Al', 'ALUMINUM': '27Al', 'SELENIUM': '77Se',
    'TIN': '119Sn', 'PLATINUM': '195Pt', 'CADMIUM': '113Cd', 'XENON': '129Xe',
}
ELEMENTS = {'H': 'H', 'C': 'C', 'N': 'N', 'O': 'O', 'F': 'F', 'P': 'P', 'SI': 'Si', 'B': 'B', 'LI': 'Li',
            'NA': 'Na', 'AL': 'Al', 'SE': 'Se', 'SN': 'Sn', 'PT': 'Pt', 'CD': 'Cd', 'XE': 'Xe', 'S': 'S',
            'CL': 'Cl', 'K': 'K', 'V': 'V', 'CO': 'Co', 'CU': 'Cu', 'ZN': 'Zn', 'HG': 'Hg', 'PB': 'Pb'}
ELEMENT_NAMES = {'HYDROGEN': 'H', 'PROTON': 'H', 'CARBON': 'C', 'NITROGEN': 'N', 'OXYGEN': 'O', 'FLUORINE': 'F',
                 'PHOSPHORUS': 'P', 'SILICON': 'Si', 'BORON': 'B', 'LITHIUM': 'Li', 'SODIUM': 'Na',
                 'ALUMINIUM': 'Al', 'ALUMINUM': 'Al', 'SELENIUM': 'Se', 'TIN': 'Sn', 'PLATINUM': 'Pt',
                 'CADMIUM': 'Cd', 'XENON': 'Xe', 'SULFUR': 'S', 'SULPHUR': 'S', 'CHLORINE': 'Cl',
                 'DEUTERIUM': 'H', 'TRITIUM': 'H'}


def parse_nucleus(text):
    """Isotope from the forms JCAMP writers use: '^1H', '1H', 'H1', '^13C', 'C13', 'Carbon13',
    'Proton', '^Proton', 'Carbon'. Returns {'symbol', 'mass_number', 'element', 'as_written'} or None."""
    if text is None:
        return None
    raw = str(text).strip()
    t = raw.lstrip('^').strip().strip('<>').strip()
    if not t or t.upper() in ('OFF', 'NONE', '?'):
        return None
    u = t.upper().replace('-', '').replace(' ', '')
    m = re.match(r'^(\d+)([A-Z]{1,2})$', u)
    if m and m.group(2) in ELEMENTS:
        return _nuc(int(m.group(1)), ELEMENTS[m.group(2)], raw)
    m = re.match(r'^([A-Z]{1,2})(\d+)$', u)
    if m and m.group(1) in ELEMENTS:
        return _nuc(int(m.group(2)), ELEMENTS[m.group(1)], raw)
    m = re.match(r'^([A-Z]+?)(\d+)$', u)
    if m and m.group(1) in ELEMENT_NAMES:
        return _nuc(int(m.group(2)), ELEMENT_NAMES[m.group(1)], raw)
    if u in NUCLEUS_NAMES:
        sym = NUCLEUS_NAMES[u]
        mm = re.match(r'^(\d+)([A-Za-z]+)$', sym)
        out = _nuc(int(mm.group(1)), mm.group(2), raw)
        if u in ('CARBON', 'NITROGEN', 'C', 'N', 'OXYGEN', 'SILICON', 'BORON'):
            out['mass_number_assumed'] = True          # 'Carbon' -> the NMR-active 13C
        return out
    return None


def _nuc(a, el, raw):
    return {'symbol': f'{a}{el}', 'mass_number': a, 'element': el, 'as_written': raw}


# IUPAC 2001 recommendations (Harris et al., Pure Appl. Chem. 73, 1795): frequency ratios Xi (%) of
# the reference compounds, relative to 1H of TMS = 100 %. Used only when a file gives no frequency
# for an indirect dimension: nu_ref(X) = nu_ref(1H) * Xi(X) / 100.
XI_PERCENT = {'1H': 100.0, '2H': 15.350609, '13C': 25.145020, '15N': 10.136767, '19F': 94.094011,
              '31P': 40.480742, '29Si': 19.867187, '11B': 32.083974, '17O': 13.556457, '7Li': 38.863797,
              '23Na': 26.451900, '27Al': 26.056859, '77Se': 19.071513, '119Sn': 37.290632,
              '195Pt': 21.496784, '113Cd': 22.193175, '129Xe': 27.810186}


# ---------------------------------------------------------------------------
# Vendors and exporters
# ---------------------------------------------------------------------------

ORIGIN_VENDORS = [
    (r'bruker', 'Bruker BioSpin'), (r'jeol|delta', 'JEOL'), (r'varian|agilent|vnmr', 'Agilent/Varian'),
    (r'mestre|mnova', 'Mestrelab Research'), (r'nanalysis', 'Nanalysis'), (r'magritek|spinsolve', 'Magritek'),
    (r'thermo|picospin', 'Thermo Fisher Scientific'), (r'oxford', 'Oxford Instruments'), (r'acd', 'ACD/Labs'),
]


def vendor_from_text(text):
    t = (text or '').lower()
    for pat, vendor in ORIGIN_VENDORS:
        if re.search(pat, t):
            return vendor
    return None


EXPORTER_PATTERNS = [
    (re.compile(r'NMR Plug-in\s+([\d.]+)\s+of\s+MestReNova\s+([\w.\-]+)', re.I), 'NMR Plug-in of MestReNova'),
    (re.compile(r'MestReNova\s+([\w.\-]+)', re.I), 'MestReNova'),
    (re.compile(r'JEOL NMR\s+v?([\w.\-]+)', re.I), 'JEOL Delta NMR'),
    (re.compile(r'TopSpin\s*([\w.\-]*)', re.I), 'TopSpin'),
    (re.compile(r'ACD/?\s*([\w.\- ]+)', re.I), 'ACD/Labs'),
    (re.compile(r'VnmrJ\s*([\w.\-]*)', re.I), 'VnmrJ'),
]


def exporter_from_comment(comment):
    """Exporter name/version from the '$$' comment of ##JCAMP-DX= (e.g. '$$ MestReNova 14.0.0-23239')."""
    if not comment:
        return None
    for rx, name in EXPORTER_PATTERNS:
        m = rx.search(comment)
        if m:
            out = {'name': name, 'version': m.group(1) or None, 'as_written': comment.strip()}
            if name == 'NMR Plug-in of MestReNova':
                out['name'] = 'NMR Plug-in'
                out['host'] = {'name': 'MestReNova', 'version': m.group(2)}
            return out
    return {'name': comment.strip(), 'version': None, 'as_written': comment.strip()}


# ---------------------------------------------------------------------------
# Experiment classification from the pulse-sequence name (Bruker, JEOL Delta, Varian/Agilent)
# ---------------------------------------------------------------------------

JCAMP_EXPERIMENT_RULES = [
    # (key, regex on the normalised name, dimensionality or None, label)
    ('HSQC_TOCSY', r'hsqc.*(tocsy|dipsi|mlev)', 2, 'HSQC-TOCSY'),
    ('HSQC_EDITED', r'^hsqced|hsqc.*(edit|_ed\b|mult)', 2, 'multiplicity-edited HSQC'),
    ('HSQC', r'hsqc', 2, 'HSQC'),
    ('HMQC', r'hmqc', 2, 'HMQC'),
    ('HMBC', r'hmbc', 2, 'HMBC'),
    ('H2BC', r'h2bc', 2, 'H2BC'),
    ('JRES', r'jres|j_res', 2, 'J-resolved'),
    ('TOCSY', r'^(tocsy|dipsi|mlev|clmlev|zqtocsy)', 2, 'TOCSY'),
    ('DQF_COSY', r'(dqf.?cosy|cosydq|dqcosy)', 2, 'DQF-COSY'),
    ('COSY', r'cosy', 2, 'COSY'),
    ('ROESY', r'roesy', 2, 'ROESY'),
    ('NOESY_1D_SELECTIVE', r'(noe.?1d.*(dpfgse|sel))|(dpfgse.?noe)|selno|^noe_?1d|^noesy1d$|selnoesy', 1,
     'selective 1D NOE'),
    ('TOCSY_1D_SELECTIVE', r'(tocsy.?1d|seltocsy|selmlgp|seldigp)', 1, 'selective 1D TOCSY'),
    ('ROESY_1D_SELECTIVE', r'(roesy.?1d|selrogp)', 1, 'selective 1D ROESY'),
    ('NOESY_1D', r'noesy.*1d', 1, '1D NOESY'),
    ('DEPT', r'^dept', 1, 'DEPT'),
    ('APT', r'^(apt|jmod)', 1, 'APT'),
    ('NOESY', r'noesy', 2, 'NOESY'),
    ('CPMG', r'cpmg', 1, 'CPMG'),
    ('ZG', r'^(zg|s2pul|single.?pulse|pulse.?acquisition|onepulse|1pulse|proton|carbon)', 1, 'single pulse'),
    ('PRESAT', r'^presat', 1, 'presaturation'),
]

FEATURE_TOKENS = [
    (r'^g(?=[a-z])|gp|pfg|grad', 'pulsed field gradients'), (r'ad(?![a-z])|ad\b|adiab', 'adiabatic pulses'),
    (r'edit|mult', 'multiplicity editing'), (r'dec', 'heteronuclear decoupling'), (r'ph(ase)?\b|_ph|phase', 'phase sensitive'),
    (r'dpfgse', 'DPFGSE selective excitation'), (r'pr(?=\d|$|q|_)|presat', 'presaturation'),
    (r'qf', 'magnitude mode (QF)'), (r'et', 'echo-antiecho gradient selection'), (r'pg', 'power-gated decoupling'),
]


def normalise_sequence(name):
    """'ghsqcad.jxp' -> 'hsqcad'; 'noesy_phase_pfgz' unchanged; 'hsqcetgpsisp2.2' -> 'hsqcetgpsisp2'."""
    if not name:
        return ''
    t = str(name).strip().lower()
    t = re.sub(r'\.(jxp|ex2|ex|exp|seq|pp)$', '', t)
    t = re.sub(r'\.\d+$', '', t)
    t = re.sub(r'_(exp|expt)_\d+$', '', t)
    if re.match(r'^g(hsqc|hmbc|hmqc|cosy|dqcosy|tocsy|noesy|roesy|h2bc)', t):
        t = t[1:]                      # Varian/JEOL gradient prefix: gHSQCAD, ghsqcad, gCOSY
    if re.match(r'^c(roesy)', t):
        t = t[1:]                      # croesy..., the Bruker 'compensated' ROESY variants
    return t


def classify_sequence(name, ndim):
    """(key, label, features, rule) for a pulse-sequence name of any vendor."""
    raw = (name or '').strip()
    bkey, blabel, bfeatures = bruker_classify(raw, ndim)
    bruker_style = bool(re.match(r'^[a-z0-9]+(\.\d+)?$', raw)) and not raw.lower().startswith('g')
    t = normalise_sequence(raw)
    for k, pattern, dims, lab in JCAMP_EXPERIMENT_RULES:
        if re.search(pattern, t) and (dims is None or dims == ndim):
            if bruker_style and bkey == k:
                return k, blabel, bfeatures, f'nmrml2d.bruker.vocab.classify_experiment and jcampdx_nmr.vocab rule {k!r}'
            feats = [m for p, m in FEATURE_TOKENS if re.search(p, raw.lower())]
            return k, lab, feats, f'jcampdx_nmr.vocab rule {k!r} on {t!r}'
    if not bkey.startswith('UNKNOWN'):
        return bkey, blabel, bfeatures, 'nmrml2d.bruker.vocab.classify_experiment'
    return ('UNKNOWN_%dD' % ndim), ('%dD (pulse sequence %s)' % (ndim, raw or '?')), [], 'no rule matched'


NEW_EXPERIMENT_KEYS = {   # keys not in nmrml2d.bruker.vocab; shared with the Varian reader where it has them
    'NOESY_1D_SELECTIVE': 'selective 1D NOE (JEOL noe_1d_dpfgse, Bruker selnogp, Varian selnoesy); distinct from '
                          'NOESY_1D, the presaturation 1D NOESY used for water suppression',
    'TOCSY_1D_SELECTIVE': 'selective 1D TOCSY', 'ROESY_1D_SELECTIVE': 'selective 1D ROESY',
    'H2BC': 'H2BC (heteronuclear two-bond correlation), Varian gH2BC', 'DEPT': 'DEPT', 'APT': 'APT / J-modulated',
    'PRESAT': '1D with presaturation (Varian PRESAT)',
}


# ---------------------------------------------------------------------------
# Acquisition scheme (##.ACQUISITION SCHEME) -> quadrature detection of the indirect dimension
# ---------------------------------------------------------------------------

def acquisition_scheme(text):
    """Normalised ##.ACQUISITION SCHEME (JCAMP-DX 6.00): 'PHASE SENSITIVE', 'NOT PHASE SENSITIVE',
    'ECHO-ANTIECHO', 'STATES', 'TPPI', 'STATES-TPPI', 'QF' ... (NMR Plug-in writes 'NOT PHASESENSITIVE')."""
    if not text:
        return None
    u = re.sub(r'\s+', ' ', str(text).strip().upper())
    compact = u.replace(' ', '').replace('_', '').replace('-', '')
    table = {'NOTPHASESENSITIVE': 'NOT PHASE SENSITIVE', 'PHASESENSITIVE': 'PHASE SENSITIVE',
             'ECHOANTIECHO': 'ECHO-ANTIECHO', 'STATES': 'STATES', 'TPPI': 'TPPI', 'STATESTPPI': 'STATES-TPPI',
             'QF': 'QF', 'QSEQ': 'QSEQ', 'MAGNITUDE': 'NOT PHASE SENSITIVE'}
    label = table.get(compact, u)
    phase_sensitive = None if label in ('QF', 'QSEQ') else label != 'NOT PHASE SENSITIVE'
    if label == 'QF':
        phase_sensitive = False
    return {'label': label, 'as_written': str(text).strip(), 'phase_sensitive': phase_sensitive}


PRIVATE_LABELS = {'OWNER', '$AUTHOR', '$FILENAME', '$NODENAME', '$PARAMETERFILE', '$SITE', '$PROJECTID',
                  '$USER', '$OPERATOR', 'PERSON', '$INSTSERIALNUMBER', '$INSTRUMENTSERIALNUMBER', '$COMMENT'}
PATH_RE = re.compile(r'([A-Za-z]:[\\/]|\\\\|/Users/|/home/|/data/|/opt/|%[0-9A-F]{2}.*[\\/])')
