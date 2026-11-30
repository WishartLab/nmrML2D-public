"""JCAMP-DX numeric data forms: AFFN, PAC, SQZ, DIF and DUP (ASDF).

References
  McDonald & Wilks, Appl. Spectrosc. 42 (1988) 151 (JCAMP-DX 4.24, the compression forms);
  Lampen et al., Appl. Spectrosc. 53 (1999) 72A (JCAMP-DX 5.01);
  Davies & Lampen, Appl. Spectrosc. 47 (1993) 1093 (JCAMP-DX for NMR);
  Davies et al., Pure Appl. Chem. 73 (2001) 1749 (JCAMP-DX for multidimensional NMR, 6.00).

Forms
  AFFN  ASCII free-format numeric: 12 -3.5 1.2E+03, separated by blanks or commas
  PAC   packed: the sign (+ or -) is the separator: 12+34-5
  SQZ   squeezed: the first digit and its sign become one character
        @=0, A..I = 1..9, a..i = -1..-9           (A12 = 112, d8 = -48)
  DIF   difference from the previous ordinate, same digit rule with
        %=0, J..R = 1..9, j..r = -1..-9           (J5 = +15)
  DUP   the previous token is used n times in total: S..Z = 1..8, s = 9  (T = twice, S0 = 10 times)

The Y check (DIF form): when a line ends with an ordinate in DIF form, the next line starts with
that same ordinate as an absolute (SQZ) value. The decoder verifies and drops it; a mismatch is a
data-integrity finding. The abscissa written at the start of each line belongs to the first ordinate
on that line, the check value included (measured on JEOL exports: 12 ordinates on the first line,
the second line's abscissa is 11 points further).
"""
import math
import re

import numpy as np

SQZ_DIGITS = {'@': 0, 'A': 1, 'B': 2, 'C': 3, 'D': 4, 'E': 5, 'F': 6, 'G': 7, 'H': 8, 'I': 9,
              'a': -1, 'b': -2, 'c': -3, 'd': -4, 'e': -5, 'f': -6, 'g': -7, 'h': -8, 'i': -9}
DIF_DIGITS = {'%': 0, 'J': 1, 'K': 2, 'L': 3, 'M': 4, 'N': 5, 'O': 6, 'P': 7, 'Q': 8, 'R': 9,
              'j': -1, 'k': -2, 'l': -3, 'm': -4, 'n': -5, 'o': -6, 'p': -7, 'q': -8, 'r': -9}
DUP_DIGITS = {'S': 1, 'T': 2, 'U': 3, 'V': 4, 'W': 5, 'X': 6, 'Y': 7, 'Z': 8, 's': 9}

_DIGITS = r'(\d*(?:\.\d*)?)'
ASDF_TOKEN = re.compile(r'([@A-Ia-i])' + _DIGITS + r'|([%J-Rj-r])' + _DIGITS + r'|([S-Zs])(\d*)'
                        r'|([+-]?(?:\d+(?:\.\d*)?|\.\d+))|(\?)|(\S)')
AFFN_TOKEN = re.compile(r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)|(\?)|(\S)')
ASDF_CHARS = re.compile(r'[@A-DF-Za-df-z%]')       # any ASDF pseudo-digit except E/e (exponent)
EXPONENT = re.compile(r'\d[Ee][+-]?\d')
PAC_SIGN = re.compile(r'[\d.][+-]\d')
SEPARATORS = {',', ';'}

ABS, DIF = 1, 2


def strip_inline_comment(line):
    """Data line without a trailing '$$ comment' (JEOL writes '$$ checkpoint')."""
    i = line.find('$$')
    return (line, None) if i < 0 else (line[:i], line[i + 2:].strip())


def _compose(lead, digits):
    """Value of a pseudo-digit (its signed lead digit) followed by more digits."""
    text = str(abs(lead)) + digits
    v = float(text) if '.' in text else int(text)
    return -v if lead < 0 else v


def _number(text):
    if '.' in text or 'e' in text or 'E' in text:
        return float(text)
    return int(text)


def detect_form(text):
    """'ASDF' or 'AFFN' for a block of data lines (comments already removed)."""
    if ASDF_CHARS.search(text):
        return 'ASDF'
    if EXPONENT.search(text):
        return 'AFFN'
    return 'ASDF'          # plain numbers decode identically either way


