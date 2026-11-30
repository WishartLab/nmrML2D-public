"""Vendor adapters for the nmrML writer.

The writer works on the vendor-neutral `dataset` block of an intermediate. What still depends on
the source format is collected here: format, file, software and instrument terms; the vendor
parameter groups; which files hold acquisition / processing parameters; and how the FID and the
processed spectra are decoded from the stored files.

All adapters return FIDs in one frequency-sign convention (specification section 7.2): the one
of Bruker data, for which numpy's fftshift(fft(fid)) puts the lowest frequency first.
"""
import re

from ..bruker import binary as bbin
from ..bruker.restore import get_file
from . import terms as T


def _num_type(v):
    if isinstance(v, bool):
        return 'xsd:boolean'
    if isinstance(v, int):
        return 'xsd:integer'
    if isinstance(v, float):
        return 'xsd:double'
    return 'xsd:string'


class Adapter:
    name = 'vendor'
    software_id = 'acquisition_software'
    format_term = T.GENERIC_FILE
    fid_note = None              # text for fileContent when the FID was transformed to the common convention

    def __init__(self, doc):
        self.doc = doc
        self.files = {f['path']: f for f in doc['files']}

    # files ------------------------------------------------------------------------------------
    def file_terms(self, f):
        return [T.GENERIC_FILE]

    def acquisition_parameter_files(self):
        return []

    def processing_parameter_files(self, p):
        return []

    # parameters -------------------------------------------------------------------------------
    def parameter_groups(self, spectra):
        """[(group id, source file path, [(name, value, xsd type), ...])]"""
        return []

    # software and instrument --------------------------------------------------------------------
    def software_term(self, sw):
        return T.NMR_SOFTWARE

    def software_info(self, sw):
        """(term, version) of the program that wrote the source data"""
        return self.software_term(sw), (sw or {}).get('version')

    def extra_software(self):
        """[(term, id, version)] e.g. ICON-NMR"""
        return []

    def notes(self):
        """[(name, text)] written as userParams of fileDescription/fileContent"""
        return []

    def instrument_terms(self, inst):
        return []

    # data ---------------------------------------------------------------------------------------
    def load_fid(self, base_dir=None):
        return None

    def load_component(self, p, code, base_dir=None):
        return None


class BrukerAdapter(Adapter):
    name = 'Bruker'
    software_id = 'topspin'
    format_term = T.BRUKER_FORMAT

    def file_terms(self, f):
        name = f['path'].rsplit('/', 1)[-1]
        return T.FILE_TERMS.get(name) or T.FILE_TERMS.get(f['role']) or [T.GENERIC_FILE]

    def _status_files(self, spectra):
        nd = self.doc['dataset']['acquisition']['dimensionality']
        out = ['acqus'] + [f'acqu{n}s' for n in range(2, nd + 1)]
        for p in spectra:
            out += [f'{p["path"]}/procs'] + [f'{p["path"]}/proc{n}s' for n in range(2, p['dimensionality'] + 1)]
        return out

    def acquisition_parameter_files(self):
        acq = self.doc['dataset']['acquisition']
        nd = acq['dimensionality']
        return ['acqus'] + [f'acqu{n}s' for n in range(2, nd + 1)] + [acq.get('pulse_program_source') or 'pulseprogram']

    def processing_parameter_files(self, p):
        return [path for path in sorted(self.files) if path.startswith(p['path'] + '/') and self.files[path]['role'] in (
            'processing_status_parameters', 'processing_parameters', 'title', 'processing_audit_trail')]

    # parameters that name samples or people, left out of nmrML like the private fields of the other formats
    # (specification section 7.6): sample barcode or changer position, a free-text title copy, user strings
    PRIVATE_PARAMETERS = {'AUTOPOS', 'TI', 'USERA1', 'USERA2', 'USERA3', 'USERA4', 'USERA5'}

    def parameter_groups(self, spectra):
        from .writer import _vendor_param_value, _ABS_PATH
        out = []
        for path in self._status_files(spectra):
            parsed = (self.files.get(path) or {}).get('parsed') or {}
            if not parsed.get('parameters'):
                continue
            items = []
            for name, entry in parsed['parameters'].items():
                value, vtype = _vendor_param_value(entry)
                if name in self.PRIVATE_PARAMETERS or (isinstance(value, str) and _ABS_PATH.search(value)):
                    continue
                items.append((name, value, vtype))
            out.append(('bruker_' + path.replace('/', '_'), path, items))
        return out

    def software_term(self, sw):
        return T.XWIN_NMR if (sw or {}).get('name') == 'XWIN-NMR' else T.TOPSPIN

    def extra_software(self):
        icon = any('ICON-NMR' in (e.get('what') or '') for f in self.doc['files'] if f['format'] == 'jcamp_audit'
                   for e in (f.get('parsed') or {}).get('entries', []))
        return [(T.ICON_NMR, 'icon_nmr', None)] if icon else []

    def instrument_terms(self, inst):
        out = [T.AVANCE_III_HD if re.search(r'Avance III HD', inst.get('system') or '', re.I) else T.BRUKER_INSTRUMENT,
               T.BRUKER]
        if inst.get('probe_is_cryoprobe'):
            out.append(T.CRYOPROBE)
        if inst.get('probe_is_inverse'):
            out.append(T.INVERSE_PROBE)
        return out

    def load_fid(self, base_dir=None):
        raw_name = (self.doc['dataset']['acquisition'].get('raw_data') or {}).get('file')
        if not raw_name or raw_name not in self.files:
            return None
        return bbin.decode_raw(get_file(self.doc, raw_name, base_dir), self.files[raw_name]['binary'])

    def load_component(self, p, code, base_dir=None):
        entry = next((x for x in p.get('data', []) if x.get('component') == code), None)
        if entry is None:
            return None
        return bbin.decode_processed(get_file(self.doc, entry['file'], base_dir), self.files[entry['file']]['binary'])


