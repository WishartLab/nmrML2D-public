"""JSON intermediate (Bruker, Agilent/Varian or JCAMP-DX) -> nmrML.

1D datasets with raw data -> nmrML 1.0.rc1 (official schema, released vocabularies only)
2D datasets, and any dataset without raw data -> nmrML 2D extension 1.1.0-draft.1
(spec/schema/nmrML-2D.xsd)

Binary arrays follow nmrML conventions: little-endian, zlib-compressed, base64-encoded.
FIDs are Complex128 with vendor integer scaling applied (Bruker: x 2**NC), in one frequency-sign
convention for all vendors; the digital-filter group delay is NOT removed, it is reported in
groupDelay. Spectra are Float64 with vendor intensity scaling applied (Bruker: x 2**NC_proc).
Vendor-specific parts (terms, parameter files, decoders) are in vendors.py.
"""
import base64
import hashlib
import re
import xml.etree.ElementTree as ET
import zlib

import numpy as np

from .. import __version__
from ..bruker import binary as bbin
from ..bruker.restore import get_file
from . import terms as T
from .vendors import adapter_for

NS = 'http://nmrml.org/schema'
XSI = 'http://www.w3.org/2001/XMLSchema-instance'
VERSION_1D = '1.0.rc1'
VERSION_2D = '1.1.0-draft.1'
SCHEMA_LOCATION_1D = 'http://nmrml.org/schema http://nmrml.org/schema/v1.0.rc1/nmrML.xsd'
SCHEMA_LOCATION_2D = 'http://nmrml.org/schema nmrML-2D.xsd'


class WriterError(Exception):
    pass


def num(v):
    """Shortest round-trip text for a number."""
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        f = float(v)
        return str(int(f)) if f.is_integer() and abs(f) < 1e15 else repr(f)
    return str(v)


def ncname(s):
    s = re.sub(r'[^A-Za-z0-9_.-]', '_', str(s))
    return s if re.match(r'^[A-Za-z_]', s) else '_' + s


# NMR2D terms that can occur in 1D documents, and the released nmrCV term used instead there
FALLBACK_1D = {'NMR2D:0000115': T.VARIAN_SOFTWARE}


class Builder:
    def __init__(self, two_d):
        self.two_d = two_d
        self.used_cvs = set()

    def el(self, parent, tag, attrib=None, text=None):
        e = ET.SubElement(parent, f'{{{NS}}}{tag}', {k: v for k, v in (attrib or {}).items() if v is not None})
        if text is not None:
            e.text = text
        return e

    def term(self, parent, tag, t, **extra):
        if t is None:
            return None
        if not self.two_d and t.cv == 'NMR2D':      # plain 1.0.rc1 document: released vocabularies only
            t = FALLBACK_1D.get(t.accession)
            if t is None:
                return None
        self.used_cvs.add(t.cv)
        return self.el(parent, tag, {'cvRef': t.cv, 'accession': t.accession, 'name': t.name, **extra})

    def cv_param(self, parent, t, value=None, tag='cvParam'):
        return self.term(parent, tag, t, value=None if value is None else num(value))

    def cv_param_unit(self, parent, t, value, unit, tag='cvParamWithUnit'):
        self.used_cvs.add(unit.cv)
        return self.term(parent, tag, t, value=num(value), unitCvRef=unit.cv,
                         unitAccession=unit.accession, unitName=unit.name)

    def value_unit(self, parent, tag, value, unit):
        if unit is not None:
            self.used_cvs.add(unit.cv)
        return self.el(parent, tag, {'value': None if value is None else num(value),
                                     'unitCvRef': unit.cv if unit else None,
                                     'unitAccession': unit.accession if unit else None,
                                     'unitName': unit.name if unit else None})

    def user_param(self, parent, name, value, value_type=None, unit=None):
        attrs = {'name': name, 'value': None if value is None else (value if isinstance(value, str) else num(value)),
                 'valueType': value_type}
        if unit is not None:
            self.used_cvs.add(unit.cv)
            attrs.update({'unitCvRef': unit.cv, 'unitAccession': unit.accession, 'unitName': unit.name})
        return self.el(parent, 'userParam', attrs)

    def binary(self, parent, tag, array, byte_format, shape=None, component=None, force_shape=False):
        if byte_format == 'Complex128':
            raw = np.ascontiguousarray(array, dtype='<c16').tobytes()
        else:
            raw = np.ascontiguousarray(array, dtype='<f8').tobytes()
        b64 = base64.b64encode(zlib.compress(raw, 6)).decode('ascii')
        attrs = {'compressed': 'true', 'encodedLength': str(len(b64)), 'byteFormat': byte_format}
        if self.two_d:
            attrs['arrayShape'] = ' '.join(str(int(s)) for s in shape) if shape and (len(shape) > 1 or force_shape) else None
            attrs['dataComponent'] = component
            attrs['sha256'] = hashlib.sha256(raw).hexdigest()
        return self.el(parent, tag, attrs, b64)


