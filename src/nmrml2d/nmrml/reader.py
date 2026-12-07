"""Read nmrML documents (nmrML 1.0.rc1 and the 2D extension) into numpy arrays.

    import nmrml2d
    doc = nmrml2d.read('24001225.2D.nmrML')
    s = doc.spectrum                  # the main spectrum: the 2D one if there is one
    s.data                            # real part (RR), shape (F1 points, F2 points)
    f1, f2 = s.axes                   # in array order: s.data[i, j] lies at (f1.values()[i], f2.values()[j])
    f2.unit, f2.nucleus, f2.values()  # 'ppm', '1H', the chemical shift of every point
    s.component('RI')                 # another hypercomplex component
    doc.fid.data                      # raw FIDs, complex, shape (rows, complex points)
    doc.acquisition.dimensions        # nucleus, sweep width, frequency, dwell time, ... per dimension
    doc.parameters('bruker_acqus')    # vendor parameters, typed

Binary arrays are decoded when first used and then cached. With verify=True (the default) each one
is checked against its encodedLength and sha256 attributes when present (rules S-8, S-9).

The reader also accepts nmrML files from other writers: byteFormat in any letter case, zlib, raw
deflate or gzip compression, `UO_0000169`-style unit accessions, 1D spectra stored as complex values,
and FIDs stored as interleaved real/imaginary pairs (both reported in Document.warnings).
It does not validate: use nmrml2d.nmrml.validate.validate_nmrml for that.
"""
import base64
import hashlib
import io
import os
import re
import zlib
from xml.etree import ElementTree as ET

import numpy as np

__all__ = ['read', 'ReadError', 'Document', 'Acquisition', 'AcquisitionDimension', 'FID', 'Spectrum', 'Axis',
           'BinaryArray']


class ReadError(ValueError):
    """The document cannot be read: malformed XML, an undecodable array, or a failed checksum."""


# --- small helpers over namespaced or plain elements ---------------------------------------------

def _local(tag):
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ''


def _kids(el, name=None):
    if el is None:
        return []
    return [c for c in el if name is None or _local(c.tag) == name]


def _kid(el, *names):
    for name in names:
        for c in _kids(el, name):
            return c
    return None


