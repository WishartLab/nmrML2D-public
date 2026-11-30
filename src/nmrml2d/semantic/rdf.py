"""Dataset metadata as RDF (Turtle / JSON-LD) using the NMR2D structural model, and
SHACL validation against spec/ontology/nmr2d-shapes.ttl.

Requires the optional dependencies rdflib and pyshacl (pip install 'nmrml2d[semantic]').
Binary data are not exported: the graph describes the dataset and points to its files
by path and SHA-256, so it can be published as FAIR metadata next to the data.
"""
import os

from ..nmrml import terms as T
from ..nmrml.writer import _pulse_sequence_term

SPEC_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'spec'))
NMR2D_NS = 'https://w3id.org/nmrml/nmr2d/'
NMRCV_NS = 'http://nmrML.org/nmrCV#'
OBO_NS = 'http://purl.obolibrary.org/obo/'


def term_iri(t):
    if t.cv == 'NMRCV':
        return NMRCV_NS + t.accession
    if t.cv == 'NMR2D':
        return NMR2D_NS + 'NMR2D_' + t.accession.split(':')[1]
    return OBO_NS + t.accession.replace(':', '_')


def to_graph(doc, base=None):
    import rdflib
    from rdflib import RDF, XSD, Literal, URIRef
    from rdflib.namespace import DCTERMS

    g = rdflib.Graph()
    N = rdflib.Namespace(NMR2D_NS)
    g.bind('nmr2d', N)
    g.bind('nmrcv', rdflib.Namespace(NMRCV_NS))
    g.bind('obo', rdflib.Namespace(OBO_NS))
    g.bind('dcterms', DCTERMS)
    base = base or f'urn:nmrml2d:{doc["source"]["manifest_sha256"]}#'
    B = rdflib.Namespace(base)
    P = {k: N[f'NMR2D_{v}'] for k, v in {
        'dim': '0002001', 'nucleus': '0002002', 'encoding': '0002003', 'pulse_seq': '0002004', 'spectrum': '0002005',
        'component': '0002006', 'file': '0002007', 'projection_of': '0002008', 'from_dim': '0002009',
        'unit': '0002010', 'raw': '0002011', 'spectrum_type': '0002012',
        'label': '0003001', 'axis': '0003002', 'npoints': '0003003', 'sw': '0003004', 'freq': '0003005',
        'start': '0003006', 'end': '0003007', 'sha256': '0003008', 'ns': '0003009', 'temp': '0003010',
        'pulprog': '0003011', 'td': '0003012', 'path': '0003013', 'increment': '0003014', 'b0': '0003015',
        'ndim': '0003016'}.items()}
    DIRECT, INDIRECT = N['NMR2D_0000031'], N['NMR2D_0000032']

    def lit(v, dt=XSD.double):
        return Literal(v, datatype=dt)

    ds_model = doc['dataset']
    acq = ds_model['acquisition']
    ndim = acq['dimensionality']
    ds = B['dataset']
    g.add((ds, RDF.type, N['NMR2D_0000100']))
    g.add((ds, DCTERMS.identifier, Literal(doc['source']['folder_name'])))
    g.add((ds, DCTERMS.title, Literal(acq['experiment']['display_name'])))
    ctx = doc.get('context') or {}
    if ctx.get('sample_label'):
        g.add((ds, DCTERMS.description, Literal(f'sample: {ctx["sample_label"]}')))
    g.add((ds, P['ndim'], lit(ndim, XSD.positiveInteger)))
    if acq.get('pulse_program'):
        g.add((ds, P['pulprog'], Literal(acq['pulse_program'])))
    if acq.get('number_of_scans') is not None:
        g.add((ds, P['ns'], lit(acq['number_of_scans'], XSD.integer)))
    if acq.get('temperature_K') is not None:
        g.add((ds, P['temp'], lit(float(acq['temperature_K']))))
    b0 = (acq.get('instrument') or {}).get('magnetic_field_T')
    if b0:
        g.add((ds, P['b0'], lit(float(b0))))
    pst = _pulse_sequence_term(acq, ndim == 2)
    if pst:
        g.add((ds, P['pulse_seq'], URIRef(term_iri(pst))))

    # raw data and its time-domain dimensions
    raw = B['raw']
    g.add((ds, P['raw'], raw))
    g.add((raw, RDF.type, N['NMR2D_0000101']))
    acq_nodes = {}
    for d in acq['dimensions']:
        n = B[f'acq-{d["label"]}']
        acq_nodes[d['label']] = n
        g.add((raw, P['dim'], n))
        g.add((n, RDF.type, DIRECT if d['role'] == 'direct' else INDIRECT))
        g.add((n, P['label'], Literal(d['label'])))
        nuc = T.NUCLEUS.get(d['nucleus'].get('symbol'))
        if nuc:
            g.add((n, P['nucleus'], URIRef(term_iri(nuc))))
        if d.get('time_domain_size'):
            g.add((n, P['td'], lit(d['time_domain_size'], XSD.positiveInteger)))
        if d.get('spectral_width_Hz') is not None:
            g.add((n, P['sw'], lit(float(d['spectral_width_Hz']))))
        if d.get('carrier_frequency_MHz') is not None:
            g.add((n, P['freq'], lit(float(d['carrier_frequency_MHz']))))
        if d['role'] == 'direct':
            mode = (d.get('acquisition_mode') or {}).get('label')
            if mode in T.ACQUISITION_MODE:
                g.add((n, P['encoding'], URIRef(term_iri(T.ACQUISITION_MODE[mode]))))
        else:
            enc = (d.get('quadrature_detection') or {}).get('label')
            g.add((n, P['encoding'], URIRef(term_iri(T.ENCODING.get(enc, T.ENCODING['undefined'])))))
            if d.get('increment_s') is not None:
                g.add((n, P['increment'], lit(float(d['increment_s']))))

    # spectra
    main = None
    for p in ds_model['processing']:
        if not p.get('data'):
            continue
        s = B['spectrum-' + p['path'].replace('/', '-')]
        g.add((ds, P['spectrum'], s))
        g.add((s, DCTERMS.identifier, Literal(p['path'])))
        if p['dimensionality'] == 2:
            main = main or s
            g.add((s, RDF.type, URIRef(term_iri(T.SPECTRUM_2D))))
            st = T.SPECTRUM_TYPE.get(acq['experiment']['key'])
            if st:
                g.add((s, RDF.type, URIRef(term_iri(st))))
                g.add((s, P['spectrum_type'], URIRef(term_iri(st))))
        else:
            g.add((s, RDF.type, URIRef(term_iri(T.SPECTRUM_1D))))
        comp_iri = {'RR': 'NMR2D_0000041', 'RI': 'NMR2D_0000042', 'IR': 'NMR2D_0000043', 'II': 'NMR2D_0000044'}
        for x in p['data']:
            if x.get('component') in comp_iri:
                g.add((s, P['component'], N[comp_iri[x['component']]]))
        for d in p['dimensions']:
            n = B[f'{s.split("#")[-1]}-{d["label"]}']
            g.add((s, P['dim'], n))
            g.add((n, RDF.type, DIRECT if d['role'] == 'direct' else INDIRECT))
            g.add((n, P['label'], Literal(d['label'])))
            g.add((n, P['axis'], lit(d['storage_axis'], XSD.nonNegativeInteger)))
            if d.get('size'):
                g.add((n, P['npoints'], lit(d['size'], XSD.positiveInteger)))
            nuc = T.NUCLEUS.get(d['nucleus'].get('symbol'))
            if nuc:
                g.add((n, P['nucleus'], URIRef(term_iri(nuc))))
            if d.get('spectral_width_Hz') is not None:
                g.add((n, P['sw'], lit(float(d['spectral_width_Hz']))))
            if d.get('reference_frequency_MHz') is not None:
                g.add((n, P['freq'], lit(float(d['reference_frequency_MHz']))))
            unit = d.get('preferred_axis_unit', 'ppm')
            ax = d.get('axis_Hz' if unit == 'Hz' else 'axis_ppm') or {}
            if 'first' in ax:
                g.add((n, P['start'], lit(float(ax['first']))))
                g.add((n, P['end'], lit(float(ax['last']))))
            g.add((n, P['unit'], URIRef(term_iri(T.HERTZ if unit == 'Hz' else T.PPM))))
            if p['dimensionality'] == ndim and d['label'] in acq_nodes:
                g.add((n, P['from_dim'], acq_nodes[d['label']]))
        if p.get('projection') and main is not None:
            g.add((s, P['projection_of'], main))
    # second pass for projections listed before their source spectrum
    if main is not None:
        for p in ds_model['processing']:
            if p.get('projection'):
                g.add((B['spectrum-' + p['path'].replace('/', '-')], P['projection_of'], main))

    # files
    for f in doc['files']:
        n = B['file-' + f['path'].replace('/', '-')]
        g.add((ds, P['file'], n))
        g.add((n, P['path'], Literal(f['path'])))
        g.add((n, P['sha256'], Literal(f['sha256'])))
        name = f['path'].rsplit('/', 1)[-1]
        for t in T.FILE_TERMS.get(name) or T.FILE_TERMS.get(f['role']) or [T.GENERIC_FILE]:
            g.add((n, RDF.type, URIRef(term_iri(t))))
    return g


def to_jsonld(doc, base=None):
    return to_graph(doc, base).serialize(format='json-ld', indent=1)


def validate_graph(g, shapes=None, ontology=None):
    """SHACL-validate a dataset graph. Returns (conforms, results_text)."""
    import rdflib
    from pyshacl import validate
    sg = rdflib.Graph().parse(shapes or os.path.join(SPEC_DIR, 'ontology', 'nmr2d-shapes.ttl'))
    og = rdflib.Graph().parse(ontology or os.path.join(SPEC_DIR, 'ontology', 'nmr2d.ttl'))
    conforms, _, text = validate(g, shacl_graph=sg, ont_graph=og, inference='rdfs', allow_warnings=True)
    return conforms, text