def _pid(p):
    """Identifier of a processing entry: the pdata path (Bruker), else file/block/spectrum."""
    if p.get('path'):
        return p['path']
    return f"{p.get('file') or 'spectrum'}_b{p.get('block', 0)}_s{p.get('spectrum', p.get('index', 0))}"


def _fit_dimensions(p, shape, notes):
    """When the data hold fewer points than declared (a truncated file), describe the data that are there:
    sizes from the array, axes cut at the last point, and a note."""
    for d in p.get('dimensions') or []:
        ax_i = d.get('storage_axis', 0)
        if ax_i >= len(shape) or d.get('size') in (None, shape[ax_i]):
            continue
        n_decl, n = d['size'], int(shape[ax_i])
        notes.append(('spectrum truncated', f'{_pid(p)}: dimension {d.get("label")} holds {n} of the {n_decl} points declared'))
        d['size_declared'] = n_decl
        d['size'] = n
        for key in ('axis_ppm', 'axis_Hz'):
            ax = d.get(key)
            if ax and 'first' in ax and 'last' in ax and n_decl > 1:
                step = (ax['last'] - ax['first']) / (n_decl - 1)
                d[key] = {**ax, 'last': ax['first'] + step * (n - 1)}


def _is_spectrum(p):
    return bool(p.get('data')) and 'fid' not in str(p.get('kind') or '').lower()


def _files(doc):
    return {f['path']: f for f in doc['files']}


def _vendor_param_value(entry):
    t = entry.get('type')
    v = entry.get('value')
    if t == 'array':
        toks = [f'<{x}>' if isinstance(x, str) else num(x) for x in v]
        kinds = entry.get('element_types') or []
        base = 'xsd:string' if 'string' in kinds or 'word' in kinds else ('xsd:double' if 'float' in kinds else 'xsd:integer')
        lo, hi = entry['index_range']
        return ' '.join(toks), f'list of {base} [{lo}..{hi}]'
    if t == 'integer':
        return num(v), 'xsd:integer'
    if t == 'float':
        return num(v), 'xsd:double'
    if t == 'empty':
        return '', 'xsd:string'
    return str(v), 'xsd:string'


