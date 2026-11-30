"""JCAMP-DX NMR reader (nmrml2d.jcampdx_nmr).

Unit tests use synthetic data with known answers. Tests marked `data` read the NP-MRD JCAMP-DX
deposits from NMRML2D_NPMRD_DATA (one folder per deposit id, LABEL.txt inside starting with
'jcamp'); they are skipped when the folder is missing. The deposits contain owner names and user
paths, so nothing from them is copied into the repository.
"""
import json
import os
import warnings

import numpy as np
import pytest

from nmrml2d.jcampdx_nmr import (asdf, layout, load_component, normalize_label, parse_dataset, parse_text,
                                 restore_dataset, verify_folder)
from nmrml2d.jcampdx_nmr.vocab import acquisition_scheme, classify_sequence, parse_nucleus

from conftest import NPMRD_DATA as NPMRD


# ---------------------------------------------------------------------------
# ASDF decoding
# ---------------------------------------------------------------------------

def test_sqz_dif_dup_tokens():
    x, ys, kinds, info = asdf.decode_line('100@A1b2')
    assert x == 100 and ys == [0, 11, -22] and info['counts']['SQZ'] == 3
    x, ys, kinds, _ = asdf.decode_line('7A0JKq%J1')          # J = +1, K = +2, q = -8, % = 0, J1 = +11
    assert ys == [10, 11, 13, 5, 5, 16] and kinds[-1] == asdf.DIF
    _, ys, _, _ = asdf.decode_line('0A0T')                  # DUP of an absolute value
    assert ys == [10, 10]
    _, ys, _, _ = asdf.decode_line('0A0JU')                 # DUP of a difference repeats the difference
    assert ys == [10, 11, 12, 13]
    _, ys, _, _ = asdf.decode_line('0@S0')                  # S0 = ten times in total
    assert ys == [0] * 10
    _, ys, _, _ = asdf.decode_line('0d8i99')                # negative SQZ: d8 = -48, i99 = -999
    assert ys == [-48, -999]


def test_affn_and_pac_forms():
    assert asdf.decode_line('1 10 20 -30')[1] == [10, 20, -30]
    assert asdf.decode_line('1+10+20-30')[1] == [10, 20, -30]
    assert asdf.decode_line('1,10,20,-30')[1] == [10, 20, -30]
    x, ys, _, _ = asdf.decode_line('0.5 1.5E+02 -2.5e-1', form='AFFN')
    assert x == 0.5 and ys == [150.0, -0.25]
    assert asdf.detect_form('1 1.5E+02 -2.5e-1') == 'AFFN' and asdf.detect_form('12A3J4') == 'ASDF'
    _, ys, _, info = asdf.decode_line('1 2 ? 4')
    assert np.isnan(ys[1]) and info['counts']['missing'] == 1


def test_y_check_is_verified_and_dropped():
    vals, info = asdf.decode_xpp([(1, '0A0JJ'), (2, '2A2J'), (3, '3A3')])
    assert vals == [10, 11, 12, 13]
    yc = info['y_check']
    assert yc['checked'] == 2 and yc['passed'] == 2 and yc['failed'] == 0
    assert [lx[2] for lx in info['line_abscissas']] == [0, 2, 3]      # abscissa = first value incl. the check value


def test_y_check_mismatch_is_reported():
    vals, info = asdf.decode_xpp([(1, '0A0JJ'), (2, '2A5J')], y_check=True)
    assert vals == [10, 11, 12, 16]                       # check value dropped, chain continues from it
    assert info['y_check']['failed'] == 1
    d = info['y_check']['details'][0]
    assert d['check_value'] == 15 and d['decoded_value'] == 12


def test_no_check_after_a_line_ending_in_dup_jeol():
    # JEOL Delta v1.10: a line ending with a DUP is not followed by a check value
    lines = [(1, '0A0JT'), (2, '3A3J')]
    vals, info = asdf.decode_xpp(lines, expected=5)
    assert vals == [10, 11, 12, 13, 14]
    assert info['y_check']['reading_key'] == 'no_check_after_dup'
    vals, info = asdf.decode_xpp(lines, y_check=True)     # standard reading: the 13 is taken as a failed check
    assert len(vals) == 4 and info['y_check']['failed'] == 1


def test_missing_check_value_kept_when_the_count_requires_it():
    # a DIF line followed by a new value (the writer dropped a DUP at the end of a full line)
    vals, info = asdf.decode_xpp([(1, '0A0JJ'), (2, '3A3J')], expected=5)
    assert vals == [10, 11, 12, 13, 14] and info['y_check']['kept_as_new_point'] == 1


def test_writer_without_y_check():
    vals, info = asdf.decode_xpp([(1, '0A0JJ'), (2, '3A5J'), (3, '5A9J')])
    assert vals == [10, 11, 12, 15, 16, 19, 20]
    assert info['y_check']['reading_key'] == 'none'


