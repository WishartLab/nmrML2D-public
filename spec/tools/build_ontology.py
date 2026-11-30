"""Write spec/ontology/nmr2d.owl (RDF/XML, for Protege and OBO tools) from nmr2d.ttl,
and print a term summary. Run: python spec/tools/build_ontology.py"""
import os
from collections import Counter

import rdflib
from rdflib.namespace import OWL, RDF, RDFS

HERE = os.path.dirname(os.path.abspath(__file__))
TTL = os.path.join(HERE, '..', 'ontology', 'nmr2d.ttl')
OWL_OUT = os.path.join(HERE, '..', 'ontology', 'nmr2d.owl')
NS = 'https://w3id.org/nmrml/nmr2d/NMR2D_'

g = rdflib.Graph()
g.parse(TTL)
g.serialize(destination=OWL_OUT, format='pretty-xml')
classes = sorted(str(c) for c in g.subjects(RDF.type, OWL.Class) if str(c).startswith(NS))
groups = Counter(int(c[len(NS):]) // 10 for c in classes)
print(f'wrote {os.path.relpath(OWL_OUT)}: {len(g)} triples, {len(classes)} NMR2D classes, '
      f'{len(set(g.subjects(RDF.type, OWL.ObjectProperty)))} object properties, '
      f'{len(set(g.subjects(RDF.type, OWL.DatatypeProperty)))} datatype properties')
for c in classes:
    print(f'  NMR2D:{c[len(NS):]}  {g.value(rdflib.URIRef(c), RDFS.label)}')
