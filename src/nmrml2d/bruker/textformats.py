"""Parsers for the non-JCAMP files found in Bruker experiment folders.

Each parser returns a JSON-ready dict describing what it understood. None of them
is needed to rebuild the file (the reader keeps the original bytes); they exist so
that the content is machine-readable and can be mapped to nmrML / ontology terms.
"""
import re
import shlex
import struct
import xml.etree.ElementTree as ET

from .jcampdx import convert_token

# ---------------------------------------------------------------------------
# Pulse programs (pulseprogram, stanprogram*, cpdprg*)
# ---------------------------------------------------------------------------

PP_DIRECTIVE_RE = re.compile(r'^;\s*\$(\w+)\s*=\s*(.*)$')
PP_DEFINITION_RE = re.compile(r'^;\s*([a-zA-Z]{1,6}\d{0,3}(?:\[\d+\])?)\s*:\s*(.+)$')
PP_INCLUDE_RE = re.compile(r'^#\s*include\s*[<"]([^>"]+)[>"]')
PP_LINEMARK_RE = re.compile(r'^#\s+(\d+)\s+"([^"]+)"')
PP_REFERENCE_RE = re.compile(r'(J\.|Journal|Magn\.|Reson\.|Chem\.|Soc\.|Biomol\.|Angew\.|\(\d{4}\))')


def parse_pulse_program(text):
    """Header comments, $CLASS/$DIM/$TYPE/$SUBTYPE/$COMMENT directives, parameter
    definitions (';d1 : relaxation delay'), included files and literature references."""
    lines = text.splitlines()
    out = {'name': None, 'avance_version': None, 'description': [], 'directives': {},
           'definitions': {}, 'includes': [], 'source_files': [], 'references': [], 'line_count': len(lines)}
    in_header = True
    for line in lines:
        s = line.strip()
        lm = PP_LINEMARK_RE.match(s)
        if lm:
            path = lm.group(2)
            if path not in out['source_files'] and not path.startswith('mc_line'):
                out['source_files'].append(path)
            continue
        inc = PP_INCLUDE_RE.match(s)
        if inc:
            out['includes'].append(inc.group(1))
            continue
        d = PP_DIRECTIVE_RE.match(s)
        if d:
            out['directives'][d.group(1)] = d.group(2).strip()
            continue
        if s.startswith(';'):
            body = s.lstrip(';').strip()
            dm = PP_DEFINITION_RE.match(s)
            if dm and not in_header:
                key = dm.group(1).lower()
                out['definitions'].setdefault(key, dm.group(2).strip())
                continue
            if in_header:
                if out['name'] is None and body:
                    out['name'] = body
                elif body.startswith('avance-version'):
                    out['avance_version'] = body
                elif body:
                    out['description'].append(body)
            elif dm:
                out['definitions'].setdefault(dm.group(1).lower(), dm.group(2).strip())
        elif s and not s.startswith('#'):
            in_header = False
    # literature references live in the header description: join continuation lines
    refs, cur = [], []
    for body in out['description']:
        if PP_REFERENCE_RE.search(body) or (cur and body.startswith(' ')):
            cur.append(body)
            if re.search(r'\(\d{4}\)\s*$', body):
                refs.append(' '.join(cur))
                cur = []
        elif cur:
            refs.append(' '.join(cur))
            cur = []
    if cur:
        refs.append(' '.join(cur))
    out['references'] = refs
    return out


# ---------------------------------------------------------------------------
# format.temp: TopSpin parameter editor definition (gives a description per parameter)
# ---------------------------------------------------------------------------

def parse_format_temp(text):
    """Blocks 'T_NAME <name> ... END' with TYPE, CLASS, SUBRANGE, REL, INV_REL, FORMAT, TEXT."""
    out = {'settings': {}, 'headers': [], 'parameters': {}}
    current = None
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        key, _, rest = s.partition(' ')
        if '\t' in s and (not rest or len(key) > len(s.split('\t')[0])):
            key, _, rest = s.partition('\t')
        rest = rest.strip()
        if key == 'T_NAME':
            current = {'header': out['headers'][-1] if out['headers'] else None}
            out['parameters'][rest] = current
        elif key == 'END':
            current = None
        elif key == 'HEADER':
            out['headers'].append(rest.strip('"'))
        elif current is not None:
            current[key.lower()] = rest.strip('"') if key in ('TEXT', 'REL', 'INV_REL', 'FORMAT') else rest
        else:
            out['settings'][key] = rest
    return out


# ---------------------------------------------------------------------------
# Instrument / configuration files
# ---------------------------------------------------------------------------