def _float(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _int(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        f = _float(text)
        return int(f) if f is not None and f == int(f) else None


def _value(el):
    return _float(el.get('value')) if el is not None else None


def _unit(el):
    """'ppm', 'Hz' or the unit name as written, from unitAccession (UO:… or UO_…) or unitName."""
    if el is None:
        return None
    acc = (el.get('unitAccession') or '').replace('_', ':')
    name = (el.get('unitName') or '').strip()
    if acc == 'UO:0000169' or name.lower() in ('parts per million', 'ppm'):
        return 'ppm'
    if acc == 'UO:0000106' or name.lower() in ('hertz', 'hz'):
        return 'Hz'
    return name or acc or None


_ELEMENTS = {'hydrogen': 'H', 'helium': 'He', 'lithium': 'Li', 'boron': 'B', 'carbon': 'C', 'nitrogen': 'N',
             'oxygen': 'O', 'fluorine': 'F', 'sodium': 'Na', 'aluminium': 'Al', 'aluminum': 'Al', 'silicon': 'Si',
             'phosphorus': 'P', 'sulfur': 'S', 'chlorine': 'Cl', 'potassium': 'K', 'vanadium': 'V', 'cobalt': 'Co',
             'selenium': 'Se', 'cadmium': 'Cd', 'tin': 'Sn', 'xenon': 'Xe', 'platinum': 'Pt', 'mercury': 'Hg',
             'lead': 'Pb'}


def _nucleus(el):
    """'1H', '13C', … from a ChEBI atom term name ('protium atom', 'carbon-13 atom'); the name if unknown."""
    if el is None:
        return None
    name = (el.get('name') or '').strip()
    low = name.lower()
    if low in ('protium atom', 'proton', 'hydrogen atom', 'hydrogen-1 atom'):
        return '1H'
    if low in ('deuterium atom', 'hydrogen-2 atom'):
        return '2H'
    m = re.fullmatch(r'([a-z]+)-(\d+)(?: atom)?', low)
    if m and m.group(1) in _ELEMENTS:
        return m.group(2) + _ELEMENTS[m.group(1)]
    return name or None


# --- binary arrays -------------------------------------------------------------------------------

# byteFormat (lower case, letters and digits only) -> (numpy dtype, little-endian, complex)
_FORMATS = {
    'complex128': ('<c16', True), 'complex64': ('<c8', True), 'complex32int': ('<i2', True),
    'float64': ('<f8', False), 'double': ('<f8', False), 'real64': ('<f8', False),
    'float32': ('<f4', False), 'float': ('<f4', False), 'real32': ('<f4', False),
    'integer64': ('<i8', False), 'int64': ('<i8', False), 'integer32': ('<i4', False), 'int32': ('<i4', False),
    'integer16': ('<i2', False), 'int16': ('<i2', False),
}


def _inflate(raw):
    for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS, zlib.MAX_WBITS | 16):      # zlib (nmrML), raw deflate, gzip
        try:
            return zlib.decompress(raw, wbits)
        except zlib.error:
            continue
    raise ReadError('the array is marked compressed but is not zlib, deflate or gzip data')


class BinaryArray:
    """One binary array element (fidData, spectrumDataArray, …), decoded on first use."""

    def __init__(self, element, verify=True, where=None):
        self.element = element
        self.where = where or _local(element.tag)
        self.byte_format = element.get('byteFormat')
        shape = element.get('arrayShape')
        self.shape = tuple(int(x) for x in shape.split()) if shape else None
        self.component = element.get('dataComponent')
        self.sha256 = element.get('sha256')
        self.compressed = (element.get('compressed') or '').lower() in ('true', '1')
        key = re.sub(r'[^a-z0-9]', '', (self.byte_format or '').lower())
        # an unknown byteFormat fails only when the array is decoded, so the metadata stay readable
        self.dtype, self.is_complex = (np.dtype(_FORMATS[key][0]), _FORMATS[key][1]) if key in _FORMATS else (None, False)
        self._verify = verify
        self._values = None

    def values(self):
        """The stored values as a flat array: complex128 for complex formats, float64 otherwise."""
        if self._values is None:
            if self.dtype is None:
                raise ReadError(f'{self.where}: unsupported byteFormat "{self.byte_format}"')
            text = ''.join((self.element.text or '').split())
            declared = self.element.get('encodedLength')
            if self._verify and declared is not None and _int(declared) != len(text):
                raise ReadError(f'{self.where}: encodedLength {declared} != {len(text)} base64 characters')
            try:
                raw = base64.b64decode(text, validate=True)
            except ValueError as e:
                raise ReadError(f'{self.where}: invalid base64 ({e})') from None
            if self.compressed:
                raw = _inflate(raw)
            if self._verify and self.sha256 and hashlib.sha256(raw).hexdigest() != self.sha256.lower():
                raise ReadError(f'{self.where}: SHA-256 of the decoded array does not match the sha256 attribute')
            if len(raw) % self.dtype.itemsize:
                raise ReadError(f'{self.where}: {len(raw)} bytes is not a whole number of {self.byte_format} values')
            v = np.frombuffer(raw, dtype=self.dtype)
            if self.is_complex and self.dtype.kind != 'c':          # integer pairs -> complex
                v = v.astype(np.float64)
                v = v[0::2] + 1j * v[1::2]
            self._values = v.astype(np.complex128 if self.is_complex else np.float64)   # native, writable copy
        return self._values

    def array(self):
        """values() in the declared arrayShape (row-major), or flat when no shape is declared."""
        v = self.values()
        if self.shape is None:
            return v
        if int(np.prod(self.shape)) != v.size:
            raise ReadError(f'{self.where}: arrayShape {" x ".join(map(str, self.shape))} does not match '
                            f'{v.size} decoded values')
        return v.reshape(self.shape)

    def __repr__(self):
        shape = 'x'.join(map(str, self.shape)) if self.shape else '?'
        return f'BinaryArray({self.where}, {self.byte_format}, shape {shape})'


# --- document model ------------------------------------------------------------------------------

class Axis:
    """One axis of a spectrum. Points are equally spaced from `start` (index 0) to `end` (last index)."""

    def __init__(self, size, unit=None, start=None, end=None, label=None, role=None, nucleus=None,
                 spectrometer_frequency=None, spectral_width=None, reference_shift=None, acquisition_dimension=None):
        self.size = size                                      # number of points
        self.unit = unit                                      # 'ppm', 'Hz', or the unit as written
        self.start, self.end = start, end                     # value at the first and the last point
        self.label = label                                    # 'F2', 'F1', … (None for a plain 1D spectrum)
        self.role = role                                      # 'direct' or 'indirect'
        self.nucleus = nucleus                                # '1H', '13C', …
        self.spectrometer_frequency = spectrometer_frequency  # MHz at 0 ppm (2D documents)
        self.spectral_width = spectral_width                  # Hz covered by the points (2D documents)
        self.reference_shift = reference_shift                # Hz, e.g. Bruker SR (2D documents)
        self.acquisition_dimension = acquisition_dimension    # AcquisitionDimension it was transformed from

    def values(self):
        """The axis value of every point (numpy array); point indices when the file gives no scale."""
        if self.start is None or self.end is None:
            return np.arange(self.size, dtype=np.float64)
        return np.linspace(self.start, self.end, self.size)

    def __repr__(self):
        scale = f'{self.start:g} .. {self.end:g} {self.unit or ""}'.rstrip() if self.start is not None else 'no scale'
        name = ' '.join(x for x in (self.label, self.nucleus) if x)
        return f'Axis({name + ", " if name else ""}{self.size} points, {scale})'


class AcquisitionDimension:
    """One time-domain dimension of the acquisition (direct first, then the indirect ones)."""

    def __init__(self, element, role, verify):
        self.element = element
        self.role = role
        self.id = element.get('id')
        self.label = element.get('label')
        self.size = _int(element.get('numberOfDataPoints'))            # as written (Bruker TD: real values)
        self.nucleus = _nucleus(_kid(element, 'acquisitionNucleus'))
        self.decoupled = (element.get('decoupled') or '').lower() == 'true'
        self.decoupling_nucleus = _nucleus(_kid(element, 'decouplingNucleus'))
        self.sweep_width = _value(_kid(element, 'sweepWidth'))         # Hz
        self.frequency = _value(_kid(element, 'irradiationFrequency'))  # MHz (carrier)
        self.offset = _value(_kid(element, 'irradiationFrequencyOffset'))  # Hz
        self.dwell_time = _value(_kid(element, 'dwellTime'))           # s
        self.pulse_width = _value(_kid(element, 'pulseWidth'))         # µs as written
        enc, smp = _kid(element, 'encodingMethod'), _kid(element, 'samplingStrategy')
        self.encoding = enc.get('name') if enc is not None else None
        self.sampling = smp.get('name') if smp is not None else None
        st = _kid(element, 'samplingTimePoints')
        self._sampling_times = BinaryArray(st, verify, f'{self.label or role} samplingTimePoints') if st is not None else None

    @property
    def sampling_times(self):
        """Sampled evolution times in seconds (non-uniform sampling), or None."""
        return self._sampling_times.values() if self._sampling_times is not None else None

    def __repr__(self):
        bits = [self.label or self.role, self.nucleus, f'{self.size} points' if self.size else None,
                f'SW {self.sweep_width:g} Hz' if self.sweep_width else None]
        return f'AcquisitionDimension({", ".join(b for b in bits if b)})'


class Acquisition:
    """acquisition1D or acquisitionMultiD: parameters common to all dimensions, and the dimensions."""

    def __init__(self, element, verify):
        self.element = element
        self.multidimensional = _local(element.tag) == 'acquisitionMultiD'
        aps = _kid(element, 'acquisitionParameterSet')
        self.dimensions = []
        self.scans = self.dummy_scans = self.temperature = self.relaxation_delay = None
        self.pulse_sequence = self.pulse_program = self.encoding_scheme = self.group_delay = None
        if aps is None:
            return
        self.scans = _int(aps.get('numberOfScans'))
        self.dummy_scans = _int(aps.get('numberOfSteadyStateScans'))
        t = _kid(aps, 'sampleAcquisitionTemperature')
        self.temperature = _value(t)                                          # kelvin
        if self.temperature is not None and 'celsius' in (t.get('unitName') or '').lower():
            self.temperature += 273.15
        self.relaxation_delay = _value(_kid(aps, 'relaxationDelay'))         # s
        ps = _kid(aps, 'pulseSequence')
        term = _kid(ps, 'cvParam')
        self.pulse_sequence = term.get('name') if term is not None else None
        for u in _kids(ps, 'userParam'):
            if u.get('name') == 'pulse program':
                self.pulse_program = u.get('value')
        es = _kid(aps, 'encodingScheme')
        self.encoding_scheme = es.get('name') if es is not None else None
        self.group_delay = _value(_kid(aps, 'groupDelay'))                   # points
        direct = _kid(aps, 'directDimensionParameterSet', 'DirectDimensionParameterSet')
        if direct is not None:
            self.dimensions.append(AcquisitionDimension(direct, 'direct', verify))
        for d in _kids(aps, 'indirectDimensionParameterSet'):
            self.dimensions.append(AcquisitionDimension(d, 'indirect', verify))

    def __repr__(self):
        return f'Acquisition({self.pulse_program or self.pulse_sequence or "?"}, {len(self.dimensions)} dimension(s))'


class FID:
    """Raw time-domain data: one row per FID, complex points along the last axis."""

    def __init__(self, element, acquisition, verify, warnings):
        self.array = BinaryArray(element, verify, 'fidData')
        self.acquisition = acquisition
        self.dimensions = acquisition.dimensions
        self.group_delay = acquisition.group_delay
        self._warnings = warnings
        self._data = None

    @property
    def data(self):
        """complex128 array: (complex points,) for 1D; (rows, complex points) for 2D, in acquisition order."""
        if self._data is None:
            a = self.array
            v = a.values()
            if not a.is_complex:
                self._warnings.append(f'fidData: byteFormat {a.byte_format} is not complex; values read as '
                                      'interleaved real/imaginary pairs')
                v = v[0::2] + 1j * v[1::2]
            shape = a.shape
            if shape is not None:
                if int(np.prod(shape)) != v.size:
                    raise ReadError(f'fidData: arrayShape {" x ".join(map(str, shape))} does not match '
                                    f'{v.size} complex points')
                v = v.reshape(shape)
            self._data = v
        return self._data

    def __repr__(self):
        shape = 'x'.join(map(str, self.array.shape)) if self.array.shape else '1D'
        return f'FID({shape}, {self.array.byte_format})'


class Spectrum:
    """A processed spectrum (spectrum1D or spectrumMultiD).

    axes are in array order (slowest first), so data.shape[i] == axes[i].size; for 2D data the
    direct dimension is the last axis. data is the all-real component ('RR' in 2D, 'R' in 1D).
    """

    def __init__(self, element, doc, verify):
        self.element = element
        self.id = element.get('id')
        self.name = element.get('name')
        self.multidimensional = _local(element.tag) == 'spectrumMultiD'
        self.number_of_points = _int(element.get('numberOfDataPoints'))
        vt = _kid(element, 'intensityValueType')
        self.value_type = vt.get('name') if vt is not None else None       # 'real value type', 'magnitude value type', …
        pr = _kid(element, 'spectralProjectionParameterSet')
        self.projection = None
        if pr is not None:
            method = _kid(pr, 'projectionMethod')
            self.projection = {'axis': pr.get('projectionAxis'), 'source': pr.get('sourceSpectrumRef'),
                               'method': method.get('name') if method is not None else None}
        self._doc, self._verify = doc, verify
        self._arrays = {}                        # component code -> BinaryArray
        self._decoded = {}                       # component code -> ndarray
        main = _kid(element, 'spectrumDataArray')
        if main is not None:
            self._arrays[main.get('dataComponent') or ('RR' if self.multidimensional else 'R')] = \
                BinaryArray(main, verify, f'{self.id or "spectrum"} spectrumDataArray')
        for i, e in enumerate(_kids(element, 'additionalSpectrumDataArray')):
            self._arrays[e.get('dataComponent') or f'extra{i + 1}'] = \
                BinaryArray(e, verify, f'{self.id or "spectrum"} additionalSpectrumDataArray')
        self.axes = self._axes_multid() if self.multidimensional else self._axes_1d()

    # axes ---------------------------------------------------------------------------------------
    def _axes_multid(self):
        dims = _kids(_kid(self.element, 'spectrumDimensionList'), 'spectrumDimension')
        acq = {d.id: d for d in self._doc.acquisition.dimensions} if self._doc.acquisition else {}
        out = []
        for i, d in enumerate(dims):
            ax = _kid(d, 'axis')
            pos = _int(d.get('arrayAxis'))
            out.append(((pos is None, pos if pos is not None else 0, i), Axis(
                _int(d.get('numberOfDataPoints')), _unit(ax), _float(ax.get('startValue')) if ax is not None else None,
                _float(ax.get('endValue')) if ax is not None else None, label=d.get('label'), role=d.get('role'),
                nucleus=_nucleus(_kid(d, 'nucleus')), spectrometer_frequency=_value(_kid(d, 'spectrometerFrequency')),
                spectral_width=_value(_kid(d, 'spectralWidth')), reference_shift=_value(_kid(d, 'referenceShift')),
                acquisition_dimension=acq.get(d.get('acquisitionDimensionRef')))))
        if out:
            return [a for _, a in sorted(out, key=lambda t: t[0])]
        # no spectrumDimensionList (not from this writer): sizes from arrayShape, scale only for xAxis
        main = self._arrays.get('RR') or next(iter(self._arrays.values()), None)
        shape = main.shape if main is not None and main.shape else ()
        axes = [Axis(n) for n in shape]
        x = _kid(self.element, 'xAxis')
        if axes and x is not None:
            axes[-1] = Axis(shape[-1], _unit(x), _float(x.get('startValue')), _float(x.get('endValue')), role='direct')
        return axes

    def _axes_1d(self):
        x = _kid(self.element, 'xAxis')
        n = self.number_of_points
        label = self.projection['axis'] if self.projection else None
        if x is None:
            return [Axis(n, role='direct', label=label)]
        return [Axis(n, _unit(x), _float(x.get('startValue')), _float(x.get('endValue')), role='direct', label=label)]

    # data ---------------------------------------------------------------------------------------
    @property
    def components(self):
        """Component codes present: 'RR', 'RI', 'IR', 'II' for 2D; 'R' (and 'I' for complex 1D data)."""
        if not self.multidimensional and self._decoded:
            return list(self._decoded)
        if not self.multidimensional and 'R' in self._arrays and self._arrays['R'].is_complex:
            return ['R', 'I'] + [c for c in self._arrays if c != 'R']
        return list(self._arrays)

    @property
    def data(self):
        """The all-real component as a float64 array shaped like the axes."""
        return self.component('RR' if self.multidimensional else 'R')

    def component(self, code):
        """One component by code ('RR', 'RI', 'IR', 'II'; 'R' or 'I' for 1D)."""
        if code not in self._decoded:
            if self.multidimensional:
                if code not in self._arrays:
                    raise KeyError(f'{self.id}: no {code} component (present: {", ".join(self._arrays) or "none"})')
                self._decoded[code] = self._arrays[code].array()
            else:
                self._load_1d()
                if code not in self._decoded:
                    raise KeyError(f'{self.id}: no {code} component (present: {", ".join(self._decoded) or "none"})')
        return self._decoded[code]

    def _load_1d(self):
        a = self._arrays.get('R')
        if a is None:
            raise KeyError(f'{self.id}: the spectrum holds no data array')
        v = a.values()
        if a.is_complex:
            re_, im_ = v.real.copy(), v.imag.copy()
            if _kid(self.element, 'xAxis') is None and (xy := _xy_pairs(re_, im_)):
                x, y = xy                         # non-standard: (x, y) pairs stored as "complex" values
                self._doc.warnings.append(f'{self.id}: no xAxis; the complex values are read as (x, y) pairs')
                old = self.axes[0]
                self.axes = [Axis(len(x), None, float(x[0]), float(x[-1]), label=old.label, role='direct',
                                  nucleus=old.nucleus, acquisition_dimension=old.acquisition_dimension)]
                self._decoded['R'] = y
            else:
                self._decoded['R'], self._decoded['I'] = re_, im_
        else:
            self._decoded['R'] = v
        n, ax = self._decoded['R'].size, self.axes[0]
        if ax.size != n:
            if ax.size is not None:
                self._doc.warnings.append(f'{self.id}: numberOfDataPoints says {ax.size}, the array holds {n} values')
            ax.size = n

    def __repr__(self):
        kind = ' x '.join(str(a.size) for a in self.axes)
        what = f'projection along {self.projection["axis"]}' if self.projection else ('2D' if self.multidimensional else '1D')
        return f'Spectrum({self.id}, {what}, {kind}, components {"/".join(self._arrays) or "none"})'


def _xy_pairs(re_, im_):
    n = re_.size
    if n < 8:
        return None

    def linear(v):
        d = (v[-1] - v[0]) / (n - 1)
        if not abs(d) > 0:
            return False
        return all(abs(v[i] - (v[0] + d * i)) <= abs(d) * 0.5 for i in (1, n >> 2, n >> 1, (3 * n) >> 2, n - 2))

    if linear(re_):
        return re_, im_
    if linear(im_):
        return im_, re_
    return None


def _typed(value, value_type):
    t = (value_type or '').strip()
    if t.startswith('list of'):
        toks = [a if a is not None and a != '' else b for a, b in re.findall(r'<([^>]*)>|(\S+)', value or '')]
        if 'string' in t:
            return toks
        conv = int if 'integer' in t else float
        try:
            return [conv(x) for x in toks]
        except ValueError:
            return toks
    if t == 'xsd:integer':
        return _int(value) if _int(value) is not None else value
    if t in ('xsd:double', 'xsd:float', 'xsd:decimal'):
        f = _float(value)
        return f if f is not None else value
    return value


class Document:
    """An nmrML document. Every element is also reachable through `root` (an ElementTree element)."""

    def __init__(self, root, source=None, verify=True):
        if _local(root.tag) != 'nmrML':
            raise ReadError(f'the root element is <{_local(root.tag)}>, not <nmrML>')
        self.root = root
        self.source = source
        self.version = root.get('version')
        self.extension = bool(self.version) and not self.version.startswith('1.0')   # uses the 2D extension
        self.warnings = []
        fc = _kid(_kid(root, 'fileDescription'), 'fileContent')
        self.terms = [c.get('name') for c in _kids(fc, 'cvParam')]           # fileContent terms
        self.notes = {u.get('name'): u.get('value') for u in _kids(fc, 'userParam')}
        self.raw_data_available = not any(c.get('accession') == 'NMR2D:0000102' for c in _kids(fc, 'cvParam'))
        self.software = [{'id': s.get('id'), 'name': s.get('name'), 'version': s.get('version')}
                         for s in _kids(_kid(root, 'softwareList'), 'software')]
        self.source_files = [{'name': f.get('name'), 'location': f.get('location'), 'sha1': f.get('sha1')}
                             for f in _kids(_kid(root, 'sourceFileList'), 'sourceFile')]
        self.instrument = {}
        for ic in _kids(_kid(root, 'instrumentConfigurationList'), 'instrumentConfiguration'):
            for c in _kids(ic):
                if _local(c.tag) in ('cvParam', 'cvParamWithUnit', 'userParam'):
                    self.instrument.setdefault(c.get('name'), c.get('value'))
        acq_el = _kid(_kid(root, 'acquisition'), 'acquisition1D', 'acquisitionMultiD')
        self.acquisition = Acquisition(acq_el, verify) if acq_el is not None else None
        fid_el = _kid(acq_el, 'fidData') if acq_el is not None else None
        self.fid = FID(fid_el, self.acquisition, verify, self.warnings) if fid_el is not None else None
        self.spectra = [Spectrum(s, self, verify) for s in _kids(_kid(root, 'spectrumList'))
                        if _local(s.tag) in ('spectrum1D', 'spectrumMultiD')]
        self._link_nuclei()

    def _link_nuclei(self):
        # 1D spectra state no nucleus: a projection takes the nucleus of the 2D dimension it keeps, and the
        # spectrum of a 1D acquisition the direct acquisition nucleus (other 1D spectra in a 2D document stay unknown)
        by_id = {s.id: s for s in self.spectra}
        acq = self.acquisition
        direct = acq.dimensions[0] if acq and acq.dimensions and not acq.multidimensional else None
        for s in self.spectra:
            if s.multidimensional or not s.axes:
                continue
            ax = s.axes[0]
            if s.projection:
                src = by_id.get(s.projection['source'])
                match = [a for a in (src.axes if src else []) if a.label == s.projection['axis']]
                if match:
                    ax.nucleus = match[0].nucleus
                    ax.acquisition_dimension = match[0].acquisition_dimension
            elif direct is not None:
                ax.nucleus, ax.acquisition_dimension = direct.nucleus, direct

    @property
    def spectrum(self):
        """The main spectrum: the first 2D spectrum, else the first 1D spectrum that is not a projection."""
        for s in self.spectra:
            if s.multidimensional:
                return s
        for s in self.spectra:
            if not s.projection:
                return s
        return self.spectra[0] if self.spectra else None

    @property
    def sample_label(self):
        return self.notes.get('sample label')

    @property
    def experiment(self):
        return self.notes.get('experiment')

    @property
    def parameter_groups(self):
        """Ids of the vendor parameter groups (e.g. 'bruker_acqus', 'bruker_pdata_1_procs', 'varian_procpar')."""
        return [g.get('id') for g in _kids(_kid(self.root, 'referenceableParamGroupList'), 'referenceableParamGroup')]

    def parameters(self, group):
        """Vendor parameters of one group as {name: value}, typed from valueType (int, float, str or list)."""
        for g in _kids(_kid(self.root, 'referenceableParamGroupList'), 'referenceableParamGroup'):
            if g.get('id') == group:
                out = {}
                for p in _kids(g, 'userParam'):
                    out.setdefault(p.get('name'), _typed(p.get('value'), p.get('valueType')))
                return out
        raise KeyError(f'no parameter group "{group}" (present: {", ".join(self.parameter_groups) or "none"})')

    def __repr__(self):
        what = ', '.join(repr(s) for s in self.spectra) or 'no spectra'
        name = os.path.basename(self.source) if isinstance(self.source, str) else 'nmrML'
        return f'Document({name}, version {self.version}, {"FID, " if self.fid else ""}{what})'


def read(source, verify=True):
    """Read an nmrML document.

    source: a file path, an open binary file, bytes, or the XML text itself (e.g. from write_nmrml).
    verify: check every decoded array against its encodedLength and sha256 attributes (when present)
            and raise ReadError on a mismatch.
    Returns a Document; arrays are decoded on first access.
    """
    try:
        if isinstance(source, bytes):
            root, name = ET.parse(io.BytesIO(source)).getroot(), None
        elif isinstance(source, str) and source.lstrip().startswith('<'):
            root, name = ET.fromstring(source), None
        elif isinstance(source, (str, os.PathLike)):
            root, name = ET.parse(os.fspath(source)).getroot(), os.fspath(source)
        else:
            root, name = ET.parse(source).getroot(), getattr(source, 'name', None)
    except ET.ParseError as e:
        raise ReadError(f'not well-formed XML: {e}') from None
    return Document(root, name, verify)
