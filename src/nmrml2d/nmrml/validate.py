"""Validate nmrML documents in three layers.

1. Syntax:    XML Schema (nmrML 1.0.rc1 for version="1.0.rc1", else the 2D extension schema).
2. Terms:     every CV term exists in its vocabulary with its label (nmrCV 1.1.0 + NMR2D),
              every cvRef is declared, and the CV-mapping rules (spec/ontology/nmr2d-cv-mapping.xml)
              hold.  Needs rdflib.
3. Semantics: the rules of the 2D extension that XML Schema cannot express (specification,
              section 8, rules S-1 to S-12): array shapes, dimensions, components, axes,
              references, and (deep=True) the decoded size and SHA-256 of every binary array.
"""
import base64
import hashlib
import math
import os
import zlib

from lxml import etree

SPEC_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'spec'))
NS = {'n': 'http://nmrml.org/schema'}
SCHEMAS = {'1.0.rc1': os.path.join(SPEC_DIR, 'upstream', 'nmrML-1.0.rc1.xsd'),
           '2D': os.path.join(SPEC_DIR, 'schema', 'nmrML-2D.xsd')}
MAPPING = os.path.join(SPEC_DIR, 'ontology', 'nmr2d-cv-mapping.xml')
ITEM_SIZE = {'complex128': 16, 'complex64': 8, 'float64': 8, 'float32': 4, 'integer32': 4, 'integer64': 8}

_schema_cache = {}


class Report:
    def __init__(self):
        self.errors, self.warnings, self.info = [], [], []
        self.schema = None

    @property
    def ok(self):
        return not self.errors

    def as_dict(self):
        return {'schema': self.schema, 'valid': self.ok, 'errors': self.errors, 'warnings': self.warnings,
                'info': self.info}


def _schema(key):
    if key not in _schema_cache:
        _schema_cache[key] = etree.XMLSchema(etree.parse(SCHEMAS[key]))
    return _schema_cache[key]


def _local(el):
    return etree.QName(el).localname


def _path(el):
    parts = []
    while el is not None and isinstance(el.tag, str):
        parts.append(_local(el))
        el = el.getparent()
    return '/' + '/'.join(reversed(parts))


def validate_nmrml(source, deep=False, check_terms=True):
    """source: path, bytes or str. Returns a Report."""
    rep = Report()
    try:
        if isinstance(source, str) and not source.lstrip().startswith('<'):
            tree = etree.parse(source, etree.XMLParser(huge_tree=True))
            root = tree.getroot()
        else:
            data = source.encode() if isinstance(source, str) else source
            root = etree.fromstring(data, etree.XMLParser(huge_tree=True))
    except etree.XMLSyntaxError as e:
        rep.schema = None
        rep.errors.append(f'not well-formed XML: {e}')
        return rep
    version = root.get('version')
    rep.schema = '1.0.rc1' if version == '1.0.rc1' else '2D'
    xsd = _schema(rep.schema)
    if not xsd.validate(root):
        for e in xsd.error_log:
            rep.errors.append(f'XSD line {e.line}: {e.message}')
    if check_terms:
        try:
            _check_terms(root, rep)
            _check_mapping(root, rep)
        except ImportError:
            rep.warnings.append('rdflib not installed: CV term and mapping checks skipped')
    if rep.schema == '2D':
        _check_semantics(root, rep, deep)
    return rep


# --- layer 2: terms ------------------------------------------------------------------------

def _check_terms(root, rep):
    from .vocabulary import default_vocabulary, normalise
    vocab = default_vocabulary()
    cvs = {cv.get('id'): cv for cv in root.iterfind('n:cvList/n:cv', NS)}
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for ref_attr, acc_attr, name_attr in (('cvRef', 'accession', 'name'),
                                              ('unitCvRef', 'unitAccession', 'unitName')):
            ref, acc = el.get(ref_attr), el.get(acc_attr)
            if ref is None and acc is None:
                continue
            where = _path(el)
            if ref not in cvs:
                rep.errors.append(f'{where}: {ref_attr}="{ref}" is not declared in cvList')
                continue
            if ref in ('NMRCV', 'NMR2D'):
                prefix = 'NMR:' if ref == 'NMRCV' else 'NMR2D:'
                if not (acc or '').startswith(prefix):
                    rep.errors.append(f'{where}: accession {acc} does not belong to {ref}')
                elif not vocab.has(acc):
                    rep.errors.append(f'{where}: unknown term {acc}')
                else:
                    if el.get(name_attr) is not None and normalise(el.get(name_attr)) != vocab.labels[acc]:
                        rep.errors.append(f'{where}: name "{el.get(name_attr)}" does not match the label '
                                          f'"{vocab.labels[acc]}" of {acc}')
                    if acc in vocab.deprecated:
                        rep.warnings.append(f'{where}: {acc} is deprecated')
            elif not (acc or '').startswith(ref + ':'):
                rep.errors.append(f'{where}: accession {acc} does not belong to {ref}')


def _xpath(path):
    steps = [s for s in path.strip('/').split('/') if s]
    return '/' + '/'.join(s if s == '*' else f'n:{s}' for s in steps)