def write_nmrml(doc, base_dir=None, components='all', vendor_parameters=True, include_fid=True):
    """nmrML text for one JSON intermediate (dict). base_dir resolves external binaries.

    components: 'all' (every hypercomplex quadrant of 2D spectra) or 'real' (RR only).
    vendor_parameters: copy every parameter of the status parameter files (acqus, acqu2s,
                       procs, proc2s) into referenceableParamGroups as userParams.
    """
    ds = doc['dataset']
    acq = ds['acquisition']
    ndim = acq['dimensionality']
    if ndim == 0:
        raise WriterError('no spectrum or FID could be decoded from the source')
    if ndim not in (1, 2):
        raise WriterError(f'{ndim}D data are not covered by this writer (1D and 2D only)')
    two_d = ndim == 2
    files = _files(doc)
    raw_name = (acq.get('raw_data') or {}).get('file')
    has_raw = bool(raw_name and raw_name in files)
    # nmrML 1.0.rc1 requires fidData, so a document without raw data uses the extension schema
    # (X10, rule S-12) even when it is 1D. 'ext' selects schema version and vocabularies,
    # 'two_d' the element structure.
    ext = two_d or not has_raw
    V = adapter_for(doc)
    b = Builder(ext)
    b.adapter = V
    ET.register_namespace('', NS)
    ET.register_namespace('xsi', XSI)
    root = ET.Element(f'{{{NS}}}nmrML', {'version': VERSION_2D if ext else VERSION_1D,
                                f'{{{XSI}}}schemaLocation': SCHEMA_LOCATION_2D if ext else SCHEMA_LOCATION_1D,
                                'id': ncname(doc['source']['folder_name'])})
    cv_list = b.el(root, 'cvList')

    # fileDescription ------------------------------------------------------------------------
    fc = b.el(b.el(root, 'fileDescription'), 'fileContent')
    b.cv_param(fc, T.ACQ_PARAM_SET_2D if two_d else T.ACQ_PARAM_SET_1D)
    spectra = [p for p in ds['processing'] if _is_spectrum(p)]
    notes = list(V.notes())
    # spectra whose data cannot be decoded are left out (and said so) instead of failing the document
    readable = []
    for p in spectra:
        main = 'RR' if p['dimensionality'] > 1 else 'R'
        try:
            arr = V.load_component(p, main, base_dir)
            ok = arr is not None
        except Exception as e:                       # e.g. a 2rr shorter than its SI values
            ok = False
            notes.append(('spectrum not written', f'{_pid(p)}: {e}'))
        if ok:
            _fit_dimensions(p, arr.shape, notes)
            readable.append(p)
        elif not any(n == 'spectrum not written' and v.startswith(_pid(p)) for n, v in notes):
            notes.append(('spectrum not written', f'{_pid(p)}: no {main} component'))
    spectra = readable
    # a dimension without a nucleus (some JCAMP-DX headers) takes it from the spectrum, else the observe nucleus
    dims = acq['dimensions']
    by_label = {d.get('label'): d for p in ds['processing'] for d in p.get('dimensions') or []}
    for d in dims:
        if not (d.get('nucleus') or {}).get('symbol'):
            sym = ((by_label.get(d.get('label')) or {}).get('nucleus') or {}).get('symbol')
            if not sym and d.get('role') == 'direct':
                sym = acq.get('observe_nucleus') if isinstance(acq.get('observe_nucleus'), str) else (acq.get('observe_nucleus') or {}).get('symbol')
            if not sym and d.get('role') == 'direct' and ndim == 1:
                prog = (acq.get('pulse_program') or '').lower()
                guess = '1H' if re.search(r'proton|^1h|_1h|h1\b', prog) else ('13C' if re.search(r'carbon|^13c|_13c|c13\b', prog) else None)
                if guess:
                    sym = guess
                    notes.append(('nucleus inferred', f'{guess} from the pulse sequence name "{acq.get("pulse_program")}" '
                                                      '(the source does not state the observed nucleus)'))
            if sym:
                d['nucleus'] = {**(d.get('nucleus') or {}), 'symbol': sym}
    if not has_raw and not spectra:
        raise WriterError('the source holds neither raw data (fid/ser) nor a processed spectrum')
    if spectra:
        b.cv_param(fc, T.SPECTRUM_2D if two_d else T.SPECTRUM_1D)
    if not has_raw:
        b.cv_param(fc, T.RAW_DATA_NOT_AVAILABLE)
    exp_key = acq['experiment']['key']
    if two_d and exp_key in T.SPECTRUM_TYPE:
        b.cv_param(fc, T.SPECTRUM_TYPE[exp_key])
    # userParams after all cvParams (ParamGroupType order)
    if has_raw and V.fid_note and include_fid:
        b.user_param(fc, 'FID frequency sign convention', V.fid_note, 'xsd:string')
    for n_, t_ in notes:
        b.user_param(fc, n_, t_, 'xsd:string')
    ctx = doc.get('context') or {}
    if ctx.get('sample_label'):
        b.user_param(fc, 'sample label', ctx['sample_label'], 'xsd:string')
    b.user_param(fc, 'experiment', acq['experiment']['display_name'], 'xsd:string')

    # referenceableParamGroupList: vendor parameters ---------------------------------------------
    groups = V.parameter_groups(spectra) if vendor_parameters else []
    if groups:
        rpgl = b.el(root, 'referenceableParamGroupList')
        for gid, path, items in groups:
            g = b.el(rpgl, 'referenceableParamGroup', {'id': ncname(gid)})
            b.user_param(g, '_source_file', path, 'xsd:string')
            for name, value, vtype in items:
                b.user_param(g, name, value, vtype)

    # sourceFileList -------------------------------------------------------------------------
    sfl = b.el(root, 'sourceFileList')
    sf_id = {}
    for f in doc['files']:
        fid = ncname('file_' + f['path'].replace('/', '_'))
        sf_id[f['path']] = fid
        e = b.el(sfl, 'sourceFile', {'id': fid, 'name': f['path'].rsplit('/', 1)[-1], 'location': f['path'],
                                     'sha1': f['sha1']})
        b.cv_param(e, V.format_term)
        ft = V.file_terms(f)
        ft = [t for t in ft if ext or t.cv != 'NMR2D'] or [T.GENERIC_FILE]   # plain 1.0.rc1: released terms only
        for t in ft:
            b.cv_param(e, t)
        b.user_param(e, 'sha256', f['sha256'], 'xsd:string')
        b.user_param(e, 'file role', f['role'], 'xsd:string')

    # softwareList -----------------------------------------------------------------------------
    swl = b.el(root, 'softwareList')
    sw = acq.get('software') or {}
    sw_term, sw_version = V.software_info(sw)
    b.term(swl, 'software', sw_term, id=V.software_id, version=sw_version)
    # processing done with another program version (e.g. acquired in TopSpin 3.6, processed in 4.0)
    proc_sw = {}
    for p in spectra:
        s_ = p.get('software') or {}
        key = (s_.get('name'), s_.get('version'))
        if s_.get('version') and key != (sw.get('name'), sw.get('version')) and key not in proc_sw:
            proc_sw[key] = ncname(f'processing_{s_["name"]}_{s_["version"]}'.replace(' ', '_').replace('.', '_'))
            b.term(swl, 'software', V.software_term(s_), id=proc_sw[key], version=s_['version'])
    for p in spectra:
        s_ = p.get('software') or {}
        p['_software_ref'] = proc_sw.get((s_.get('name'), s_.get('version')), V.software_id)
    for t_, id_, ver_ in V.extra_software():
        b.term(swl, 'software', t_, id=id_, version=ver_)
    b.term(swl, 'software', T.NMR_SOFTWARE, id='nmrml2d', version=f'nmrml2d {__version__}')

    # instrumentConfigurationList ----------------------------------------------------------------
    inst = acq.get('instrument') or {}
    ic = b.el(b.el(root, 'instrumentConfigurationList'), 'instrumentConfiguration', {'id': 'instrument'})
    for t_ in V.instrument_terms(inst):
        b.cv_param(ic, t_)
    if inst.get('magnetic_field_T'):
        b.cv_param_unit(ic, T.FIELD_STRENGTH, round(inst['magnetic_field_T'], 6), T.TESLA)
    for label, key in (('instrument name', 'name'), ('spectrometer system', 'system'), ('probe', 'probe_name'),
                       ('probe identifier', 'probe_id'), ('1H frequency (MHz)', 'proton_frequency_MHz')):
        if inst.get(key) is not None:
            b.user_param(ic, label, inst[key])
    b.el(ic, 'softwareRef', {'ref': V.software_id})

    # acquisition --------------------------------------------------------------------------------
    a_parent = b.el(root, 'acquisition')
    if two_d:
        a_el = b.el(a_parent, 'acquisitionMultiD')
    else:
        a_el = b.el(a_parent, 'acquisition1D', {'id': 'acquisition', 'name': acq['experiment']['display_name']})
    aps = b.el(a_el, 'acquisitionParameterSet', {'numberOfSteadyStateScans': num(acq.get('number_of_dummy_scans', 0)),
                                                 'numberOfScans': num(acq.get('number_of_scans', 0))})
    b.el(aps, 'softwareRef', {'ref': V.software_id})
    b.term(aps, 'sampleContainer', T.SAMPLE_TUBE)
    b.value_unit(aps, 'sampleAcquisitionTemperature', acq.get('temperature_K'), T.KELVIN)
    if 'presaturation' in acq['experiment'].get('pulse_sequence_features', []):
        b.cv_param(aps, T.PRESAT, 'presaturation', tag='solventSuppressionMethod')
    b.value_unit(aps, 'spinningRate', acq.get('spinning_rate_Hz', 0), T.HERTZ)
    b.value_unit(aps, 'relaxationDelay', acq.get('relaxation_delay_s'), T.SECOND)
    ps = b.el(aps, 'pulseSequence')
    pst = _pulse_sequence_term(acq, two_d, ext)
    if pst:
        b.cv_param(ps, pst)
    b.user_param(ps, 'pulse program', acq.get('pulse_program'), 'xsd:string')
    for it in acq.get('pulse_program_parameters') or []:
        if 'value' in it and not isinstance(it['value'], list):
            unit = {'s': T.SECOND, 'us': T.MICROSECOND, 'Hz': T.HERTZ}.get(it.get('unit'))
            label = f'{it["symbol"]}: {it["description"]}' + (f' [{it["unit"]}]' if it.get('unit') and unit is None else '')
            b.user_param(ps, label, it['value'], 'xsd:string' if isinstance(it['value'], str) else 'xsd:double', unit)
    shapes = [p for p in files if files[p]['role'] == 'rf_shape']
    if shapes:
        b.el(aps, 'shapedPulseFile', {'ref': sf_id[sorted(shapes)[0]]})
    gd = (acq.get('digital_filter') or {}).get('group_delay_points')
    if gd is not None:
        b.value_unit(aps, 'groupDelay', gd, T.DIMENSIONLESS)
    refs = b.el(aps, 'acquisitionParameterRefList')
    for p in V.acquisition_parameter_files():
        if p in sf_id:
            b.el(refs, 'acquisitionParameterFileRef', {'ref': sf_id[p]})

    dims = acq['dimensions']
    _acq_dimension(b, aps, 'directDimensionParameterSet' if two_d else 'DirectDimensionParameterSet', dims[0], two_d)
    if two_d:
        enc = (dims[1].get('quadrature_detection') or {}).get('label')
        b.cv_param(aps, T.ENCODING.get(enc, T.ENCODING['undefined']), tag='encodingScheme')
        _acq_dimension(b, aps, 'indirectDimensionParameterSet', dims[1], two_d)

    if has_raw and include_fid:
        fid = V.load_fid(base_dir)
        if fid is None:
            raise WriterError(f'{raw_name}: the raw data could not be decoded')
        if two_d and fid.ndim == 1:
            fid = fid.reshape(1, -1)             # a 2D acquisition stopped after one row
        b.binary(a_el, 'fidData', fid, 'Complex128', shape=list(fid.shape), force_shape=two_d)
    elif has_raw:
        raise WriterError('fidData is required by the nmrML schema when the source holds raw data')

    # spectrumList -------------------------------------------------------------------------------
    if spectra:
        sl = b.el(root, 'spectrumList')
        one_d = [p for p in spectra if p['dimensionality'] == 1]
        multi = [p for p in spectra if p['dimensionality'] > 1] if two_d else []
        main_id = ncname(f'spectrum_{_pid(multi[0])}') if multi else None
        for p in one_d:
            _spectrum_1d(b, sl, doc, p, files, sf_id, base_dir, two_d, main_id)
        for p in multi:
            _spectrum_2d(b, sl, doc, p, files, sf_id, base_dir, components)

    # cvList last, so that it lists exactly the vocabularies used
    for cv_id, full, version, uri in (T.CV_LIST if ext else T.CV_LIST_1D):
        if cv_id in b.used_cvs:
            b.el(cv_list, 'cv', {'id': cv_id, 'fullName': full, 'version': version, 'URI': uri})
    ET.indent(root, space='  ')
    comment = (f'Generated by nmrml2d {__version__} from {V.name} data "{doc["source"]["folder_name"]}" '
               f'(manifest SHA-256 {doc["source"]["manifest_sha256"]}).')
    return '<?xml version="1.0" encoding="UTF-8"?>\n<!-- ' + comment + ' -->\n' + ET.tostring(root, encoding='unicode') + '\n'


