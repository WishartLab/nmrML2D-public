"""nmrml2d: lossless NMR parsing (Bruker, Agilent/Varian, JCAMP-DX) and nmrML (1D and 2D) generation.

Pipeline:  vendor data --(nmrml2d.bruker / .varian / .jcampdx_nmr)--> lossless JSON intermediate
           --(nmrml2d.nmrml)--> nmrML 1.0.rc1 (1D) or nmrML 2D extension (2D)
           --(nmrml2d.semantic)--> RDF / JSON-LD metadata checked with SHACL

The specification (schema, ontology, shapes, CV mapping rules) lives in spec/.
"""
__version__ = '0.1.0b1'
