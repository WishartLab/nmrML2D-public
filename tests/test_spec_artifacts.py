"""The specification artifacts are consistent with each other and with the upstream nmrML files."""
import glob
import os
import subprocess
import sys

import pytest
from lxml import etree

from conftest import REPO, SPEC

rdflib = pytest.importorskip('rdflib')
from rdflib.namespace import OWL, RDF, RDFS  # noqa: E402

UPSTREAM_XSD = os.path.join(SPEC, 'upstream', 'nmrML-1.0.rc1.xsd')
EXT_XSD = os.path.join(SPEC, 'schema', 'nmrML-2D.xsd')
NMR2D = 'https://w3id.org/nmrml/nmr2d/NMR2D_'
OBO = rdflib.Namespace('http://purl.obolibrary.org/obo/')


def upstream_examples():
    files = sorted(glob.glob(os.path.join(REPO, 'tests', 'fixtures', 'upstream', '*.nmrML')))
    extra = os.environ.get('NMRML_UPSTREAM_EXAMPLES')
    if extra:
        files += sorted(glob.glob(os.path.join(extra, '**', '*.nmrML'), recursive=True))
    return files


def test_extension_schema_is_rebuilt_identically(tmp_path):
    """spec/schema/nmrML-2D.xsd is exactly what spec/tools/build_schema.py produces from 1.0.rc1."""
    with open(EXT_XSD, encoding='utf-8') as f:
        committed = f.read()
    subprocess.run([sys.executable, os.path.join(SPEC, 'tools', 'build_schema.py')], check=True, capture_output=True)
    with open(EXT_XSD, encoding='utf-8') as f:
        assert f.read() == committed


@pytest.mark.parametrize('path', upstream_examples(), ids=os.path.basename)
def test_extension_schema_accepts_every_valid_1_0_document(path):
    official = etree.XMLSchema(etree.parse(UPSTREAM_XSD))
    extended = etree.XMLSchema(etree.parse(EXT_XSD))
    doc = etree.parse(path, etree.XMLParser(huge_tree=True))
    if official.validate(doc):
        assert extended.validate(doc), str(extended.error_log.last_error)


def test_cv_mapping_file_follows_the_psi_grammar():
    xsd = etree.XMLSchema(etree.parse(os.path.join(SPEC, 'upstream', 'CvMapping.xsd')))
    assert xsd.validate(etree.parse(os.path.join(SPEC, 'ontology', 'nmr2d-cv-mapping.xml'))), str(xsd.error_log)


def test_cv_mapping_terms_exist_with_their_labels():
    from nmrml2d.nmrml.vocabulary import default_vocabulary, normalise
    v = default_vocabulary()
    for t in etree.parse(os.path.join(SPEC, 'ontology', 'nmr2d-cv-mapping.xml')).iter('CvTerm'):
        if t.get('cvIdentifierRef') == 'NMR':
            assert v.labels.get(t.get('termAccession')) == normalise(t.get('termName')), t.get('termAccession')


@pytest.fixture(scope='module')
def ontology():
    g = rdflib.Graph()
    g.parse(os.path.join(SPEC, 'ontology', 'nmr2d.ttl'))
    return g


def test_every_new_class_has_label_definition_and_status(ontology):
    classes = [c for c in ontology.subjects(RDF.type, OWL.Class) if str(c).startswith(NMR2D)]
    assert len(classes) > 50
    for c in classes:
        assert ontology.value(c, RDFS.label), c
        assert ontology.value(c, OBO.IAO_0000115), c
        assert ontology.value(c, OBO.IAO_0000114), c
        assert list(ontology.objects(c, RDFS.subClassOf)), c


def test_external_declarations_match_nmrcv(ontology):
    """Labels and parents declared for nmrCV terms in nmr2d.ttl are those of nmrCV 1.1.0."""
    cv = rdflib.Graph()
    cv.parse(os.path.join(SPEC, 'upstream', 'nmrCV-1.1.0.owl'))
    for c in set(ontology.subjects(RDF.type, OWL.Class)):
        if str(c).startswith('http://nmrML.org/nmrCV#'):
            assert str(ontology.value(c, RDFS.label)) == str(cv.value(c, RDFS.label)), c   # nmrCV tags some labels @en
            assert set(ontology.objects(c, RDFS.subClassOf)) <= set(cv.objects(c, RDFS.subClassOf)), c


def test_owl_export_is_in_sync(ontology):
    owl = rdflib.Graph()
    owl.parse(os.path.join(SPEC, 'ontology', 'nmr2d.owl'))
    from rdflib.compare import isomorphic
    assert isomorphic(owl, ontology)


def test_writer_terms_exist_with_their_labels():
    from nmrml2d.nmrml import terms as T
    from nmrml2d.nmrml.vocabulary import default_vocabulary
    v = default_vocabulary()
    used = set()
    for value in vars(T).values():
        items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else [value]
        for t in items:
            for x in (t if isinstance(t, list) else [t[1]] if isinstance(t, tuple) and not isinstance(t, T.Term) else [t]):
                if isinstance(x, T.Term):
                    used.add(x)
    nmr = [t for t in used if t.cv in ('NMRCV', 'NMR2D')]
    assert len(nmr) > 60
    for t in nmr:
        assert v.labels.get(t.accession) == t.name, t


def test_json_schema_is_a_valid_schema():
    jsonschema = pytest.importorskip('jsonschema')
    import json
    with open(os.path.join(SPEC, 'json-schema', 'nmrml2d-bruker-intermediate.schema.json')) as f:
        jsonschema.Draft202012Validator.check_schema(json.load(f))
