"""Convert one vendor dataset folder into an nmrML file.

Output extension follows the data:
  1D dataset  ->  <name>.nmrML      an nmrML 1.0.rc1 document (official schema)
  2D dataset  ->  <name>.2D.nmrML   an nmrML 2D extension document. It keeps the .nmrML extension
                                    because the 2D schema is a superset of 1.0.rc1 (the file is
                                    nmrML); the .2D infix marks the use of the 2D extension

Stages, each logged:
  1. parse     vendor folder -> intermediate (errors after reading are recorded, not raised)
  2. json      write the intermediate to disk
  3. nmrml     write the nmrML document to a temporary file next to the output
  4. validate  XML Schema + CV terms + 2D semantic rules, with array checksums (deep)
  5. finalize  move the temporary file into place (an existing file is replaced only now)

Files (<base> = output folder + dataset name, or the name given with -o without its extension):
  output  <base>.nmrML or <base>.2D.nmrML. Never left half-written.
  json    kept at json_path when one is given; otherwise a temporary file that is deleted on
          success and kept as <base>.json on failure (a dated name is used rather than
          overwriting an existing file).
  log     on failure: <base>.log (or log_path); on success only when log_path is given.
"""
import datetime
import io
import logging
import os
import platform
import sys
import time
import traceback
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .bruker import load_dictionary, write_json
from .formats import detect, find_experiments, parse_dataset

EXTENSION_1D = '.nmrML'
EXTENSION_2D = '.2D.nmrML'
# extensions removed from a name given with -o before the right one is added (longest first)
KNOWN_EXTENSIONS = ('.2d.nmrml', '.nmrml.2d', '.nmrml2d', '.nmrml', '.xml')


def extension_for(ndim):
    return EXTENSION_2D if ndim and ndim > 1 else EXTENSION_1D


@dataclass
class ConvertResult:
    ok: bool
    input: str
    output: str = None                 # the nmrML file written (None unless ok)
    json: str = None                   # intermediate JSON that was kept (None if deleted / never written)
    log: str = None                    # log file written (None if not written)
    failed_stage: str = None
    error: str = None
    experiment: str = None
    dimensionality: int = None
    warnings: list = field(default_factory=list)
    integrity_failures: list = field(default_factory=list)
    validation_errors: list = field(default_factory=list)
    seconds: float = 0.0

    def as_dict(self):
        return dict(self.__dict__)


class ConversionError(Exception):
    def __init__(self, stage, message, details=()):
        super().__init__(message)
        self.stage = stage
        self.details = list(details)


def output_base(input_dir, output=None):
    """Output path without extension: ./<folder> by default; <dir>/<folder> for a folder (existing,
    or given with a trailing '/'); otherwise the given name without a known nmrML/XML extension."""
    name = os.path.basename(os.path.normpath(str(input_dir)))
    if os.path.isfile(str(input_dir)) and name.lower().endswith(('.jdx', '.dx', '.jcamp')):
        name = os.path.splitext(name)[0]
    if output is None:
        return Path.cwd() / name
    out = Path(output)
    if out.is_dir() or str(output).endswith((os.sep, '/')):
        return out / name
    lower = out.name.lower()
    for ext in KNOWN_EXTENSIONS:
        if lower.endswith(ext) and len(lower) > len(ext):
            return out.with_name(out.name[:-len(ext)])
    return out


def resolve_output(input_dir, output=None, ndim=1):
    """Full output path for a dataset of the given dimensionality."""
    base = output_base(input_dir, output)
    return base.with_name(base.name + extension_for(ndim))


def _sibling(base, suffix):
    return base.with_name(base.name + suffix)


def _free_name(path):
    """path itself if it does not exist, else path with a UTC timestamp (and a counter) added."""
    path = Path(path)
    if not path.exists():
        return path
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    candidate = path.with_name(f'{path.stem}.failed-{stamp}{path.suffix}')
    n = 1
    while candidate.exists():
        candidate = path.with_name(f'{path.stem}.failed-{stamp}-{n}{path.suffix}')
        n += 1
    return candidate


