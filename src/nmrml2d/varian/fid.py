"""Layout descriptors and decoders for VnmrJ binary data files (fid, datdir/data, datdir/phasefile).

All three share one container format (OpenVnmrJ src/vnmr/data.h):

    file header (32 bytes)  struct datafilehead
        int32 nblocks, ntraces, np, ebytes, tbytes, bbytes; int16 vers_id, status; int32 nbheaders
    then nblocks blocks of bbytes bytes, each
        nbheaders block headers of 28 bytes (struct datablockhead, then struct hypercmplxbhead)
            int16 scale, status, index, mode; int32 ctcount; float32 lpval, rpval, lvl, tlt
        ntraces traces of tbytes = np * ebytes bytes

The file is big-endian (also when written on Linux); the byte order is still detected from the
header so that files converted by other software can be read. A FID trace holds np values,
real and imaginary interleaved, of type int16 (ebytes 2), int32 (S_32) or float32 (S_FLOAT).
Traces are stored in acquisition order: for a 2D experiment with array='phase' the order is
(t1 increment, phase), phase fastest, which is the row order of a Bruker ser file.

A descriptor is a JSON-ready dict; decode_fid turns bytes + descriptor into a numpy array.
"""
import struct

import numpy as np

FILE_HEADER_BYTES = 32
BLOCK_HEADER_BYTES = 28
FILE_HEADER_FIELDS = ('nblocks', 'ntraces', 'np', 'ebytes', 'tbytes', 'bbytes', 'vers_id', 'status', 'nbheaders')
BLOCK_HEADER_FIELDS = ('scale', 'status', 'index', 'mode', 'ctcount', 'lpval', 'rpval', 'lvl', 'tlt')
HYPER_HEADER_FIELDS = ('s_spare1', 'status', 's_spare2', 's_spare3', 'l_spare1', 'lpval1', 'rpval1', 'f_spare1',
                       'f_spare2')

# data.h, verbatim names and comments
FILE_STATUS_BITS = [
    (0x1, 'S_DATA', '0 = no data, 1 = data'),
    (0x2, 'S_SPEC', '0 = fid, 1 = spectrum'),
    (0x4, 'S_32', '0 = 16 bit, 1 = 32 bit'),
    (0x8, 'S_FLOAT', '0 = integer, 1 = floating point'),
    (0x10, 'S_COMPLEX', '0 = real, 1 = complex'),
    (0x20, 'S_HYPERCOMPLEX', '1 = hypercomplex'),
    (0x40, 'S_BC', '1 = baseline corrected'),
    (0x80, 'S_DDR', '0 = not DDR acquisition, 1 = DDR acquisition'),
    (0x100, 'S_SECND', '0 = first ft, 1 = second ft'),
    (0x200, 'S_TRANSF', '0 = regular, 1 = transposed'),
    (0x400, 'S_3D', '1 = 3D data'),
    (0x800, 'S_NP', '1 = np dimension is active'),
    (0x1000, 'S_NF', '1 = nf dimension is active'),
    (0x2000, 'S_NI', '1 = ni dimension is active'),
    (0x4000, 'S_NI2', '1 = ni2 dimension is active'),
]
BLOCK_STATUS_BITS = FILE_STATUS_BITS[:7] + [
    (0x80, 'MORE_BLOCKS', '0 = absent, 1 = present'),
    (0x100, 'NP_CMPLX', '1 = complex, 0 = real'),
    (0x200, 'NF_CMPLX', '1 = complex, 0 = real'),
    (0x400, 'NI_CMPLX', '1 = complex, 0 = real'),
    (0x800, 'NI2_CMPLX', '1 = complex, 0 = real'),
]
BLOCK_MODE_BITS = [
    (0x1, 'NP_PHMODE'), (0x2, 'NP_AVMODE'), (0x4, 'NP_PWRMODE'), (0x8, 'NP_PAMODE'),
    (0x10, 'NF_PHMODE'), (0x20, 'NF_AVMODE'), (0x40, 'NF_PWRMODE'), (0x80, 'NF_PAMODE'),
    (0x100, 'NI_PHMODE'), (0x200, 'NI_AVMODE'), (0x400, 'NI_PWRMODE'),
    (0x800, 'NI2_PHMODE'), (0x1000, 'NI2_AVMODE'), (0x2000, 'NI2_PWRMODE'),
    (0x4000, 'NI_PAMODE'), (0x8000, 'NI2_PAMODE'),
]
# vers_id: bits 0-5 software version, bits 6-10 file type, bits 11-14 vendor (data.h)
FILE_TYPES = {0x0: None, 0x40: 'FID_FILE', 0x80: 'DATA_FILE', 0xc0: 'PHAS_FILE', 0x100: 'DATA3D_FILE'}
VENDOR_IDS = {0x0: 'S_VAR (Varian)', 0x800: 'S_QONE', 0x1000: 'S_MAKEFID', 0x2000: 'S_JEOL', 0x4000: 'S_BRU',
              0x1800: 'S_MAG (Magritek)', 0x2800: 'S_OX (Oxford)'}


