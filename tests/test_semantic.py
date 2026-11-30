"""RDF export conforms to the SHACL shapes; the shapes reject inconsistent metadata."""
import pytest

from conftest import EXPERIMENTS_1D, EXPERIMENTS_2D

rdflib = pytest.importorskip('rdflib')
pytest.importorskip('pyshacl')
from nmrml2d.semantic.rdf import to_graph, validate_graph  # noqa: E402

pytestmark = pytest.mark.data
N = rdflib.Namespace('https://w3id.org/nmrml/nmr2d/')
OBO = rdflib.Namespace('http://purl.obolibrary.org/obo/')


@pytest.mark.parametrize('name', EXPERIMENTS_1D + EXPERIMENTS_2D)
def test_metadata_conforms(name, parsed):
    ok, text = validate_graph(to_graph(parsed(name)))
    assert ok, text


def _indirect_nodes(g):
    return [s for s in g.subjects(rdflib.RDF.type, N.NMR2D_0000032)]


def _messages(g):
    ok, text = validate_graph(g)
    return ok, ' '.join(line for line in text.splitlines() if 'Message' in line)


def test_homonuclear_spectrum_with_two_nuclei_fails(parsed):
    g = to_graph(parsed('HH_rep'))
    for d in _indirect_nodes(g):
        g.set((d, N.NMR2D_0002002, OBO.CHEBI_36928))
    ok, msg = _messages(g)
    assert not ok and 'homonuclear' in msg


def test_hsqc_with_proton_indirect_dimension_fails(parsed):
    g = to_graph(parsed('24001225'))
    for d in _indirect_nodes(g):
        g.set((d, N.NMR2D_0002002, OBO.CHEBI_29236))
    ok, msg = _messages(g)
    assert not ok and 'HSQC' in msg


def test_j_resolved_ppm_axis_fails(parsed):
    g = to_graph(parsed('HJ_rep'))
    for d in _indirect_nodes(g):
        if (d, N.NMR2D_0002010, OBO.UO_0000106) in g:
            g.set((d, N.NMR2D_0002010, OBO.UO_0000169))
    ok, msg = _messages(g)
    assert not ok and 'hertz axis' in msg


def test_missing_checksum_fails(parsed):
    g = to_graph(parsed('24001220'))
    f = next(g.subjects(N.NMR2D_0003013, rdflib.Literal('acqus')))
    g.remove((f, N.NMR2D_0003008, None))
    assert not validate_graph(g)[0]