def decode_line(line, form='ASDF', want_x=True):
    """Decode one data line.

    Returns (x, ys, kinds, info): x is the first token (the abscissa) when want_x, ys the ordinates
    as exact ints (floats when a decimal point or exponent is present), kinds[i] = ABS or DIF tells
    how ys[i] was produced (DUP copies take the kind of the token they repeat), info counts forms and
    lists unexpected characters. DIF values are relative to the previous value ON THIS LINE; a DIF
    first value is returned relative to 0 and flagged in info['leading_dif'] (the caller resolves it).
    """
    ys, kinds = [], []
    counts = {'AFFN': 0, 'SQZ': 0, 'DIF': 0, 'DUP': 0, 'missing': 0}
    bad = []
    x = None
    cur = 0
    last_kind = None
    last_delta = 0
    leading_dif = False
    first = want_x
    if form == 'AFFN':
        for num, miss, other in AFFN_TOKEN.findall(line):
            if num:
                v = _number(num)
                if first:
                    x, first = v, False
                    continue
                ys.append(v)
                kinds.append(ABS)
                counts['AFFN'] += 1
            elif miss:
                if first:
                    first = False
                    continue
                ys.append(math.nan)
                kinds.append(ABS)
                counts['missing'] += 1
            elif other not in SEPARATORS:
                bad.append(other)
        return x, ys, kinds, {'counts': counts, 'bad_characters': bad, 'leading_dif': False}

    for sq, sqd, df, dfd, dp, dpd, num, miss, other in ASDF_TOKEN.findall(line):
        if df:
            d = _compose(DIF_DIGITS[df], dfd)
            if first:          # a DIF abscissa makes no sense; keep the line decodable
                bad.append(df + dfd)
                first = False
                continue
            if last_kind is None:
                leading_dif = True
            cur = cur + d
            ys.append(cur)
            kinds.append(DIF)
            last_kind, last_delta = DIF, d
            counts['DIF'] += 1
        elif sq:
            v = _compose(SQZ_DIGITS[sq], sqd)
            if first:
                x, first = v, False
                continue
            cur = v
            ys.append(cur)
            kinds.append(ABS)
            last_kind = ABS
            counts['SQZ'] += 1
        elif dp:
            n = _compose(DUP_DIGITS[dp], dpd)
            if last_kind is None or not isinstance(n, int) or n < 1:
                bad.append(dp + dpd)
                continue
            counts['DUP'] += 1
            for _ in range(n - 1):
                if last_kind == DIF:
                    cur = cur + last_delta
                ys.append(cur)
                kinds.append(last_kind)
        elif num:
            v = _number(num)
            if first:
                x, first = v, False
                continue
            cur = v
            ys.append(cur)
            kinds.append(ABS)
            last_kind = ABS
            counts['AFFN'] += 1
        elif miss:
            if first:
                first = False
                continue
            cur = math.nan
            ys.append(cur)
            kinds.append(ABS)
            last_kind = ABS
            counts['missing'] += 1
        elif other not in SEPARATORS:
            bad.append(other)
    return x, ys, kinds, {'counts': counts, 'bad_characters': bad, 'leading_dif': leading_dif}


def _same(a, b):
    if isinstance(a, float) and math.isnan(a):
        return isinstance(b, float) and math.isnan(b)
    return a == b