def _pulse_sequence_term(acq, two_d, ext=False):
    key = acq['experiment']['key']
    if not two_d and ext:                 # 1D extension document (no raw data): NMR2D terms allowed
        return T.PULSE_SEQUENCE.get(key)
    prog = (acq.get('pulse_program') or '').lower()
    if two_d:
        for pattern, t in T.PULSE_SEQUENCE_BY_PROGRAM:
            if re.match(pattern, prog):
                return t
        return T.PULSE_SEQUENCE.get(key)
    return T.PULSE_SEQUENCE.get(key) if key in T.PULSE_SEQUENCE_1D_SAFE else None


def _acq_dimension(b, parent, tag, d, two_d):
    decoupled = bool(d.get('decoupling'))
    attrs = {'decoupled': 'true' if decoupled else 'false', 'numberOfDataPoints': num(d.get('time_domain_size', 0))}
    if two_d:
        attrs.update({'id': ncname('acq_' + d['label']), 'label': d['label']})
    e = b.el(parent, tag, attrs)
    sym = (d.get('nucleus') or {}).get('symbol')
    b.term(e, 'acquisitionNucleus', T.NUCLEUS.get(sym) or T.Term('CHEBI', '', sym or 'unknown'))
    b1 = (d.get('rf_field') or {}).get('B1_T')
    b.value_unit(e, 'effectiveExcitationField', b1, T.TESLA)
    b.value_unit(e, 'sweepWidth', d.get('spectral_width_Hz'), T.HERTZ)
    b.value_unit(e, 'pulseWidth', d.get('pulse_width_90_us'), T.MICROSECOND)
    b.value_unit(e, 'irradiationFrequency', d.get('carrier_frequency_MHz'), T.MEGAHERTZ)
    b.value_unit(e, 'irradiationFrequencyOffset', d.get('carrier_offset_Hz'), T.HERTZ)
    if decoupled:
        nuc = d['decoupling'][0].get('nucleus')
        if nuc in T.NUCLEUS:
            b.term(e, 'decouplingNucleus', T.NUCLEUS[nuc])
    sampling = (d.get('sampling') or {}).get('label')
    nus_effective = sampling == 'non-uniform_sampling' and not (d.get('nus') or {}).get('full_grid_acquired')
    b.term(e, 'samplingStrategy', T.NON_UNIFORM_SAMPLING if nus_effective else T.UNIFORM_SAMPLING)
    schedule = (d.get('nus') or {}).get('schedule')
    if two_d and schedule and d.get('increment_s'):
        # sampled evolution times (s) = grid index x increment (the nuslist indices are kept in the
        # sampling schedule file and the JSON intermediate)
        import numpy as _np
        b.binary(e, 'samplingTimePoints', _np.asarray(schedule, dtype=float) * d['increment_s'], 'Float64')
    if two_d:
        if d['role'] == 'direct':
            mode = (d.get('acquisition_mode') or {}).get('label')
            if mode in T.ACQUISITION_MODE:
                b.term(e, 'encodingMethod', T.ACQUISITION_MODE[mode])
            if d.get('dwell_time_s') is not None:
                b.value_unit(e, 'dwellTime', d['dwell_time_s'], T.SECOND)
        else:
            enc = (d.get('quadrature_detection') or {}).get('label')
            b.term(e, 'encodingMethod', T.ENCODING.get(enc, T.ENCODING['undefined']))
            if d.get('increment_s') is not None:
                b.value_unit(e, 'dwellTime', d['increment_s'], T.SECOND)
    return e


