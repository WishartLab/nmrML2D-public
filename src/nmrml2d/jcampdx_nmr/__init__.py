"""JCAMP-DX NMR spectra (1D and nD) -> lossless JSON intermediate.

Reads JCAMP-DX 4.24 / 5.01 / 6.00 NMR files as written by JEOL Delta, MestReNova (and its NMR
Plug-in), Bruker and Varian/Agilent software: XYDATA and NTUPLES tables in every data form (AFFN,
PAC, SQZ, DIF, DUP), LINK blocks, embedded parameter files.

    from nmrml2d.jcampdx_nmr import parse_dataset, load_component, restore_dataset
    doc = parse_dataset('path/to/folder_or_file.jdx')
    entry = doc['dataset']['processing'][0]
    rr = load_component(doc, entry, 'RR')        # 2D: shape [F1, F2]; 1D codes 'R', 'I'

The intermediate uses the same file entries as the Bruker one, so nmrml2d.bruker.restore
(restore_dataset, verify_folder, file_bytes) works on it unchanged.
"""
from ..bruker.restore import RestoreError, file_bytes, get_file, restore_dataset, verify_folder
from .asdf import decode_line, decode_xpp
from .parser import normalize_label, parse_text
from .reader import INTERMEDIATE_SCHEMA, INTERMEDIATE_VERSION, DatasetError, load_component, parse_dataset

__all__ = ['parse_dataset', 'load_component', 'restore_dataset', 'verify_folder', 'file_bytes', 'get_file',
           'decode_line', 'decode_xpp', 'parse_text', 'normalize_label', 'DatasetError', 'RestoreError',
           'INTERMEDIATE_SCHEMA', 'INTERMEDIATE_VERSION']