class _RunLog:
    """Collects the run's log in memory; written to a file only when needed."""

    def __init__(self, echo):
        self.buffer = io.StringIO()
        self.logger = logging.getLogger(f'nmrml2d.convert.{uuid.uuid4().hex}')
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False
        h = logging.StreamHandler(self.buffer)
        h.setFormatter(logging.Formatter('%(asctime)s %(levelname)-7s %(message)s', '%H:%M:%S'))
        self.logger.addHandler(h)
        self.handlers = [h]
        if echo:
            c = logging.StreamHandler(sys.stderr)
            c.setLevel(logging.INFO)
            c.setFormatter(logging.Formatter('%(message)s'))
            self.logger.addHandler(c)
            self.handlers.append(c)

    def write(self, path, header, footer):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(header + '\n' + self.buffer.getvalue() + '\n' + footer + '\n', encoding='utf-8')
        return str(path)

    def close(self):
        for h in self.handlers:
            self.logger.removeHandler(h)


def _versions():
    out = [f'python {platform.python_version()}']
    for mod in ('numpy', 'lxml', 'rdflib', 'pyshacl'):
        try:
            m = __import__(mod)
            out.append(f'{mod} {getattr(m, "__version__", "?")}')
        except ImportError:
            out.append(f'{mod} not installed')
    return ', '.join(out)


