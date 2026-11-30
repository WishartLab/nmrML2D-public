"""Regressions for problems found on real deposits (NP-MRD survey): missing pulse programs,
non-uniform sampling, FID scaling, legacy digital filters, TopSpin 4.x file layouts,
spectrum-only sources, partial deposits, malformed nmrML."""
import os
import shutil

import numpy as np
import pytest

from conftest import DATA
from nmrml2d.bruker import binary
from nmrml2d.bruker.reader import parse_dataset
from nmrml2d.bruker.vocab import DSP_GROUP_DELAY, classify_path, dsp_group_delay, enum_label
from nmrml2d.convert import convert_dataset
from nmrml2d.nmrml.validate import validate_nmrml


def _copy(name, tmp_path, drop=()):
    dst = tmp_path / name
    shutil.copytree(os.path.join(DATA, name), dst)
    for rel in drop:
        p = dst / rel
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    return dst


# --- units ---------------------------------------------------------------------------------

def test_data_type_codes_are_the_documented_ones():
    assert enum_label('DTYPA', 0) == {'code': 0, 'label': 'int', 'label_verified': True}
    assert enum_label('DTYPA', 2)['label'] == 'double'
    assert 'label' not in enum_label('DTYPA', 1)          # not a Bruker code
    with pytest.raises(ValueError):
        binary.raw_descriptor(1024, 1, 0, 256)


def test_legacy_digital_filter_delay_comes_from_the_firmware_table():
    assert dsp_group_delay(21, 1664, 76) == (76, 'acqus:GRPDLY')
    gd, src = dsp_group_delay(10, 16, -1)
    assert gd == DSP_GROUP_DELAY[10][16] and 'DSPFVS 10' in src
    gd, src = dsp_group_delay(12, 16, None)               # XWIN-NMR / TopSpin 1.x consoles
    assert gd == 71.625
    assert dsp_group_delay(None, None, None)[0] is None


def test_topspin4_and_nus_files_have_roles():
    assert classify_path('pulseprogram.precomp')[0] == 'pulse_program_precompiled'
    assert classify_path('lists/pp/zgpg30')[0] == 'pulse_program_source'
    assert classify_path('lists/pp/Avance.incl')[0] == 'pulse_program_include'
    assert classify_path('lists/cpd/waltz65')[0] == 'composite_pulse_decoupling_program'
    assert classify_path('nuslist')[0] == 'sampling_schedule'
    assert classify_path('adcInfo_TRX2.xml')[0] == 'receiver_adc_information'
    assert classify_path('topshimreport')[0] == 'shim_report'
    assert classify_path('pdata/1/assocs')[0] == 'associated_datasets'


def test_integer_fid_is_scaled_by_2_to_the_nc():
    raw = np.array([[1, 2, 3, 4]], dtype='<i4')
    data = np.zeros((1, 256), dtype='<i4')
    data[0, :4] = raw[0]
    desc, _ = binary.raw_descriptor(data.nbytes, 0, 0, 4, (1,), nc=-6)
    assert desc['intensity_scale']['factor'] == 2.0 ** -6
    scaled = binary.decode_raw(data.tobytes(), desc)
    unscaled = binary.decode_raw(data.tobytes(), desc, apply_scale=False)
    assert np.allclose(scaled, unscaled * 2.0 ** -6) and unscaled[0, 0] == 1 + 2j
    desc2, _ = binary.raw_descriptor(256 * 8, 2, 0, 4, (1,), nc=-6)    # doubles: no NC
    assert 'intensity_scale' not in desc2


