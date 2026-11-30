"""Layout descriptors and decoders for Bruker binary data files.

Raw data (fid, ser)
  Interleaved real/imaginary samples of type DTYPA (0 = int32, 2 = float64) in byte
  order BYTORDA. In a ser file every FID (row) is padded to a multiple of 1024 bytes.
  Rows are stored in acquisition order: for 2D, TD(F1) rows of TD(F2) values.
  Integer data are scaled: true intensity = stored value * 2**NC (acqus NC). Verified by
  rebuilding TopSpin's 1r from the fid: the fitted intensity ratio is 2**NC (log2 -5.99
  for NC = -6) independently of NC_proc.
  A stopped acquisition: TopSpin lowers TD(F1) to the number of rows acquired, while the file
  may keep the size it was allocated, so the rows after TD(F1) are empty (NP-MRD deposits 861,
  4686: rows 236-255 and 186-255 are all zero).
  Non-uniformly sampled data (FnTYPE = 2): the schedule has round(NusTD/2 * NusAMOUNT/100)
  complex points, i.e. twice that many rows; the file holds either all allocated rows or only
  the acquired ones, and TD(F1) counts the rows acquired.

Processed data (1r, 1i, 2rr, 2ri, 2ir, 2ii, ...)
  Type DTYPP, byte order BYTORDP. Integer data are scaled: true intensity =
  stored value * 2**NC_proc (see Bruker's NC_proc definition). 2D data are stored as
  submatrices of XDIM(F1) x XDIM(F2) points, submatrices in row-major order.

A descriptor is a JSON-ready dict; decode_* turn bytes + descriptor into numpy arrays.
"""
import math

import numpy as np

from .vocab import DTYPE_NAME, DTYPE_NUMPY

ROW_ALIGN_BYTES = 1024


def _np_dtype(dtyp, bytord):
    if dtyp not in DTYPE_NUMPY:
        raise ValueError(f'unsupported Bruker data type code {dtyp}')
    return np.dtype(('<' if bytord in (0, None) else '>') + DTYPE_NUMPY[dtyp])