def decode_xpp(lines, form=None, y_check=None, expected=None):
    """Decode an (X++(Y..Y)) table.

    lines:    list of (line_number, text) data lines ($$ comments may still be present).
    form:     'ASDF', 'AFFN' or None (detect from the text).
    y_check:  True  - standard reading only: a line ending with a DIF ordinate (also when a DUP
                      repeats it) is followed by its Y check value, which is verified and dropped;
              False - no value is ever dropped (writers that do not use the Y check);
              None  - automatic (default): start from the standard reading; when checks fail, try
                      the readings real writers produce (no check after a line ending in DUP; a
                      check value missing on single lines; no checks at all) and keep the one that
                      gives the declared number of points (`expected`).
    expected: the declared number of points, if known.

    Writer defects are repaired only on evidence and always reported in info:
      - 32-bit overflow of DIF sums: a check value that equals the decoded value modulo 2**32
        (or chained values outside the int32 range while every absolute value is inside it)
        -> values are wrapped into the int32 range;
      - missing check values -> the value is kept as a new point.

    Returns (values, info). values: exact ordinates (ints, or floats when written with a decimal
    point), unscaled. info: points, lines, form, counts per form, y_check (reading used, checks,
    passed, passed modulo 2**32, kept as new points, failed), int32_wrap, line_abscissas
    [(line_number, x, index of the line's first ordinate)], bad characters, leading-DIF lines.
    """
    clean, comments = [], []
    for n, text in lines:
        body, com = strip_inline_comment(text)
        if com is not None:
            comments.append(com)
        if body.strip():
            clean.append((n, body))
    sample = '\n'.join(t for _, t in clean[:200])
    if form is None:
        form = detect_form(sample)
    decoded = []
    for n, t in clean:
        x, ys, kinds, li = decode_line(t, form)
        end = None
        if kinds:
            if kinds[-1] == DIF:
                end = 'DUPDIF' if _ends_with_dup(t) else 'DIF'
            else:
                end = 'ABS'
        decoded.append((n, x, ys, kinds, li, end))

    STANDARD = ('DIF', 'DUPDIF')
    if y_check is False:
        candidates = [('none', (), False)]
    elif y_check is True:
        candidates = [('standard', STANDARD, False)]
    else:
        candidates = [('standard', STANDARD, False), ('no_check_after_dup', ('DIF',), False),
                      ('standard', STANDARD, True), ('no_check_after_dup', ('DIF',), True),
                      ('none', (), False)]
    results = []
    chosen = None
    for name, after, keep in candidates:
        values, checks, line_x = _assemble(decoded, after, keep)
        failed = [c for c in checks if c['status'] == 'failed']
        results.append((name, after, keep, values, checks, line_x, failed))
        if expected is None:
            if not failed:
                chosen = results[-1]
                break
            continue
        if len(values) == expected and (not failed or keep or name == 'none'):
            chosen = results[-1]
            break
    basis = None
    if chosen is None:
        if expected is not None:
            basis = f'no reading gives the declared {expected} points'
        # no reading is consistent: standard reading, unless the checks fail on most lines (no Y check used)
        std = results[0]
        alt = next((r for r in results if r[0] == 'no_check_after_dup' and not r[2]), None)
        n_checks = len(std[4])
        if n_checks and len(std[6]) > 0.5 * n_checks and y_check is None:
            chosen = next(r for r in results if r[0] == 'none')
        elif alt is not None and len(alt[6]) < len(std[6]):
            chosen = alt
        else:
            chosen = std
    elif expected is not None:
        basis = f'declared point count {expected}'
    name, after, keep, values, checks, line_x, failed = chosen

    wrap = _int32_wrap(values, decoded, checks)
    yc = {'reading': {'standard': 'Y check after every line ending in DIF form (including a DUP of a DIF)',
                      'no_check_after_dup': 'Y check after lines ending in a DIF; none after lines ending in a DUP',
                      'none': 'no Y check (no value dropped)'}[name],
          'reading_key': name, 'checked': len(checks),
          'passed': sum(1 for c in checks if c['status'] == 'ok'),
          'passed_modulo_2_32': sum(1 for c in checks if c['status'] == 'mod32'),
          'kept_as_new_point': sum(1 for c in checks if c['status'] == 'failed' and c.get('kept')),
          'failed': sum(1 for c in checks if c['status'] == 'failed' and not c.get('kept')),
          'details': [c for c in checks if c['status'] != 'ok'][:10]}
    if name == 'no_check_after_dup':
        yc['lines_ending_in_dup_without_check'] = sum(1 for d in decoded if d[5] == 'DUPDIF')
    if basis:
        yc['decision_basis'] = basis
    info = {'points': len(values), 'lines': len(decoded), 'counts': _sum_counts(decoded), 'y_check': yc,
            'int32_wrap': wrap, 'line_abscissas': line_x,
            'bad_characters': [{'line': d[0], 'characters': ''.join(d[4]['bad_characters'])[:40]}
                               for d in decoded if d[4]['bad_characters']][:20],
            'leading_dif_line_count': sum(1 for d in decoded if d[4]['leading_dif']),
            'form': form, 'pac': bool(PAC_SIGN.search(sample)),
            'comment_texts': sorted(set(comments))[:10], 'comment_count': len(comments)}
    return values, info