def test_nus_file_is_checked_against_the_allocated_schedule():
    row = 1024                       # TD 256 int32 values = one 1024-byte row
    desc, findings = binary.raw_descriptor(256 * row, 0, 0, 256, (210,), allocated_rows=256, grid_rows=512)
    by = {f['check']: f for f in findings}
    assert by['raw file size = rows x padded row size']['ok'] is True
    assert by['acquisition complete']['ok'] is False          # stopped before the schedule was complete
    assert desc['acquired_rows'] == 210 and desc['allocated_rows'] == 256
    _, findings = binary.raw_descriptor(256 * row, 0, 0, 256, (256,), allocated_rows=256, grid_rows=512)
    assert all(f['ok'] for f in findings)
    # a stopped NUS file may hold only the acquired rows (NP-MRD 10671: 39 of 128)
    _, findings = binary.raw_descriptor(39 * row, 0, 0, 256, (39,), allocated_rows=128, grid_rows=512)
    by = {f['check']: f for f in findings}
    assert by['raw file size = rows x padded row size']['ok'] and not by['acquisition complete']['ok']
    # flagged non-uniform but the full grid was acquired (NP-MRD 30807)
    _, findings = binary.raw_descriptor(256 * row, 0, 0, 256, (256,), allocated_rows=82, grid_rows=256)
    by = {f['check']: f for f in findings}
    assert by['raw file size = rows x padded row size']['ok'] and not by['sampling flag agrees with the rows acquired']['ok']


def test_stopped_uniform_acquisition_is_not_a_size_error():
    row = 1024                       # NP-MRD 861: 256 rows allocated, TD(F1) lowered to 236
    _, findings = binary.raw_descriptor(256 * row, 0, 0, 256, (236,))
    by = {f['check']: f for f in findings}
    assert by['raw file size = rows x padded row size']['ok'] is True
    assert by['acquisition complete']['ok'] is False and 'stopped after 236 rows' in by['acquisition complete']['detail']
    _, findings = binary.raw_descriptor(200 * row, 0, 0, 256, (236,))         # truncated: fewer rows than acquired
    assert not {f['check']: f for f in findings}['raw file size = rows x padded row size']['ok']


def test_malformed_nmrml_is_reported_not_raised(tmp_path):
    p = tmp_path / 'bad.nmrML'
    p.write_text('<?xml version="1.0"?>\n<nmrML version="1.0.rc1"></nmrML>\n<extra/>\n')
    rep = validate_nmrml(str(p))
    assert not rep.ok and rep.schema is None and 'not well-formed' in rep.errors[0]


# --- on real data with files removed, as in filtered deposits -------------------------------

@pytest.mark.data
def test_2d_without_pulse_program_uses_the_spectral_width(tmp_path):
    d = _copy('24001225', tmp_path, drop=['pulseprogram'])      # HSQC, nd0 = 2
    acq = parse_dataset(str(d), decode_binaries=False)['dataset']['acquisition']
    f1 = acq['dimensions'][1]
    assert acq.get('pulse_program_source') is None
    assert f1['increment_consistent_with_spectral_width'] is True
    assert f1['increment_multiplier'] == 2 and 'inferred' in f1['sources']['increment_multiplier']
    assert f1['increment_s'] == pytest.approx(1 / f1['spectral_width_Hz'])


@pytest.mark.data
def test_spectrum_only_source_gives_a_valid_extension_document(tmp_path):
    d = _copy('24001220', tmp_path, drop=['fid'])               # 1D, processed data only
    r = convert_dataset(str(d), output=tmp_path / 'out' / '')
    assert r.ok, r.error
    rep = validate_nmrml(r.output, deep=True)
    assert rep.ok and rep.schema == '2D', rep.errors            # 1.0.rc1 requires fidData
    text = open(r.output, encoding='utf-8').read()
    assert 'NMR2D:0000102' in text and '<fidData' not in text and '<spectrum1D' in text
    # S-12: removing the declaration is an error
    bad = text.replace('NMR2D:0000102', 'NMR:1400162', 1).replace('raw data not available', '2D spectrum', 1)
    assert any(e.startswith('S-12') for e in validate_nmrml(bad).errors)


@pytest.mark.data
def test_missing_processed_file_is_not_an_audit_mismatch(tmp_path):
    d = _copy('24001220', tmp_path, drop=['pdata/1/1r', 'pdata/1/1i'])
    integ = parse_dataset(str(d), decode_binaries=False)['integrity']
    assert not [c for c in integ['checks'] if 'audit' in c['check'] and not c['ok']]
    assert any('pdata/1' in x['detail'] for x in integ.get('not_checkable', []))


