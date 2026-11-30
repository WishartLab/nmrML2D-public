"""VnmrJ / OpenVnmrJ parameter file (procpar) parser.

Format, as written by OpenVnmrJ src/vnmr/pvars.c (storeOnDisk) and read by nmrglue:

    <name> <subtype> <basictype> <maxvalue> <minvalue> <stepsize> <Ggroup> <Dgroup> <protection> <active> <intptr>
    <count> <value 1> [<value 2> ...]
    <enumeration count> [<enumeration value> ...]

* name line: printf "%s %hd %hd %.12g %.12g %.12g %hd %hd %d %hd %x"; intptr is a dummy written
  as hexadecimal 100, i.e. always "64".
* basictype: 0 undefined, 1 real, 2 string (variables.h T_UNDEF, T_REAL, T_STRING).
* subtype: 0 undefined, 1 real, 2 string, 3 delay, 4 flag, 5 frequency, 6 pulse, 7 integer
  (variables.h ST_*).
* real values: all on the value line, each printed with "%1.12g ".
* string values: one per line, in double quotes; an embedded double quote is written as \\" and an
  embedded newline is written as is, so one string can span several lines.
* enumeration line: count, then the allowed values (quoted for strings) on one line.

The parser keeps every parameter in file order with all of its attributes, values and allowed
values, and the line numbers where it was found, so that the file can be audited or scrubbed
line by line. The original bytes are stored separately by the reader; nothing here needs to
round-trip the text.
"""
import math
import re

BASIC_TYPES = {0: 'undefined', 1: 'real', 2: 'string'}
SUBTYPES = {0: 'undefined', 1: 'real', 2: 'string', 3: 'delay', 4: 'flag', 5: 'frequency', 6: 'pulse',
            7: 'integer'}
# Units implied by the subtype (VnmrJ stores delays in s, pulses in us, frequencies in Hz or MHz
# depending on the parameter, so frequency gets no unit here)
SUBTYPE_UNITS = {3: 's', 6: 'us'}

INT_RE = re.compile(r'^[+-]?\d+$')
NAME_FIELDS = ('name', 'subtype', 'basictype', 'maxvalue', 'minvalue', 'stepsize', 'Ggroup', 'Dgroup',
               'protection', 'active', 'intptr')


class ProcparError(Exception):
    pass


def _number(tok):
    """Integer if the token is an integer literal, float if finite, else the token text."""
    if INT_RE.match(tok):
        return int(tok)
    try:
        v = float(tok)
    except ValueError:
        return tok
    return v if math.isfinite(v) else tok


class _Cursor:
    """Character cursor over the text with line tracking."""

    def __init__(self, text):
        self.t = text
        self.i = 0
        self.n = len(text)
        self._nl = [m.start() for m in re.finditer('\n', text)]

    def line_of(self, pos):
        # 1-based line number of character position pos
        lo, hi = 0, len(self._nl)
        while lo < hi:
            mid = (lo + hi) // 2
            if self._nl[mid] < pos:
                lo = mid + 1
            else:
                hi = mid
        return lo + 1

    def at_end(self):
        return self.i >= self.n

    def skip_blank_lines(self):
        while self.i < self.n and self.t[self.i] in ' \t\r\n':
            self.i += 1

    def skip_spaces(self):
        """Skip spaces and tabs, not newlines."""
        while self.i < self.n and self.t[self.i] in ' \t':
            self.i += 1

    def skip_ws(self):
        while self.i < self.n and self.t[self.i] in ' \t\r\n':
            self.i += 1

    def read_line(self):
        j = self.t.find('\n', self.i)
        if j < 0:
            j = self.n
        line = self.t[self.i:j]
        self.i = min(j + 1, self.n)
        return line

    def rest_of_line(self):
        """Remaining characters of the current line (consumed, including the newline)."""
        return self.read_line()

    def bare(self):
        self.skip_ws()
        j = self.i
        while j < self.n and self.t[j] not in ' \t\r\n':
            j += 1
        tok = self.t[self.i:j]
        self.i = j
        return tok

    def quoted(self):
        """Read a double-quoted string; \\" is an escaped quote, any other backslash is literal."""
        self.skip_ws()
        if self.i >= self.n or self.t[self.i] != '"':
            raise ProcparError(f'line {self.line_of(self.i)}: expected a quoted string')
        start = self.i
        self.i += 1
        out = []
        while self.i < self.n:
            c = self.t[self.i]
            if c == '\\' and self.i + 1 < self.n and self.t[self.i + 1] == '"':
                out.append('"')
                self.i += 2
                continue
            if c == '"':
                self.i += 1
                return ''.join(out), start
            out.append(c)
            self.i += 1
        raise ProcparError(f'line {self.line_of(start)}: unterminated string')


