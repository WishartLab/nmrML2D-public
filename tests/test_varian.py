"""Agilent/Varian VnmrJ reader: procpar, fid, dataset model, integrity checks, lossless restore.

Real data: NP-MRD deposits in $NMRML2D_NPMRD_DATA (default: the dev scratch folder), one folder per
deposit id holding procpar, fid, log, text (possibly one level down). Tests that need them are
skipped when the folder is absent. Parameter values that identify people are never printed or
compared here; only their presence and location are checked.
"""
import copy
import json
import os
import shutil

import numpy as np
import pytest

from nmrml2d.bruker.restore import restore_dataset, verify_folder
from nmrml2d.varian import DatasetError, find_experiments, load_fid, parse_dataset, parse_procpar
from nmrml2d.varian import fid as vfid
from nmrml2d.varian import model as vmodel
from nmrml2d.varian.procpar import format_procpar_entry
from nmrml2d.varian.textformats import parse_log, parse_sampling_schedule

from conftest import NPMRD_DATA as DATA

# id -> (experiment key, dimensionality, F1 quadrature, F1 sampling, console)
EXPECTED = {
    '33305': ('ZG', 1, None, None, 'vnmrs'),
    '21163': ('ZG', 1, None, None, 'inova'),
    '20461': ('COSY', 2, 'QF', 'uniform', 'mercury'),          # INDEX label says "1D mercury"; it is a gCOSY
    '31866': ('COSY', 2, 'QF', 'uniform', 'vnmrs'),
    '31876': ('HSQC_EDITED', 2, 'Echo-Antiecho', 'uniform', 'vnmrs'),
    '29951': ('HMBC', 2, 'Echo-Antiecho', 'uniform', 'vnmrs'),
    '31886': ('NOESY', 2, 'States', 'uniform', 'vnmrs'),
    '32729': ('ROESY', 2, 'States', 'uniform', 'vnmrs'),
    '28708': ('TOCSY', 2, 'States', 'uniform', 'inova'),
    '28698': ('ROESY', 2, 'States', 'uniform', 'inova'),
    '29545': ('COSY', 2, 'QF', 'uniform', 'vnmrs'),            # sampling='s' but CSdensity 100 %, all increments
    '24935': ('COSY', 2, 'QF', 'uniform', 'vnmrs'),
    '29775': ('ZG', 1, None, None, 'vnmrs'),
    '30669': ('HSQC_EDITED', 2, 'Echo-Antiecho', 'uniform', 'vnmrs'),
    '20543': ('H2BC', 2, 'Echo-Antiecho', 'uniform', 'vnmrs'),
}
FID_SETS = ['33305', '21163', '20461', '28708', '31876', '29951', '30669', '20543']


def folder(i):
    base = os.path.join(DATA, i)
    if not os.path.isdir(base):
        pytest.skip(f'NP-MRD dev data not available ({base})')
    found = find_experiments(base)
    assert found, f'no procpar under {base}'
    return found[0]


_DOCS = {}


def doc_for(i):
    if i not in _DOCS:
        _DOCS[i] = parse_dataset(folder(i), on_error='record')
    return _DOCS[i]


def checks(doc, ok=None):
    return {c['check']: c for c in doc['integrity']['checks'] if ok is None or c['ok'] is ok}


# ---------------------------------------------------------------------------
# procpar
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('i', sorted(EXPECTED))
def test_procpar_reformats_to_identical_text(i):
    """Writing the parsed parameters back with VnmrJ's storeOnDisk formatting gives the original
    file byte for byte: nothing was lost or misread."""
    with open(os.path.join(folder(i), 'procpar'), 'rb') as f:
        text = f.read().decode('latin-1')
    p = parse_procpar(text)
    assert not p['warnings']
    assert ''.join(format_procpar_entry(p['parameters'][n]) for n in p['order']) == text


@pytest.mark.parametrize('i', ['33305', '31876', '28708'])
def test_procpar_agrees_with_nmrglue(i):
    ng = pytest.importorskip('nmrglue')
    path = os.path.join(folder(i), 'procpar')
    ref = ng.varian.read_procpar(path)
    p = parse_procpar(open(path, encoding='latin-1').read())
    assert set(ref) == set(p['parameters'])
    for name, r in ref.items():
        e = p['parameters'][name]
        assert e['subtype']['code'] == int(r['subtype']) and e['basictype']['code'] == int(r['basictype'])
        assert e['active'] == (r['active'] == '1')
        if r['basictype'] == '1':
            assert [float(x) for x in r['values']] == [float(x) for x in e['values']]
        else:
            assert r['values'] == e['values']