def test_int32_overflow_of_dif_sums_is_repaired():
    true = [2147483600, 2147483640, -2147483600, -2147483590]
    wrap = lambda v: (v + 2 ** 31) % 2 ** 32 - 2 ** 31
    d1, d2, d3 = (wrap(true[i + 1] - true[i]) for i in range(3))
    sq = lambda v: asdf._pseudo(v, asdf._SQZ_POS, asdf._SQZ_NEG)
    dif = lambda v: asdf._pseudo(v, asdf._DIF_POS, asdf._DIF_NEG)
    lines = [(1, '0' + sq(true[0]) + dif(d1) + dif(d2)), (2, '2' + sq(true[2]) + dif(d3)), (3, '3' + sq(true[3]))]
    vals, info = asdf.decode_xpp(lines, expected=4)
    assert vals == true
    assert info['int32_wrap']['applied'] and info['y_check']['passed_modulo_2_32'] == 1


@pytest.mark.parametrize('mode', ['AFFN', 'PAC', 'SQZ', 'DIF', 'DIFDUP'])
def test_encode_decode_round_trip(mode):
    rng = np.random.default_rng(7)
    values = [int(v) for v in rng.integers(-5000, 5000, size=257)]
    values[40:60] = [123] * 20                             # runs exercise DUP
    values[100:120] = list(range(100, 120))                # constant differences exercise DUP of DIF
    xs = list(range(1000, 1000 - 257, -1))
    lines = list(enumerate(asdf.encode_xpp(values, xs, per_line=9, mode=mode), 1))
    vals, info = asdf.decode_xpp(lines, expected=len(values))
    assert vals == values
    assert info['y_check']['failed'] == 0 and info['y_check']['kept_as_new_point'] == 0
    xc = asdf.check_abscissas(info['line_abscissas'], 1000, -1, 1)
    assert xc['ok'] and xc['max_deviation_points'] == 0


def test_tuple_tables():
    rows, info = asdf.decode_tuples([(1, '1.0, 2.0; 3.0,4.0'), (2, '5, 6  7, ?')])
    assert rows == [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0], [7.0, None]] and info['tuples'] == 4


def test_hilbert_helper_matches_known_pair():
    t = np.linspace(0, 1, 256, endpoint=False)
    re_, im_ = np.cos(2 * np.pi * 8 * t), np.sin(2 * np.pi * 8 * t)
    assert layout.correlation(layout.hilbert_imag(re_), im_) > 0.999


# ---------------------------------------------------------------------------
# Labels, blocks, vocabulary
# ---------------------------------------------------------------------------

def test_label_normalisation():
    keys = {normalize_label(x) for x in ('DATA TYPE', 'DATATYPE', 'data_type', 'Data-Type', 'DATA/TYPE')}
    assert keys == {'DATATYPE'}
    assert normalize_label('VAR_NAME') == normalize_label('VAR NAME') == 'VARNAME'
    assert normalize_label('$PARAMETER FILE') == normalize_label('$PARAMETERFILE')
    assert normalize_label('.OBSERVE FREQUENCY') == '.OBSERVEFREQUENCY'


def test_block_structure_link_comments_and_multiline():
    text = '\n'.join([
        '##TITLE= outer', '##JCAMP-DX= 5.01', '##DATA TYPE= LINK', '##BLOCKS= 2',
        '##TITLE= first', 'second title line', '##JCAMP-DX= 5.01 $$ some writer 2.0', '##DATA TYPE= NMR SPECTRUM',
        '##BLOCK_ID= 1', '$$ a comment line', '##$SITE', '##END=',
        '##TITLE= second', '##DATATYPE= NMR PEAK TABLE', '##BLOCK_ID= 2', '##PEAK TABLE= (XY..XY)', '1.0, 2.0; 3.0, 4.0',
        '##END=', '##END='])
    st = parse_text(text)
    b0, b1, b2 = st['blocks']
    assert b0['children'] == [1, 2] and b1['parent'] == 0 and all(b['closed'] for b in st['blocks'])
    assert b1['title'] == 'first\nsecond title line' and b1['block_id'] == 1
    assert b1['comments'][0]['text'] == 'a comment line'
    assert any(f['detail'].startswith('"##$SITE" has no') for f in st['findings'])
    assert b2['data_type'] == 'NMR PEAK TABLE' and b2['tables'][0]['format']['symbols'] == 'XY'


def test_unclosed_link_block_is_a_finding():
    st = parse_text('##TITLE= l\n##DATA TYPE= LINK\n##BLOCKS= 1\n##TITLE= c\n##DATA TYPE= NMR SPECTRUM\n##END=\n')
    assert any('not closed' in f['detail'] for f in st['findings'])


@pytest.mark.parametrize('text,symbol', [('^1H', '1H'), ('1H', '1H'), ('^13C', '13C'), ('C13', '13C'),
                                         ('Carbon13', '13C'), ('Proton', '1H'), ('^Proton', '1H'), ('15N', '15N'),
                                         ('Nitrogen15', '15N'), ('^Carbon', '13C')])
