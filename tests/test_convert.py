"""The convert command: output naming (.nmrML for 1D, .2D.nmrML for 2D), intermediate JSON
lifecycle, logs on failure."""
import json
import os
from pathlib import Path

import pytest

from conftest import DATA, SPEC
from nmrml2d.cli import main
from nmrml2d.convert import convert_dataset, output_base, resolve_output


def test_output_naming(tmp_path):
    assert resolve_output('/data/24001225', ndim=2) == Path.cwd() / '24001225.2D.nmrML'
    assert resolve_output('/data/24001220', ndim=1) == Path.cwd() / '24001220.nmrML'
    assert resolve_output('/data/24001225', tmp_path, ndim=2) == tmp_path / '24001225.2D.nmrML'
    assert resolve_output('/data/x', str(tmp_path / 'new') + '/', ndim=1) == tmp_path / 'new' / 'x.nmrML'
    # a name given with -o keeps its stem; a known extension is replaced by the one the data need
    for given in ('hsqc', 'hsqc.nmrML', 'hsqc.2D.nmrML', 'hsqc.2d.nmrml', 'hsqc.nmrML.2D', 'hsqc.nmrml2d', 'hsqc.xml'):
        assert resolve_output('/data/x', tmp_path / given, ndim=2) == tmp_path / 'hsqc.2D.nmrML', given
        assert resolve_output('/data/x', tmp_path / given, ndim=1) == tmp_path / 'hsqc.nmrML', given
    assert resolve_output('/data/x', tmp_path / 'run.v2', ndim=2) == tmp_path / 'run.v2.2D.nmrML'
    assert output_base('/data/x', tmp_path / 'hsqc.2D.nmrML') == tmp_path / 'hsqc'


def _files(d):
    return sorted(p.name for p in Path(d).iterdir())


def test_not_a_dataset_leaves_a_log_and_no_json(tmp_path):
    (tmp_path / 'empty').mkdir()
    r = convert_dataset(tmp_path / 'empty', output=str(tmp_path / 'out') + '/')     # trailing slash: a folder
    assert not r.ok and r.failed_stage == 'parse' and r.json is None
    log = Path(r.log).read_text()
    assert 'no acqus' in log and 'RESULT: FAILED at stage "parse"' in log
    assert _files(tmp_path / 'out') == ['empty.log']


@pytest.mark.data
def test_1d_dataset_gives_nmrml_file_only(tmp_path):
    r = convert_dataset(os.path.join(DATA, '1H_rep'), output=tmp_path)
    assert r.ok, r.error
    assert _files(tmp_path) == ['1H_rep.nmrML']          # temporary JSON deleted, no log, no temp files
    assert r.json is None and r.log is None
    from nmrml2d.nmrml.validate import validate_nmrml
    rep = validate_nmrml(r.output)
    assert rep.ok and rep.schema == '1.0.rc1'


@pytest.mark.data
def test_2d_dataset_gives_nmrml_2d_file(tmp_path):
    r = convert_dataset(os.path.join(DATA, 'HJ_rep'), output=tmp_path / 'jres.nmrML')   # extension follows the data
    assert r.ok, r.error
    assert _files(tmp_path) == ['jres.2D.nmrML']
    from nmrml2d.nmrml.validate import validate_nmrml
    assert validate_nmrml(r.output).schema == '2D'


@pytest.mark.data
def test_json_and_log_kept_when_requested(tmp_path):
    r = convert_dataset(os.path.join(DATA, '1H_rep'), output=tmp_path / 'out' / '', json_path=tmp_path / 'keep' / 'x.json',
                        log_path=tmp_path / 'run.log')
    assert r.ok
    assert Path(r.json) == tmp_path / 'keep' / 'x.json' and json.loads(Path(r.json).read_text())['schema']
    assert 'RESULT: OK' in Path(r.log).read_text()


@pytest.mark.data
def test_writer_failure_keeps_json_and_points_to_the_problem(tmp_path, monkeypatch):
    import nmrml2d.nmrml

    def broken(*a, **k):
        raise RuntimeError('simulated writer bug')
    monkeypatch.setattr(nmrml2d.nmrml, 'write_nmrml', broken)
    (tmp_path / '1H_rep.nmrML').write_text('previous good file')
    r = convert_dataset(os.path.join(DATA, '1H_rep'), output=tmp_path)
    assert not r.ok and r.failed_stage == 'nmrml'
    assert Path(r.json) == tmp_path / '1H_rep.json'
    log = Path(r.log).read_text()
    assert 'simulated writer bug' in log and 'Traceback' in log and 'retry from it' in log
    assert 'existing 1H_rep.nmrML was left unchanged' in log
    assert (tmp_path / '1H_rep.nmrML').read_text() == 'previous good file'      # not touched by a failed run
    assert _files(tmp_path) == ['1H_rep.json', '1H_rep.log', '1H_rep.nmrML']    # no temporary files left