class VarianAdapter(Adapter):
    name = 'Agilent/Varian'
    software_id = 'vnmrj'
    format_term = T.VARIAN_FORMAT
    fid_note = ('complex conjugate of the stored Agilent/Varian FID, so that all vendors share one '
                'frequency-sign convention (specification section 7.2)')

    FILE_TERMS = {
        'fid': [T.nmrcv('NMR:1400119', 'FID file'), T.VARIAN_FID_FILE],
        'procpar': [T.VARIAN_ACQ_PARAM_FILE, T.PROCPAR],
        'log': [T.ACQ_LOG_FILE],
        'sampling.sch': [T.nmrcv('NMR:1400267', 'data file'), T.nmr2d('NMR2D:0000097', 'sampling schedule file')],
    }

    def file_terms(self, f):
        name = f['path'].rsplit('/', 1)[-1]
        return self.FILE_TERMS.get(name) or [T.GENERIC_FILE]

    def acquisition_parameter_files(self):
        return ['procpar']

    def processing_parameter_files(self, p):
        return ['procpar'] if 'procpar' in self.files else []

    def _private(self):
        return {(x.get('file'), x.get('parameter')) for x in self.doc['source'].get('private_fields') or []}

    def parameter_groups(self, spectra):
        parsed = (self.files.get('procpar') or {}).get('parsed') or {}
        params = parsed.get('parameters') or {}
        private = self._private()
        items = []
        for name, e in params.items():
            if ('procpar', name) in private:
                continue
            vals = e.get('values') or []
            if len(vals) == 1:
                v = vals[0]
                items.append((name, v if isinstance(v, str) else v, _num_type(v)))
            else:
                base = 'xsd:string' if any(isinstance(v, str) for v in vals) else 'xsd:double'
                text = ' '.join(f'<{v}>' if isinstance(v, str) else repr(v) for v in vals)
                items.append((name, text, f'list of {base} [1..{len(vals)}]'))
        return [('varian_procpar', 'procpar', items)] if items else []

    def software_term(self, sw):
        name = (sw or {}).get('name')
        return T.VNMRJ if name == 'VnmrJ' else (T.OPENVNMRJ if name == 'OpenVnmrJ' else T.VARIAN_SOFTWARE)

    def instrument_terms(self, inst):
        console = (inst.get('console') or '').lower()
        model = {'vnmrs': T.VARIAN_VNMRS, 'inova': T.VARIAN_INOVA, 'mercury': T.VARIAN_MERCURY}.get(console,
                                                                                                   T.VARIAN_INSTRUMENT)
        out = [model, T.VARIAN]
        if inst.get('probe_is_cryoprobe'):
            out.append(T.VARIAN_COLD_PROBE)
        return out

    def load_fid(self, base_dir=None):
        from ..varian.reader import load_fid
        return load_fid(self.doc, base_dir, convention='bruker')

    def load_component(self, p, code, base_dir=None):
        from ..varian.reader import load_component
        try:
            return load_component(self.doc, p, code, base_dir)
        except ValueError:           # orientation of VnmrJ processed files not verified: not written
            return None


