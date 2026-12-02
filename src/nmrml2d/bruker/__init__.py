"""Lossless Bruker TopSpin dataset parser (folder -> JSON intermediate -> folder).

    from nmrml2d.bruker import parse_dataset, restore_dataset, load_dictionary
    doc = parse_dataset('path/to/sample/3')
    # optional sample/experiment labels from a CSV (see load_dictionary)
    doc = parse_dataset('path/to/sample/3', context=load_dictionary('samples.csv').get('3'))
"""
import csv
import json
import math
import os

from .reader import INTERMEDIATE_SCHEMA, INTERMEDIATE_VERSION, DatasetError, parse_dataset
from .restore import RestoreError, file_bytes, get_file, restore_dataset, verify_folder

__all__ = ['parse_dataset', 'restore_dataset', 'verify_folder', 'file_bytes', 'get_file', 'load_dictionary',
           'find_experiments', 'write_json', 'read_json', 'DatasetError', 'RestoreError',
           'INTERMEDIATE_SCHEMA', 'INTERMEDIATE_VERSION']


def load_dictionary(path):
    """Read a dataset dictionary: a CSV naming the sample and experiment type of each folder.

    Layout: first row = sample names (first cell empty); first column = experiment labels;
    cells = experiment folder names. Returns {folder: {'sample_label', 'experiment_label',
    'dictionary_file'}}.
    """
    out = {}
    with open(path, newline='', encoding='utf-8-sig') as f:
        rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    if not rows:
        return out
    samples = [s.strip() for s in rows[0][1:]]
    for r in rows[1:]:
        label = r[0].strip()
        for sample, cell in zip(samples, r[1:]):
            if cell.strip():
                out[cell.strip()] = {'sample_label': sample, 'experiment_label': label,
                                     'dictionary_file': os.path.basename(path)}
    return out


def find_experiments(root):
    """Experiment folders (holding acqus) directly or one level below root."""
    root = os.path.abspath(root)
    if os.path.isfile(os.path.join(root, 'acqus')):
        return [root]
    return sorted(os.path.join(root, d) for d in os.listdir(root)
                  if os.path.isfile(os.path.join(root, d, 'acqus')))


def _finite(o):
    """JSON has no inf/nan: such numbers (overflowing parameter values, statistics of damaged data)
    are written as text; the source bytes keep the original value."""
    if isinstance(o, float) and not math.isfinite(o):
        return repr(o)
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_finite(v) for v in o]
    return o


def write_json(doc, path, indent=1):
    try:
        text = json.dumps(doc, indent=indent, ensure_ascii=False, allow_nan=False)
    except ValueError:
        text = json.dumps(_finite(doc), indent=indent, ensure_ascii=False, allow_nan=False)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text + '\n')


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)