def _ends_with_dup(text):
    t = text.rstrip()
    m = re.search(r'([S-Zs])\d*$', t)
    return m is not None


def _sum_counts(decoded):
    counts = {'AFFN': 0, 'SQZ': 0, 'DIF': 0, 'DUP': 0, 'missing': 0}
    for d in decoded:
        for k, v in d[4]['counts'].items():
            counts[k] += v
    return counts


def _assemble(decoded, check_after, keep_failed):
    """Join decoded lines. check_after: line-end types followed by a Y check value.
    keep_failed: a check value that does not match is kept as a new point instead of dropped."""
    values, checks, line_x = [], [], []
    prev_end = None
    for n, x, ys, kinds, li, end in decoded:
        if li['leading_dif']:
            # DIF values at the start of a line continue from the previous line's last value
            base = values[-1] if values else 0
            ys = list(ys)
            j = 0
            while j < len(ys) and kinds[j] == DIF:
                ys[j] = ys[j] + base
                j += 1
        start = len(values)
        if prev_end in check_after and ys and values and kinds[0] == ABS:
            cv, dv = ys[0], values[-1]
            if _same(cv, dv):
                status = 'ok'
            elif isinstance(cv, int) and isinstance(dv, int) and (cv - dv) % 4294967296 == 0:
                status = 'mod32'
            else:
                status = 'failed'
            c = {'line': n, 'status': status, 'check_value': _json_num(cv), 'decoded_value': _json_num(dv),
                 'point_index': len(values) - 1, 'previous_line_end': prev_end}
            if status == 'failed' and keep_failed:
                c['kept'] = True
                c['point_index'] = len(values)
            else:
                start = len(values) - 1
                ys = ys[1:]
            checks.append(c)
        line_x.append((n, x, start))
        values.extend(ys)
        if end is not None:
            prev_end = end
    return values, checks, line_x


INT32 = 2147483648


def _json_num(v):
    return None if isinstance(v, float) and not math.isfinite(v) else v


def _int32_wrap(values, decoded, checks):
    """Wrap DIF-chained values into the int32 range when the writer evidently overflowed."""
    mod32 = [c for c in checks if c['status'] == 'mod32']
    outside = [i for i, v in enumerate(values) if isinstance(v, int) and not -INT32 <= v < INT32]
    if not outside:
        return {'applied': False} if not mod32 else {'applied': False, 'note': 'checks matched modulo 2**32 only'}
    abs_inside = True
    for d in decoded:
        for v, k in zip(d[2], d[3]):
            if k == ABS and isinstance(v, int) and not -INT32 <= v < INT32:
                abs_inside = False
                break
        if not abs_inside:
            break
    if not (mod32 or abs_inside):
        return {'applied': False, 'values_outside_int32': len(outside),
                'note': 'values outside the int32 range, but absolute values are too: not a 32-bit writer'}
    for i in outside:
        values[i] = (values[i] + INT32) % 4294967296 - INT32
    return {'applied': True, 'values_changed': len(outside), 'first_index': outside[0],
            'evidence': (f'{len(mod32)} Y check(s) equal the DIF chain only modulo 2**32' if mod32 else
                         'every absolutely written value fits in 32 bits, DIF-chained values do not'),
            'interpretation': 'the writer summed differences in 32-bit integers, which overflowed; values were '
                              'wrapped back into the int32 range'}


def check_abscissas(line_x, first, step, x_factor):
    """Compare the abscissa at the start of each line with first + index * step.

    Returns {'max_deviation_points', 'tolerance_points', 'ok', 'lines_checked', 'worst_line'}.
    The abscissas are rounded by the writer to whole units of x_factor, so the tolerance is
    0.5 * |x_factor / step| points (plus half a point of slack)."""
    if not step or first is None:
        return None
    worst, worst_line, k = 0.0, None, 0
    for n, x, idx in line_x:
        if x is None or isinstance(x, float) and math.isnan(x):
            continue
        dev = (x * x_factor - (first + idx * step)) / step
        k += 1
        if abs(dev) > abs(worst):
            worst, worst_line = dev, n
    tol = 0.5 * abs(x_factor / step) + 0.5
    return {'lines_checked': k, 'max_deviation_points': round(worst, 4), 'tolerance_points': round(tol, 4),
            'ok': abs(worst) <= tol + 1e-9, 'worst_line': worst_line}


