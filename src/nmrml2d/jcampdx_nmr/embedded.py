"""Files that JCAMP-DX exporters embed in the header.

MestReNova and its NMR Plug-in write, after ##$PARAMETER FILE=(name, ASCII|BASE64, path, offset):
  ASCII  - the original file as comment lines ('$$ ' + line): Bruker acqus, acqu2s, procs, proc2s,
           pulseprogram, audit trails, ...; Varian procpar, log, text;
  BASE64 - binary content as continuation lines: the JEOL .jdf header (starts with 'JEOL.NMR'),
           the JEOL experiment source ('footer'), the 32-byte Varian fid file header.
  'datafile' entries carry no content; they name the source data file (a private path).
MestReNova 15 adds ##$MNOVA/METADATA=(DOCUMENT|ITEM, BASE64): JSON describing the document layout.

The reconstructed ASCII content is the text without the '$$ ' prefix joined with LF; it is not
claimed to be byte-identical to the original file (line endings and trailing blanks are lost).
"""
import json
import re
import struct

from . import parser

BRUKER_PARAMETER_FILES = {'acqus', 'acqu', 'acqu2s', 'acqu2', 'acqu3s', 'acqu3', 'procs', 'proc', 'proc2s', 'proc2',
                          'proc3s', 'proc3', 'clevels', 'outd', 'uxnmr.par', 'specpar', 'used_from'}
PARSED_BRUKER = {'acqus', 'acqu2s', 'acqu3s', 'procs', 'proc2s', 'proc3s'}


def describe(lines, e, charset):
    """Descriptor (and parsed content where useful) of one embedded file."""
    data, problems = parser.embedded_content(lines, e, charset)
    d = {k: e.get(k) for k in ('name', 'encoding', 'source_path', 'offset', 'label_line') if e.get(k) is not None}
    if e.get('lines'):
        d['content_lines'] = list(e['lines'])
    d['bytes'] = len(data)
    d['sha256'] = parser.sha256(data)
    if problems:
        d['problems'] = sorted(set(problems))
    name = (e.get('name') or '').strip()
    low = name.lower()
    kind, parsed = None, None
    try:
        if e.get('kind_hint') == 'mnova_metadata':
            kind = 'MestReNova document metadata (JSON)'
            parsed = json.loads(data.decode('utf-8'))
        elif low == 'datafile':
            kind = 'reference to the source data file (no content)'
        elif low in BRUKER_PARAMETER_FILES:
            kind = 'Bruker parameter file (JCAMP-DX)'
            if low in PARSED_BRUKER:
                from ..bruker.jcampdx import parse_parameter_file
                parsed = parse_parameter_file(data.decode(charset, 'replace'))
        elif low == 'pulseprogram':
            kind = 'Bruker pulse program'
            from ..bruker.textformats import parse_pulse_program
            parsed = parse_pulse_program(data.decode(charset, 'replace'))
        elif low in ('audita.txt', 'auditp.txt'):
            kind = 'Bruker audit trail'
            from ..bruker.jcampdx import parse_audit_trail
            a = parse_audit_trail(data)
            parsed = {'entries': len(a.get('entries', [])), 'self_hash': a.get('self_hash')}
        elif low in ('format.temp', 'parm.txt', 'title', 'intrng') or low.startswith('cpdprg'):
            kind = 'Bruker text file'
        elif low == 'procpar':
            kind = 'Varian/Agilent procpar'
            parsed = parse_procpar(data.decode(charset, 'replace'))
        elif low in ('log', 'text'):
            kind = 'Varian/Agilent text file'
        elif low == 'header' and data[:8] == b'JEOL.NMR':
            kind = 'JEOL Delta .jdf file header (binary)'
            parsed = parse_jdf_header(data)
        elif low == 'header' and len(data) == 32:
            kind = 'Varian/Agilent fid file header (32 bytes)'
            parsed = parse_varian_fid_header(data)
        elif low == 'footer':
            text = _jeol_text(data)
            if text:
                kind = 'JEOL Delta experiment source (from the .jdf parameter section)'
                parsed = parse_jeol_experiment_source(text)
            else:
                kind = 'JEOL Delta .jdf footer (no text found)'
        else:
            kind = 'unrecognised embedded file'
    except Exception as ex:  # an embedded file must never break the parse
        d.setdefault('problems', []).append(f'could not parse ({type(ex).__name__}: {ex})')
    d['kind'] = kind
    if parsed is not None:
        d['parsed'] = parsed
    return d, data


