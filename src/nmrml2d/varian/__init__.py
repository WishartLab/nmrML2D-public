"""Lossless Agilent/Varian VnmrJ / OpenVnmrJ dataset parser (.fid folder -> JSON intermediate -> folder).

    from nmrml2d.varian import parse_dataset, load_fid
    from nmrml2d.bruker import restore_dataset, verify_folder   # vendor-neutral, work on this intermediate too
    doc = parse_dataset('path/to/experiment.fid')
    fid = load_fid(doc)          # complex128 [rows, np/2] (or [np/2] for a single FID)
"""
from .fid import decode_fid, fid_descriptor
from .procpar import parse_procpar
from .reader import (INTERMEDIATE_SCHEMA, INTERMEDIATE_VERSION, DatasetError, find_experiments, list_files,
                     load_component, load_fid, parse_dataset)

__all__ = ['parse_dataset', 'find_experiments', 'list_files', 'load_fid', 'load_component', 'parse_procpar',
           'fid_descriptor', 'decode_fid', 'DatasetError', 'INTERMEDIATE_SCHEMA', 'INTERMEDIATE_VERSION']