def raw_descriptor(file_size, dtypa, bytorda, td_direct, td_indirect=(), nc=0, allocated_rows=None, grid_rows=None):
    """Describe a fid/ser file. td_indirect: TD of each indirect dimension (F1[, F2...]),
    outermost first (TD(F1) = rows acquired). nc: acqus NC (integer data only).
    allocated_rows / grid_rows: for non-uniformly sampled data, the rows of the sampling schedule
    and of the full grid (NusTD). Returns the descriptor and a list of consistency findings."""
    dt = _np_dtype(dtypa, bytorda)
    findings = []
    row_bytes_data = td_direct * dt.itemsize
    if td_indirect:
        row_bytes = int(math.ceil(row_bytes_data / ROW_ALIGN_BYTES) * ROW_ALIGN_BYTES)
    else:
        row_bytes = row_bytes_data
    acquired_rows = int(np.prod(td_indirect)) if td_indirect else 1
    expected_rows = int(allocated_rows) if (td_indirect and allocated_rows) else acquired_rows
    rows_in_file = file_size // row_bytes if row_bytes else 0
    if td_indirect:
        whole = file_size == rows_in_file * row_bytes
        nus = bool(allocated_rows)
        full_grid = nus and grid_rows and acquired_rows >= grid_rows
        if nus and not full_grid:
            ok = whole and rows_in_file in (acquired_rows, expected_rows)
            what = f'{acquired_rows} acquired or {expected_rows} allocated for the sampling schedule'
        else:
            ok = whole and rows_in_file >= acquired_rows
            what = f'at least the {acquired_rows} acquired'
        findings.append({'check': 'raw file size = rows x padded row size', 'ok': ok,
                         'detail': f'{file_size} bytes; {rows_in_file} rows of {row_bytes} bytes; expected {what} rows'})
        if full_grid:
            findings.append({'check': 'sampling flag agrees with the rows acquired', 'ok': False,
                             'detail': f'FnTYPE says non-uniform sampling, but TD(F1) = {acquired_rows} rows were acquired '
                                       f'= the full grid (NusTD {grid_rows}): the data are uniformly sampled'})
        elif nus:
            findings.append({'check': 'acquisition complete', 'ok': acquired_rows >= expected_rows,
                             'detail': f'TD(F1) = {acquired_rows} rows acquired of {expected_rows} in the sampling schedule'
                                       + ('' if acquired_rows >= expected_rows else
                                          '; the acquisition stopped before the schedule was complete')})
        elif whole and rows_in_file > acquired_rows:
            findings.append({'check': 'acquisition complete', 'ok': False,
                             'detail': f'the file holds {rows_in_file} rows but TD(F1) = {acquired_rows}: the acquisition was '
                                       f'stopped after {acquired_rows} rows (TopSpin lowers TD(F1) on halt) and the remaining '
                                       'rows are empty'})
    else:
        ok = file_size >= row_bytes_data
        findings.append({'check': 'fid file holds TD values', 'ok': ok,
                         'detail': f'{file_size} bytes; TD = {td_direct} values of {dt.itemsize} bytes'
                                   + (f'; {file_size - row_bytes_data} trailing padding bytes' if file_size > row_bytes_data else '')})
    desc = {
        'layout': 'bruker_raw_interleaved',
        'value_type': DTYPE_NAME.get(dtypa, str(dtypa)),
        'byte_order': 'little' if bytorda in (0, None) else 'big',
        'numpy_dtype': dt.str,
        'complex_interleaved': True,
        'values_per_row': td_direct,
        'complex_points_per_row': td_direct // 2,
        'row_bytes_stored': row_bytes,
        'row_padding_bytes': row_bytes - row_bytes_data,
        'rows': rows_in_file if td_indirect else 1,
        'expected_rows': expected_rows,
        'acquired_rows': acquired_rows,
        'shape_complex': ([rows_in_file] if td_indirect else []) + [td_direct // 2],
        'axis_order': 'slowest-to-fastest; last axis = direct dimension (F2) time domain',
    }
    if allocated_rows:
        desc['allocated_rows'] = int(allocated_rows)
    if DTYPE_NAME.get(dtypa) == 'int32':
        nc = nc if isinstance(nc, int) else 0
        desc['intensity_scale'] = {'nc': nc, 'factor': float(2.0 ** nc),
                                   'rule': 'true intensity = stored value * 2**NC (acqus NC)'}
    return desc, findings


def decode_raw(data, desc, apply_scale=True):
    """Complex128 array of shape desc['shape_complex'] (row padding removed). Integer data are
    multiplied by 2**NC unless apply_scale is False."""
    dt = np.dtype(desc['numpy_dtype'])
    f = (desc.get('intensity_scale') or {}).get('factor') if apply_scale else None
    if desc['rows'] == 1 and len(desc['shape_complex']) == 1:
        n = min(desc['values_per_row'], (len(data) // dt.itemsize) // 2 * 2)     # a short fid: what is there
        v = np.frombuffer(data, dtype=dt, count=n).astype(np.float64)
    else:
        per_row = desc['row_bytes_stored'] // dt.itemsize
        v = np.frombuffer(data, dtype=dt, count=desc['rows'] * per_row).reshape(desc['rows'], per_row)
        v = v[:, :desc['values_per_row']].astype(np.float64)
    if f and f != 1.0:
        v = v * f
    return v[..., 0::2] + 1j * v[..., 1::2]


def processed_descriptor(file_size, dtypp, bytordp, nc_proc, si, xdim=None):
    """Describe a processed data file. si / xdim: sizes per dimension, F1 first for 2D
    (i.e. slowest axis first), e.g. si=[SI(F1), SI(F2)]."""
    dt = _np_dtype(dtypp, bytordp)
    si = [int(s) for s in si]
    n = int(np.prod(si))
    findings = [{'check': 'processed file size = product of SI x item size', 'ok': file_size == n * dt.itemsize,
                 'detail': f'{file_size} bytes; SI = {"x".join(map(str, si))}; {dt.itemsize} bytes per value'}]
    desc = {
        'layout': 'bruker_processed' if len(si) == 1 else 'bruker_processed_submatrix',
        'value_type': DTYPE_NAME.get(dtypp, str(dtypp)),
        'byte_order': 'little' if bytordp in (0, None) else 'big',
        'numpy_dtype': dt.str,
        'shape': si,
        'axis_order': 'slowest-to-fastest; last axis = direct dimension (F2)',
        'intensity_scale': {'nc_proc': nc_proc, 'factor': float(2.0 ** nc_proc) if isinstance(nc_proc, int) else None,
                            'rule': 'true intensity = stored value * 2**NC_proc' if DTYPE_NAME.get(dtypp) == 'int32'
                            else 'values stored as floating point; NC_proc recorded but not applied'},
    }
    if len(si) > 1:
        xd = [int(x) if x else s for x, s in zip(xdim or si, si)]
        tiles_ok = all(s % x == 0 for s, x in zip(si, xd))
        desc['submatrix_shape'] = xd
        desc['submatrix_grid'] = [s // x for s, x in zip(si, xd)] if tiles_ok else None
        desc['tiled'] = xd != si
        findings.append({'check': 'SI is a multiple of XDIM in every dimension', 'ok': tiles_ok,
                         'detail': f'SI = {si}, XDIM = {xd}'})
    return desc, findings


def decode_processed(data, desc, apply_scale=True):
    """Float64 array in natural (row-major) order; submatrices reassembled."""
    dt = np.dtype(desc['numpy_dtype'])
    shape = desc['shape']
    if len(data) < int(np.prod(shape)) * dt.itemsize:
        raise ValueError(f'processed file holds {len(data) // dt.itemsize} values, SI gives {int(np.prod(shape))}')
    v = np.frombuffer(data, dtype=dt, count=int(np.prod(shape)))
    if len(shape) > 1 and desc.get('tiled'):
        sub = desc['submatrix_shape']
        grid = desc['submatrix_grid']
        nd = len(shape)
        # (grid0, grid1, ..., sub0, sub1, ...) -> interleave -> (grid0, sub0, grid1, sub1, ...)
        v = v.reshape(*grid, *sub).transpose(*[x for i in range(nd) for x in (i, nd + i)]).reshape(shape)
    else:
        v = v.reshape(shape)
    v = v.astype(np.float64)
    f = desc.get('intensity_scale', {}).get('factor')
    if apply_scale and f and desc['value_type'] == 'int32':
        v = v * f
    return v


def tile(array, submatrix_shape):
    """Inverse of the submatrix reordering (natural order -> Bruker storage order)."""
    shape = array.shape
    nd = len(shape)
    grid = [s // x for s, x in zip(shape, submatrix_shape)]
    a = array.reshape(*[x for g, s in zip(grid, submatrix_shape) for x in (g, s)])
    return a.transpose(*[2 * i for i in range(nd)], *[2 * i + 1 for i in range(nd)]).ravel()


def array_stats(a):
    a = np.asarray(a)
    if np.iscomplexobj(a):
        mag = np.abs(a)
        out = {'points': int(a.size), 'max_abs': float(mag.max()) if a.size else None,
               'real_min': float(a.real.min()), 'real_max': float(a.real.max()),
               'imag_min': float(a.imag.min()), 'imag_max': float(a.imag.max())}
        if a.ndim == 2:
            zero = np.where(~a.any(axis=1))[0]
            out['all_zero_rows'] = int(zero.size)
            if zero.size:
                out['first_all_zero_row'] = int(zero[0])
        return out
    return {'points': int(a.size), 'min': float(a.min()), 'max': float(a.max()),
            'mean': float(a.mean()), 'nonfinite': int(np.count_nonzero(~np.isfinite(a)))}
