"""nmrML output: 1D against the official 1.0.rc1 schema, 2D against the extension; data fidelity;
and the validator catches broken documents (needs NMRML2D_TEST_DATA)."""
import base64
import os
import re
import zlib

import numpy as np
import pytest
from lxml import etree

from conftest import EXPERIMENTS_1D, EXPERIMENTS_2D, SPEC
from nmrml2d.bruker import binary, get_file
from nmrml2d.nmrml.validate import validate_nmrml

pytestmark = pytest.mark.data
NS = {'n': 'http://nmrml.org/schema'}


@pytest.mark.parametrize('name', EXPERIMENTS_1D)
def test_1d_documents_are_valid_nmrml_1_0_rc1(name, nmrml_text):
    xml = nmrml_text(name)
    official = etree.XMLSchema(etree.parse(os.path.join(SPEC, 'upstream', 'nmrML-1.0.rc1.xsd')))
    root = etree.fromstring(xml.encode(), etree.XMLParser(huge_tree=True))
    assert root.get('version') == '1.0.rc1'
    assert official.validate(root), str(official.error_log.last_error)
    assert 'NMR2D' not in xml                                   # released vocabularies only
    r = validate_nmrml(xml, deep=True)
    assert r.ok, r.errors


@pytest.mark.parametrize('name', EXPERIMENTS_2D)
def test_2d_documents_pass_all_validation_layers(name, nmrml_text):
    r = validate_nmrml(nmrml_text(name), deep=True)
    assert r.schema == '2D'
    assert r.ok, r.errors[:5]
    assert not r.warnings


def _array(el):
    raw = zlib.decompress(base64.b64decode(el.text))
    return np.frombuffer(raw, dtype='<c16' if el.get('byteFormat') == 'Complex128' else '<f8')


def test_hsqc_arrays_equal_the_bruker_data(parsed, nmrml_text):
    doc = parsed('24001225')
    files = {f['path']: f for f in doc['files']}
    root = etree.fromstring(nmrml_text('24001225').encode(), etree.XMLParser(huge_tree=True))
    s = root.find('.//n:spectrumMultiD', NS)
    for el in [s.find('n:spectrumDataArray', NS)] + s.findall('n:additionalSpectrumDataArray', NS):
        name = '2' + el.get('dataComponent').lower()
        want = binary.decode_processed(get_file(doc, f'pdata/1/{name}'), files[f'pdata/1/{name}']['binary'])
        got = _array(el).reshape([int(x) for x in el.get('arrayShape').split()])
        assert np.array_equal(got, want), name                  # exact, including 2**NC_proc scaling
    fid = root.find('.//n:acquisitionMultiD/n:fidData', NS)
    want = binary.decode_raw(get_file(doc, 'ser'), files['ser']['binary'])
    assert np.array_equal(_array(fid).reshape(want.shape), want)


def test_dimension_axes_and_references(nmrml_text):
    root = etree.fromstring(nmrml_text('HJ_rep').encode(), etree.XMLParser(huge_tree=True))
    dims = {d.get('label'): d for d in root.iterfind('.//n:spectrumDimension', NS)}
    assert dims['F1'].find('n:axis', NS).get('unitAccession') == 'UO:0000106'         # J axis in Hz
    assert dims['F2'].find('n:axis', NS).get('unitAccession') == 'UO:0000169'
    steps = [st.find('n:cvTerm', NS) for st in root.iterfind('.//n:processingStep', NS)]
    assert {'NMR2D:0000052', 'NMR2D:0000053'} <= {t.get('accession') for t in steps if t is not None}  # tilt, symj


MUTATIONS = [
    ('wrong arrayShape', lambda x: x.replace('arrayShape="1024 1024" dataComponent="RR"', 'arrayShape="1024 512" dataComponent="RR"', 1), 'S-2'),
    ('repeated component', lambda x: x.replace('dataComponent="RI"', 'dataComponent="IR"', 1), 'S-4'),
    ('bad term label', lambda x: x.replace('name="2D spectrum"', 'name="two-D spectrum"', 1), 'does not match the label'),
    ('unknown term', lambda x: x.replace('accession="NMR2D:0000003"', 'accession="NMR2D:0009999"', 1), 'unknown term'),
    ('Hz/ppm unit on dimension', lambda x: re.sub(r'(<spectrumDimension [^>]*label="F1".*?<axis unitCvRef="UO" unitAccession=")UO:0000169',
                                                  r'\1UO:0000010', x, count=1, flags=re.S), 'spectrumDimension_axisUnit_must'),
    ('dangling acquisition ref', lambda x: x.replace('acquisitionDimensionRef="acq_F1"', 'acquisitionDimensionRef="spectrum_pdata_1_F2"', 1), 'S-6'),
    ('direct dimension not fastest', lambda x: x.replace('role="direct" arrayAxis="1"', 'role="direct" arrayAxis="0"', 1)
                                               .replace('role="indirect" arrayAxis="0"', 'role="indirect" arrayAxis="1"', 1), 'S-3'),
]


@pytest.mark.parametrize('label,mutate,expect', MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_validator_catches_broken_documents(label, mutate, expect, nmrml_text):
    original = nmrml_text('24001224')
    broken = mutate(original)
    assert broken != original, 'mutation did not apply'
    r = validate_nmrml(broken)
    assert not r.ok and any(expect in e for e in r.errors), r.errors[:5]


def test_deep_validation_catches_corrupted_array(nmrml_text):
    xml = nmrml_text('24001224')
    m = re.search(r'(dataComponent="RR" sha256=")([0-9a-f]{64})', xml)
    broken = xml[:m.start(2)] + ('0' * 64) + xml[m.end(2):]
    r = validate_nmrml(broken, deep=True)
    assert any('SHA-256' in e for e in r.errors)


@pytest.mark.parametrize('name', EXPERIMENTS_1D + EXPERIMENTS_2D)
def test_documents_leave_out_private_values(name, nmrml_text):
    """Sample barcodes, user comments, user strings and data paths stay in the intermediate (section 7.6)."""
    xml = re.sub(r'>[A-Za-z0-9+/=]{200,}<', '><', nmrml_text(name))     # not inside base64 payloads
    for private in ('name="AUTOPOS"', 'name="TI"', 'name="USERA1"', 'User ID', '/opt/'):
        assert private not in xml, private


def test_audit_text_loses_absolute_paths_only():
    from nmrml2d.nmrml.writer import _without_paths
    assert _without_paths('1 2024294 "Standards_7" "/opt/user/data/acct/nmr"') == '1 2024294 "Standards_7" "[path removed]"'
    assert _without_paths(r'read C:\Users\someone\x.fid ok') == 'read [path removed] ok'
    for kept in ('positive projection of all 1024 rows', 'xf2 1/2 rows', 'ratio "a/b"'):
        assert _without_paths(kept) == kept