def test_nucleus_forms(text, symbol):
    assert parse_nucleus(text)['symbol'] == symbol


@pytest.mark.parametrize('name,nd,key', [
    ('ghsqcad.jxp', 2, 'HSQC'), ('gHSQCAD', 2, 'HSQC'), ('hsqc_edit_dec_ph', 2, 'HSQC_EDITED'),
    ('hsqcedetgpsisp2.3', 2, 'HSQC_EDITED'), ('hsqcetgpsisp2.2', 2, 'HSQC'), ('cosy.jxp', 2, 'COSY'),
    ('cosygpmfppqf', 2, 'COSY'), ('noesy_phase_pfgz', 2, 'NOESY'), ('hmbcgpndqf', 2, 'HMBC'), ('croesyphpr', 2, 'ROESY'),
    ('zgpg30', 1, 'ZG'), ('single_pulse.ex2', 1, 'ZG'), ('PULSE ACQUISITION DEC', 1, 'ZG'),
    ('noe_1d_dpfgse.ex', 1, 'NOESY_1D_SELECTIVE'), ('noesygppr1d', 1, 'NOESY_1D'), ('dipsi2esgpph', 2, 'TOCSY'),
    ('jresgpprqf', 2, 'JRES'), ('selnogp', 1, 'NOESY_1D_SELECTIVE'), ('deptsp135', 1, 'DEPT'),
    ('mystery', 2, 'UNKNOWN_2D')])
def test_experiment_keys(name, nd, key):
    assert classify_sequence(name, nd)[0] == key


def test_acquisition_scheme_forms():
    assert acquisition_scheme('NOT PHASESENSITIVE')['label'] == 'NOT PHASE SENSITIVE'
    assert acquisition_scheme('ECHO-ANTIECHO')['phase_sensitive'] is True
    assert acquisition_scheme('PHASE SENSITIVE')['phase_sensitive'] is True


# ---------------------------------------------------------------------------
# Synthetic files: orientation, FID, private fields, restore, on_error
# ---------------------------------------------------------------------------

def _write(path, lines):
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


ASC_VALUES = [10, 11, 13, 13, 13, 20, 0, -5, -5, 7, 8]


def _ascending_1d(folder):
    xs = [-1000 + 1000 * i for i in range(len(ASC_VALUES))]       # X / XFACTOR, ascending ppm
    _write(folder / 'spec.jdx', [
        '##TITLE= link', '##JCAMP-DX= 5.01', '##DATA TYPE= LINK', '##BLOCKS= 2',
        '##TITLE= ascending 1D', '##JCAMP-DX= 5.01 $$ synthetic writer 1.0', '##DATA TYPE= NMR SPECTRUM',
        '##DATA CLASS= XYDATA', '##BLOCK_ID= 1', '##ORIGIN= synthetic', '##OWNER= Jane Doe',
        '##$FILENAME= C:\\Users\\someone\\spec.jdf', '##LONG DATE= 2024/01/ 2 03:04:05',
        '##.OBSERVE FREQUENCY= 400.0', '##.OBSERVE NUCLEUS= ^1H', '##.PULSE SEQUENCE= zg30',
        '##.SHIFT REFERENCE= (INTERNAL, TMS, 2, 0.0)',
        '##XUNITS= PPM', '##YUNITS= ARBITRARY UNITS', '##FIRSTX= -1.0', '##LASTX= 9.0', '##DELTAX= 1.0',
        '##XFACTOR= 0.001', '##YFACTOR= 0.5', '##FIRSTY= 5.0', '##NPOINTS= 11', '##XYDATA= (X++(Y..Y))']
        + asdf.encode_xpp(ASC_VALUES, xs, per_line=4) + ['##END=',
        '##TITLE= peaks', '##JCAMP-DX= 5.01', '##DATA TYPE= NMR PEAK TABLE', '##BLOCK_ID= 2',
        '##PEAK TABLE= (XY..XY)', '4.0, 10.0; 8.0, 5.5', '##END=', '##END='])
    return folder


def test_ascending_axis_is_reported_descending_and_reversed_on_load(tmp_path):
    doc = parse_dataset(str(_ascending_1d(tmp_path)))
    p = doc['dataset']['processing'][0]
    d = p['dimensions'][0]
    assert d['axis_ppm']['first'] == 9.0 and d['axis_ppm']['last'] == -1.0 and d['axis_ppm']['step'] == -1.0
    assert d['axis_Hz']['first'] == pytest.approx(3600.0) and 'reversed' in d['storage_order']
    r = load_component(doc, p, 'R')
    assert r.tolist() == [v * 0.5 for v in reversed(ASC_VALUES)]
    assert p['data'][0]['reverse_axes'] == [True]
    assert d['shift_reference']['agrees_with_axis'].startswith('counting from 1')
    acq = doc['dataset']['acquisition']
    assert acq['started'] == '2024-01-02T03:04:05' and acq['experiment']['key'] == 'ZG'
    assert acq['raw_data']['present'] is False
    peaks = doc['files'][0]['parsed']['blocks'][2]['tables'][0]['decoded']
    assert peaks['tuples'] == 2 and peaks['first_rows'][1] == [8.0, 5.5]
    checks = {c['check']: c for c in doc['integrity']['checks']}
    assert checks['##BLOCKS= equals the number of child blocks']['ok']
    assert checks['##FIRSTY = first ordinate x ##YFACTOR']['ok']
    assert checks['line abscissas agree with the point index']['ok']


