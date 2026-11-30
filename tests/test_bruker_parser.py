"""Lossless parsing of the CSF_2D example datasets (needs NMRML2D_TEST_DATA)."""
import json
import os

import numpy as np
import pytest

from conftest import DATA, EXPERIMENTS_1D, EXPERIMENTS_2D, SPEC
from nmrml2d.bruker import binary, get_file, read_json, restore_dataset, verify_folder, write_json

ALL = EXPERIMENTS_1D + EXPERIMENTS_2D
pytestmark = pytest.mark.data


@pytest.mark.parametrize('name', ALL)
def test_json_round_trip_restores_every_file_byte_exactly(name, parsed, tmp_path):
    doc = parsed(name)
    assert doc['source']['lossless'] is True
    path = tmp_path / f'{name}.json'
    write_json(doc, str(path))
    back = read_json(str(path))
    restore_dataset(back, str(tmp_path / 'restored'))
    assert verify_folder(back, str(tmp_path / 'restored')) == ([], [], [])
    assert verify_folder(back, os.path.join(DATA, name)) == ([], [], [])     # nothing left out


@pytest.mark.parametrize('name', ALL)
def test_intermediate_follows_its_json_schema(name, parsed):
    jsonschema = pytest.importorskip('jsonschema')
    with open(os.path.join(SPEC, 'json-schema', 'nmrml2d-bruker-intermediate.schema.json')) as f:
        schema = json.load(f)
    jsonschema.validate(json.loads(json.dumps(parsed(name))), schema)


@pytest.mark.parametrize('name', ALL)
def test_every_file_is_classified_and_parsed_where_possible(name, parsed):
    for f in parsed(name)['files']:
        assert f['role'] != 'unclassified', f['path']
        if f['format'] not in ('text', 'binary', 'bruker_raw_binary', 'bruker_processed_binary') and f['size']:
            assert 'parsed' in f and 'error' not in f['parsed'], f['path']
        if f['format'] in ('bruker_raw_binary', 'bruker_processed_binary'):
            assert 'binary' in f and 'statistics' in f['binary'], f['path']


@pytest.mark.parametrize('name', ALL)
def test_audit_trails_verify(name, parsed):
    integ = parsed(name)['integrity']
    assert all(h['match'] for h in integ['audit_self_hashes'])
    for c in integ['checks']:
        if name == 'HC_rep' and c.get('file') in ('audita.txt', 'ser'):
            continue
        assert c['ok'], c


def test_damaged_raw_file_is_detected(parsed):
    """HC_rep/ser: 997 of 1536 FIDs are zero and the MD5 differs from TopSpin's acquisition record,
    while the processed spectrum still matches its processing audit trail."""
    integ = parsed('HC_rep')['integrity']
    failed = {c['check'] for c in integ['checks'] if not c['ok']}
    assert failed == {'every acquired FID row holds data', 'latest audit-trail data hash matches a current data file'}
    assert parsed('HC_rep')['files'][[f['path'] for f in parsed('HC_rep')['files']].index('ser')][
        'binary']['statistics']['all_zero_rows'] == 997


def test_experiment_types_and_dictionary_agree(parsed):
    expected = {'1H_rep': 'CPMG', '24001220': 'NOESY_1D', '24001223': 'JRES', '24001224': 'TOCSY', '24001225': 'HSQC',
                'HC_rep': 'HSQC', 'HH_rep': 'TOCSY', 'HJ_rep': 'JRES'}
    for name, key in expected.items():
        doc = parsed(name)
        assert doc['dataset']['acquisition']['experiment']['key'] == key
        assert doc['dataset']['context_check']['consistent'] is True


def test_hsqc_model(parsed):
    a = parsed('24001225')['dataset']['acquisition']
    f2, f1 = a['dimensions']
    assert (f2['nucleus']['symbol'], f1['nucleus']['symbol']) == ('1H', '13C')
    assert f1['quadrature_detection']['label'] == 'Echo-Antiecho'
    assert f1['increment_s'] == pytest.approx(1 / f1['spectral_width_Hz'], rel=1e-6)   # in0 x nd0
    assert f2['pulse_width_90_us'] == 11.68 and f1['pulse_width_90_us'] == 12          # p1 (f1), p3 (f2)
    assert f2['decoupling'][0]['nucleus'] == '13C'
    assert a['spinning_rate_Hz'] == 0


def test_tocsy_projection_and_jres_axes(parsed):
    procs = {p['procno']: p for p in parsed('24001224')['dataset']['processing']}
    assert procs[98]['kind'] == '1D projection' and procs[98]['projection']['method'] == 'positive projection'
    assert parsed('24001224')['dataset']['acquisition']['mixing_time']['value'] == 0.08
    jres = parsed('HJ_rep')['dataset']['processing'][0]
    assert jres['tilted'] == 'yes' and jres['symmetrization']['label'] == 'symj' and jres['value_type'] == 'magnitude'
    assert jres['dimensions'][1]['preferred_axis_unit'] == 'Hz'


def test_quadrant_naming_is_f2_then_f1(parsed):
    """2ir is the Hilbert partner of 2rr along F2 (rows) and 2ri along F1 (columns)."""
    scipy_signal = pytest.importorskip('scipy.signal')
    doc = parsed('HH_rep')
    files = {f['path']: f for f in doc['files']}
    q = {k: binary.decode_processed(get_file(doc, f'pdata/1/{k}'), files[f'pdata/1/{k}']['binary'])
         for k in ('2rr', '2ri', '2ir')}
    h_f2 = np.imag(scipy_signal.hilbert(q['2rr'], axis=1))
    h_f1 = np.imag(scipy_signal.hilbert(q['2rr'], axis=0))
    corr = lambda a, b: abs(np.corrcoef(a.ravel(), b.ravel())[0, 1])
    assert corr(h_f2, q['2ir']) > 0.9 > corr(h_f2, q['2ri'])
    assert corr(h_f1, q['2ri']) > 0.9 > corr(h_f1, q['2ir'])
