"""Command line: nmrml2d convert | batch | parse | restore | nmrml | validate | rdf | view"""
import argparse
import json
import os
import sys
import time

from . import __version__
from .formats import UnknownFormat, find_experiments, parse_dataset
from .bruker import (DatasetError, RestoreError, load_dictionary, read_json,
                     restore_dataset, verify_folder, write_json)


def _external_writer(json_path):
    side = os.path.splitext(json_path)[0] + '.files'

    def write(rel, data):
        target = os.path.join(side, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, 'wb') as f:
            f.write(data)
        return os.path.relpath(target, os.path.dirname(os.path.abspath(json_path)))
    return write


def _context(args, folder):
    if not getattr(args, 'dictionary', None):
        return None
    return load_dictionary(args.dictionary).get(os.path.basename(os.path.normpath(folder)))


def _load(path, args):
    """A JSON intermediate (path to .json) or a Bruker folder parsed on the fly."""
    if os.path.isdir(path) or not path.lower().endswith('.json'):
        return parse_dataset(path, context=_context(args, path)), None
    return read_json(path), os.path.dirname(os.path.abspath(path))


def cmd_parse(args):
    exps = find_experiments(args.input)
    if not exps:
        print(f'error: no NMR dataset (Bruker acqus, Varian procpar or JCAMP-DX file) in {args.input}', file=sys.stderr)
        return 1
    batch = len(exps) > 1 or (args.output and os.path.isdir(args.output))
    for exp in exps:
        name = os.path.basename(exp)
        out = os.path.join(args.output or '.', name + '.json') if batch else (args.output or name + '.json')
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        writer = _external_writer(out) if args.binary == 'external' else None
        t = time.time()
        doc = parse_dataset(exp, binary_mode=args.binary, compress=not args.no_compress,
                            external_writer=writer, context=_context(args, exp))
        write_json(doc, out)
        bad = [c for c in doc['integrity']['checks'] if not c['ok']]
        print(f'{name}: {doc["source"]["file_count"]} files -> {out} ({os.path.getsize(out) / 1e6:.1f} MB, '
              f'{time.time() - t:.1f} s, lossless={doc["source"]["lossless"]}, failed checks={len(bad)})')
        for c in bad:
            print(f'  ! {c.get("file", "")}: {c["check"]} -- {c.get("detail", "")}')
    return 0


def cmd_restore(args):
    doc = read_json(args.input)
    written = restore_dataset(doc, args.output, base_dir=os.path.dirname(os.path.abspath(args.input)),
                              overwrite=args.overwrite)
    missing, changed, extra = verify_folder(doc, args.output)
    ok = not (missing or changed or extra)
    print(f'restored {len(written)} files to {args.output}; byte-exact: {ok}')
    return 0 if ok else 1


def cmd_nmrml(args):
    from .nmrml import write_nmrml
    doc, base = _load(args.input, args)
    xml = write_nmrml(doc, base_dir=base, components=args.components, vendor_parameters=not args.no_vendor_params)
    from .convert import extension_for
    out = args.output or doc['source']['folder_name'] + extension_for(doc['dataset']['acquisition']['dimensionality'])
    with open(out, 'w', encoding='utf-8') as f:
        f.write(xml)
    print(f'wrote {out} ({os.path.getsize(out) / 1e6:.1f} MB, nmrML {"2D extension" if doc["dataset"]["acquisition"]["dimensionality"] > 1 else "1.0.rc1"})')
    if args.validate:
        return _report(args, out)
    return 0


def _report(args, path):
    from .nmrml.validate import validate_nmrml
    r = validate_nmrml(path, deep=getattr(args, 'deep', False))
    if getattr(args, 'json', False):
        print(json.dumps(r.as_dict(), indent=1))
    else:
        print(f'{path}: schema {r.schema}, {"VALID" if r.ok else "INVALID"} '
              f'({len(r.errors)} errors, {len(r.warnings)} warnings)')
        for e in r.errors:
            print('  error:', e)
        for w in r.warnings:
            print('  warning:', w)
    return 0 if r.ok else 1


def cmd_validate(args):
    status = 0
    for p in args.input:
        status |= _report(args, p)
    return status


def cmd_rdf(args):
    from .semantic.rdf import to_graph, validate_graph
    doc, _ = _load(args.input, args)
    g = to_graph(doc, base=args.base)
    out = args.output or doc['source']['folder_name'] + '.jsonld'
    fmt = 'json-ld' if out.endswith(('.jsonld', '.json')) else 'turtle'
    g.serialize(destination=out, format=fmt)
    print(f'wrote {out} ({len(g)} triples)')
    if args.validate:
        ok, text = validate_graph(g)
        print('SHACL:', 'conforms' if ok else 'does NOT conform')
        if not ok:
            print(text)
        return 0 if ok else 1
    return 0