def test_private_fields_are_pointers(tmp_path):
    doc = parse_dataset(str(_ascending_1d(tmp_path)))
    pf = doc['source']['private_fields']
    assert {x['label'] for x in pf} >= {'##OWNER', '##$FILENAME'}
    assert 'Jane Doe' not in json.dumps(pf)
    owner = next(x for x in pf if x['label'] == '##OWNER')
    assert owner['copied_to'] == ['/dataset/acquisition/operator']
    assert doc['dataset']['acquisition']['operator'] == 'Jane Doe'


def test_restore_is_byte_exact(tmp_path):
    (tmp_path / 'src').mkdir()
    folder = _ascending_1d(tmp_path / 'src')
    doc = json.loads(json.dumps(parse_dataset(str(folder)), allow_nan=False))
    restore_dataset(doc, str(tmp_path / 'out'))
    assert verify_folder(doc, str(tmp_path / 'out')) == ([], [], [])
    single = parse_dataset(str(folder / 'spec.jdx'))
    assert single['source']['file_name'] == 'spec.jdx' and single['source']['file_count'] == 1


def _two_d(folder, ascending_pages=True):
    f1 = [1.0, 2.0, 3.0] if ascending_pages else [3.0, 2.0, 1.0]
    rows = {1.0: [1, 2, 3, 4], 2.0: [5, 6, 7, 8], 3.0: [9, 10, 11, 12]}
    lines = ['##TITLE= synthetic 2D', '##JCAMP-DX= 6.00', '##DATA TYPE= nD NMR SPECTRUM', '##DATA CLASS= NTUPLES',
             '##NUM DIM= 2', '##ORIGIN= synthetic', '##.OBSERVE FREQUENCY= 400.0', '##.OBSERVE NUCLEUS= ^1H',
             '##.PULSE SEQUENCE= hsqcetgpsisp2.2', '##.ACQUISITION SCHEME= ECHO-ANTIECHO',
             '##NTUPLES= nD NMR SPECTRUM', '##VAR_NAME= FREQUENCY1, FREQUENCY2, SPECTRUM', '##SYMBOL= F1, F2, Y',
             '##.NUCLEUS= 13C, 1H', '##VAR_TYPE= INDEPENDENT, INDEPENDENT, DEPENDENT', '##VAR_FORM= AFFN, ASDF, ASDF',
             '##VAR_DIM= 3, 4, 12', '##UNITS= PPM, PPM, ARBITRARY UNITS',
             f'##FIRST= {f1[0]}, 10.0, ', f'##LAST= {f1[-1]}, 7.0, ', '##FACTOR= 1, 1, 2.0']
    for v in f1:
        lines += [f'##PAGE= F1={v}', f'##FIRST= {f1[0]}, 10.0, {rows[v][0] * 2.0}', '##DATA TABLE= (F2++(Y..Y)), PROFILE']
        lines += asdf.encode_xpp(rows[v], [10, 9, 8, 7], per_line=3)
    lines += ['##END NTUPLES= nD NMR SPECTRUM', '##END=']
    _write(folder / 'two_d.jdx', lines)
    return folder


def test_2d_rows_follow_the_bruker_orientation(tmp_path):
    doc = parse_dataset(str(_two_d(tmp_path)))
    p = doc['dataset']['processing'][0]
    rr = load_component(doc, p, 'RR')
    assert rr.shape == (3, 4)
    assert rr[0].tolist() == [18, 20, 22, 24] and rr[-1].tolist() == [2, 4, 6, 8]   # row 0 = highest F1 ppm
    f2, f1 = p['dimensions']
    assert (f2['label'], f1['label']) == ('F2', 'F1')
    assert f1['axis_ppm']['first'] == 3.0 and f1['axis_ppm']['last'] == 1.0
    assert f2['axis_ppm']['first'] == 10.0 and f2['nucleus']['symbol'] == '1H' and f1['nucleus']['symbol'] == '13C'
    assert f1['reference_frequency_MHz'] == pytest.approx(400 * 0.25145020)
    assert 'Xi(13C)' in f1['derived']['reference_frequency_MHz']
    assert p['data'][0]['reverse_axes'] == [True, False]
    acq = doc['dataset']['acquisition']
    assert acq['experiment']['key'] == 'HSQC' and acq['experiment']['display_name'] == '1H-13C HSQC'
    assert acq['dimensions'][1]['quadrature_detection']['label'] == 'ECHO-ANTIECHO'


