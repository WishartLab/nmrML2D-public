"""Controlled-vocabulary terms used by the nmrML writer.

Sources (checked by tests/test_terms.py):
  NMRCV  nmrCV 1.1.0 (spec/upstream/nmrCV-1.1.0.owl)
  NMR2D  the nmrML 2D extension terms (spec/ontology/nmr2d.ttl)
  UO     Unit Ontology;  CHEBI  Chemical Entities of Biological Interest
Labels are the ontology labels with whitespace normalised (nmrCV has a few labels with
leading or doubled spaces; see the specification, "Issues found in nmrCV 1.1.0").
"""
from collections import namedtuple

Term = namedtuple('Term', 'cv accession name')

CV_LIST = [
    # id, fullName, version (None: not pinned), URI
    ('NMRCV', 'Nuclear Magnetic Resonance CV', '1.1.0', 'http://nmrml.org/cv/v1.1.0/nmrCV.owl'),
    ('NMR2D', 'nmrML 2D extension vocabulary', '0.1.0', 'https://w3id.org/nmrml/nmr2d/0.1.0/nmr2d.owl'),
    ('UO', 'Unit Ontology', None, 'http://purl.obolibrary.org/obo/uo.owl'),
    ('CHEBI', 'Chemical Entities of Biological Interest', None, 'http://purl.obolibrary.org/obo/chebi.owl'),
]
CV_LIST_1D = [c for c in CV_LIST if c[0] != 'NMR2D']  # 1D documents use released vocabularies only


def nmrcv(acc, name):
    return Term('NMRCV', acc, name)


def nmr2d(acc, name):
    return Term('NMR2D', acc, name)


def uo(acc, name):
    return Term('UO', acc, name)


def chebi(acc, name):
    return Term('CHEBI', acc, name)


# --- units -----------------------------------------------------------------------------
PPM = uo('UO:0000169', 'parts per million')
HERTZ = uo('UO:0000106', 'hertz')
MEGAHERTZ = uo('UO:0000325', 'megaHertz')
SECOND = uo('UO:0000010', 'second')
MICROSECOND = uo('UO:0000029', 'microsecond')
KELVIN = uo('UO:0000012', 'kelvin')
DEGREE = uo('UO:0000185', 'degree')
TESLA = uo('UO:0000228', 'tesla')
DIMENSIONLESS = uo('UO:0000186', 'dimensionless unit')

# --- nuclei ------------------------------------------------------------------------------
NUCLEUS = {
    '1H': chebi('CHEBI:29236', 'protium atom'),
    '2H': chebi('CHEBI:29237', 'deuterium atom'),
    '13C': chebi('CHEBI:36928', 'carbon-13 atom'),
    '15N': chebi('CHEBI:36934', 'nitrogen-15 atom'),
    '19F': chebi('CHEBI:36940', 'fluorine-19 atom'),
    '31P': chebi('CHEBI:37971', 'phosphorus-31 atom'),
}

# --- file content, spectra, pulse sequences ----------------------------------------------
ACQ_PARAM_SET_1D = nmrcv('NMR:1400165', '1D NMR acquisition parameter set')
ACQ_PARAM_SET_2D = nmrcv('NMR:1400166', '2D NMR acquisition parameter set')
SPECTRUM_1D = nmrcv('NMR:1400161', '1D spectrum')
SPECTRUM_2D = nmrcv('NMR:1400162', '2D spectrum')