def cmd_convert(args):
    """One vendor experiment folder -> <name>.nmrML (1D) or <name>.2D.nmrML (2D); JSON kept only when asked or on failure."""
    from .convert import convert_dataset
    r = convert_dataset(args.input, output=args.output, json_path=args.json, log_path=args.log,
                        dictionary=args.dictionary, components=args.components,
                        vendor_parameters=not args.no_vendor_params, validate=not args.no_validate,
                        strict=args.strict, echo=not args.quiet, command=' '.join(['nmrml2d'] + sys.argv[1:]))
    if r.ok:
        print(r.output)
        if r.json:
            print(f'intermediate JSON: {r.json}')
        if r.log:
            print(f'log: {r.log}')
        return 0
    print(f'conversion FAILED at stage "{r.failed_stage}": {r.error}', file=sys.stderr)
    if r.json:
        print(f'intermediate JSON kept: {r.json}', file=sys.stderr)
    if r.log:
        print(f'log: {r.log}', file=sys.stderr)
    return 1


def cmd_batch(args):
    """Every experiment folder under a parent folder -> .nmrML / .2D.nmrML files + summary.json."""
    from .convert import convert_batch
    results = convert_batch(args.input, args.output, keep_json=args.keep_json, dictionary=args.dictionary,
                            echo=False, rdf=args.rdf, components=args.components,
                            vendor_parameters=not args.no_vendor_params, validate=not args.no_validate,
                            strict=args.strict, command=' '.join(['nmrml2d'] + sys.argv[1:]))
    if not results:
        print(f'error: no NMR dataset (Bruker acqus, Varian procpar or JCAMP-DX file) under {args.input}', file=sys.stderr)
        return 1
    for r in results:
        name = os.path.basename(r.input)
        status = 'OK    ' if r.ok else f'FAILED ({r.failed_stage})'
        extra = f'  integrity warnings: {len(r.integrity_failures)}' if r.integrity_failures else ''
        print(f'{name:12s} {status:20s} {r.experiment or "":22s} {r.seconds:5.1f} s{extra}')
        if not r.ok:
            print(f'{"":12s} {r.error}\n{"":12s} log: {r.log}  json: {r.json}')
    with open(os.path.join(args.output, 'summary.json'), 'w') as f:
        json.dump([r.as_dict() for r in results], f, indent=1)
    failed = sum(not r.ok for r in results)
    print(f'{len(results) - failed} of {len(results)} converted; summary: {os.path.join(args.output, "summary.json")}')
    return 1 if failed else 0


def cmd_view(args):
    from .viewer import serve
    return serve(args.paths or ['.'], port=args.port, open_browser=not args.no_browser)