def test_2d_pages_stored_last_to_first(tmp_path):
    doc = parse_dataset(str(_two_d(tmp_path, ascending_pages=False)))   # FIRST=3 > LAST=1: descending, pages in order
    p = doc['dataset']['processing'][0]
    rr = load_component(doc, p, 'RR')
    assert rr[0].tolist() == [18, 20, 22, 24] and p['data'][0]['reverse_axes'] == [False, False]


def test_fid_block_is_raw_data(tmp_path):
    re_, im_ = [100, 80, 60, 40, 20, 0], [0, -10, -20, -30, -40, -50]
    xs = list(range(6))
    lines = ['##TITLE= fid', '##JCAMP-DX= 5.01', '##DATA TYPE= NMR FID', '##DATA CLASS= NTUPLES',
             '##.OBSERVE FREQUENCY= 400.0', '##.OBSERVE NUCLEUS= ^1H', '##NTUPLES= NMR FID',
             '##VAR_NAME= TIME, FID/REAL, FID/IMAG, PAGE NUMBER', '##SYMBOL= X, R, I, N',
             '##VAR_TYPE= INDEPENDENT, DEPENDENT, DEPENDENT, PAGE', '##VAR_FORM= AFFN, ASDF, ASDF, AFFN',
             '##VAR_DIM= 6, 6, 6, 2', '##UNITS= SECONDS, ARBITRARY UNITS, ARBITRARY UNITS,',
             '##FIRST= 0.0, 100, 0, 1', '##LAST= 0.005, 0, -50, 2', '##FACTOR= 0.001, 1, 1, 1',
             '##PAGE= N=1', '##DATA TABLE= (X++(R..R)), XYDATA'] + asdf.encode_xpp(re_, xs, per_line=4) + \
            ['##PAGE= N=2', '##DATA TABLE= (X++(I..I)), XYDATA'] + asdf.encode_xpp(im_, xs, per_line=4) + \
            ['##END NTUPLES= NMR FID', '##END=']
    _write(tmp_path / 'fid.jdx', lines)
    doc = parse_dataset(str(tmp_path))
    acq = doc['dataset']['acquisition']
    assert acq['raw_data']['present'] is True
    p = doc['dataset']['processing'][0]
    assert p['kind'] == '1D FID' and p['dimensions'][0]['axis_s']['last'] == 0.005
    assert load_component(doc, p, 'I').tolist() == im_ and load_component(doc, p, 'R').tolist() == re_


def test_on_error_record_keeps_files(tmp_path, monkeypatch):
    folder = _ascending_1d(tmp_path)
    from nmrml2d.jcampdx_nmr import reader

    def boom(*a, **k):
        raise RuntimeError('model failed')
    monkeypatch.setattr(reader, 'build_dataset_model', boom)
    doc = parse_dataset(str(folder), on_error='record')
    assert doc['source']['complete'] is False and doc['dataset'] is None
    assert doc['errors'][0]['stage'] == 'dataset_model' and 'model failed' in doc['errors'][0]['error']
    assert doc['files'][0]['content']['encoding'] == 'text'
    with pytest.raises(RuntimeError):
        parse_dataset(str(folder))
    monkeypatch.setattr(reader, '_decode_layout', boom)
    doc = parse_dataset(str(folder), on_error='record')
    assert any(e['stage'].startswith('parse ') for e in doc['errors'])


def test_load_component_unknown_code(tmp_path):
    doc = parse_dataset(str(_ascending_1d(tmp_path)))
    with pytest.raises(KeyError):
        load_component(doc, doc['dataset']['processing'][0], 'RI')


# ---------------------------------------------------------------------------
# NP-MRD deposits
# ---------------------------------------------------------------------------