@pytest.mark.data
def test_validation_failure_lists_the_errors(tmp_path, monkeypatch):
    import nmrml2d.nmrml
    real = nmrml2d.nmrml.write_nmrml
    monkeypatch.setattr(nmrml2d.nmrml, 'write_nmrml',
                        lambda doc, **k: real(doc, **k).replace('name="1D spectrum"', 'name="one-D spectrum"'))
    r = convert_dataset(os.path.join(DATA, '1H_rep'), output=tmp_path)
    assert not r.ok and r.failed_stage == 'validate' and r.validation_errors
    assert 'does not match the label' in Path(r.log).read_text()
    assert _files(tmp_path) == ['1H_rep.json', '1H_rep.log']


@pytest.mark.data
def test_failure_never_overwrites_an_existing_json(tmp_path, monkeypatch):
    import nmrml2d.nmrml
    monkeypatch.setattr(nmrml2d.nmrml, 'write_nmrml', lambda *a, **k: 1 / 0)
    (tmp_path / '1H_rep.json').write_text('user file')
    r = convert_dataset(os.path.join(DATA, '1H_rep'), output=tmp_path)
    assert (tmp_path / '1H_rep.json').read_text() == 'user file'
    assert Path(r.json).name.startswith('1H_rep.failed-') and Path(r.json).exists()


@pytest.mark.data
def test_model_failure_keeps_a_partial_json(tmp_path, monkeypatch):
    import nmrml2d.bruker.reader as reader

    def boom(*a, **k):
        raise KeyError('TD')
    monkeypatch.setattr(reader, 'build_dataset_model', boom)
    r = convert_dataset(os.path.join(DATA, '1H_rep'), output=tmp_path)
    assert not r.ok and r.failed_stage == 'parse'
    doc = json.loads(Path(r.json).read_text())
    assert doc['source']['complete'] is False and doc['dataset'] is None
    assert doc['errors'][0]['stage'] == 'dataset_model' and "KeyError: 'TD'" in doc['errors'][0]['error']
    assert len(doc['files']) == 9                             # every file still stored
    jsonschema = pytest.importorskip('jsonschema')
    with open(os.path.join(SPEC, 'json-schema', 'nmrml2d-bruker-intermediate.schema.json')) as f:
        jsonschema.validate(doc, json.load(f))
    log = Path(r.log).read_text()
    assert 'dataset_model' in log and '1H_rep.nmrML (1D) or' in log    # name not yet known at failure


@pytest.mark.data
def test_strict_mode_fails_on_damaged_source_data_not_on_the_xml(tmp_path):
    r = convert_dataset(os.path.join(DATA, 'HC_rep'), output=tmp_path, strict=True)
    assert not r.ok and r.failed_stage == 'integrity' and len(r.integrity_failures) == 2
    assert not r.validation_errors                            # the generated document was valid
    assert _files(tmp_path) == ['HC_rep.json', 'HC_rep.log']
    log = Path(r.log).read_text()
    assert 'validate: valid' in log and 'not written because --strict is on' in log
    assert '997 of 1536 rows are all zeros' in log


@pytest.mark.data
def test_cli_convert_and_batch(tmp_path):
    assert main(['convert', os.path.join(DATA, '24001220'), '-o', str(tmp_path / 'a') + os.sep, '-q',
                 '--dictionary', os.path.join(DATA, 'nmr_types.csv')]) == 0
    assert _files(tmp_path / 'a') == ['24001220.nmrML']
    assert main(['convert', str(tmp_path / 'a'), '-o', str(tmp_path / 'b') + os.sep, '-q']) == 1   # not a dataset
    parent = tmp_path / 'datasets'
    parent.mkdir()
    for name in ('1H_rep', 'HJ_rep'):
        (parent / name).symlink_to(os.path.join(DATA, name))
    assert main(['batch', str(parent), '-o', str(tmp_path / 'c'), '--keep-json']) == 0
    assert _files(tmp_path / 'c') == ['1H_rep.json', '1H_rep.nmrML', 'HJ_rep.2D.nmrML', 'HJ_rep.json', 'summary.json']