class JcampAdapter(Adapter):
    name = 'JCAMP-DX'
    software_id = 'exporter'
    format_term = T.JCAMP_FORMAT

    def file_terms(self, f):
        if f['path'].lower().endswith(('.jdx', '.dx', '.jcamp')):
            return [T.nmrcv('NMR:1400267', 'data file'), T.JCAMP_FILE]
        return [T.GENERIC_FILE]

    def processing_parameter_files(self, p):
        return [x for x in (p.get('file'), p.get('source_file')) if x and x in self.files][:1]

    def acquisition_parameter_files(self):
        return [p for p in sorted(self.files) if p.lower().endswith(('.jdx', '.dx', '.jcamp'))][:1]

    def parameter_groups(self, spectra):
        """Header labels of each JCAMP-DX block, without private values and without the vendor
        parameter files that exporters embed as comments (kept in the source file and the JSON)."""
        out = []
        norm = lambda s: re.sub(r'[\s\-/_#]', '', str(s)).upper()
        private = {(x.get('file'), x.get('block'), norm(x.get('label') or '')) for x in self.doc['source'].get('private_fields') or []}
        for path, f in sorted(self.files.items()):
            parsed = f.get('parsed') or {}
            for blk in parsed.get('blocks') or []:
                items = []
                for lab in blk.get('labels') or []:
                    name = lab.get('label')
                    if not name or (path, blk.get('index'), norm(name)) in private or norm(name).startswith('$PARAMETERFILE'):
                        continue
                    if norm(name) in ('XYDATA', 'DATATABLE', 'PEAKTABLE', 'XYPOINTS', 'PAGE', 'ENDNTUPLES', 'END'):
                        continue
                    value = lab.get('raw', lab.get('value'))
                    items.append((name, '' if value is None else str(value)[:2000], 'xsd:string'))
                if items:
                    out.append((f'jcamp_{re.sub(r"[^A-Za-z0-9_]", "_", path)}_block{blk.get("index")}', path, items))
        return out

    def software_info(self, sw):
        exp = (sw or {}).get('exporter') or self.doc['source'].get('exporter') or {}
        return self.software_term({'name': exp.get('name')}), exp.get('version')

    def notes(self):
        out = []
        ex = self.doc['source'].get('exporter') or {}
        if ex.get('name'):
            out.append(('exported by', f'{ex.get("name")} {ex.get("version") or ""}'.strip()))
        orig = ((self.doc['dataset'].get('acquisition') or {}).get('software') or {}).get('original_format')
        if orig:
            out.append(('original data format', orig))
        repaired = [c.get('detail') for c in self.doc.get('integrity', {}).get('checks', []) if 'repair' in (c.get('detail') or '')]
        if repaired:
            out.append(('source data repaired', '; '.join(sorted(set(repaired)))[:2000]))
        derived = sorted({d['label'] for p in self.doc['dataset'].get('processing', []) for d in p.get('dimensions', [])
                          if (d.get('derived') or {}).get('reference_frequency_MHz')})
        if derived:
            out.append(('reference frequency derived', f'dimensions {", ".join(derived)}: not in the JCAMP-DX file, '
                                                         'derived (see the JSON intermediate for the basis)'))
        return out

    def software_term(self, sw):
        n = ((sw or {}).get('name') or '').lower()
        if 'mestre' in n:
            return T.MESTRELAB
        if 'delta' in n or 'jeol' in n:
            return T.DELTA
        if 'topspin' in n:
            return T.TOPSPIN
        if 'vnmr' in n:
            return T.VNMRJ
        return T.NMR_SOFTWARE

    def instrument_terms(self, inst):
        v = (inst.get('vendor') or self.doc['source'].get('vendor') or '').lower()
        if 'jeol' in v:
            return [T.JEOL_INSTRUMENT, T.JEOL]
        if 'bruker' in v:
            return [T.BRUKER_INSTRUMENT, T.BRUKER]
        if 'varian' in v or 'agilent' in v:
            return [T.VARIAN_INSTRUMENT, T.VARIAN]
        return [T.NMR_INSTRUMENT]          # vendor not stated in the file

    fid_note = ('JCAMP-DX FID as stored (real + i * imaginary pages); the frequency-sign convention of the '
                'exporter is not verified')

    def load_fid(self, base_dir=None):
        from ..jcampdx_nmr.reader import load_component
        p = next((x for x in self.doc['dataset'].get('processing', []) if 'fid' in str(x.get('kind') or '').lower()), None)
        if p is None:
            return None
        re_, im_ = load_component(self.doc, p, 'R', base_dir), load_component(self.doc, p, 'I', base_dir)
        if re_ is None:
            return None
        return re_ + 1j * (im_ if im_ is not None else 0.0)

    def load_component(self, p, code, base_dir=None):
        from ..jcampdx_nmr.reader import load_component
        try:
            return load_component(self.doc, p, code, base_dir)
        except KeyError:                 # component not in the file (MestReNova exports RR only)
            return None


def adapter_for(doc):
    schema = doc.get('schema') or ''
    if schema.startswith('nmrml2d-varian'):
        return VarianAdapter(doc)
    if schema.startswith('nmrml2d-jcampdx'):
        return JcampAdapter(doc)
    return BrukerAdapter(doc)