# ---------------------------------------------------------------------------

def parse_procpar(text):
    """Varian/Agilent procpar -> {name: {'type': 'real'|'string', 'values': [...]}}.

    Each parameter is: a header line (name subtype basictype max min step Ggroup Dgroup protection
    active intptr), a value line ('n v1 v2 ...'; strings: one quoted value per line), and an
    enumeration line ('n e1 e2 ...')."""
    lines = text.split('\n')
    out, i, n = {}, 0, len(lines)
    head_re = re.compile(r'^(\S+)\s+(\d+)\s+(\d+)\s+(\S+\s+){7}\S+\s*$')
    while i < n:
        m = head_re.match(lines[i])
        if not m:
            i += 1
            continue
        name, basic = m.group(1), int(m.group(3))
        i += 1
        if i >= n:
            break
        first = lines[i].strip()
        parts = first.split(None, 1)
        try:
            count = int(parts[0])
        except (ValueError, IndexError):
            continue
        if basic == 2:      # strings
            vals = []
            rest = parts[1] if len(parts) > 1 else ''
            vals.extend(re.findall(r'"((?:[^"\\]|\\.)*)"', rest))
            while len(vals) < count and i + 1 < n:
                i += 1
                vals.extend(re.findall(r'"((?:[^"\\]|\\.)*)"', lines[i]))
            out[name] = {'type': 'string', 'values': vals[:count]}
        else:
            nums = []
            for tok in (parts[1].split() if len(parts) > 1 else []):
                try:
                    nums.append(float(tok))
                except ValueError:
                    pass
            out[name] = {'type': 'real', 'values': nums[:count]}
        i += 1
        if i < n:          # enumeration line (may hold quoted strings)
            i += 1
    return out


def procpar_value(pp, name, index=0):
    v = (pp or {}).get(name)
    if not v or not v.get('values') or index >= len(v['values']):
        return None
    return v['values'][index]


def parse_varian_fid_header(data):
    nblocks, ntraces, np_, ebytes, tbytes, bbytes, vers_id, status, nbheaders = struct.unpack('>6ihhi', data[:32])
    return {'nblocks': nblocks, 'ntraces': ntraces, 'np': np_, 'ebytes': ebytes, 'tbytes': tbytes, 'bbytes': bbytes,
            'vers_id': vers_id, 'status': status, 'nbheaders': nbheaders,
            'note': 'header of the Varian fid file only; the FID data are not embedded'}


def parse_jdf_header(data):
    """A few fields of the JEOL Delta .jdf binary header (only the identification is decoded)."""
    out = {'signature': data[:8].decode('ascii', 'replace'), 'bytes': len(data)}
    m = re.search(rb'[\x20-\x7e]{3,}', data[32:200])
    if m:
        out['title'] = m.group(0).decode('latin-1')
        out['title_offset'] = 32 + m.start()
    out['note'] = 'binary .jdf header; only the signature and title are decoded'
    return out


def _jeol_text(data):
    t = data.decode('latin-1')
    i = t.find('header\n')
    if i < 0:
        return None
    j = t.find('\x00', i)
    return t[i:j if j > 0 else len(t)]


ASSIGN_RE = re.compile(r'^\s{0,8}([A-Za-z_][A-Za-z0-9_]*)\s*(=>|=\?|=)\s*(.*?);\s*$')
SECTION_RE = re.compile(r'^(header|instrument|acquisition|pulse|scan|processing)\s*$')


def parse_jeol_experiment_source(text):
    """Simple assignments of the JEOL Delta experiment source ('name => value;'), per section.
    '=>' marks a user-editable parameter, '=' a fixed one, '=?' a derived one (shown, not edited)."""
    sections, current = {}, None
    for line in text.split('\n'):
        s = SECTION_RE.match(line.strip()) if not line.startswith(' ') else None
        if s:
            current = s.group(1)
            sections.setdefault(current, {})
            continue
        if line.strip().startswith('end ') and line.strip().rstrip(';').split()[-1] == (current or ''):
            current = None
            continue
        if current is None:
            continue
        m = ASSIGN_RE.match(line)
        if m and m.group(1) not in sections[current]:
            val = m.group(3).split(', help')[0].strip()
            sections[current][m.group(1)] = {'value': val, 'kind': {'=>': 'editable', '=': 'fixed', '=?': 'derived'}[m.group(2)]}
    return {'sections': sections}
