# nmrml2d: 2D NMR data in nmrML

A specification and reference implementation for storing two-dimensional NMR data in [nmrML](https://nmrml.org), the open data standard for NMR endorsed by the Metabolomics Standards Initiative.

- **Specification:** [`spec/nmrML-2D-specification.md`](spec/nmrML-2D-specification.md). It defines a backward-compatible XML Schema extension of nmrML 1.0.rc1, an OWL vocabulary of new terms (NMR2D) aligned with nmrCV, CV mapping rules, SHACL shapes and a JSON Schema.
- **Software:** the `nmrml2d` Python package. It parses Bruker TopSpin experiment folders, Agilent/Varian VnmrJ `.fid` folders and JCAMP-DX files (JEOL Delta, MestReNova and other exporters) into a lossless JSON intermediate, writes nmrML from it and validates the result.
- **Real-world test bed:** [`spec/survey/npmrd-survey.md`](spec/survey/npmrd-survey.md): statistics of the 32,660 released NP-MRD deposits (formats, software versions, encodings, completeness, defects, duplicates) and the conversion of a 708-deposit test corpus.

1D data with raw data stay standard: such an experiment is written as an nmrML 1.0.rc1 document that validates against the official schema. 2D experiments, and sources without raw data (spectrum-only JCAMP-DX exports), use the extension.

Status: first public beta, `nmrml2d` 0.1.0b1 (schema `1.1.0-draft.1`, vocabulary `0.1.0`), for community review. The schema, the vocabulary IRIs and the JSON intermediate may still change before 1.0. Please report problems and suggestions as GitHub issues.

## Install

Use the `nmrML2D` conda environment, for running and for development (the package is installed in editable mode):

```bash
conda env create -f environment.yml      # from the repository root; creates the env "nmrML2D"
conda activate nmrML2D
nmrml2d --help
```

After changing dependencies in `environment.yml`: `conda env update -n nmrML2D -f environment.yml --prune`.
Without conda: `pip install -e '.[test]'` (Python 3.9 or newer; the core needs only numpy; validation needs lxml; CV checks, RDF and SHACL need rdflib and pyshacl).

## Quick start: convert a dataset

Replace the paths with your own data. A Bruker experiment is the numbered folder that holds `acqus` (here `sample/1`, a 1D experiment, and `sample/3`, a 2D one); the output is named after the folder unless `-o` gives a name.

```bash
nmrml2d convert path/to/sample/1                              # 1D -> ./1.nmrML
nmrml2d convert path/to/sample/3                              # 2D -> ./3.2D.nmrML
nmrml2d convert path/to/sample/3 -o hsqc.nmrML                # 2D -> ./hsqc.2D.nmrML
nmrml2d convert path/to/sample/3 -o out/ --json out/          # -> out/3.2D.nmrML and keep out/3.json
nmrml2d convert path/to/gHSQCAD.fid                           # Agilent/Varian VnmrJ folder (procpar + fid)
nmrml2d convert path/to/spectrum.jdx                          # JCAMP-DX file: a spectrum-only document
nmrml2d batch path/to/data -o out/                            # every dataset found below a folder
```

`convert` takes one dataset and detects its format: a Bruker experiment folder (holding `acqus`), an Agilent/Varian `.fid` folder (holding `procpar`), or a JCAMP-DX file (or a folder holding one). It writes a validated nmrML file whose extension follows the data:

| Data | File | Content |
|---|---|---|
| 1D | `<name>.nmrML` | standard nmrML 1.0.rc1 (official schema, released vocabularies) |
| 2D | `<name>.2D.nmrML` | nmrML 2D extension. The file keeps the `.nmrML` extension because the 2D schema is a superset of nmrML 1.0.rc1, so nmrML-aware tools and file filters recognise it; the `.2D` infix marks the 2D extension. |
| 1D without raw data | `<name>.nmrML` | nmrML extension version (1.0.rc1 requires an FID); declares *raw data not available* (rule S-12) |

The steps are:

1. **parse** the folder into the lossless intermediate JSON;
2. **write** the nmrML document (nmrML 1.0.rc1 for a 1D dataset, the nmrML 2D extension for a 2D dataset);
3. **validate** it (schema, CV terms, 2D rules, array checksums);
4. **move** it into place. An output file only ever appears complete and valid, and an existing file is replaced only by a successful run.

What is left behind:

| | Success | Failure |
|---|---|---|
| `<name>.nmrML` / `<name>.2D.nmrML` | written | not written (an existing file is left unchanged) |
| intermediate JSON | kept only with `--json PATH`; otherwise deleted | always kept: at `--json PATH`, or as `<name>.json` next to the output (a dated name if that file exists) |
| log | only with `--log PATH` | `<name>.log` next to the output (or `--log PATH`): every stage, the stage that failed, the errors, and the command to retry from the JSON |

| Option | Effect |
|---|---|
| `-o PATH` | Output name, or a folder (existing, or ending in `/`). The extension is chosen from the data: `-o hsqc.nmrML` for a 2D dataset gives `hsqc.2D.nmrML`. |
| `--json PATH` | Keep the intermediate JSON (file or folder) |
| `--log PATH` | Always write the log |
| `--dictionary CSV` | Optional: name the sample and experiment type of each folder from a CSV you write (see [Sample labels](#optional-sample-labels)) |
| `--strict` | Fail when an integrity check of the **source data** fails (e.g. a raw file that no longer matches its acquisition checksum); without it these are warnings. The generated document is still validated either way. |
| `--components real` | 2D: write only the real/real spectrum instead of all hypercomplex quadrants |
| `--no-validate`, `--no-vendor-params`, `-q` | Skip validation; leave vendor parameters out; no progress messages |

Exit status: 0 on success, 1 on failure.

Many datasets at once: `nmrml2d batch path/to/data -o out` converts every dataset found under `path/to/data` with the same rules (`--keep-json` keeps every JSON, `--rdf` adds JSON-LD metadata) and writes `out/summary.json`.

### Optional: sample labels

Vendor files record how a spectrum was acquired but usually not what the sample was; a Bruker experiment folder is just a number. To record the sample, write a CSV with one column per sample and one row per experiment type, with the folder names in the cells:

```
,Serum,Glucose standard
1D,1,11
HSQC,3,13
```

Pass it with `--dictionary samples.csv` to `convert`, `batch` or `parse`. Each listed folder then gets a `sample label` parameter in the nmrML file and a description in the JSON-LD, and its experiment label (`1D`, `JRES`, `TOCSY`, `HSQC`, `HMBC`, `COSY`, ...) is checked against the pulse program: a mismatch is reported as an integrity warning, or a failure with `--strict`. The experiment type written to the file always comes from the pulse program, and folders that are not listed are converted without labels.

## Viewing the results

```bash
nmrml2d view out/                                             # every .nmrML under out/, in the browser
nmrml2d view out/3.2D.nmrML                                   # one file
```

`nmrml2d view` serves a single self-contained page (`src/nmrml2d/viewer/nmrml-viewer.html`: no external scripts, styles or fonts; the server uses only the Python standard library) on 127.0.0.1 and opens it in the default browser. The page decodes the arrays itself (base64, zlib, little-endian numbers) and shows:

- the raw FID: real, imaginary and magnitude against time; for 2D data one row at a time or all rows as a log-scaled map, where rows that were allocated but never acquired show as background; and a magnitude FFT preview, referenced in ppm from the vendor parameters when the file has them (Bruker BF1, VnmrJ rfl/rfp/reffrq). The preview is for a quick look and is not the processing stored in the file;
- processed spectra: 1D spectra and projections as line plots, and 2D spectra as contour plots (positive and negative levels, any stored component RR/RI/IR/II, adjustable contour floor);
- a summary of the metadata, the vendor parameters with a filter, the XML tree, and a check of every binary array (encodedLength and, where declared, SHA-256).

Drag to zoom, Shift-drag to pan, wheel for the vertical scale (contour floor in 2D), double-click to reset. The page also works without the server: open `nmrml-viewer.html` in a browser and drop a file on it. Files are read in the browser and not uploaded. It reads nmrML 1.0.rc1 files from other writers too.

## Reading nmrML in Python

`nmrml2d.read` loads an nmrML document into numpy arrays, with axes and metadata, for software that displays or processes the data:

```python
import nmrml2d

doc = nmrml2d.read('out/3.2D.nmrML')          # a path, an open file, bytes or the XML text
s = doc.spectrum                               # the main spectrum: the 2D one if there is one
s.data                                         # real part (RR) as a numpy array, shape (F1 points, F2 points)
f1, f2 = s.axes                                # in array order: s.data[i, j] lies at (f1.values()[i], f2.values()[j])
f2.unit, f2.nucleus, f2.values()               # 'ppm', '1H', the chemical shift of every point
f1.spectrometer_frequency, f1.spectral_width   # MHz at 0 ppm, Hz
s.component('RI')                              # the other hypercomplex components: 'RI', 'IR', 'II'
doc.spectra                                    # every spectrum, including projections (s.projection says which)
doc.fid.data                                   # raw FIDs, complex: (points,) for 1D, (rows, points) for 2D
doc.acquisition.dimensions                     # per dimension: nucleus, sweep width, carrier, dwell time, encoding
doc.parameters('bruker_acqus')['NS']           # vendor parameters, typed (doc.parameter_groups lists the groups)
```

- Arrays are decoded on first use and checked against their `encodedLength` and `sha256` attributes; a mismatch raises `nmrml2d.ReadError` (`verify=False` skips the checks).
- Axes are listed in array order, so `s.data.shape[i] == s.axes[i].size`; the direct dimension is the last axis.
- FIDs use the sign convention of the specification (section 7.2): Agilent/Varian FIDs are stored conjugated.
- nmrML 1.0.rc1 files from other writers are read too (`float64` in lower case, `UO_0000169`-style unit accessions, raw-deflate or gzip compression, 1D spectra stored as complex values). Anything the reader had to interpret is listed in `doc.warnings`.
- The reader does not validate; use `nmrml2d validate` for that. Elements it does not model are available through `doc.root` and each object's `element`.

## Individual steps

```bash
nmrml2d parse   path/to/sample/3 -o 3.json                    # lossless JSON intermediate
nmrml2d restore 3.json -o restored/                           # rebuild the folder, byte for byte
nmrml2d nmrml   3.json                                        # nmrML from the intermediate -> 3.2D.nmrML
nmrml2d validate 3.2D.nmrML --deep                            # schema + CV terms + 2D semantic rules + array checksums
nmrml2d rdf     3.json -o 3.jsonld --validate                 # FAIR metadata, checked with SHACL
```

`parse --binary external` writes binary files next to the JSON instead of inside it. `python -m nmrml2d` works like `nmrml2d`.

From Python:

```python
from nmrml2d.convert import convert_dataset
r = convert_dataset('path/to/sample/3', output='out/')
print(r.ok, r.output, r.json, r.log, r.failed_stage, r.integrity_failures)

# or step by step (any supported format)
from nmrml2d.formats import parse_dataset
from nmrml2d.nmrml import write_nmrml
from nmrml2d.nmrml.validate import validate_nmrml

doc = parse_dataset('path/to/sample/3')
xml = write_nmrml(doc)
report = validate_nmrml(xml, deep=True)
print(report.schema, report.ok, report.errors)
```

## What the parsers do

The JSON intermediate keeps **every file byte-exactly**: text as text, everything else as base64 (zlib-compressed). It also parses everything it can understand. For Bruker data:
- JCAMP-DX parameter files, with typed values, comments, provenance and order;
- RF and gradient shapes, pulse programs (including parameter definitions and literature references) and audit trails;
- spectrometer configuration, shim values and frequency lists;
- binary data: type, byte order, shape, row padding, submatrix tiling, intensity scaling, hypercomplex component and statistics.

For Agilent/Varian data: every procpar parameter (re-formatting reproduces the file byte for byte), the fid header and block headers (aborted and stopped acquisitions), the acquisition log. For JCAMP-DX: every block and label, NTUPLES pages, all ASDF compression forms with the checkpoint rule, the vendor parameter files that exporters embed, and exporter defects (JEOL interleaved rows, missing checkpoints, 32-bit overflow, off-by-one axes), which are repaired only on evidence and reported.

On top of that sits a vendor-neutral description (dimensions, nuclei, quadrature detection, sampling, axes, processing, history). Every derived value names the vendor parameter it came from. Personal names, hosts and paths are listed in `source.private_fields` and not copied into nmrML; for Bruker data the sample barcode (`AUTOPOS`), free-text parameters, user comments in audit trails and absolute paths are left out (specification section 7.6). Spectrum titles are copied as written, so check them before sharing a document. The JSON intermediate is lossless and keeps everything: treat it as private.

Integrity is checked, not assumed:
- file sizes against parameters;
- every TopSpin audit-trail data MD5 against the binary files;
- each audit file's own MD5;
- the experiment label from `--dictionary`, when one is given, against the pulse program.

On the Bruker reference datasets (specification, section 15) this found one damaged raw file. In HC_rep, 997 of 1536 FIDs in `ser` are zero and the file no longer matches its acquisition checksum, while its processed spectrum is intact. On NP-MRD deposits it reports stopped and truncated acquisitions, non-uniformly sampled data without their schedule, altered audit trails and exporter defects (see the survey).

## The 2D extension in brief

nmrML 1.0.rc1 has placeholder multidimensional types but no way to give a 2D spectrum's shape, its second axis or its hypercomplex components. The extension adds, without breaking any 1.0.rc1 document:

| Addition | Purpose |
|---|---|
| `arrayShape`, `dataComponent`, `sha256` on binary arrays | Shape (row-major, direct dimension last), RR/RI/IR/II component, integrity |
| `spectrumDimensionList/spectrumDimension` | Per-dimension nucleus, axis (ppm or Hz), reference frequency, spectral width, link to the acquisition dimension |
| `additionalSpectrumDataArray`, `intensityValueType` | All hypercomplex quadrants; real / magnitude / power |
| `encodingMethod`, `dwellTime`, `id`, `label` on acquisition dimensions | Quadrature detection per dimension, t1 increment |
| spectrum lists mixing 1D and 2D; `spectralProjectionParameterSet` | Projections and reference spectra next to the 2D spectrum |
| `crossPeakList`, `crossPeakAssignment` | 2D peaks with one position and atom set per dimension |
| `processingStepList` | Processing history with vendor checksums |
| fidData optional (spectrum-only documents) | Sources without raw data, e.g. JCAMP-DX exports (rule S-12) |
| 81 new terms (NMR2D) | 2D spectrum and pulse-sequence types (incl. H2BC, ADEQUATE, HSQMBC, NOAH), States/QF/DQD detection, dimensions, components, 2D processing, vendor files, 2D parameters, cross peaks, sampling schedules, quality checks |

## Validation

`nmrml2d validate` checks three layers:
1. **XML Schema:** the official 1.0.rc1 schema for 1D documents, `spec/schema/nmrML-2D.xsd` for 2D documents.
2. **Terms:** every term exists with its label in nmrCV 1.1.0 + NMR2D, and the CV mapping rules hold.
3. **Semantic rules S-1 to S-12:** shapes, dimensions, components, axes, references and spectrum-only documents. With `--deep`, every array is also decoded and its size and SHA-256 checked.

`nmrml2d rdf --validate` adds SHACL validation of the metadata.

## Tests

```bash
conda activate nmrML2D
NMRML2D_TEST_DATA=../CSF_2D python -m pytest
```

Tests that need the example datasets are skipped when `NMRML2D_TEST_DATA` (default `../CSF_2D`) is missing; the Agilent/Varian and JCAMP-DX tests use NP-MRD deposits from `NMRML2D_NPMRD_DATA` and are skipped without it. Neither collection is part of this repository (the Bruker datasets were shared by collaborators; NP-MRD deposits can be downloaded from [np-mrd.org](https://np-mrd.org)). Without them about 110 tests still run: the schema, ontology, mapping rules, small upstream fixtures, the reader, the viewer and the unit tests. The suite checks:
- the byte-exact round trip of every dataset;
- validity of every output;
- exact equality of nmrML arrays with the vendor data, and of decoded Varian and JCAMP-DX arrays with nmrglue;
- that broken documents and inconsistent metadata are rejected;
- that the extension schema still accepts nmrML 1.0.rc1 examples;
- that the schema, ontology, mapping rules and code agree.

## Repository layout

```
spec/
  nmrML-2D-specification.md        the specification
  schema/nmrML-2D.xsd              extension schema (generated by spec/tools/build_schema.py)
  ontology/nmr2d.ttl, nmr2d.owl    NMR2D vocabulary and structural model (OWL 2)
  ontology/nmr2d-shapes.ttl        SHACL shapes
  ontology/nmr2d-cv-mapping.xml    CV mapping rules (PSI CvMapping format)
  json-schema/                     JSON Schema of the intermediate
  survey/npmrd-survey.md           statistics of the NP-MRD deposits and the corpus conversion
  examples/                        abridged nmrML, intermediate excerpts and JSON-LD
  upstream/                        official nmrML 1.0.rc1 schema, CvMapping.xsd, nmrCV 1.1.0 (unchanged)
  tools/                           build scripts for the schema, ontology export and examples
docs/
  topspin-version-coverage.md      which TopSpin versions the Bruker reader supports, and why
environment.yml                    conda environment nmrML2D (runtime + development)
src/nmrml2d/
  bruker/     Bruker parser (jcampdx, textformats, binary, vocab, model, reader, restore)
  varian/     Agilent/Varian VnmrJ parser (procpar, fid, log, model, reader)
  jcampdx_nmr/ JCAMP-DX NMR parser (ASDF decoder, blocks and NTUPLES, embedded files, model, reader)
  formats.py  format detection and dispatch
  nmrml/      writer, reader (nmrml2d.read), vendor adapters, validator, CV terms, vocabulary hierarchy
  semantic/   RDF / JSON-LD export and SHACL validation
  convert.py  convert / batch: staged conversion, intermediate JSON lifecycle, failure logs
  viewer/     nmrml2d view: the self-contained viewer page and its local server
  cli.py      the nmrml2d command
tests/
```

## Licence

Code and schema: MIT ([`LICENSE`](LICENSE)). Specification text and vocabulary: CC BY 4.0 ([`spec/LICENSE`](spec/LICENSE)). Files in `spec/upstream/` and `tests/fixtures/upstream/` are from the nmrML project (MIT, see `spec/upstream/LICENSE-nmrML`).