def to_array(values, factor=1.0):
    """Ordinates (exact ints/floats) -> float64 array times factor."""
    arr = np.asarray(values, dtype=np.float64)
    if factor not in (None, 1, 1.0):
        arr = arr * float(factor)
    return arr


TUPLE_SPLIT = re.compile(r'[;\s]+')


def decode_tuples(lines):
    """Decode an AFFN tuple table such as (XY..XY), (XYW..XYW) or (XYM..XYM).

    Tuples are separated by blanks or semicolons, values inside a tuple by commas. Returns
    (rows, info) with rows as lists of floats (None for '?' or empty fields)."""
    rows, bad = [], []
    for n, text in lines:
        body, _ = strip_inline_comment(text)
        body = re.sub(r'\s*,\s*', ',', body.strip())        # '1.0, 2.0' is one tuple
        for group in TUPLE_SPLIT.split(body):
            if not group:
                continue
            row = []
            for f in group.split(','):
                f = f.strip()
                if f in ('', '?'):
                    row.append(None)
                    continue
                try:
                    row.append(float(f))
                except ValueError:
                    row.append(None)
                    bad.append({'line': n, 'text': f[:40]})
            rows.append(row)
    return rows, {'tuples': len(rows), 'bad_fields': bad[:20]}


# ---------------------------------------------------------------------------
# Encoder (used by the tests to build synthetic data with known answers)
# ---------------------------------------------------------------------------

_SQZ_POS = '@ABCDEFGHI'
_SQZ_NEG = '@abcdefghi'
_DIF_POS = '%JKLMNOPQR'
_DIF_NEG = '%jklmnopqr'
_DUP = 'STUVWXYZs'


def _pseudo(v, pos, neg):
    s = str(abs(int(v)))
    return (pos if v >= 0 else neg)[int(s[0])] + s[1:]


def _dup(n):
    s = str(n)
    return _DUP[int(s[0]) - 1] + s[1:]


def encode_xpp(values, x_values, per_line=10, mode='DIFDUP'):
    """Encode integer ordinates as (X++(Y..Y)) lines. mode: 'AFFN', 'PAC', 'SQZ', 'DIF', 'DIFDUP'.
    DIF modes follow the Y-check rule (each line after a DIF line repeats its last value in SQZ)
    and end with a check-only line when the last line ends in DIF form."""
    out = []
    n = len(values)
    i = 0
    while i < n:
        chunk = values[i:i + per_line]
        x = x_values[i]
        if mode == 'AFFN':
            out.append(f'{x} ' + ' '.join(str(v) for v in chunk))
        elif mode == 'PAC':
            out.append(f'{x}' + ''.join(('+' if v >= 0 else '-') + str(abs(v)) for v in chunk))
        elif mode == 'SQZ':
            out.append(f'{x}' + ''.join(_pseudo(v, _SQZ_POS, _SQZ_NEG) for v in chunk))
        else:
            toks = [_pseudo(chunk[0], _SQZ_POS, _SQZ_NEG)]
            diffs = [chunk[k] - chunk[k - 1] for k in range(1, len(chunk))]
            k = 0
            while k < len(diffs):
                d = diffs[k]
                run = 1
                if mode == 'DIFDUP':
                    while k + run < len(diffs) and diffs[k + run] == d:
                        run += 1
                toks.append(_pseudo(d, _DIF_POS, _DIF_NEG))
                if run > 1:
                    toks.append(_dup(run))
                k += run
            out.append(f'{x}' + ''.join(toks))
            # next line repeats the last value of this one (Y check) when this line ended in DIF
            if len(chunk) > 1:
                i += len(chunk) - 1
                if i == n - 1:
                    out.append(f'{x_values[i]}' + _pseudo(values[i], _SQZ_POS, _SQZ_NEG))
                    break
                continue
        i += len(chunk)
    return out