def _proc_params(b, parent, tag, d):
    e = b.el(parent, tag)
    ph = d.get('phase_correction') or {}
    if ph.get('zero_order_deg') is not None:
        b.value_unit(e, 'zeroOrderPhaseCorrection', ph['zero_order_deg'], T.DEGREE)
    if ph.get('first_order_deg') is not None:
        b.value_unit(e, 'firstOrderPhaseCorrection', ph['first_order_deg'], T.DEGREE)
    if d.get('reference_shift_Hz') is not None:
        b.value_unit(e, 'calibrationReferenceShift', d['reference_shift_Hz'], T.HERTZ)
    w = d.get('window_function') or {}
    wt = (w.get('type') or {}).get('label')
    if wt in T.WINDOW:
        we = b.el(e, 'windowFunction')
        b.term(we, 'windowFunctionMethod', T.WINDOW[wt])
        if wt in ('sine', 'qsine', 'sinc'):
            # TopSpin SSB is a divisor: the sine starts at pi/SSB (SSB = 2: cosine); SSB 0 or 1: pure sine
            ssb = w.get('sine_bell_shift', 0)
            angle = 180.0 / ssb if isinstance(ssb, (int, float)) and ssb >= 2 else 0.0
            b.cv_param(we, T.SINE_ANGLE, num(angle), tag='windowFunctionParameter')
        else:
            b.cv_param(we, T.LINE_BROADENING, w.get('line_broadening_Hz', 0), tag='windowFunctionParameter')
            if wt == 'gm':
                b.cv_param(we, T.GAUSS_MAX, w.get('gaussian_broadening', 0), tag='windowFunctionParameter')
    return e