SPECTRUM_TYPE = {
    'HSQC': nmrcv('NMR:1000107', 'heteronuclear single quantum coherence spectrum'),
    'HSQC_EDITED': nmr2d('NMR2D:0000008', 'multiplicity-edited heteronuclear single quantum coherence spectrum'),
    'HSQC_TOCSY': nmr2d('NMR2D:0000009', 'heteronuclear single quantum coherence-total correlation spectroscopy spectrum'),
    'JRES': nmrcv('NMR:1000128', 'homonuclear J-resolved spectrum'),
    'COSY': nmr2d('NMR2D:0000001', 'correlation spectroscopy spectrum'),
    'DQF_COSY': nmr2d('NMR2D:0000002', 'double-quantum-filtered correlation spectroscopy spectrum'),
    'TOCSY': nmr2d('NMR2D:0000003', 'total correlation spectroscopy spectrum'),
    'NOESY': nmr2d('NMR2D:0000004', 'nuclear Overhauser effect spectroscopy spectrum'),
    'ROESY': nmr2d('NMR2D:0000005', 'rotating-frame Overhauser effect spectroscopy spectrum'),
    'HMBC': nmr2d('NMR2D:0000006', 'heteronuclear multiple bond correlation spectrum'),
    'HMQC': nmr2d('NMR2D:0000007', 'heteronuclear multiple quantum coherence spectrum'),
    'H2BC': nmr2d('NMR2D:0000104', 'heteronuclear two-bond correlation spectrum'),
    'ADEQUATE': nmr2d('NMR2D:0000105', 'ADEQUATE spectrum'),
    'INADEQUATE': nmr2d('NMR2D:0000106', 'INADEQUATE spectrum'),
    'HSQMBC': nmr2d('NMR2D:0000107', 'heteronuclear single quantum multiple bond correlation spectrum'),
    'HETLOC': nmr2d('NMR2D:0000108', 'HETLOC spectrum'),
}

PULSE_SEQUENCE = {
    'NOESY_1D': nmrcv('NMR:1400142', 'nuclear overhauser and exchange spectroscopy-presat'),
    'CPMG': nmrcv('NMR:1400167', 'carr purcell meiboom gill pulse sequence'),
    'TOCSY': nmrcv('NMR:1400168', 'total correlation spectroscopy pulse sequence'),
    'JRES': nmrcv('NMR:1400170', 'J-resolved pulse sequence'),
    'COSY': nmr2d('NMR2D:0000010', 'correlation spectroscopy pulse sequence'),
    'DQF_COSY': nmr2d('NMR2D:0000010', 'correlation spectroscopy pulse sequence'),
    'NOESY': nmr2d('NMR2D:0000011', 'nuclear Overhauser effect spectroscopy pulse sequence'),
    'HSQC': nmr2d('NMR2D:0000012', 'heteronuclear single quantum coherence pulse sequence'),
    'HSQC_EDITED': nmr2d('NMR2D:0000012', 'heteronuclear single quantum coherence pulse sequence'),
    'HMBC': nmr2d('NMR2D:0000014', 'heteronuclear multiple bond correlation pulse sequence'),
    'ROESY': nmr2d('NMR2D:0000017', 'rotating-frame Overhauser effect spectroscopy pulse sequence'),
    'HMQC': nmr2d('NMR2D:0000018', 'heteronuclear multiple quantum coherence pulse sequence'),
    'NOAH': nmr2d('NMR2D:0000109', 'NOAH supersequence'),
    'DEPT': nmr2d('NMR2D:0000110', 'DEPT pulse sequence'),
    'APT': nmr2d('NMR2D:0000111', 'attached proton test pulse sequence'),
    'NOESY_1D_SELECTIVE': nmr2d('NMR2D:0000112', 'selective 1D NOESY pulse sequence'),
    'TOCSY_1D_SELECTIVE': nmr2d('NMR2D:0000113', 'selective 1D TOCSY pulse sequence'),
    'ROESY_1D_SELECTIVE': nmr2d('NMR2D:0000114', 'selective 1D ROESY pulse sequence'),
}
# More specific pulse sequences, chosen from the Bruker pulse program name
PULSE_SEQUENCE_BY_PROGRAM = [
    (r'^hsqcetgpsisp', nmr2d('NMR2D:0000013', 'sensitivity-improved echo-antiecho heteronuclear single quantum coherence pulse sequence')),
    (r'^dipsi2', nmr2d('NMR2D:0000015', 'DIPSI-2 total correlation spectroscopy pulse sequence')),
    (r'^jresgp', nmr2d('NMR2D:0000016', 'gradient-selected J-resolved pulse sequence')),
]
PULSE_SEQUENCE_1D_SAFE = {'NOESY_1D', 'CPMG'}  # terms from released nmrCV, usable in 1.0.rc1 documents