def _values(cur, count, basic, what, warnings, name):
    vals, multiline = [], False
    for _ in range(count):
        cur.skip_ws()
        if cur.at_end():
            raise ProcparError(f'{name}: file ends inside the {what} list')
        if cur.t[cur.i] == '"':
            s, start = cur.quoted()
            if '\n' in s:
                multiline = True
            if basic == 1:
                warnings.append(f'{name}: quoted {what} in a real-valued parameter')
            vals.append(s)
        else:
            tok = cur.bare()
            if basic == 2:
                warnings.append(f'{name}: unquoted {what} {tok!r} in a string parameter')
                vals.append(tok)
            else:
                v = _number(tok)
                if isinstance(v, str):
                    warnings.append(f'{name}: {what} {tok!r} is not a finite number (kept as text)')
                vals.append(v)
    return vals, multiline


def parse_procpar(text):
    """Parse procpar text. Returns a JSON-ready dict:

    {'format': 'vnmrj_procpar', 'count': n, 'order': [names in file order],
     'parameters': {name: {...}}, 'duplicates': [...], 'line_endings': 'LF'|'CRLF'|'mixed'|'none',
     'warnings': [...]}

    Each parameter: name, subtype {code, label}, basictype {code, label}, max, min, step, Ggroup,
    Dgroup, protection, active (bool), intptr, values (list, always), enumeration (list of the
    allowed values, possibly empty), line (of the name line), lines [first, last], and
    multiline_string when a string value contains a newline. Duplicated names keep the last
    occurrence (as VnmrJ does when it loads the file) and are listed in 'duplicates'.
    """
    warnings = []
    params, order, duplicates = {}, [], []
    crlf = text.count('\r\n')
    lf = text.count('\n')
    line_endings = 'none' if lf == 0 else 'CRLF' if crlf == lf else 'LF' if crlf == 0 else 'mixed'
    cur = _Cursor(text)
    while True:
        cur.skip_blank_lines()
        if cur.at_end():
            break
        start = cur.i
        line_no = cur.line_of(start)
        head = cur.read_line().rstrip('\r')
        toks = head.split()
        if len(toks) != 11:
            raise ProcparError(f'line {line_no}: expected 11 fields on a parameter name line, found {len(toks)}: '
                               f'{head[:80]!r}')
        name = toks[0]
        try:
            subtype, basic = int(toks[1]), int(toks[2])
            nums = [_number(t) for t in toks[3:6]]
            ggroup, dgroup, prot, active = int(toks[6]), int(toks[7]), int(toks[8]), int(toks[9])
        except ValueError as e:
            raise ProcparError(f'line {line_no}: bad attribute on the name line of {name}: {e}')
        if toks[10] != '64':
            warnings.append(f'{name}: intptr field is {toks[10]!r} (VnmrJ always writes 64)')
        if subtype not in SUBTYPES:
            warnings.append(f'{name}: unknown subtype {subtype}')
        if basic not in BASIC_TYPES:
            warnings.append(f'{name}: unknown basic type {basic}')
        cnt_tok = cur.bare()
        if not INT_RE.match(cnt_tok):
            raise ProcparError(f'line {cur.line_of(cur.i)}: {name}: value count {cnt_tok!r} is not an integer')
        values, multiline = _values(cur, int(cnt_tok), basic, 'value', warnings, name)
        # The value line normally ends here. storeOnDisk writes no newline after an empty string
        # list, so the enumeration count may follow on the same line.
        cur.skip_spaces()
        if cur.i < cur.n and cur.t[cur.i] == '\r':
            cur.i += 1
        if cur.i < cur.n and cur.t[cur.i] == '\n':
            cur.i += 1
        elif not (values == [] and basic == 2):
            warnings.append(f'{name}: the value line does not end after {len(values)} value(s)')
        enum_tok = cur.bare()
        if not INT_RE.match(enum_tok):
            raise ProcparError(f'line {cur.line_of(cur.i)}: {name}: enumeration count {enum_tok!r} is not an integer')
        enum, _ = _values(cur, int(enum_tok), basic, 'enumeration value', warnings, name)
        last_pos = cur.i
        extra = cur.rest_of_line().strip()
        if extra:
            warnings.append(f'{name}: unexpected text after the enumeration: {extra[:60]!r}')
        entry = {'name': name,
                 'subtype': {'code': subtype, 'label': SUBTYPES.get(subtype)},
                 'basictype': {'code': basic, 'label': BASIC_TYPES.get(basic)},
                 'max': nums[0], 'min': nums[1], 'step': nums[2],
                 'Ggroup': ggroup, 'Dgroup': dgroup, 'protection': prot, 'active': bool(active),
                 'intptr': toks[10], 'values': values, 'enumeration': enum,
                 'line': line_no, 'lines': [line_no, cur.line_of(max(last_pos - 1, start))]}
        if subtype in SUBTYPE_UNITS:
            entry['unit'] = SUBTYPE_UNITS[subtype]
        if active not in (0, 1):
            entry['active_code'] = active
            warnings.append(f'{name}: active flag {active} is neither 0 nor 1')
        if multiline:
            entry['multiline_string'] = True
        if enum and basic in (1, 2):
            bad = [v for v in values if v not in enum]
            if bad:
                entry['values_outside_enumeration'] = bad
        if name in params:
            duplicates.append({'name': name, 'lines': [params[name]['line'], line_no]})
            warnings.append(f'{name}: defined twice (lines {params[name]["line"]} and {line_no}); the last one is used')
            order.remove(name)
        params[name] = entry
        order.append(name)
    return {'format': 'vnmrj_procpar', 'count': len(order), 'order': order, 'parameters': params,
            'duplicates': duplicates, 'line_endings': line_endings, 'warnings': warnings}