def _bits(code, table):
    return {name: bool(code & bit) for bit, name, *_ in table}


def _unknown_bits(code, table):
    known = 0
    for bit, *_ in table:
        known |= bit
    return (code & 0xFFFF) & ~known


def _header_ok(h):
    nblocks, ntraces, np_, ebytes, tbytes, bbytes, _, _, nbheaders = h
    return (nblocks >= 0 and ntraces >= 1 and np_ >= 0 and ebytes in (2, 4, 8) and 0 <= nbheaders < 1000
            and tbytes == np_ * ebytes and bbytes == ntraces * tbytes + nbheaders * BLOCK_HEADER_BYTES)


def read_file_header(data):
    """(fields dict, byte order 'big'|'little', detection note). Raises ValueError for < 32 bytes."""
    if len(data) < FILE_HEADER_BYTES:
        raise ValueError(f'file of {len(data)} bytes is shorter than the 32-byte VnmrJ file header')
    big = struct.unpack('>6i2hi', data[:FILE_HEADER_BYTES])
    little = struct.unpack('<6i2hi', data[:FILE_HEADER_BYTES])
    if _header_ok(big):
        h, order, note = big, 'big', 'header fields consistent when read big-endian (VnmrJ standard)'
    elif _header_ok(little):
        h, order, note = little, 'little', 'header fields consistent only when read little-endian'
    else:
        h, order, note = big, 'big', 'header fields inconsistent in both byte orders; big-endian assumed'
    return dict(zip(FILE_HEADER_FIELDS, h)), order, note


def describe_header(fields):
    """Decoded status and vers_id bits of a file header (JSON-ready)."""
    st, vers = fields['status'] & 0xFFFF, fields['vers_id'] & 0xFFFF
    out = {'status_bits': _bits(st, FILE_STATUS_BITS),
           'vers_id_fields': {'software_version': vers & 0x3F,
                              'file_type_code': vers & 0x7C0, 'file_type': FILE_TYPES.get(vers & 0x7C0, 'unknown'),
                              'vendor_code': vers & 0x7800, 'vendor': VENDOR_IDS.get(vers & 0x7800, 'unknown')}}
    unk = _unknown_bits(st, FILE_STATUS_BITS)
    if unk:
        out['unknown_status_bits'] = unk
    return out


def _value_type(fields):
    st, eb = fields['status'], fields['ebytes']
    if eb == 2:
        return 'int16', 'i2'
    if eb == 4:
        return ('float32', 'f4') if st & 0x8 else ('int32', 'i4')
    if eb == 8:
        return 'float64', 'f8'
    raise ValueError(f'unsupported element size {eb} bytes')