# id: exporter, JCAMP version, storage, components -> shape, (F2 or X first, last ppm), (F1 first, last ppm), key
EXPECTED = {
    '8993': ('JEOL Delta NMR', '6.00', 'NTUPLES', {'RR': (1024, 1024)}, (12.50511, -2.49045), (12.50173, -2.48708), 'COSY'),
    '9400': ('JEOL Delta NMR', '6.00', 'NTUPLES', {'RR': (512, 819), 'RI': (512, 819)}, (12.49160, -2.49160),
             (12.50079, -2.47149), 'NOESY'),
    '14988': ('JEOL Delta NMR', '5.01', 'NTUPLES', {'RR': (512, 1638), 'RI': (512, 1638)}, (10.99988, -0.99256),
              (225.09739, -24.60872), 'HSQC'),
    '21426': ('NMR Plug-in', '6.0', 'NTUPLES', {'RR': (1024, 820)}, (11.03072, -0.95887), (176.4377, -3.4494), 'HSQC'),
    '24618': ('MestReNova', '6.0', 'NTUPLES', {'RR': (1024, 2048)}, (14.01578, -2.01579), (189.97501, -9.99076), 'HSQC'),
    '31099': ('JEOL Delta NMR', '6.00', 'NTUPLES', {'R': (26214,), 'I': (26214,)}, (225.01883, -25.00929), None, 'ZG'),
    '31109': ('JEOL Delta NMR', '6.00', 'NTUPLES', {'R': (13107,), 'I': (13107,)}, (10.00371, -0.00218), None,
              'NOESY_1D_SELECTIVE'),
    '32010': ('JEOL Delta NMR', '5.01', 'NTUPLES', {'RR': (512, 819), 'RI': (512, 819)}, (8.99608, -0.99608),
              (170.02266, 0.30946), 'HSQC_EDITED'),
    '32040': ('NMR Plug-in', '6.0', 'NTUPLES', {'RR': (1024, 2048)}, (10.90452, -0.50777), (225.02529, -25.02529), 'HMBC'),
    '32050': ('NMR Plug-in', '6.0', 'NTUPLES', {'RR': (1024, 1024)}, (9.85421, -0.13243), (9.85421, -0.13243), 'ROESY'),
    '32060': ('NMR Plug-in', '6.0', 'NTUPLES', {'RR': (1024, 1024)}, (9.85321, -0.13343), (9.85321, -0.13343), 'ROESY'),
    '32120': ('MestReNova', '6.0', 'NTUPLES', {'RR': (1024, 820)}, (13.69722, 0.18562), (180.02493, 0.13472),
              'HSQC_EDITED'),
    '32449': ('MestReNova', '6.0', 'XYDATA', {'R': (65536,)}, (234.36819, -14.09425), None, 'ZG'),
    '32459': ('MestReNova', '6.0', 'XYDATA', {'R': (131072,)}, (16.22677, -3.92669), None, 'ZG'),
    '32469': ('MestReNova', '6.0', 'NTUPLES', {'RR': (1024, 1024)}, (14.97519, -1.03064), (14.96147, -1.02297), 'COSY'),
    '32982': ('JEOL Delta NMR', '5.01', 'NTUPLES', {'R': (13107,), 'I': (13107,)}, (13.75611, -1.25273), None,
              'NOESY_1D_SELECTIVE'),
    '32992': ('JEOL Delta NMR', '5.01', 'NTUPLES', {'R': (13107,), 'I': (13107,)}, (12.50442, -2.50442), None, 'ZG'),
}
ONE_D = [k for k, v in EXPECTED.items() if v[5] is None]


def _folder(ident):
    path = os.path.join(NPMRD, ident)
    if not os.path.isdir(path):
        pytest.skip(f'NP-MRD deposit {ident} not found under {NPMRD} (set NMRML2D_NPMRD_DATA)')
    return path


@pytest.fixture(scope='module')
def deposit():
    cache = {}

    def get(ident):
        if ident not in cache:
            cache[ident] = parse_dataset(_folder(ident))
        return cache[ident]
    return get


def _checks(doc, name):
    return [c for c in doc['integrity']['checks'] if c['check'] == name]


@pytest.mark.data
@pytest.mark.parametrize('ident', sorted(EXPECTED, key=int))
def test_deposit_structure(ident, deposit):
    exporter, version, storage, comps, ax2, ax1, key = EXPECTED[ident]
    doc = deposit(ident)
    src = doc['source']
    assert src['exporter']['name'] == exporter and src['format'] == f'JCAMP-DX {version}' and src['lossless']
    ds = doc['dataset']
    acq = ds['acquisition']
    assert acq['experiment']['key'] == key
    assert acq['dimensionality'] == (1 if ax1 is None else 2) == acq.get('dimensionality_declared', acq['dimensionality'])
    assert acq['raw_data']['present'] is False
    p = ds['processing'][0]
    assert p['storage'] == storage
    assert {d['component']: tuple(d['shape']) for d in p['data']} == comps
    direct = p['dimensions'][0]
    assert direct['axis_ppm']['first'] == pytest.approx(ax2[0], abs=2e-4)
    assert direct['axis_ppm']['last'] == pytest.approx(ax2[1], abs=2e-4)
    assert direct['size'] == next(iter(comps.values()))[-1]
    if ax1:
        f1 = p['dimensions'][1]
        assert f1['axis_ppm']['first'] == pytest.approx(ax1[0], abs=2e-3)
        assert f1['axis_ppm']['last'] == pytest.approx(ax1[1], abs=2e-3)
        assert f1['nucleus']['symbol'] in ('1H', '13C')
        assert f1['sources']['reference_frequency_MHz']
    for d in p['dimensions']:
        assert d['axis_ppm']['step'] < 0 and d['sources']['axis']
    for c in _checks(doc, 'every table has the declared number of points'):
        assert c['ok'], c
    assert not [c for c in doc['integrity']['checks'] if c.get('severity') == 'error' and not c['ok']]


@pytest.mark.data
@pytest.mark.parametrize('ident', ONE_D)
def test_deposit_1d_matches_nmrglue(ident, deposit):
    ng = pytest.importorskip('nmrglue')
    doc = deposit(ident)
    p = doc['dataset']['processing'][0]
    path = os.path.join(_folder(ident), p['file'])
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        _, data = ng.jcampdx.read(path)
    expected = data if isinstance(data, list) else [data]
    for code, ref in zip(['R', 'I'], expected):
        ours = load_component(doc, p, code)
        assert ours.shape == np.asarray(ref).shape
        assert np.array_equal(ours, np.asarray(ref, dtype=float))