def convert_dataset(input_dir, output=None, json_path=None, log_path=None, dictionary=None, context=None,
                    components='all', vendor_parameters=True, validate=True, strict=False, echo=False,
                    command=None):
    """Convert one vendor experiment folder to <name>.nmrML (1D) or <name>.2D.nmrML (2D).
    Returns a ConvertResult; conversion problems are reported in the result (and the log), not raised.

    output:      file name (its extension is replaced by the right one) or folder; default ./<folder>.
    json_path:   keep the intermediate here (a folder gets <name>.json); None = temporary.
    log_path:    always write the log here; None = <name>.log, on failure only.
    dictionary:  dataset dictionary CSV (see bruker.load_dictionary), or pass context directly.
    strict:      treat failed integrity checks (e.g. audit-trail checksum mismatch) as a failure.
    echo:        also print progress to stderr.
    """
    t0 = time.time()
    started = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    input_dir = os.path.abspath(str(input_dir))
    base = output_base(input_dir, output).absolute()
    out = None                                   # known once the dimensionality is known
    keep_json = json_path is not None
    if keep_json:
        jp = Path(json_path)
        json_target = (jp / (base.name + '.json')) if (jp.is_dir() or str(json_path).endswith((os.sep, '/'))) else jp
    else:
        json_target = base.parent / f'.{base.name}.{uuid.uuid4().hex[:8]}.json.tmp'
    json_target = json_target.absolute()
    tmp_xml = base.parent / f'.{base.name}.{uuid.uuid4().hex[:8]}.nmrML.tmp'
    result = ConvertResult(ok=False, input=input_dir)
    log = _RunLog(echo)
    L = log.logger
    json_written = False
    stage = 'setup'
    try:
        base.parent.mkdir(parents=True, exist_ok=True)

        # 1. parse -----------------------------------------------------------------------------
        stage = 'parse'
        if not os.path.exists(input_dir):
            raise ConversionError(stage, f'input does not exist: {input_dir}')
        fmt = detect(input_dir)
        if fmt is None:
            inner = find_experiments(input_dir) if os.path.isdir(input_dir) else []
            hint = ([f'this folder holds {len(inner)} datasets ({", ".join(os.path.basename(i) for i in inner[:6])}'
                     f'{", ..." if len(inner) > 6 else ""}); convert one of them, or use `nmrml2d batch`']
                    if inner else
                    ['give a Bruker experiment folder (acqus), an Agilent/Varian .fid folder (procpar) '
                     'or a JCAMP-DX file (.jdx, .dx)'])
            raise ConversionError(stage, f'not a recognised NMR dataset (no acqus, procpar or JCAMP-DX file): {input_dir}', hint)
        L.info(f'parse: format {fmt}')
        if context is None and dictionary:
            context = load_dictionary(dictionary).get(os.path.basename(os.path.normpath(input_dir)))
            if context is None:
                L.warning(f'parse: {os.path.basename(input_dir)} is not listed in {dictionary}; no sample/experiment labels')
        t = time.time()
        doc = parse_dataset(input_dir, context=context, on_error='record')
        src = doc['source']
        acq = (doc.get('dataset') or {}).get('acquisition') or {}
        result.experiment = (acq.get('experiment') or {}).get('display_name')
        result.dimensionality = acq.get('dimensionality')
        L.info(f'parse: {src["file_count"]} files, {src["total_bytes"] / 1e6:.1f} MB -> '
               f'{result.experiment or "?"} ({result.dimensionality or "?"}D) in {time.time() - t:.1f} s')
        if context:
            L.info(f'parse: sample "{context.get("sample_label")}", dictionary label "{context.get("experiment_label")}"')
        for w in doc['integrity']['warnings']:
            L.debug(f'parse: note: {w}')
            result.warnings.append(w)
        for c in doc['integrity']['checks']:
            if not c['ok']:
                msg = f'{c.get("file", "")}: check failed: {c["check"]} ({c.get("detail", "")})'
                result.integrity_failures.append(msg)
                L.warning(f'integrity: {msg}')

        # 2. json ------------------------------------------------------------------------------
        stage = 'json'
        json_target.parent.mkdir(parents=True, exist_ok=True)
        write_json(doc, str(json_target))
        json_written = True
        L.info(f'json: intermediate written ({json_target.stat().st_size / 1e6:.1f} MB, lossless={src["lossless"]})')
        if doc.get('errors'):
            for e in doc['errors']:
                L.error(f'parse: {e["stage"]}{" " + e["file"] if e.get("file") else ""}: {e["error"]}')
                if e.get('traceback'):
                    L.debug(e['traceback'].rstrip())
            raise ConversionError('parse', f'{len(doc["errors"])} error(s) while interpreting the dataset '
                                           f'(first: {doc["errors"][0]["stage"]}: {doc["errors"][0]["error"]})')
        out = _sibling(base, extension_for(result.dimensionality))

        # 3. nmrml -----------------------------------------------------------------------------
        stage = 'nmrml'
        from .nmrml import write_nmrml
        t = time.time()
        xml = write_nmrml(doc, components=components, vendor_parameters=vendor_parameters)
        tmp_xml.write_text(xml, encoding='utf-8')
        del xml
        kind = 'nmrML 2D extension' if (result.dimensionality or 1) > 1 else 'nmrML 1.0.rc1'
        L.info(f'nmrml: {kind} document written ({tmp_xml.stat().st_size / 1e6:.1f} MB) in {time.time() - t:.1f} s')

        # 4. validate --------------------------------------------------------------------------
        stage = 'validate'
        if validate:
            try:
                from .nmrml.validate import validate_nmrml
            except ImportError as e:
                L.warning(f'validate: skipped ({e}); install lxml to validate')
            else:
                t = time.time()
                report = validate_nmrml(str(tmp_xml), deep=True)
                for w in report.warnings:
                    L.warning(f'validate: {w}')
                    result.warnings.append(w)
                if report.errors:
                    result.validation_errors = report.errors
                    for e in report.errors:
                        L.error(f'validate: {e}')
                    raise ConversionError(stage, f'the generated document is not valid ({len(report.errors)} errors, '
                                                 f'schema {report.schema}); first: {report.errors[0]}')
                L.info(f'validate: valid (schema {report.schema}, CV terms, semantic rules, array checksums) '
                       f'in {time.time() - t:.1f} s')
        else:
            L.warning('validate: skipped (--no-validate)')
        if strict and result.integrity_failures:
            stage = 'integrity'
            raise ConversionError(stage, f'{len(result.integrity_failures)} integrity check(s) of the source data failed '
                                         f'and strict mode is on (the generated document itself is valid)',
                                  result.integrity_failures)

        # 5. finalize --------------------------------------------------------------------------
        stage = 'finalize'
        replaced = out.exists()
        os.replace(tmp_xml, out)
        result.output = str(out)
        L.info(f'finalize: {"replaced" if replaced else "wrote"} {out}')
        if keep_json:
            result.json = str(json_target)
        elif json_written:
            json_target.unlink(missing_ok=True)
            L.debug('finalize: temporary intermediate deleted')
        result.ok = True
    except (Exception, KeyboardInterrupt) as e:
        result.failed_stage = getattr(e, 'stage', stage)
        result.error = str(e) if isinstance(e, ConversionError) else f'{type(e).__name__}: {e}'
        if isinstance(e, ConversionError):
            L.error(f'{result.failed_stage}: {e}')
            for d in e.details:
                L.error(f'{result.failed_stage}:   {d}')
        else:
            L.error(f'{result.failed_stage}: unexpected {type(e).__name__}: {e}')
            L.debug(traceback.format_exc().rstrip())
        tmp_xml.unlink(missing_ok=True)
        if json_written:
            if keep_json:
                result.json = str(json_target)
            else:
                kept = _free_name(_sibling(base, '.json'))
                os.replace(json_target, kept)
                result.json = str(kept)
        if isinstance(e, KeyboardInterrupt):
            result.error = 'interrupted'
    finally:
        result.seconds = time.time() - t0
        if log_path or not result.ok:
            header = '\n'.join([
                f'nmrml2d {__version__} convert -- {started}',
                f'command: {command or "convert_dataset()"}',
                f'input:   {input_dir}',
                f'output:  {out or f"{base}{EXTENSION_1D} (1D) or {base}{EXTENSION_2D} (2D)"}',
                f'json:    {json_target if keep_json else "(temporary; kept only if the conversion fails)"}',
                f'env:     {_versions()}',
                '-' * 78])
            target = Path(log_path) if log_path else _sibling(base, '.log')
            if target.is_dir():
                target = target / (base.name + '.log')
            try:
                result.log = log.write(target, header, _footer(result, base, out))
            except OSError as e:          # never hide the conversion result behind a log failure
                sys.stderr.write(f'nmrml2d: could not write log {target}: {e}\n')
        log.close()
    return result