# --- quadrature / encoding ----------------------------------------------------------------
ENCODING = {
    'TPPI': nmrcv('NMR:1400051', 'time proportional phase incrementation'),
    'States-TPPI': nmrcv('NMR:1400053', 'states-time proportional phase incrementation'),
    'Echo-Antiecho': nmrcv('NMR:1400057', 'echo anti-echo coherence selection'),
    'echo-antiecho': nmrcv('NMR:1400057', 'echo anti-echo coherence selection'),
    'States': nmr2d('NMR2D:0000020', 'States quadrature detection'),
    'QF': nmr2d('NMR2D:0000021', 'single-channel detection'),
    'QSEQ': nmr2d('NMR2D:0000022', 'sequential quadrature detection'),
    'undefined': nmrcv('NMR:1000008', 'quadrature detection'),
}
ACQUISITION_MODE = {
    'DQD': nmr2d('NMR2D:0000023', 'digital quadrature detection'),
    'qsim': nmr2d('NMR2D:0000024', 'simultaneous quadrature detection'),
    'qseq': nmr2d('NMR2D:0000022', 'sequential quadrature detection'),
    'qf': nmr2d('NMR2D:0000021', 'single-channel detection'),
}
UNIFORM_SAMPLING = nmrcv('NMR:1000349', 'uniform sampling')
NON_UNIFORM_SAMPLING = nmrcv('NMR:1000350', 'non-uniform sampling')

# --- processing ----------------------------------------------------------------------------
FOURIER_TRANSFORM = nmrcv('NMR:1000070', 'FID fourier transformation')
WINDOW = {
    'em': nmrcv('NMR:1400069', 'exponential multiplication window function'),
    'gm': nmrcv('NMR:1400070', 'Gaussian window function'),
    'sine': nmrcv('NMR:1400071', 'sine window function'),
    'qsine': nmrcv('NMR:1400072', 'sine squared window'),
    'trap': nmrcv('NMR:1000104', 'trapezoid window function'),
    'sinc': nmrcv('NMR:1000102', 'sinc window multiplication of FID (1D)'),
    'traf': nmrcv('NMR:1000256', 'traf window function'),
    'trafs': nmrcv('NMR:1000257', 'trafs window function'),
}
LINE_BROADENING = nmrcv('NMR:1400097', 'line broadening')
SINE_ANGLE = nmrcv('NMR:1000057', 'angle of sinusoid')
GAUSS_MAX = nmrcv('NMR:1000430', 'Gaussian maximum position')
ZERO_ORDER_PHASE = nmrcv('NMR:1400079', 'zero order phase correction')
FIRST_ORDER_PHASE = nmrcv('NMR:1400080', 'first order phase correction')
BASELINE_POLYNOMIAL = nmrcv('NMR:1000225', 'baseline correction using polynomial function')
SYMMETRISATION = nmrcv('NMR:1400081', 'symmetrisation')
TILT = nmr2d('NMR2D:0000052', 'spectrum tilt')
SYMJ = nmr2d('NMR2D:0000053', 'J-resolved symmetrization')
MAGNITUDE_CALC = nmr2d('NMR2D:0000054', 'magnitude calculation')
VALUE_TYPE = {
    'real (phase-sensitive)': nmrcv('NMR:1000205', 'real value type'),
    'magnitude': nmrcv('NMR:1000204', 'magnitude value type'),
    'power': nmrcv('NMR:1000203', 'power value type'),
}
PROJECTION = {
    'positive projection': nmrcv('NMR:1000100', 'skyline projection'),
    'sum projection': nmrcv('NMR:1400077', 'summation projection'),
}