@pytest.mark.data
@pytest.mark.parametrize('ident', ['32469', '9400', '21426', '24618', '32040'])
def test_deposit_2d_pages_match_nmrglue_asdf(ident, deposit):
    ngj = pytest.importorskip('nmrglue.fileio.jcampdx')
    from nmrml2d.jcampdx_nmr import parser
    doc = deposit(ident)
    p = doc['dataset']['processing'][0]
    f = next(x for x in doc['files'] if x['path'] == p['file'])
    lines, _ = parser.split_lines(f['content']['text'])
    block = f['parsed']['blocks'][p['block']]
    comp = block['spectra'][p['spectrum']]['components'][0]
    rr = load_component(doc, p, comp['code'])
    pages = list(range(comp['pages']['start'], comp['pages']['stop'], comp['pages']['step']))
    for row in sorted({0, 1, len(pages) // 2, len(pages) - 1}):
        t = block['ntuples']['pages'][pages[row]]['table']
        s, e = t['data_lines']
        body = '\n'.join(parser.split_comment(lines[k - 1])[0] for k in range(s, e + 1))
        ref = ngj._parse_data(t['format_text'] + '\n' + body)[0] * comp['factor']
        assert np.array_equal(rr[row], ref)


@pytest.mark.data
def test_deposit_restore_byte_exact(deposit, tmp_path):
    for ident in ('32469', '32992', '8993'):
        doc = json.loads(json.dumps(deposit(ident), allow_nan=False))
        out = tmp_path / ident
        restore_dataset(doc, str(out))
        assert verify_folder(doc, str(out)) == ([], [], [])
        assert verify_folder(doc, _folder(ident)) == ([], [], [])


@pytest.mark.data
@pytest.mark.parametrize('ident', ['9400', '14988', '32010'])
def test_jeol_interleaved_imaginary_pages(ident, deposit):
    p = deposit(ident)['dataset']['processing'][0]
    ev = p['interleave']['evidence']
    assert p['page_layout'] == 'interleaved' and ev['confirmed']
    assert ev['correlation_RI_with_hilbert_F1_of_RR'] < -0.99          # same sign as Bruker 2ri vs 2rr
    assert p['page_labels']['beyond_last'] > 500


@pytest.mark.data
def test_jeol_8993_missing_y_checks(deposit):
    doc = deposit('8993')
    c = _checks(doc, 'DIF Y checks')[0]
    assert 'no_check_after_dup' in c['detail'] and '1 not a check value' in c['detail'] and ', 0 failed' in c['detail']
    assert any('XYDATA, but the data are in an NTUPLES' in x['detail'] for x in doc['integrity']['checks'])
    assert doc['dataset']['processing'][0]['value_type'] == 'magnitude'


@pytest.mark.data
@pytest.mark.parametrize('ident,n', [('14988', 18), ('32120', 16)])
def test_int32_overflow_repaired(ident, n, deposit):
    c = _checks(deposit(ident), "DIF sums stay within the writer's integer range")[0]
    assert c['detail'].startswith(f'{n} value(s)')


@pytest.mark.data
def test_plugin_last_is_one_step_too_far_32040(deposit):
    p = deposit('32040')['dataset']['processing'][0]
    for d in p['dimensions']:
        chk = d['embedded_parameter_check']
        assert chk['deviation_first_points'] == pytest.approx(0, abs=1e-3)
        assert chk['deviation_last_points'] == pytest.approx(-1, abs=1e-3)
        assert 'one step beyond' in chk['diagnosis']
    assert deposit('32050')['dataset']['processing'][0]['dimensions'][0]['embedded_parameter_check']['agrees']


@pytest.mark.data
def test_jeol_shift_reference_counts_from_zero(deposit):
    sr = deposit('8993')['dataset']['processing'][0]['dimensions'][0]['shift_reference']
    assert sr['data_point'] == 512 and sr['agrees_with_axis'] == 'only counting from 0'


@pytest.mark.data
@pytest.mark.parametrize('ident,labels', [
    ('32992', {'##OWNER', '##$AUTHOR', '##$FILENAME', '##$NODENAME'}),
    ('32449', {'##OWNER', '##$PARAMETER FILE', '##TITLE'}),
    ('21426', {'##$PARAMETERFILE'})])
def test_deposit_private_fields(ident, labels, deposit):
    pf = deposit(ident)['source']['private_fields']
    assert labels <= {x['label'] for x in pf}
    assert all({'file', 'block', 'label', 'line', 'reason'} <= set(x) <= {'file', 'block', 'label', 'line', 'reason',
                                                                       'copied_to'} for x in pf)


@pytest.mark.data
def test_deposit_embedded_files(deposit):
    acq = deposit('32040')['dataset']['acquisition']
    assert acq['number_of_scans'] == 8 and acq['sources']['number_of_scans'] == 'jcamp:##$PARAMETER FILE(acqus):NS'
    assert acq['source_acquisition']['pulse_program'] == 'hmbcgpndqf'
    v = deposit('24618')['dataset']
    assert 'procpar' in v['processing'][0]['dimensions'][1]['sources']['reference_frequency_MHz']
    j = deposit('21426')['dataset']['acquisition']
    assert j['number_of_scans'] == 8 and 'JEOL experiment source' in j['sources']['number_of_scans']
    assert 'Xi(13C)' in deposit('21426')['dataset']['processing'][0]['dimensions'][1]['derived']['reference_frequency_MHz']


def test_3d_ntuples_are_stored_but_not_decoded(tmp_path):
    lines = ['##TITLE= 3D', '##JCAMP-DX= 6.00', '##DATA TYPE= nD NMR SPECTRUM', '##DATA CLASS= NTUPLES', '##NUM DIM= 3',
             '##.OBSERVE FREQUENCY= 400.0', '##.OBSERVE NUCLEUS= ^1H', '##NTUPLES= nD NMR SPECTRUM',
             '##VAR_NAME= FREQUENCY1, FREQUENCY2, FREQUENCY3, SPECTRUM', '##SYMBOL= F1, F2, F3, Y',
             '##VAR_TYPE= INDEPENDENT, INDEPENDENT, INDEPENDENT, DEPENDENT', '##VAR_DIM= 2, 2, 3, 12',
             '##UNITS= PPM, PPM, PPM, ARBITRARY UNITS', '##FIRST= 2, 2, 3,', '##LAST= 1, 1, 1,', '##FACTOR= 1, 1, 1, 1']
    for f1 in (2, 1):
        for f2 in (2, 1):
            lines += [f'##PAGE= F1={f1}, F2={f2}', '##DATA TABLE= (F3++(Y..Y)), PROFILE', '3 1 2 3']
    lines += ['##END NTUPLES= nD NMR SPECTRUM', '##END=']
    _write(tmp_path / 'three_d.jdx', lines)
    doc = parse_dataset(str(tmp_path))
    p = doc['dataset']['processing'][0]
    assert p['dimensionality'] == 3 and 'data' not in p
    assert any('3D or higher' in c['detail'] for c in doc['integrity']['checks'])


def test_crlf_bom_and_xydata_real_imaginary(tmp_path):
    re_, im_ = [5, 4, 3, 2, 1], [0, 1, 0, -1, 0]
    xs = [4000, 3000, 2000, 1000, 0]
    lines = ['﻿##TITLE= crlf', '##JCAMP-DX= 4.24', '##DATA TYPE= NMR SPECTRUM', '##.OBSERVE FREQUENCY= 100.0',
             '##.OBSERVE NUCLEUS= ^13C', '##XUNITS= HZ', '##FIRSTX= 4000', '##LASTX= 0', '##NPOINTS= 5',
             '##XFACTOR= 1', '##YFACTOR= 1', '##XYDATA= (X++(R..R))'] + asdf.encode_xpp(re_, xs, per_line=3, mode='AFFN') + \
            ['##XYDATA= (X++(I..I))'] + asdf.encode_xpp(im_, xs, per_line=3, mode='PAC') + ['##END=']
    (tmp_path / 'crlf.dx').write_bytes(('\r\n'.join(lines) + '\r\n').encode('utf-8'))
    doc = parse_dataset(str(tmp_path))
    f = doc['files'][0]
    assert f['parsed']['line_ending'] == 'CRLF' and f['parsed']['blocks'][0]['title'] == 'crlf'
    p = doc['dataset']['processing'][0]
    assert load_component(doc, p, 'R').tolist() == re_ and load_component(doc, p, 'I').tolist() == im_
    d = p['dimensions'][0]
    assert d['axis_ppm']['first'] == 40.0 and d['axis_Hz']['last'] == 0 and d['nucleus']['symbol'] == '13C'
    restore_dataset(doc, str(tmp_path / 'out'))
    assert verify_folder(doc, str(tmp_path / 'out')) == ([], [], [])


def test_peak_table_only(tmp_path):
    _write(tmp_path / 'peaks.jdx', ['##TITLE= peaks', '##JCAMP-DX= 5.01', '##DATA TYPE= NMR PEAK TABLE',
                                     '##.OBSERVE FREQUENCY= 400', '##.OBSERVE NUCLEUS= ^1H', '##.PULSE SEQUENCE= zg30',
                                     '##PEAK TABLE= (XY..XY)', '7.26, 100; 1.25, 50', '##END='])
    doc = parse_dataset(str(tmp_path))
    assert doc['dataset']['processing'] == [] and doc['dataset']['acquisition']['experiment']['key'] == 'ZG'
    assert doc['dataset']['acquisition']['dimensionality'] == 0
    assert doc['files'][0]['parsed']['blocks'][0]['tables'][0]['decoded']['tuples'] == 2