def _footer(r, base, out):
    lines = ['-' * 78]
    if r.ok:
        lines.append(f'RESULT: OK in {r.seconds:.1f} s -> {r.output}')
        if r.integrity_failures:
            lines.append(f'{len(r.integrity_failures)} integrity warning(s) about the source data; see the "integrity:" lines above.')
        return '\n'.join(lines)
    lines.append(f'RESULT: FAILED at stage "{r.failed_stage}" after {r.seconds:.1f} s')
    lines.append(f'cause:  {r.error}')
    if r.validation_errors:
        lines.append(f'{len(r.validation_errors)} validation error(s), listed above as "validate:" lines.')
    if r.failed_stage == 'integrity':
        lines.append('the nmrML document was generated and valid; it was not written because --strict is on. '
                     'Run without --strict to write it with these warnings.')
    existing = out if out is not None and out.exists() else None
    lines.append('no nmrML file was written' + (f' (the existing {existing.name} was left unchanged)' if existing else ''))
    if r.json:
        lines.append(f'intermediate JSON kept: {r.json}')
        if r.failed_stage in ('nmrml', 'validate', 'integrity', 'finalize'):
            target = out or _sibling(base, extension_for(r.dimensionality))
            lines.append(f'retry from it:  nmrml2d nmrml "{r.json}" -o "{target}" --validate --deep')
        lines.append('inspect it:     the "errors" and "integrity" sections of the JSON')
    else:
        lines.append('no intermediate JSON was written (the failure happened before or while writing it)')
    return '\n'.join(lines)


def convert_batch(parent, output_dir, keep_json=False, dictionary=None, echo=False, rdf=False, **options):
    """Convert every experiment folder under parent into output_dir; returns a list of ConvertResult."""
    results = []
    os.makedirs(output_dir, exist_ok=True)
    folder = os.path.join(output_dir, '')
    for exp in find_experiments(parent):
        name = os.path.splitext(os.path.basename(exp))[0] if os.path.isfile(exp) else os.path.basename(exp)
        r = convert_dataset(exp, output=folder, json_path=folder if keep_json else None,
                            dictionary=dictionary, echo=echo, **options)
        if rdf and r.ok:
            try:
                from .semantic.rdf import to_graph, validate_graph
                ctx = load_dictionary(dictionary).get(name) if dictionary else None
                g = to_graph(parse_dataset(exp, context=ctx, binary_mode='none', decode_binaries=False))
                g.serialize(destination=os.path.join(output_dir, name + '.jsonld'), format='json-ld')
                r.warnings += [] if validate_graph(g)[0] else ['RDF metadata do not conform to the SHACL shapes']
            except ImportError as e:
                r.warnings.append(f'RDF export skipped ({e})')
        results.append(r)
    return results