def test_procpar_syntax_edge_cases():
    text = (
        'title 2 2 255 0 0 2 1 0 1 64\n'
        '2 "a \\"quoted\\" word"\n'
        '"line one\nline two"\n'
        '0 \n'
        'empty 2 2 8 0 0 2 1 0 1 64\n'
        '0 2 "y" "n" \n'                       # empty string list: storeOnDisk writes no newline
        'arr 1 1 1e+18 -1e+18 0 2 1 0 0 64\n'
        '3 1 2.5 -3e-05 \n'
        '0 \n'
        'flag 4 2 4 0 0 2 1 0 1 64\n'
        '1 "y"\n'
        '2 "n" "y" \n'
        'arr 7 1 10 0 1 2 1 0 1 64\n'           # duplicate: last wins
        '1 7 \n'
        '0 \n')
    p = parse_procpar(text)
    t = p['parameters']['title']
    assert t['values'] == ['a "quoted" word', 'line one\nline two'] and t['multiline_string']
    assert p['parameters']['empty']['values'] == [] and p['parameters']['empty']['enumeration'] == ['y', 'n']
    assert p['parameters']['flag']['enumeration'] == ['n', 'y']
    assert p['parameters']['arr']['values'] == [7] and p['duplicates'][0]['name'] == 'arr'
    assert p['order'] == ['title', 'empty', 'flag', 'arr']
    assert t['lines'] == [1, 5]
    # escaped quotes and the empty list are re-written the way VnmrJ writes them
    assert format_procpar_entry(t) == text[:text.index('empty ')]
    crlf = parse_procpar(text.replace('\n', '\r\n'))
    assert crlf['line_endings'] == 'CRLF' and crlf['parameters']['flag']['values'] == ['y']


def test_procpar_bad_name_line_raises():
    from nmrml2d.varian.procpar import ProcparError
    with pytest.raises(ProcparError):
        parse_procpar('sw 1 1 1 0 0\n1 5000 \n0 \n')