def _proc_file_refs(b, spec_el, p, files, sf_id):
    paths = [x for x in b.adapter.processing_parameter_files(p) if x in sf_id]
    if paths:
        refs = b.el(spec_el, 'processingParameterFileRefList')
        for path in paths:
            b.el(refs, 'processingParameterFileRef', {'ref': sf_id[path]})


def _axis(b, parent, tag, d, unit_pref=None):
    unit = unit_pref or d.get('preferred_axis_unit', 'ppm')
    ax = d.get('axis_Hz' if unit == 'Hz' else 'axis_ppm') or {}
    t = T.HERTZ if unit == 'Hz' else T.PPM
    b.used_cvs.add(t.cv)
    return b.el(parent, tag, {'unitCvRef': t.cv, 'unitAccession': t.accession, 'unitName': t.name,
                              'startValue': num(ax['first']) if 'first' in ax else None,
                              'endValue': num(ax['last']) if 'last' in ax else None})


def _load_component(b, p, code, base_dir):
    return b.adapter.load_component(p, code, base_dir)


def _spectrum_1d(b, sl, doc, p, files, sf_id, base_dir, two_d, main_id):
    d = p['dimensions'][0]
    data = _load_component(b, p, 'R', base_dir)
    if data is None:
        return
    sid = ncname(f'spectrum_{_pid(p)}')
    s = b.el(sl, 'spectrum1D', {'numberOfDataPoints': num(data.size), 'id': sid,
                                'name': p.get('title') or _pid(p)})
    b.el(b.el(s, 'processingSoftwareRefList'), 'softwareRef', {'ref': p.get('_software_ref', b.adapter.software_id)})
    _proc_file_refs(b, s, p, files, sf_id)
    b.binary(s, 'spectrumDataArray', data, 'Float64', component='R' if two_d else None)
    _axis(b, s, 'xAxis', d, 'ppm')
    pps = b.el(s, 'processingParameterSet')
    if not p.get('projection'):
        b.term(pps, 'dataTransformationMethod', T.FOURIER_TRANSFORM)
    _proc_params(b, s, 'firstDimensionProcessingParameterSet', d)
    if two_d and p.get('projection') and main_id:
        pr = p['projection']
        spp = b.el(s, 'spectralProjectionParameterSet', {'projectionAxis': pr.get('axis'), 'sourceSpectrumRef': main_id})
        b.term(spp, 'projectionMethod', T.PROJECTION.get(pr.get('method'), T.PROJECTION['positive projection']))
    if two_d and p.get('history'):
        _history(b, s, p)
    if any(x.get('component') == 'I' for x in p['data']) and not two_d:
        s.append(ET.Comment(' The imaginary part (1i) is not representable in nmrML 1.0.rc1; '
                            'it is kept byte-exactly in the JSON intermediate. '))