@pytest.mark.data
def test_sine_bell_shift_is_written_as_an_angle(tmp_path):
    r = convert_dataset(os.path.join(DATA, '24001225'), output=tmp_path / 'o' / '')   # qsine, SSB = 2
    assert r.ok
    text = open(r.output, encoding='utf-8').read()
    assert 'name="angle of sinusoid" value="90"' in text


@pytest.mark.data
def test_processing_software_is_recorded_per_spectrum():
    doc = parse_dataset(os.path.join(DATA, '24001225'), decode_binaries=False)
    p = doc['dataset']['processing'][0]
    assert p['software']['name'] == 'TopSpin' and p['software']['version']
    assert doc['dataset']['acquisition']['software']['version'] == '3.5 pl 6'


# --- found by converting the NP-MRD test corpus (708 deposits) ------------------------------

@pytest.mark.data
def test_leftover_acqu2s_in_a_1d_folder_is_ignored(tmp_path):
    d = _copy('24001220', tmp_path)                             # PARMODE = 0
    shutil.copy(os.path.join(DATA, '24001225', 'acqu2s'), d / 'acqu2s')
    acq = parse_dataset(str(d), decode_binaries=False)['dataset']['acquisition']
    assert acq['dimensionality'] == 1
    r = convert_dataset(str(d), output=tmp_path / 'o' / '')
    assert r.ok and validate_nmrml(r.output).schema == '1.0.rc1'


@pytest.mark.data
def test_overflowing_parameter_value_does_not_break_the_json(tmp_path):
    d = _copy('24001220', tmp_path)
    text = (d / 'acqus').read_text(encoding='latin-1')
    (d / 'acqus').write_text(text.replace('##$FRQLO3= ', '##$FRQLO3= 1e+309 $$ ', 1) if '##$FRQLO3= ' in text
                             else text.replace('##$NS=', '##$ZZINF= 1e+309\n##$NS=', 1), encoding='latin-1')
    r = convert_dataset(str(d), output=tmp_path / 'o' / '', json_path=tmp_path / 'o' / 'x.json')
    assert r.ok, r.error
    import json
    json.loads((tmp_path / 'o' / 'x.json').read_text())         # strict JSON (no inf)


@pytest.mark.data
def test_truncated_processed_file_is_left_out_with_a_note(tmp_path):
    d = _copy('24001225', tmp_path)
    p = d / 'pdata' / '1' / '2rr'
    p.write_bytes(p.read_bytes()[: p.stat().st_size // 32])     # 1/32 of the SI values
    r = convert_dataset(str(d), output=tmp_path / 'o' / '')
    assert r.ok, r.error
    text = open(r.output, encoding='utf-8').read()
    assert 'spectrum not written' in text and '<fidData' in text and validate_nmrml(r.output, deep=True).ok


def _npmrd_dev(label_prefix):
    from conftest import NPMRD_DATA as root
    if not os.path.isdir(root):
        return []
    out = []
    for rid in sorted(os.listdir(root)):
        lab = os.path.join(root, rid, 'LABEL.txt')
        if os.path.isfile(lab) and open(lab).read().startswith(label_prefix):
            out.append(os.path.join(root, rid))
    return out


@pytest.mark.parametrize('folder', _npmrd_dev('varian') + _npmrd_dev('jcamp'))
def test_other_vendor_deposits_convert_to_valid_nmrml(folder, tmp_path):
    from nmrml2d.formats import find_experiments
    for ds in find_experiments(folder):
        r = convert_dataset(ds, output=tmp_path / 'o' / '')
        assert r.ok, (ds, r.failed_stage, r.error, r.validation_errors)
        rep = validate_nmrml(r.output, deep=True)
        assert rep.ok, rep.errors
        text = open(r.output, encoding='utf-8').read()
        if 'jcamp' in open(os.path.join(folder, 'LABEL.txt')).read():
            assert ('NMR2D:0000102' in text) != ('<fidData' in text)      # spectrum-only unless the file holds an FID
        else:
            assert 'FID frequency sign convention' in text               # Varian FIDs conjugated to the common sense