# ---------------------------------------------------------------------------
# fid
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('i', FID_SETS)
def test_fid_decode_equals_nmrglue(i):
    ng = pytest.importorskip('nmrglue')
    path = os.path.join(folder(i), 'fid')
    data = open(path, 'rb').read()
    desc, findings = vfid.fid_descriptor(len(data), data[:32])
    assert all(f['ok'] for f in findings), findings
    a = vfid.decode_fid(data, desc)
    _, ref = ng.varian.read_fid(path, as_2d=True)
    assert a.dtype == np.complex128 and a.shape == ref.shape == (desc['rows'], desc['values_per_trace'] // 2)
    assert np.array_equal(a, ref.astype(np.complex128))


def test_fid_value_types_and_byte_order_synthetic():
    rng = np.random.default_rng(1)
    z = (rng.integers(-3000, 3000, (3, 8)) + 1j * rng.integers(-3000, 3000, (3, 8))).astype(np.complex128)
    for vt in ('int16', 'int32', 'float32'):
        for order in ('big', 'little'):
            b = vfid.encode_fid(z, value_type=vt, byte_order=order)
            desc, findings = vfid.fid_descriptor(len(b), b[:32])
            assert desc['byte_order'] == order and desc['value_type'] == vt, (vt, order)
            assert all(f['ok'] for f in findings)
            assert np.array_equal(vfid.decode_fid(b, desc), z)
    # two block headers per block (hypercomplex header) are skipped
    b = vfid.encode_fid(z, nbheaders=2)
    desc, _ = vfid.fid_descriptor(len(b), b[:32])
    assert desc['block_headers_per_block'] == 2 and np.array_equal(vfid.decode_fid(b, desc), z)
    assert 'hyper' in vfid.block_headers(b, desc)[0]


def test_fid_truncated_file():
    z = np.arange(40, dtype=float).reshape(5, 8) * (1 + 1j)
    b = vfid.encode_fid(z)
    cut = b[:len(b) - 10]
    desc, findings = vfid.fid_descriptor(len(cut), cut[:32])
    size = next(f for f in findings if f['check'].startswith('file size'))
    assert not size['ok'] and 'missing' in size['detail']
    with pytest.raises(ValueError):
        vfid.decode_fid(cut, desc)
    a = vfid.decode_fid(cut, desc, partial=True)
    assert a.shape == (5, 8) and np.array_equal(a[:4], z[:4]) and not a[4].any()


# ---------------------------------------------------------------------------
# whole dataset
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('i', sorted(EXPECTED))
def test_experiment_classification(i):
    key, ndim, quad, sampling, console = EXPECTED[i]
    doc = doc_for(i)
    assert doc['errors'] == [] and doc['source']['complete']
    a = doc['dataset']['acquisition']
    assert a['experiment']['key'] == key
    assert a['dimensionality'] == ndim
    assert a['instrument']['console'] == console
    assert len(a['dimensions']) == ndim
    if ndim > 1:
        f1 = a['dimensions'][1]
        assert f1['label'] == 'F1' and f1['role'] == 'indirect' and f1['storage_axis'] == 0
        assert f1['quadrature_detection']['label'] == quad
        assert f1['sampling']['label'] == sampling
        hetero = key in ('HSQC_EDITED', 'HMBC', 'H2BC')
        assert f1['nucleus']['symbol'] == ('13C' if hetero else '1H')
        assert a['experiment']['display_name'].startswith('1H-13C ' if hetero else '1H-1H ')
    else:
        assert a['experiment']['display_name'] == '13C single pulse'


def test_document_layout_matches_bruker():
    doc = doc_for('31876')
    assert list(doc)[:7] == ['schema', 'schema_version', 'generator', 'created', 'source', 'context', 'dataset']
    assert doc['schema'] == 'nmrml2d-varian-intermediate' and doc['schema_version'] == '0.1.0'
    s = doc['source']
    for k in ('vendor', 'format', 'folder_name', 'file_count', 'total_bytes', 'excluded_files', 'manifest_sha256',
              'lossless', 'binary_mode', 'complete', 'private_fields'):
        assert k in s
    assert s['vendor'] == 'Agilent/Varian' and s['format'] == 'VnmrJ .fid folder' and s['lossless']
    roles = {f['path']: (f['role'], f['format']) for f in doc['files']}
    assert roles['procpar'] == ('acquisition_parameters', 'vnmrj_procpar')
    assert roles['fid'] == ('raw_data_nd', 'vnmrj_fid')
    assert roles['log'] == ('acquisition_log', 'vnmrj_log')
    assert roles['text'] == ('title', 'text')
    for f in doc['files']:
        assert {'path', 'size', 'sha256', 'sha1', 'md5', 'role', 'format', 'content'} <= set(f)
    json.dumps(doc, allow_nan=False)
    assert doc_for('33305')['files'][[f['path'] for f in doc_for('33305')['files']].index('fid')]['role'] == 'raw_data_1d'


@pytest.mark.parametrize('i', ['21163', '31876', '29951'])
def test_restore_is_byte_exact(i, tmp_path):
    doc = json.loads(json.dumps(doc_for(i), allow_nan=False))
    out = tmp_path / 'restored'
    restore_dataset(doc, str(out))
    assert verify_folder(doc, str(out)) == ([], [], [])
    assert verify_folder(doc, folder(i)) == ([], [], [])


def test_external_and_omitted_binary_modes(tmp_path):
    side = tmp_path / 'side'
    side.mkdir()

    def writer(rel, data):
        p = side / rel.replace('/', '_')
        p.write_bytes(data)
        return str(p)

    doc = parse_dataset(folder('20543'), binary_mode='external', external_writer=writer)
    assert doc['source']['lossless']
    fid_entry = next(f for f in doc['files'] if f['path'] == 'fid')
    assert fid_entry['content']['encoding'] == 'external'
    out = tmp_path / 'r'
    restore_dataset(doc, str(out))
    assert verify_folder(doc, str(out)) == ([], [], [])
    assert load_fid(doc).shape == (644, 805)
    none = parse_dataset(folder('20543'), binary_mode='none')
    assert not none['source']['lossless']
    assert next(f for f in none['files'] if f['path'] == 'fid')['content'] == {'encoding': 'omitted'}


@pytest.mark.parametrize('i', [k for k, v in EXPECTED.items() if v[1] == 2])
def test_increment_and_spectral_width_consistency(i):
    a = doc_for(i)['dataset']['acquisition']
    f2, f1 = a['dimensions']
    assert f1['increment_s'] * f1['spectral_width_Hz'] == pytest.approx(1.0, rel=1e-12)
    assert f1['time_domain_size'] == f1['complex_points'] * f1['fids_per_increment']
    assert f2['acquisition_time_s'] == pytest.approx(f2['acquisition_time_parameter_s'], abs=2e-6)
    assert f2['dwell_time_s'] == pytest.approx(0.5 / f2['spectral_width_Hz'])
    # processing axes span the spectral width and agree with the carrier: checked by the reader
    c = checks(doc_for(i))
    for k in ('referencing consistent: rfp - rfl = (carrier - reffrq) * 1e6 - sw/2',
              'referencing consistent: rfp1 - rfl1 = (carrier - reffrq1) * 1e6 - sw1/2',
              'indirect dimension 1 nucleus: refsource1, axis and apptype agree'):
        assert c[k]['ok'], c[k]
    for d in doc_for(i)['dataset']['processing'][0]['dimensions']:
        ax = d['axis_ppm']
        assert (ax['first'] - ax['last'] - ax['step']) * d['reference_frequency_MHz'] == pytest.approx(
            d['spectral_width_Hz'], rel=1e-9)


def test_tppi_increment_rule():
    p = parse_procpar(open(os.path.join(folder('31886'), 'procpar'), encoding='latin-1').read())
    p = copy.deepcopy(p)
    p['parameters']['phase']['values'] = [3]
    q = vmodel.quadrature_detection(vmodel.Params(p), 1)
    assert q['label'] == 'TPPI'


def test_sparse_flag_without_sparse_data_is_uniform():
    for i in ('29545', '24935'):
        f1 = doc_for(i)['dataset']['acquisition']['dimensions'][1]
        s = f1['sampling']
        assert s['sparse_sampling_requested'] and s['label'] == 'uniform'
        assert s['acquired_increments'] == f1['increments'] and 'CSdensity = 100' in s['basis']
        assert f1['nus']['density_percent'] == 100


def test_nus_detection_and_missing_schedule(tmp_path):
    src = folder('29545')
    p = copy.deepcopy(parse_procpar(open(os.path.join(src, 'procpar'), encoding='latin-1').read()))
    p['parameters']['CSdensity']['values'] = [50]
    P = vmodel.Params(p)
    integrity = {'checks': [], 'warnings': []}
    s, nus = vmodel.sampling_model(P, 1, 128, 1, 64, None, integrity)
    assert s['label'] == 'non-uniform_sampling' and s['expected_increments'] == 64
    assert any('sampling schedule' in w for w in integrity['warnings'])
    assert not checks({'integrity': integrity})['sampling schedule present for non-uniformly sampled data']['ok']
    # with a schedule file in the folder the schedule is parsed and handed to the model
    work = tmp_path / 'nus'
    shutil.copytree(src, work)
    sched = sorted(np.random.default_rng(3).choice(128, 64, replace=False).tolist())
    (work / 'sampling.sch').write_text(''.join(f'{x}\n' for x in sched))
    doc = parse_dataset(str(work))
    f1 = doc['dataset']['acquisition']['dimensions'][1]
    assert f1['sampling']['label'] == 'non-uniform_sampling'
    assert f1['nus']['schedule'] == sched and f1['nus']['schedule_file'] == 'sampling.sch'
    entry = next(f for f in doc['files'] if f['path'] == 'sampling.sch')
    assert entry['role'] == 'sampling_schedule' and entry['parsed']['points'] == 64
    assert parse_sampling_schedule('0\n3\n1\n')['sorted'] is False


def test_aborted_acquisition_is_reported():
    doc = doc_for('29951')
    bad = checks(doc, ok=False)
    for k in ('every acquired FID row holds data', 'every block header has the data flag (S_DATA) set',
              'every FID holds nt scans (block header ctcount = nt)',
              'celem = arraydim (all array elements / increments completed)',
              'acqstatus done code = 101 (experiment complete)', 'acquisition log ends with "Acquisition complete"',
              'blocks whose header has S_DATA = 0 hold only zeros'):
        assert k in bad, k
    st = next(f for f in doc['files'] if f['path'] == 'fid')['binary']
    assert st['statistics']['all_zero_rows'] == 44 and st['statistics']['all_zero_row_ranges'] == [[755, 798]]
    assert st['block_header_summary']['blocks_without_data'] == {'count': 45, 'first': 755}
    a = doc['dataset']['acquisition']
    assert a['acquisition_status']['done'] == 'acquisition aborted' and a['acquisition_end_state'] == 'aborted'
    assert 'completed' not in a


def test_stopped_1d_acquisition_reports_completed_scans():
    doc = doc_for('29775')
    a = doc['dataset']['acquisition']
    assert a['number_of_scans'] == a['completed_scans'] == 19832          # nt = 20000 requested
    assert a['acquisition_status']['blocks_completed'] == 2479
    assert 'log: FID 1: ADC overflow' in doc['integrity']['warnings']
    assert not checks(doc)['ct = nt (the last FID received all requested scans)']['ok']


@pytest.mark.parametrize('i', [k for k in EXPECTED if k not in ('29951', '29775')])
def test_complete_datasets_pass_all_checks(i):
    bad = checks(doc_for(i), ok=False)
    assert not bad, bad


def test_all_zero_trace_detection(tmp_path):
    """Zero one trace of a complete 2D fid (block header untouched) and one block with its header
    marked 'no data': both are found, and told apart."""
    src = folder('31866')
    work = tmp_path / 'z'
    shutil.copytree(src, work)
    data = bytearray((work / 'fid').read_bytes())
    desc, _ = vfid.fid_descriptor(len(data), bytes(data[:32]))
    bb, hb = desc['block_bytes'], desc['block_header_bytes']
    for blk in (10, 11):
        start = 32 + blk * bb
        data[start + hb:start + bb] = bytes(bb - hb)
    start = 32 + 11 * bb
    data[start + 2:start + 4] = (0).to_bytes(2, 'big')                     # block header status: no data
    (work / 'fid').write_bytes(bytes(data))
    doc = parse_dataset(str(work))
    c = checks(doc)
    zero = c['every acquired FID row holds data']
    assert not zero['ok'] and '2 of 256 rows are all zeros' in zero['detail']
    assert '1 of them are in blocks whose header says "no data"' in zero['detail']
    assert '1 all-zero rows are in blocks flagged as holding data' in zero['detail']
    assert not c['every block header has the data flag (S_DATA) set']['ok']
    assert c['blocks whose header has S_DATA = 0 hold only zeros']['ok']
    assert load_fid(doc)[10].any() == False  # noqa: E712


def test_on_error_record(tmp_path, monkeypatch):
    # a failing stage is recorded, the files are kept
    from nmrml2d.varian import reader
    monkeypatch.setattr(reader, 'build_dataset_model', lambda *a: 1 / 0)
    doc = parse_dataset(folder('31876'), on_error='record')
    assert doc['dataset'] is None and not doc['source']['complete']
    assert doc['errors'][0]['stage'] == 'dataset_model' and 'ZeroDivisionError' in doc['errors'][0]['error']
    assert {f['path'] for f in doc['files']} >= {'procpar', 'fid', 'log', 'text'}
    with pytest.raises(ZeroDivisionError):
        parse_dataset(folder('31876'))
    monkeypatch.undo()
    # an unparseable procpar: 'raise' stops, 'record' keeps every file byte-exactly
    work = tmp_path / 'bad'
    shutil.copytree(folder('20543'), work)
    (work / 'procpar').write_bytes(b'not a procpar line\n')
    with pytest.raises(DatasetError):
        parse_dataset(str(work))
    doc = parse_dataset(str(work), on_error='record')
    assert doc['dataset'] is None and doc['errors'][0]['stage'] == 'procpar'
    out = tmp_path / 'restored'
    restore_dataset(doc, str(out))
    assert verify_folder(doc, str(out)) == ([], [], [])
    # a damaged fid header is a failed check, not an exception
    work2 = tmp_path / 'badfid'
    shutil.copytree(folder('20543'), work2)
    (work2 / 'fid').write_bytes(b'\x00' * 20)
    doc = parse_dataset(str(work2), on_error='record')
    assert any(c['check'] == 'file starts with a VnmrJ file header' and not c['ok'] for c in doc['integrity']['checks'])


def test_missing_procpar_raises_with_hint(tmp_path):
    (tmp_path / 'deposit' / 'x.fid').mkdir(parents=True)
    (tmp_path / 'deposit' / 'x.fid' / 'procpar').write_text('')
    with pytest.raises(DatasetError, match=r'no procpar.*x\.fid'):
        parse_dataset(str(tmp_path / 'deposit'))
    assert find_experiments(str(tmp_path / 'deposit')) == [str(tmp_path / 'deposit' / 'x.fid')]


def test_private_fields_are_listed_not_copied():
    doc = doc_for('31876')
    pf = doc['source']['private_fields']
    names = {p.get('parameter'): p for p in pf}
    assert names['operator_']['category'] == 'person'
    assert names['operator_']['dataset_fields'] == ['/dataset/acquisition/operator']
    assert names['file']['category'] == 'path' and names['systemname_']['category'] == 'host'
    assert any(p['file'] == 'text' for p in pf)
    params = next(f for f in doc['files'] if f['path'] == 'procpar')['parsed']['parameters']
    lines = doc['files'][[f['path'] for f in doc['files']].index('procpar')]['content']['text'].splitlines()
    first, last = names['operator_']['lines']
    assert lines[first - 1].startswith('operator_ ')
    value = params['operator_']['values'][0]
    assert value and value in lines[last - 2]          # value line precedes the enumeration line
    assert value not in json.dumps(pf)


def test_load_fid_shapes_and_conventions():
    one = load_fid(doc_for('33305'))
    assert one.shape == (32768,) and one.dtype == np.complex128
    two = load_fid(doc_for('31876'))
    assert two.shape == (200, 1616)
    assert np.array_equal(load_fid(doc_for('31876'), convention='bruker'), np.conj(two))


def test_frequency_sign_convention_on_a_solvent_line():
    """CDCl3 13C triplet (77.16 ppm) of 21163 lies below the carrier; in fftshift(fft(fid)) of a
    VnmrJ fid it appears at index > N/2 (higher frequency = lower index)."""
    doc = doc_for('21163')
    fid = load_fid(doc)
    a = doc['dataset']['acquisition']
    d = a['dimensions'][0]
    reffrq = doc['dataset']['processing'][0]['dimensions'][0]['reference_frequency_MHz']
    off = (reffrq * (1 + 77.16e-6) - d['carrier_frequency_MHz']) * 1e6
    assert off < 0
    n = fid.size
    spec = np.abs(np.fft.fftshift(np.fft.fft(fid * np.exp(-8 * np.arange(n) / n))))
    k = int(np.argmax(spec))
    hz_if_reversed = (n // 2 - k) * d['spectral_width_Hz'] / n          # index 0 = highest frequency
    assert abs(hz_if_reversed - off) < 100


def test_log_parser():
    log = parse_log('Thu May 23 23:41:13 2024: Experiment started\n'
                    'Thu May 23 23:41:59 2024: BS 1 completed\n'
                    'Thu May 23 23:42:03 2024: BS 2 completed\n'
                    'Thu May 23 23:42:08 2024: BS 1 completed\n'
                    'Sat Jan  4 04:21:28 2025: FID 1: ADC overflow\n'
                    'Sat Jan  4 04:22:43 2025: Acquisition aborted\n')
    assert log['started'] == '2024-05-23T23:41:13' and log['final_state'] == 'aborted'
    assert log['ended'] == '2025-01-04T04:22:43' and log['warnings'] == ['FID 1: ADC overflow']
    assert log['block_size_completions']['count'] == 3 and log['block_size_completions']['restarts'] == 1


def test_processed_spectrum_file_is_described(tmp_path):
    """A phasefile (VnmrJ phased spectrum, same container as the fid) is stored, described and
    listed as processing data; reading it needs allow_unverified (orientation not verified)."""
    from nmrml2d.varian import load_component
    work = tmp_path / 'p'
    shutil.copytree(folder('33305'), work)
    (work / 'datdir').mkdir()
    spec = np.linspace(-1, 1, 64)
    b = vfid.encode_fid(spec[0::2] + 1j * spec[1::2], header={'status': 0x1 | 0x2 | 0x8})   # S_DATA|S_SPEC|S_FLOAT
    (work / 'datdir' / 'phasefile').write_bytes(b)
    doc = parse_dataset(str(work))
    f = next(x for x in doc['files'] if x['path'] == 'datdir/phasefile')
    assert f['role'] == 'processed_data' and f['binary']['kind'] == 'spectrum' and f['binary']['status_bits']['S_SPEC']
    proc = doc['dataset']['processing'][0]
    assert proc['kind'] == '1D spectrum' and proc['data'][0]['component'] == 'R'
    with pytest.raises(ValueError):
        load_component(doc, proc, 'R')
    assert np.allclose(load_component(doc, proc, 'R', allow_unverified=True), spec.astype(np.float32))
    assert load_component(doc, proc, 'I', allow_unverified=True) is None
    assert doc_for('33305')['dataset']['processing'][0]['data'] == []