def _check_mapping(root, rep):
    from .vocabulary import default_vocabulary
    vocab = default_vocabulary()
    rules = etree.parse(MAPPING).getroot()
    for rule in rules.iter('CvMappingRule'):
        level = rule.get('requirementLevel')
        logic = rule.get('cvTermsCombinationLogic')
        el_path, attr = rule.get('cvElementPath').rsplit('/@', 1)
        scope_path = rule.get('scopePath').rstrip('/')
        terms = list(rule.iter('CvTerm'))
        rel = el_path[len(scope_path):] if el_path.startswith(scope_path) else None
        for scope in root.xpath(_xpath(scope_path), namespaces=NS):
            found = scope.xpath('.' + _xpath(rel), namespaces=NS) if rel else root.xpath(_xpath(el_path), namespaces=NS)
            accs = [e.get(attr) for e in found if e.get(attr)]
            if not accs and level == 'MUST':
                rep.errors.append(f'rule {rule.get("id")}: no CV term at {el_path} in {_path(scope)}')
            for acc in accs:
                matches = [t for t in terms if _term_allows(t, acc, vocab)]
                ok = bool(matches) if logic != 'XOR' else len(matches) == 1
                if not ok:
                    msg = (f'rule {rule.get("id")} ({level}): {acc} at {_path(scope)} is not allowed '
                           f'(expected: {", ".join(t.get("termAccession") + " " + t.get("termName") for t in terms)})')
                    (rep.errors if level == 'MUST' else rep.warnings).append(msg)


def _term_allows(t, acc, vocab):
    want = t.get('termAccession')
    if t.get('useTerm') == 'true' and acc == want:
        return True
    if t.get('allowChildren') == 'true':
        if t.get('cvIdentifierRef') in ('CHEBI', 'UO'):
            return acc.startswith(t.get('cvIdentifierRef') + ':') and acc != want
        return acc != want and vocab.is_a(acc, want)
    return False


# --- layer 3: 2D semantics --------------------------------------------------------------------

def _shape(el):
    s = el.get('arrayShape')
    return [int(x) for x in s.split()] if s else None


def _decode(el):
    raw = base64.b64decode(el.text or '')
    if el.get('compressed') == 'true':
        raw = zlib.decompress(raw)
    return raw


def _check_array(el, rep, where, deep, expected_count=None):
    text = (el.text or '').strip()
    if el.get('encodedLength') and int(el.get('encodedLength')) != len(text):
        rep.errors.append(f'S-8 {where}: encodedLength {el.get("encodedLength")} != {len(text)} base64 characters')
    shape = _shape(el)
    count = math.prod(shape) if shape else expected_count
    if not deep:
        return
    raw = _decode(el)
    size = ITEM_SIZE.get((el.get('byteFormat') or '').lower())
    if size is None:
        rep.warnings.append(f'S-9 {where}: unknown byteFormat {el.get("byteFormat")}')
    elif count is not None and len(raw) != count * size:
        rep.errors.append(f'S-9 {where}: decoded {len(raw)} bytes, expected {count} x {size}')
    if el.get('sha256') and hashlib.sha256(raw).hexdigest() != el.get('sha256'):
        rep.errors.append(f'S-9 {where}: SHA-256 of the decoded array does not match the sha256 attribute')