def _spectrum_2d(b, sl, doc, p, files, sf_id, base_dir, components):
    dims = p['dimensions']            # [F2 (direct), F1]
    acq_dims = {d.get('label'): d for d in doc['dataset']['acquisition'].get('dimensions') or []}
    rr = _load_component(b, p, 'RR', base_dir)
    if rr is None:
        raise WriterError(f'{_pid(p)}: no RR component')
    sid = ncname(f'spectrum_{_pid(p)}')
    s = b.el(sl, 'spectrumMultiD', {'numberOfDataPoints': num(rr.size), 'id': sid, 'name': p.get('title') or _pid(p)})
    b.el(b.el(s, 'processingSoftwareRefList'), 'softwareRef', {'ref': p.get('_software_ref', b.adapter.software_id)})
    _proc_file_refs(b, s, p, files, sf_id)
    b.binary(s, 'spectrumDataArray', rr, 'Float64', shape=rr.shape, component='RR')
    _axis(b, s, 'xAxis', dims[0])
    pps = b.el(s, 'processingParameterSet')
    b.term(pps, 'dataTransformationMethod', T.FOURIER_TRANSFORM)
    _proc_params(b, s, 'firstDimensionProcessingParameterSet', dims[0])
    for d in dims[1:]:
        _proc_params(b, s, 'higherDimensionProcessingParameterSet', d)
    dl = b.el(s, 'spectrumDimensionList')
    for d in dims:
        de = b.el(dl, 'spectrumDimension', {
            'id': ncname(f'{sid}_{d["label"]}'), 'label': d['label'], 'role': d['role'],
            'arrayAxis': num(d['storage_axis']), 'numberOfDataPoints': num(d['size']),
            'acquisitionDimensionRef': ncname('acq_' + d['label'])})
        sym = (d.get('nucleus') or {}).get('symbol') or ((acq_dims.get(d.get('label')) or {}).get('nucleus') or {}).get('symbol')
        b.term(de, 'nucleus', T.NUCLEUS.get(sym) or T.Term('CHEBI', '', sym or ''))
        _axis(b, de, 'axis', d)
        b.value_unit(de, 'spectrometerFrequency', d.get('reference_frequency_MHz'), T.MEGAHERTZ)
        b.value_unit(de, 'spectralWidth', d.get('spectral_width_Hz'), T.HERTZ)
        if d.get('reference_shift_Hz') is not None:
            b.value_unit(de, 'referenceShift', d['reference_shift_Hz'], T.HERTZ)
    b.term(s, 'intensityValueType', T.VALUE_TYPE.get(p.get('value_type'), T.VALUE_TYPE['real (phase-sensitive)']))
    if components == 'all':
        for code in ('RI', 'IR', 'II'):
            arr = _load_component(b, p, code, base_dir)
            if arr is not None:
                b.binary(s, 'additionalSpectrumDataArray', arr, 'Float64', shape=arr.shape, component=code)
    if p.get('history'):
        _history(b, s, p)


