"""Term hierarchy of nmrCV 1.1.0 + NMR2D, for CV checks and CV-mapping rules.

Loads spec/upstream/nmrCV-1.1.0.owl and spec/ontology/nmr2d.ttl with rdflib (optional
dependency) and indexes terms by CURIE ('NMR:1000107', 'NMR2D:0000001').
"""
import functools
import os

SPEC_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'spec'))
NMRCV_NS = 'http://nmrML.org/nmrCV#'
NMR2D_NS = 'https://w3id.org/nmrml/nmr2d/NMR2D_'


def curie(iri):
    s = str(iri)
    if s.startswith(NMRCV_NS):
        return s[len(NMRCV_NS):]
    if s.startswith(NMR2D_NS):
        return 'NMR2D:' + s[len(NMR2D_NS):]
    if s.startswith('http://purl.obolibrary.org/obo/'):
        return s.rsplit('/', 1)[1].replace('_', ':', 1)
    return None


def normalise(label):
    return ' '.join(str(label).split())


class Vocabulary:
    def __init__(self, paths=None):
        import rdflib
        from rdflib.namespace import OWL, RDF, RDFS
        paths = paths or [os.path.join(SPEC_DIR, 'upstream', 'nmrCV-1.1.0.owl'),
                          os.path.join(SPEC_DIR, 'ontology', 'nmr2d.ttl')]
        self.labels, self.parents, self.deprecated = {}, {}, set()
        for path in paths:
            g = rdflib.Graph()
            g.parse(path)
            for c in g.subjects(RDF.type, OWL.Class):
                cid = curie(c)
                if not cid:
                    continue
                lab = g.value(c, RDFS.label)
                # declarations in nmr2d.ttl must not override the source ontology's label
                if lab is not None and cid not in self.labels:
                    self.labels[cid] = normalise(lab)
                ps = self.parents.setdefault(cid, set())
                ps.update(p for p in (curie(o) for o in g.objects(c, RDFS.subClassOf)) if p)
                if any(str(o).lower() == 'true' for o in g.objects(c, OWL.deprecated)):
                    self.deprecated.add(cid)

    def has(self, cid):
        return cid in self.labels

    @functools.lru_cache(maxsize=None)
    def ancestors(self, cid):
        out, todo = set(), list(self.parents.get(cid, ()))
        while todo:
            p = todo.pop()
            if p not in out:
                out.add(p)
                todo.extend(self.parents.get(p, ()))
        return frozenset(out)

    def is_a(self, cid, ancestor):
        return cid == ancestor or ancestor in self.ancestors(cid)


@functools.lru_cache(maxsize=1)
def default_vocabulary():
    return Vocabulary()