def main(argv=None):
    p = argparse.ArgumentParser(prog='nmrml2d', description='Lossless Bruker NMR parser and nmrML (1D / 2D) writer.')
    p.add_argument('--version', action='version', version=f'nmrml2d {__version__}')
    sub = p.add_subparsers(dest='command', required=True)

    a = sub.add_parser('convert', help='one vendor experiment folder -> .nmrML (1D) or .2D.nmrML (2D), validated',
                       description='Parse a raw vendor experiment folder (Bruker: the folder holding acqus) and write '
                                   'a validated nmrML file: <name>.nmrML for 1D data (nmrML 1.0.rc1), <name>.2D.nmrML '
                                   'for 2D data (nmrML 2D extension, a superset of 1.0.rc1). The intermediate JSON is kept '
                                   'only with --json, or when the conversion fails; a failed conversion also leaves '
                                   'a log file (<output>.log) that names the failing stage and error.')
    a.add_argument('input', help='vendor experiment folder')
    a.add_argument('-o', '--output', help='output name or folder (default: ./<folder>); the extension .nmrML or '
                                          '.2D.nmrML is chosen from the data')
    a.add_argument('--json', metavar='PATH', help='keep the intermediate JSON here (file or folder)')
    a.add_argument('--log', metavar='PATH', help='always write the log here (default: <output>.log, on failure only)')
    a.add_argument('--dictionary', help='CSV naming the sample and experiment type of each folder (samples as columns, experiment types as rows, folder names in the cells)')
    a.add_argument('--components', choices=('all', 'real'), default='all', help='2D: all hypercomplex quadrants (default) or RR only')
    a.add_argument('--no-vendor-params', action='store_true', help='do not copy vendor parameters into the nmrML file')
    a.add_argument('--no-validate', action='store_true', help='skip validation of the generated file')
    a.add_argument('--strict', action='store_true', help='fail when an integrity check fails (e.g. audit-trail checksum mismatch)')
    a.add_argument('-q', '--quiet', action='store_true', help='no progress messages')
    a.set_defaults(func=cmd_convert)

    a = sub.add_parser('batch', help='every experiment folder under a folder -> .nmrML / .2D.nmrML files + summary.json')
    a.add_argument('input', help='folder containing experiment folders')
    a.add_argument('-o', '--output', required=True, help='output folder')
    a.add_argument('--keep-json', action='store_true', help='keep every intermediate JSON (default: only for failures)')
    a.add_argument('--rdf', action='store_true', help='also write JSON-LD metadata (needs rdflib, pyshacl)')
    a.add_argument('--dictionary', help='CSV naming the sample and experiment type of each folder (samples as columns, experiment types as rows, folder names in the cells)')
    a.add_argument('--components', choices=('all', 'real'), default='all')
    a.add_argument('--no-vendor-params', action='store_true')
    a.add_argument('--no-validate', action='store_true')
    a.add_argument('--strict', action='store_true')
    a.set_defaults(func=cmd_batch)

    a = sub.add_parser('parse', help='Bruker experiment folder(s) -> lossless JSON intermediate')
    a.add_argument('input', help='an experiment folder (with acqus) or a folder of experiment folders')
    a.add_argument('-o', '--output', help='output .json (one experiment) or folder (several)')
    a.add_argument('--dictionary', help='CSV naming the sample and experiment type of each folder (samples as columns, experiment types as rows, folder names in the cells)')
    a.add_argument('--binary', choices=('inline', 'external', 'none'), default='inline',
                   help='binary files: base64 in the JSON (default), side files next to it, or omitted (not lossless)')
    a.add_argument('--no-compress', action='store_true', help='do not zlib-compress inline binaries')
    a.set_defaults(func=cmd_parse)

    a = sub.add_parser('restore', help='JSON intermediate -> the original folder, byte for byte')
    a.add_argument('input')
    a.add_argument('-o', '--output', required=True)
    a.add_argument('--overwrite', action='store_true')
    a.set_defaults(func=cmd_restore)

    a = sub.add_parser('nmrml', help='JSON intermediate (or folder) -> nmrML')
    a.add_argument('input')
    a.add_argument('-o', '--output')
    a.add_argument('--dictionary', help='CSV naming the sample and experiment type of each folder (samples as columns, experiment types as rows, folder names in the cells)')
    a.add_argument('--components', choices=('all', 'real'), default='all', help='2D: all hypercomplex quadrants (default) or RR only')
    a.add_argument('--no-vendor-params', action='store_true', help='do not copy vendor parameters into referenceableParamGroups')
    a.add_argument('--validate', action='store_true')
    a.add_argument('--deep', action='store_true')
    a.set_defaults(func=cmd_nmrml)

    a = sub.add_parser('validate', help='validate nmrML: schema, CV terms + mapping rules, 2D semantic rules')
    a.add_argument('input', nargs='+')
    a.add_argument('--deep', action='store_true', help='also decode every binary array and check its size and SHA-256')
    a.add_argument('--json', action='store_true', help='machine-readable report')
    a.set_defaults(func=cmd_validate)

    a = sub.add_parser('rdf', help='dataset metadata as JSON-LD / Turtle (NMR2D model), optional SHACL validation')
    a.add_argument('input')
    a.add_argument('-o', '--output', help='.jsonld or .ttl')
    a.add_argument('--dictionary', help='CSV naming the sample and experiment type of each folder (samples as columns, experiment types as rows, folder names in the cells)')
    a.add_argument('--base', help='base IRI for the dataset resources (default urn:nmrml2d:<manifest sha256>#)')
    a.add_argument('--validate', action='store_true')
    a.set_defaults(func=cmd_rdf)

    a = sub.add_parser('view', help='browse nmrML files in a local web viewer (FIDs, 1D spectra, 2D contours, metadata)',
                       description='Serve a self-contained viewer page and the nmrML files found under the given files '
                                   'or folders on 127.0.0.1, and open it in the default browser. Stop with Ctrl-C.')
    a.add_argument('paths', nargs='*', help='nmrML files or folders to list (default: the current folder)')
    a.add_argument('--port', type=int, default=0, help='port on 127.0.0.1 (default: any free port)')
    a.add_argument('--no-browser', action='store_true', help='print the address without opening a browser')
    a.set_defaults(func=cmd_view)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except (DatasetError, RestoreError, UnknownFormat, OSError, ValueError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