STEP_TERMS = [
    (r'^Start of raw data processing', T.FOURIER_TRANSFORM),
    (r'^tilt', T.TILT), (r'^symj', T.SYMJ), (r'^sym', T.SYMMETRISATION),
    (r'^abs[12]?\b', T.BASELINE_POLYNOMIAL), (r'^(pk|apk)', T.ZERO_ORDER_PHASE),
    (r'^(xf2m|xf1m|mc)\b', T.MAGNITUDE_CALC),
]


# absolute paths in audit text name users and servers (e.g. "/opt/<user>/data/<account>/nmr"): quoted ones and
# bare Windows or Unix ones are replaced
_ABS_PATH = re.compile(r'"(?:[A-Za-z]:[\\/]|/)[^"]*"|(?<![\w.])(?:[A-Za-z]:\\|/(?:opt|home|Users|data|mnt|net|usr|var|tmp)/)\S*')


def _without_paths(text):
    return _ABS_PATH.sub(lambda m: '"[path removed]"' if m.group(0).startswith('"') else '[path removed]', text)


def _history(b, s, p):
    hl = b.el(s, 'processingStepList')
    for i, h in enumerate(p['history'], start=1):
        st = b.el(hl, 'processingStep', {'order': str(i), 'timestamp': h.get('when'), 'softwareRef': b.adapter.software_id,
                                         'resultMd5': h.get('data_md5')})
        action = h.get('action') or ''
        t = next((t for pat, t in STEP_TERMS if re.match(pat, action)), None)
        if t is not None:
            b.term(st, 'cvTerm', t)
        # a 'user comment' entry is free text typed at the instrument (often a user ID or name): kept in the
        # JSON intermediate, not copied into nmrML
        details = _without_paths(h['details']) if h.get('details') and not action.startswith('user comment') else None
        b.user_param(st, 'vendor action', action + (f' | {details}' if details else ''), 'xsd:string')
        b.user_param(st, 'vendor process', f'{h.get("process")} ({h.get("version")})', 'xsd:string')