def format_procpar_entry(entry):
    """The text VnmrJ would write for one parsed parameter (storeOnDisk formatting).

    Used to check the parser: for files written by VnmrJ, the concatenation of all entries in
    file order reproduces the file except for real numbers that were written with more digits
    than %.12g gives (e.g. by other software)."""
    def g(v):
        return v if isinstance(v, str) else '%.12g' % v

    def q(s):
        return '"' + s.replace('"', '\\"') + '"'

    st, bt = entry['subtype']['code'], entry['basictype']['code']
    head = '%s %d %d %s %s %s %d %d %d %d %s\n' % (
        entry['name'], st, bt, g(entry['max']), g(entry['min']), g(entry['step']), entry['Ggroup'],
        entry['Dgroup'], entry['protection'], entry.get('active_code', int(entry['active'])), entry['intptr'])
    vals = entry['values']
    if bt == 2:
        body = '%d ' % len(vals) + ''.join(q(v) + '\n' for v in vals)   # no newline when empty
    else:
        body = '%d ' % len(vals) + ''.join('%s ' % g(v) for v in vals) + '\n'
    en = entry['enumeration']
    enum = '%d ' % len(en) + ''.join((q(v) if bt == 2 else g(v)) + ' ' for v in en) + '\n'
    return head + body + enum


def value(parsed, name, default=None, index=0):
    """Value number `index` of parameter `name` (first value by default)."""
    e = (parsed or {}).get('parameters', {}).get(name)
    if e is None or not e['values'] or index >= len(e['values']):
        return default
    return e['values'][index]


def values(parsed, name):
    e = (parsed or {}).get('parameters', {}).get(name)
    return None if e is None else list(e['values'])


def is_active(parsed, name):
    e = (parsed or {}).get('parameters', {}).get(name)
    return None if e is None else e['active']