def parse_uxnmr_info(text):
    """'Key : value' configuration summary written by TopSpin's cf."""
    fields, other = {}, []
    for line in text.splitlines():
        m = re.match(r'^([A-Za-z0-9 _\-]+?)\s*:\s(.*)$', line)
        if m and not line.startswith(' '):
            fields[m.group(1).strip()] = m.group(2).strip()
        elif line.strip() and not set(line.strip()) <= {'='}:
            other.append(line.rstrip())
    return {'fields': fields, 'other_lines': other}


def parse_shimvalues(text):
    meta, shims, comments = {}, {}, []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith('#$$'):
            k, _, v = s[3:].partition('=')
            meta[k.strip()] = v.strip()
        elif s.startswith('#'):
            if s.strip('#').strip():
                comments.append(s.lstrip('#').strip())
        elif s:
            parts = s.split()
            if len(parts) >= 2:
                shims[parts[0]] = convert_token(parts[1]) if len(parts) == 2 else [convert_token(p) for p in parts[1:]]
    return {'metadata': meta, 'comments': comments, 'shims': shims}


def parse_vtc_pid_settings(text):
    """'KEY=\\' followed by an XML block, per temperature-control channel."""
    out = {}
    for m in re.finditer(r'^(\w+)=\\\s*\n(<(\w+)[\s\S]*?</\3>)', text, re.M):
        try:
            root = ET.fromstring(m.group(2))
            out[m.group(1)] = _xml_to_dict(root)
        except ET.ParseError as e:
            out[m.group(1)] = {'error': f'XML not parsed: {e}'}
    return out


def _xml_to_dict(el):
    d = {'tag': el.tag, 'attributes': dict(el.attrib)}
    kids = [_xml_to_dict(c) for c in el]
    if kids:
        d['children'] = kids
    if el.text and el.text.strip():
        d['text'] = el.text.strip()
    return d


def parse_gradient_calib(text):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    out = {'lines': lines}
    if lines:
        m = re.match(r'^([\d.eE+-]+)\s*(\S+)?$', lines[0])
        if m:
            out['gradient_strength'] = {'value': float(m.group(1)), 'unit': m.group(2)}
        try:
            out['axis_factors'] = [float(v) for v in lines[1:]]
        except ValueError:
            pass
    return out


def parse_frequency_list(text):
    """Bruker frequency list (fq1list, ...): optional first line '<type> <MHz>'
    (O = offsets relative to the given frequency, 'sfo'/'bf' variants), then one value per line (Hz)."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    out = {'reference': None, 'values': [], 'unparsed': []}
    for i, ln in enumerate(lines):
        if i == 0 and re.match(r'^[A-Za-z]+\s+[\d.]+$', ln):
            kind, mhz = ln.split()
            out['reference'] = {'type': kind, 'frequency_MHz': float(mhz)}
            continue
        try:
            out['values'].append(convert_token(ln) if re.match(r'^[+-]?[\d.eE+-]+$', ln) else float(ln))
        except ValueError:
            out['unparsed'].append(ln)
    out['count'] = len(out['values'])
    return out


def parse_parm_txt(text):
    """TopSpin 'parm.txt' parameter listing: section titles and 'NAME value [unit]' lines."""
    sections, current = [], None
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) >= 2 and re.match(r'^[A-Za-z_][\w\[\]]*$', parts[0]) and line[0] not in ' \t' \
                and not line.rstrip().endswith('Parameters') and current is not None:
            value = parts[1]
            unit = ' '.join(parts[2:]) or None
            current['values'].append({'name': parts[0], 'value': convert_token(value), 'unit': unit})
        else:
            current = {'title': line.strip(), 'values': []}
            sections.append(current)
    return {'sections': sections}


def parse_portfolio(text):
    lines = text.splitlines()
    out = {'header': lines[0] if lines else '', 'entries': []}
    for ln in lines[1:]:
        if ln.strip():
            try:
                out['entries'].append(shlex.split(ln))
            except ValueError:
                out['entries'].append([ln])
    return out


def parse_precom_output(text):
    out = {'line_count': len(text.splitlines())}
    m = re.search(r'pulse program:\s*"([^"]+)"', text)
    if m:
        out['pulse_program_path'] = m.group(1)
    return out


def parse_title(text):
    return {'title': text.strip()}


# ---------------------------------------------------------------------------
# Binary file headers that are not NMR data
# ---------------------------------------------------------------------------

def parse_png(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n' or len(data) < 33:
        return {'valid_signature': False}
    width, height, depth, color = struct.unpack('>IIBB', data[16:26])
    return {'valid_signature': True, 'width': width, 'height': height, 'bit_depth': depth, 'color_type': color}


def parse_pdf(data):
    out = {'valid_signature': data.startswith(b'%PDF-')}
    m = re.match(rb'%PDF-(\d\.\d)', data)
    if m:
        out['version'] = m.group(1).decode()
    pages = re.findall(rb'/Type\s*/Page[^s]', data)
    if pages:
        out['page_objects'] = len(pages)
    return out
