"""nmrml2d: lossless NMR parsing (Bruker, Agilent/Varian, JCAMP-DX) and nmrML (1D and 2D) generation.

Pipeline:  vendor data --(nmrml2d.bruker / .varian / .jcampdx_nmr)--> lossless JSON intermediate
           --(nmrml2d.nmrml)--> nmrML 1.0.rc1 (1D) or nmrML 2D extension (2D)
           --(nmrml2d.semantic)--> RDF / JSON-LD metadata checked with SHACL

Reading nmrML back: nmrml2d.read(path) -> Document with numpy arrays, axes and metadata.

The specification (schema, ontology, shapes, CV mapping rules) lives in spec/.
"""
__version__ = '0.1.0b1'

from .nmrml.reader import ReadError, read  # noqa: E402  (after __version__: the writer imports it)

__all__ = ['read', 'ReadError', '__version__']