# --- files ----------------------------------------------------------------------------------
BRUKER_FORMAT = nmrcv('NMR:1400320', 'Bruker UXNMR/XWIN-NMR format')
FILE_TERMS = {
    'fid': [nmrcv('NMR:1400119', 'FID file'), nmrcv('NMR:1000262', 'fid file')],
    'ser': [nmrcv('NMR:1400119', 'FID file'), nmr2d('NMR2D:0000060', 'Bruker ser file')],
    'acqus': [nmrcv('NMR:1002006', 'acquisition parameter file'), nmrcv('NMR:1000229', 'acqus')],
    'acqu2s': [nmrcv('NMR:1002006', 'acquisition parameter file'), nmrcv('NMR:1000313', 'acqu2s')],
    'procs': [nmrcv('NMR:1400123', 'processing parameter file'), nmrcv('NMR:1000251', 'procs')],
    'proc2s': [nmrcv('NMR:1400123', 'processing parameter file'), nmrcv('NMR:1000315', 'proc2s')],
    'title': [nmrcv('NMR:1400123', 'processing parameter file'), nmrcv('NMR:1000320', 'title file')],
    '1r': [nmrcv('NMR:1000318', 'Bruker NMR spectrum file'), nmrcv('NMR:1000319', '1R file')],
    '1i': [nmrcv('NMR:1000318', 'Bruker NMR spectrum file'), nmr2d('NMR2D:0000065', 'Bruker 1i file')],
    '2rr': [nmrcv('NMR:1000318', 'Bruker NMR spectrum file'), nmr2d('NMR2D:0000061', 'Bruker 2rr file')],
    '2ri': [nmrcv('NMR:1000318', 'Bruker NMR spectrum file'), nmr2d('NMR2D:0000062', 'Bruker 2ri file')],
    '2ir': [nmrcv('NMR:1000318', 'Bruker NMR spectrum file'), nmr2d('NMR2D:0000063', 'Bruker 2ir file')],
    '2ii': [nmrcv('NMR:1000318', 'Bruker NMR spectrum file'), nmr2d('NMR2D:0000064', 'Bruker 2ii file')],
    'pulse_program': [nmrcv('NMR:1400122', 'pulse sequence file')],
    'rf_shape': [nmrcv('NMR:1400121', 'shaped pulse file')],
    'gradient_shape': [nmrcv('NMR:1400122', 'pulse sequence file'), nmr2d('NMR2D:0000069', 'gradient shape file')],
    'composite_pulse_decoupling_program': [nmrcv('NMR:1400122', 'pulse sequence file'),
                                           nmr2d('NMR2D:0000070', 'composite pulse decoupling program file')],
    'frequency_list': [nmrcv('NMR:1400122', 'pulse sequence file'), nmr2d('NMR2D:0000071', 'frequency list file')],
    'acquisition_audit_trail': [nmrcv('NMR:1000310', 'acquisition log file'),
                                nmr2d('NMR2D:0000067', 'acquisition audit trail file')],
    'processing_audit_trail': [nmrcv('NMR:1400267', 'data file'), nmr2d('NMR2D:0000068', 'processing audit trail file')],
    'acquisition_parameters': [nmrcv('NMR:1002006', 'acquisition parameter file')],
    'acquisition_status_parameters': [nmrcv('NMR:1002006', 'acquisition parameter file')],
    'acquisition_method_parameters': [nmrcv('NMR:1002006', 'acquisition parameter file')],
    'processing_parameters': [nmrcv('NMR:1400123', 'processing parameter file')],
    'processing_status_parameters': [nmrcv('NMR:1400123', 'processing parameter file')],
    'sampling_schedule': [nmrcv('NMR:1400267', 'data file'), nmr2d('NMR2D:0000097', 'sampling schedule file')],
    'pulse_program_precompiled': [nmrcv('NMR:1400122', 'pulse sequence file'),
                                  nmr2d('NMR2D:0000098', 'precompiled pulse program file')],
    'pulse_program_include': [nmrcv('NMR:1400122', 'pulse sequence file'),
                              nmr2d('NMR2D:0000099', 'pulse program include file')],
    'pulse_program_source': [nmrcv('NMR:1400122', 'pulse sequence file')],
}
GENERIC_FILE = nmrcv('NMR:1400267', 'data file')
RAW_DATA_NOT_AVAILABLE = nmr2d('NMR2D:0000102', 'raw data not available')