def _check_semantics(root, rep, deep):
    acq_dims = {}
    for tag in ('directDimensionParameterSet', 'indirectDimensionParameterSet'):
        for e in root.iterfind(f'.//n:acquisitionMultiD/n:acquisitionParameterSet/n:{tag}', NS):
            if e.get('id'):
                acq_dims[e.get('id')] = e
    fid = root.find('.//n:acquisitionMultiD/n:fidData', NS)
    if fid is not None:
        shape = _shape(fid)
        n_acq = 1 + len(root.findall('.//n:acquisitionMultiD/n:acquisitionParameterSet/n:indirectDimensionParameterSet', NS))
        if shape is None:
            rep.errors.append('S-7 fidData: arrayShape is required for multidimensional raw data')
        elif len(shape) != n_acq:
            rep.errors.append(f'S-7 fidData: arrayShape has {len(shape)} axes for {n_acq} acquisition dimensions')
        _check_array(fid, rep, 'fidData', deep)

    # S-12: a document without raw data says so; a document with raw data does not
    has_fid = root.find('.//n:acquisition/*/n:fidData', NS) is not None
    declared = any(c.get('accession') == 'NMR2D:0000102'
                   for c in root.iterfind('.//n:fileDescription/n:fileContent/n:cvParam', NS))
    if not has_fid and not declared:
        rep.errors.append('S-12 fidData is absent but fileContent does not declare NMR2D:0000102 (raw data not available)')
    if has_fid and declared:
        rep.errors.append('S-12 fileContent declares NMR2D:0000102 (raw data not available) but the document has fidData')
    if not has_fid and root.find('.//n:spectrumList/*', NS) is None:
        rep.errors.append('S-12 a document without fidData must hold at least one spectrum')

    spectra_md = {s.get('id'): s for s in root.iterfind('.//n:spectrumList/n:spectrumMultiD', NS)}
    for sid, s in spectra_md.items():
        where = f'spectrumMultiD[@id="{sid}"]'
        main = s.find('n:spectrumDataArray', NS)
        shape = _shape(main)
        dims = s.findall('n:spectrumDimensionList/n:spectrumDimension', NS)
        if not dims:
            rep.errors.append(f'S-1 {where}: spectrumDimensionList is required by the 2D extension')
        if s.find('n:intensityValueType', NS) is None:
            rep.errors.append(f'S-1 {where}: intensityValueType is required by the 2D extension')
        if shape is None:
            rep.errors.append(f'S-2 {where}: spectrumDataArray needs arrayShape')
            continue
        if math.prod(shape) != int(s.get('numberOfDataPoints')):
            rep.errors.append(f'S-2 {where}: product of arrayShape {shape} != numberOfDataPoints {s.get("numberOfDataPoints")}')
        n = len(shape)
        if dims:
            axes = sorted(int(d.get('arrayAxis')) for d in dims)
            if len(dims) != n or axes != list(range(n)):
                rep.errors.append(f'S-3 {where}: dimensions must use array axes 0..{n - 1} once each (got {axes})')
            direct = [d for d in dims if d.get('role') == 'direct']
            if len(direct) != 1:
                rep.errors.append(f'S-3 {where}: exactly one direct dimension is required (got {len(direct)})')
            elif int(direct[0].get('arrayAxis')) != n - 1:
                rep.errors.append(f'S-3 {where}: the direct dimension must be the fastest-varying axis ({n - 1})')
            for d in dims:
                ax = int(d.get('arrayAxis'))
                if ax < n and int(d.get('numberOfDataPoints')) != shape[ax]:
                    rep.errors.append(f'S-3 {where}: dimension {d.get("label")} has {d.get("numberOfDataPoints")} '
                                      f'points, arrayShape[{ax}] = {shape[ax]}')
                ref = d.get('acquisitionDimensionRef')
                if ref and ref in acq_dims and acq_dims[ref].get('label') not in (None, d.get('label')):
                    rep.errors.append(f'S-6 {where}: dimension {d.get("label")} refers to acquisition dimension '
                                      f'labelled {acq_dims[ref].get("label")}')
                elif ref and ref not in acq_dims:
                    rep.errors.append(f'S-6 {where}: acquisitionDimensionRef {ref} is not an acquisition dimension')
                for p in d.findall('n:spectrometerFrequency', NS) + d.findall('n:spectralWidth', NS):
                    if p.get('value') is None or float(p.get('value')) <= 0:
                        rep.errors.append(f'S-3 {where}: {_local(p)} of {d.get("label")} must be positive')
            if direct:
                xa, da = s.find('n:xAxis', NS), direct[0].find('n:axis', NS)
                for a in ('unitAccession', 'startValue', 'endValue'):
                    if xa is not None and da is not None and xa.get(a) != da.get(a):
                        rep.errors.append(f'S-5 {where}: xAxis/@{a} differs from the direct dimension axis')
        comps = [main.get('dataComponent')] + [a.get('dataComponent') for a in s.findall('n:additionalSpectrumDataArray', NS)]
        if comps[0] not in (None, 'R' * n):
            rep.errors.append(f'S-4 {where}: spectrumDataArray must hold the {"R" * n} component (got {comps[0]})')
        if len(set(comps)) != len(comps):
            rep.errors.append(f'S-4 {where}: hypercomplex components repeat: {comps}')
        for a in s.findall('n:additionalSpectrumDataArray', NS):
            if _shape(a) != shape:
                rep.errors.append(f'S-4 {where}: additional component {a.get("dataComponent")} has arrayShape '
                                  f'{_shape(a)} != {shape}')
            if not a.get('dataComponent') or len(a.get('dataComponent')) != n:
                rep.errors.append(f'S-4 {where}: additional arrays need a dataComponent of {n} letters')
            _check_array(a, rep, f'{where}/additionalSpectrumDataArray[{a.get("dataComponent")}]', deep)
        _check_array(main, rep, f'{where}/spectrumDataArray', deep)
        dim_ids = {d.get('id') for d in dims}
        for cp in s.iterfind('n:crossPeakList/n:crossPeak', NS):
            refs = [p.get('dimensionRef') for p in cp.findall('n:peakPosition', NS)]
            if set(refs) - dim_ids or len(refs) != len(set(refs)):
                rep.errors.append(f'S-11 {where}: cross peak {cp.get("id")} must give one position per dimension of this spectrum')

    for s in root.iterfind('.//n:spectrumList/n:spectrum1D', NS):
        spp = s.find('n:spectralProjectionParameterSet', NS)
        if spp is not None and spp.get('sourceSpectrumRef') not in spectra_md:
            rep.errors.append(f'S-10 spectrum1D[@id="{s.get("id")}"]: sourceSpectrumRef must name a spectrumMultiD')
        arr = s.find('n:spectrumDataArray', NS)
        _check_array(arr, rep, f'spectrum1D[@id="{s.get("id")}"]', deep, int(s.get('numberOfDataPoints')))