def fid_descriptor(file_size, header_bytes, kind='fid'):
    """Describe a VnmrJ data file from its size and first 32 bytes.

    kind: 'fid' (complex interleaved time-domain traces) or 'spectrum' (datdir/data, phasefile).
    Returns (descriptor, findings); findings are integrity checks {'check', 'ok', 'detail'}."""
    fields, order, note = read_file_header(header_bytes)
    findings = []
    vtype, code = _value_type(fields)
    dt = np.dtype(('>' if order == 'big' else '<') + code)
    nb, ntr, np_ = fields['nblocks'], fields['ntraces'], fields['np']
    nbh, bb, tb, eb = fields['nbheaders'], fields['bbytes'], fields['tbytes'], fields['ebytes']
    expected = FILE_HEADER_BYTES + nb * bb
    findings.append({'check': 'file size = 32 + nblocks x bbytes', 'ok': file_size == expected,
                     'detail': f'{file_size} bytes; header: {nb} blocks of {bb} bytes '
                               f'({nbh} block header(s) of 28 bytes + {ntr} trace(s) of {tb} bytes); expected {expected}'
                               + (f'; {file_size - expected} bytes more than expected' if file_size > expected else '')
                               + (f'; {expected - file_size} bytes missing' if file_size < expected else '')})
    consistent = tb == np_ * eb and bb == ntr * tb + nbh * BLOCK_HEADER_BYTES
    findings.append({'check': 'file header is self-consistent (tbytes = np x ebytes, bbytes = ntraces x tbytes + '
                              'nbheaders x 28)', 'ok': consistent,
                     'detail': f'np {np_}, ebytes {eb}, tbytes {tb}, ntraces {ntr}, nbheaders {nbh}, bbytes {bb}'})
    st = fields['status']
    s32, sfloat = bool(st & 0x4), bool(st & 0x8)
    type_ok = (eb == 2 and not s32 and not sfloat) or (eb == 4 and (s32 or sfloat))
    findings.append({'check': 'element size agrees with the S_32 / S_FLOAT status bits', 'ok': type_ok,
                     'detail': f'ebytes {eb}; S_32 {int(s32)}, S_FLOAT {int(sfloat)}; data read as {vtype}'})
    if kind == 'fid' and np_ % 2:
        findings.append({'check': 'np is even (real/imaginary pairs)', 'ok': False, 'detail': f'np = {np_}'})
    rows = nb * ntr
    available = max(0, (file_size - FILE_HEADER_BYTES) // bb) if bb else 0
    desc = {
        'layout': 'vnmrj_blocked',
        'kind': kind,
        'byte_order': order,
        'byte_order_detection': note,
        'file_header': fields,
        **describe_header(fields),
        'value_type': vtype,
        'numpy_dtype': dt.str,
        'complex_interleaved': kind == 'fid',
        'values_per_trace': np_,
        'blocks': nb,
        'traces_per_block': ntr,
        'block_headers_per_block': nbh,
        'block_header_bytes': BLOCK_HEADER_BYTES,
        'block_bytes': bb,
        'trace_bytes': tb,
        'data_offset': FILE_HEADER_BYTES,
        'rows': rows,
        'complete_blocks_in_file': min(available, nb),
        'expected_file_size': expected,
        'axis_order': 'slowest-to-fastest; last axis = direct dimension; rows (traces) in acquisition order',
    }
    if kind == 'fid':
        desc['complex_points_per_trace'] = np_ // 2
        desc['shape_complex'] = [np_ // 2] if rows == 1 else [rows, np_ // 2]
    else:
        desc['shape'] = [np_] if rows == 1 else [rows, np_]
    return desc, findings


def _block_matrix(data, desc, partial=False):
    """uint8 array (blocks, bbytes) of the complete blocks, and the number of blocks present."""
    nb, bb = desc['blocks'], desc['block_bytes']
    off = desc['data_offset']
    avail = max(0, (len(data) - off) // bb) if bb else 0
    if avail < nb and not partial:
        raise ValueError(f'file holds {avail} complete blocks, header says {nb} (pass partial=True to read them)')
    n = min(avail, nb)
    raw = np.frombuffer(data, dtype=np.uint8, count=n * bb, offset=off).reshape(n, bb)
    return raw, n


def block_headers(data, desc, partial=False):
    """List (one per block) of dicts with the first block header fields, plus the hypercomplex
    header fields under 'hyper' when nbheaders >= 2."""
    raw, n = _block_matrix(data, desc, partial)
    e = '>' if desc['byte_order'] == 'big' else '<'
    bh = np.dtype([(f, e + t) for f, t in zip(BLOCK_HEADER_FIELDS, ('i2', 'i2', 'i2', 'i2', 'i4', 'f4', 'f4', 'f4', 'f4'))])
    out = []
    if desc['block_headers_per_block'] < 1:
        return out
    heads = raw[:, :BLOCK_HEADER_BYTES].copy().view(bh).ravel()
    hyper = None
    if desc['block_headers_per_block'] >= 2:
        hh = np.dtype([(f, e + t) for f, t in zip(HYPER_HEADER_FIELDS, ('i2', 'i2', 'i2', 'i2', 'i4', 'f4', 'f4', 'f4', 'f4'))])
        hyper = raw[:, BLOCK_HEADER_BYTES:2 * BLOCK_HEADER_BYTES].copy().view(hh).ravel()
    for k in range(n):
        d = {f: heads[f][k].item() for f in BLOCK_HEADER_FIELDS}
        if hyper is not None:
            d['hyper'] = {f: hyper[f][k].item() for f in HYPER_HEADER_FIELDS}
        out.append(d)
    return out


def summarize_block_headers(heads, nt=None):
    """Compact JSON summary of the block headers (the full headers stay in the stored file)."""
    if not heads:
        return {'count': 0}
    n = len(heads)
    out = {'count': n}
    for f in BLOCK_HEADER_FIELDS:
        vals = [h[f] for h in heads]
        distinct = sorted(set(vals))
        out[f] = {'all': vals[0]} if len(distinct) == 1 else {'distinct': distinct[:8], 'distinct_count': len(distinct)}
    no_data = [k for k, h in enumerate(heads) if not h['status'] & 0x1]
    with_data = [k for k, h in enumerate(heads) if h['status'] & 0x1]
    # blocks never written (S_DATA = 0) have index 0; check the others
    out['index_sequential'] = all(heads[k]['index'] == k + 1 for k in with_data)
    out['blocks_without_data'] = {'count': len(no_data), 'first': no_data[0] if no_data else None}
    cts = [h['ctcount'] for h in heads]
    if len(set(cts)) > 1:
        out['ctcount_per_block'] = cts
    if nt is not None:
        short = [k for k, c in enumerate(cts) if c != nt]
        out['blocks_with_ctcount_not_nt'] = {'nt': nt, 'count': len(short), 'first': short[0] if short else None}
    out['status_bits'] = _bits(heads[0]['status'], BLOCK_STATUS_BITS)
    out['mode_bits_set'] = [name for bit, name in BLOCK_MODE_BITS if heads[0]['mode'] & bit]
    if 'hyper' in heads[0]:
        out['hypercomplex_status'] = sorted({h['hyper']['status'] for h in heads})
    return out


def decode_traces(data, desc, partial=False):
    """Float64 array (rows, values_per_trace) of the stored values, block headers removed."""
    raw, n = _block_matrix(data, desc, partial)
    dt = np.dtype(desc['numpy_dtype'])
    skip = desc['block_headers_per_block'] * desc['block_header_bytes']
    ntr, npv = desc['traces_per_block'], desc['values_per_trace']
    body = np.ascontiguousarray(raw[:, skip:skip + ntr * npv * dt.itemsize])
    v = body.view(dt).reshape(n * ntr, npv).astype(np.float64)
    if partial and n < desc['blocks']:
        v = np.vstack([v, np.zeros(((desc['blocks'] - n) * ntr, npv))])
    return v


def decode_fid(data, desc, partial=False):
    """Complex128 array [blocks*traces, np/2] in acquisition order (real, imaginary interleaved
    in the file). With partial=True, missing blocks of a truncated file are returned as zeros."""
    v = decode_traces(data, desc, partial)
    return v[:, 0::2] + 1j * v[:, 1::2]


def array_stats(a):
    """Statistics of a decoded array; for complex 2D arrays, counts all-zero rows (traces)."""
    a = np.asarray(a)
    if a.size == 0:
        return {'points': 0}
    if np.iscomplexobj(a):
        out = {'points': int(a.size), 'max_abs': float(np.abs(a).max()),
               'real_min': float(a.real.min()), 'real_max': float(a.real.max()),
               'imag_min': float(a.imag.min()), 'imag_max': float(a.imag.max()),
               'nonfinite': int(np.count_nonzero(~np.isfinite(a)))}
        if a.ndim == 2:
            zero = np.where(~a.any(axis=1))[0]
            out['all_zero_rows'] = int(zero.size)
            if zero.size:
                out['first_all_zero_row'] = int(zero[0])
                out['all_zero_row_ranges'] = _ranges(zero.tolist())
        return out
    return {'points': int(a.size), 'min': float(a.min()), 'max': float(a.max()), 'mean': float(a.mean()),
            'nonfinite': int(np.count_nonzero(~np.isfinite(a)))}


def _ranges(idx):
    """[0,1,2,5,6] -> [[0,2],[5,6]]"""
    out = []
    for i in idx:
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out[:50]


def encode_fid(array, header=None, value_type='float32', byte_order='big', block_header=None, nbheaders=1):
    """Build VnmrJ fid bytes from a complex array [rows, points] (one trace per block).

    Used by the tests to synthesise files (e.g. with all-zero traces); header overrides individual
    file-header fields; block_header(k) may return a dict of block header fields for block k."""
    a = np.atleast_2d(np.asarray(array))
    rows, pts = a.shape
    code = {'int16': 'i2', 'int32': 'i4', 'float32': 'f4'}[value_type]
    e = '>' if byte_order == 'big' else '<'
    dt = np.dtype(e + code)
    inter = np.empty((rows, 2 * pts), dtype=np.float64)
    inter[:, 0::2], inter[:, 1::2] = a.real, a.imag
    status = {'int16': 0x1, 'int32': 0x5, 'float32': 0x9}[value_type]
    np_ = 2 * pts
    tb = np_ * dt.itemsize
    h = {'nblocks': rows, 'ntraces': 1, 'np': np_, 'ebytes': dt.itemsize, 'tbytes': tb,
         'bbytes': tb + nbheaders * BLOCK_HEADER_BYTES, 'vers_id': 0, 'status': status, 'nbheaders': nbheaders}
    h.update(header or {})
    out = [struct.pack(e + '6i2hi', *[h[f] for f in FILE_HEADER_FIELDS])]
    for k in range(rows):
        bh = {'scale': 0, 'status': status, 'index': k + 1, 'mode': 0, 'ctcount': 1, 'lpval': 0.0, 'rpval': 0.0,
              'lvl': 0.0, 'tlt': 0.0}
        bh.update((block_header or (lambda _k: {}))(k))
        out.append(struct.pack(e + '4hi4f', *[bh[f] for f in BLOCK_HEADER_FIELDS]))
        for _ in range(nbheaders - 1):
            out.append(b'\x00' * BLOCK_HEADER_BYTES)
        out.append(inter[k].astype(dt).tobytes())
    return b''.join(out)