# --- instrument and software -------------------------------------------------------------------
BRUKER_INSTRUMENT = nmrcv('NMR:1400198', 'Bruker NMR instrument')
AVANCE_III_HD = nmrcv('NMR:1000371', 'AVANCE III HD')
BRUKER = nmrcv('NMR:1400256', 'Bruker')
CRYOPROBE = nmrcv('NMR:1400191', 'Bruker CryoProbe')
INVERSE_PROBE = nmrcv('NMR:1000325', 'inverse detection NMR probe')
FIELD_STRENGTH = nmrcv('NMR:1400253', 'magnetic field strength')
SAMPLE_TUBE = nmrcv('NMR:1400132', 'NMR sample tube')
PRESAT = nmrcv('NMR:1400066', 'pre-acquisition water suppression')
TOPSPIN = nmrcv('NMR:1400215', 'Bruker TopSpin software')
XWIN_NMR = nmrcv('NMR:1000352', 'Bruker XWIN-NMR software')

# --- other vendors (nmrCV 1.1.0) -----------------------------------------------------------------
VARIAN_FORMAT = nmrcv('NMR:1400297', 'Varian VNMR format')
JCAMP_FORMAT = nmrcv('NMR:1400300', 'JCAMP DX format')
JEOL_DELTA_FORMAT = nmrcv('NMR:1400290', 'Jeol Delta format')
VARIAN_FID_FILE = nmrcv('NMR:1000263', 'Varian FID file')
VARIAN_ACQ_PARAM_FILE = nmrcv('NMR:1000227', 'Varian acquisition parameter file')
PROCPAR = nmrcv('NMR:1000228', 'procpar')
ACQ_LOG_FILE = nmrcv('NMR:1000310', 'acquisition log file')
JCAMP_FILE = nmr2d('NMR2D:0000103', 'JCAMP-DX NMR data file')
VARIAN_SOFTWARE = nmrcv('NMR:1000276', 'Varian NMR software')
VNMRJ = nmrcv('NMR:1000277', 'VnmrJ software')
OPENVNMRJ = nmr2d('NMR2D:0000115', 'OpenVnmrJ software')
DELTA = nmrcv('NMR:1400230', 'Delta NMR software')
MESTRELAB = nmrcv('NMR:1000239', 'Mestrelab software')
VARIAN_INSTRUMENT = nmrcv('NMR:1400234', 'Varian NMR instrument')
VARIAN_VNMRS = nmrcv('NMR:1000395', 'Varian VNMRS instrument')
VARIAN_INOVA = nmrcv('NMR:1400236', 'Varian INOVA')
VARIAN_MERCURY = nmrcv('NMR:1400235', 'Varian MERCURY')
VARIAN_COLD_PROBE = nmrcv('NMR:1000237', 'Varian liquid cold probe')
VARIAN = nmrcv('NMR:1400257', 'Varian')
JEOL_INSTRUMENT = nmrcv('NMR:1400226', 'JEOL NMR instrument')
JEOL = nmrcv('NMR:1400258', 'JEOL')
NMR_INSTRUMENT = nmrcv('NMR:1400059', 'NMR instrument')
ICON_NMR = nmrcv('NMR:1000164', 'Bruker Biospin ICON-NMR software')
NMR_SOFTWARE = nmrcv('NMR:1400213', 'NMR software')
