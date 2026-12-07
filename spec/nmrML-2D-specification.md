# nmrML 2D Extension: Specification

| | |
|---|---|
| **Document version** | 1.1.0-draft.1 (schema), NMR2D vocabulary 0.1.0, JSON intermediate 0.1.0 |
| **Date** | 17 November 2026 |
| **Status** | Draft for community review. Not yet endorsed by the nmrML / MSI working groups. |
| **Base standard** | nmrML 1.0.rc1 schema and nmrCV 1.1.0 (https://nmrml.org, https://github.com/nmrML/nmrML, commit 99b854e7) |
| **Editors** | Wishart Lab, University of Alberta |
| **Licence** | Specification text and vocabulary: CC BY 4.0. Schema and code: MIT. |

**Normative artifacts** (all in this repository):

| Artifact | Path | Role |
|---|---|---|
| XML Schema | `spec/schema/nmrML-2D.xsd` | Syntax of nmrML 2D documents. Generated from the official 1.0.rc1 schema by `spec/tools/build_schema.py`. |
| Vocabulary (OWL 2) | `spec/ontology/nmr2d.ttl` (Turtle), `spec/ontology/nmr2d.owl` (RDF/XML) | New terms (NMR2D) and the structural model for RDF metadata. |
| CV mapping rules | `spec/ontology/nmr2d-cv-mapping.xml` | Which CV terms are allowed at which XML location (PSI CvMapping format). |
| SHACL shapes | `spec/ontology/nmr2d-shapes.ttl` | Semantic constraints on RDF metadata of a data set. |
| JSON Schema | `spec/json-schema/nmrml2d-bruker-intermediate.schema.json` | The lossless JSON intermediate. |
| Upstream (unchanged) | `spec/upstream/` | nmrML 1.0.rc1 schema, CvMapping.xsd, nmrCV 1.1.0, nmrML 1.0 mapping file, licence. |

The reference implementation is the `nmrml2d` Python package in `src/`. Section 15 reports its results on twelve reference datasets.

---

## Contents

1. [Introduction](#1-introduction)
2. [Conformance language and conformance classes](#2-conformance-language-and-conformance-classes)
3. [Design principles](#3-design-principles)
4. [Architecture](#4-architecture)
5. [Namespaces, versions and identifiers](#5-namespaces-versions-and-identifiers)
6. [XML Schema extension](#6-xml-schema-extension)
7. [Data encoding rules](#7-data-encoding-rules)
8. [Semantic rules](#8-semantic-rules)
9. [Controlled vocabulary](#9-controlled-vocabulary)
10. [Lossless JSON intermediate](#10-lossless-json-intermediate)
11. [Semantic web layer: RDF, JSON-LD, SHACL](#11-semantic-web-layer-rdf-json-ld-shacl)
12. [Bruker TopSpin mapping](#12-bruker-topspin-mapping)
13. [Agilent/Varian VnmrJ mapping](#13-agilentvarian-vnmrj-mapping)
14. [JCAMP-DX mapping (JEOL Delta, MestReNova and other exporters)](#14-jcamp-dx-mapping-jeol-delta-mestrenova-and-other-exporters)
15. [Validation and reference results](#15-validation-and-reference-results)
16. [Issues found in nmrML 1.0.rc1 and nmrCV 1.1.0](#16-issues-found-in-nmrml-10rc1-and-nmrcv-110)
17. [Open issues and roadmap](#17-open-issues-and-roadmap)
18. [References](#18-references)
- [Appendix A: Abridged 2D document](#appendix-a-abridged-2d-document)
- [Appendix B: Reproducing the results](#appendix-b-reproducing-the-results)

---

## 1. Introduction

### 1.1 Purpose

nmrML is the open, vendor-neutral XML format for NMR data endorsed by the Metabolomics Standards Initiative (Schober et al., 2018). Its 1.0.rc1 schema and controlled vocabulary (nmrCV) are complete for one-dimensional (1D) data: raw FIDs, processed spectra, acquisition and processing parameters, and assignments. Two-dimensional (2D) experiments are now routine in metabolomics and natural-product work for identification and deconvolution (TOCSY, HSQC, HMBC, J-resolved, COSY, NOESY). They have no usable representation in nmrML 1.0.rc1. The schema contains placeholder multidimensional types, but they cannot carry a 2D spectrum in a way that another program can read back unambiguously (section 1.2).

This document specifies an **extension of nmrML for 2D data**, and the means to check it:
- an XML Schema extension that is a strict superset of nmrML 1.0.rc1;
- new vocabulary terms (NMR2D), defined in OWL 2 and aligned with nmrCV, ChEBI, UO, CHMO and IAO;
- CV mapping rules and SHACL shapes for semantic validation;
- a lossless JSON intermediate representation of vendor data from which nmrML is generated;
- a mapping from Bruker TopSpin data;
- a reference implementation with test results on real data.

1D data are **not** changed: a 1D data set MUST still be written as an nmrML 1.0.rc1 document that validates against the official 1.0.rc1 schema.

### 1.2 Gaps in nmrML 1.0.rc1 for 2D data

| # | Gap in nmrML 1.0.rc1 | Consequence | Addressed by |
|---|---|---|---|
| G1 | `SpectrumType` has a single `xAxis`; there is no axis for the indirect dimension. | The ppm (or Hz) scale of F1 cannot be recorded. | X3 `spectrumDimensionList` |
| G2 | `BinaryDataArrayType` has no shape or axis order. | A 2D array cannot be reshaped without outside knowledge. | X1 `arrayShape` |
| G3 | One `spectrumDataArray` per spectrum. | The hypercomplex components (RI, IR, II) needed for re-phasing are lost. | X1 `dataComponent`, X3 `additionalSpectrumDataArray` |
| G4 | `SpectrumListType` is a choice of `spectrum1D*` or `spectrumMultiD*`. | A 2D spectrum cannot be stored with its projections or reference 1D spectra. | X2 |
| G5 | Quadrature detection is one `encodingScheme` per acquisition. Indirect-dimension parameters reuse the direct-dimension type. The dedicated `AcquisitionIndirectDimensionParameterSetType` is never used. | The encoding per dimension, the t1 increment and the link between time and frequency dimensions are missing. | X6 |
| G6 | `PeakType` and `MultipletType` have one `center`. | 2D peaks and their assignments (one atom set per dimension) cannot be expressed. | X7, X9 `crossPeakList`, `crossPeakAssignment` |
| G7 | No record of processing order or data integrity. | A 2D spectrum's provenance (tilt, symmetrisation, re-phasing) and checksums are lost. | X1 `sha256`, X3/X4 `processingStepList` |
| G8 | nmrCV lacks terms for most 2D spectrum types, States/QF detection, spectral dimensions, hypercomplex components and multidimensional vendor files. | The new elements cannot be annotated with controlled terms. | Section 9 (NMR2D) |

### 1.3 Scope

In scope: homonuclear and heteronuclear 2D experiments in the solution state (COSY and variants, TOCSY, NOESY, ROESY, J-resolved, HSQC and variants, HMQC, HMBC, H2BC, HSQMBC, ADEQUATE, INADEQUATE, HETLOC, HSQC-TOCSY), raw and processed data, uniform and non-uniform sampling, documents without raw data (spectrum-only sources), and three source formats: Bruker TopSpin folders (section 12), Agilent/Varian VnmrJ folders (section 13) and JCAMP-DX files from JEOL Delta, MestReNova and other exporters (section 14). The mappings were tested on the deposits of a public repository (section 15.4).

Designed for, but not yet specified: three- and higher-dimensional data (the dimension model is n-dimensional; section 17), native JEOL `.jdf` files (none occur in the surveyed deposits), and the reconstruction of non-uniformly sampled data.

Out of scope: processing algorithms (the format records what was done, not how to do it), and display settings such as contour levels (these are kept in the lossless intermediate, not in nmrML).

---

## 2. Conformance language and conformance classes

The key words MUST, MUST NOT, REQUIRED, SHALL, SHOULD, SHOULD NOT, RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in RFC 2119 and RFC 8174 when, and only when, they appear in capitals.

| Conformance class | Requirements |
|---|---|
| **nmrML 2D document** | Valid against `nmrML-2D.xsd`. Satisfies the semantic rules S-1 to S-11 (section 8). Uses CV terms as required by the CV mapping rules (section 9.4). |
| **nmrML 1D document** | Valid against the official nmrML 1.0.rc1 schema, with `version="1.0.rc1"`. Uses only released vocabularies (nmrCV, UO, ChEBI). |
| **Writer** | Produces conforming documents. For 2D data, writes every hypercomplex component it has unless the user asks otherwise, and writes `sha256` on every binary array. |
| **Reader** | Accepts every conforming document. Uses `arrayShape`, `spectrumDimension` and `dataComponent` to interpret arrays. Ignores unknown `userParam`s. |
| **Validator** | Implements the three validation layers of section 15.1. |
| **Intermediate producer** | Produces JSON valid against the intermediate schema (section 10). Restores every input file byte-exactly when `source.lossless` is true. |

---

## 3. Design principles

1. **Backward compatibility.** Every document valid against nmrML 1.0.rc1 MUST remain valid against the extension schema. All schema changes are additive: new optional attributes, new optional elements at the end of sequences, and one choice relaxed to a sequence of the same optional elements. This is tested on upstream example files (section 15).
2. **1D unchanged.** 1D data keep using nmrML 1.0.rc1 itself, not the extension. Existing 1D tools are unaffected.
3. **Structure in the schema, meaning in the vocabulary.** As in nmrML 1.0 and mzML, the XSD fixes the structure and controlled terms carry the meaning. New meanings are new terms, not new elements, wherever possible.
4. **Reuse before invention.** Existing nmrCV terms are used wherever they fit. New terms are defined as subclasses of nmrCV terms and cross-referenced to CHMO. Nuclides come from ChEBI and units from UO.
5. **No silent loss.** Vendor data are first converted to a lossless intermediate that stores every file byte-exactly. The nmrML document carries the full status parameter sets, every source file's SHA-1 and SHA-256, and a checksum of every binary array.
6. **Verifiable.** Every rule in this document is checked by the reference validator, and the test suite includes documents that break each rule.
7. **FAIR by construction.** Persistent term IRIs, machine-readable metadata (JSON-LD), explicit licences and provenance support the FAIR principles (Wilkinson et al., 2016): findable via rich metadata, accessible via open formats, interoperable via shared ontologies, reusable via provenance and integrity data.

---

## 4. Architecture

```
 Bruker experiment folder                       nmrML 1.0.rc1 (1D)  ── official XSD
 (acqus, acqu2s, ser/fid, pdata/N/...)    ┌──>  nmrML 2D (2D)       ── nmrML-2D.xsd + CV mapping
            │                             │            │               + semantic rules S-1..S-11
            │  nmrml2d parse              │ nmrml2d    │
            v                             │ nmrml      │ nmrml2d validate --deep
 Lossless JSON intermediate  ─────────────┤            v
 (every file byte-exact + parsed values   │      validation report
  + vendor-neutral 'dataset' description) │
            │  nmrml2d restore            └──>  RDF / JSON-LD metadata ── nmr2d-shapes.ttl (SHACL)
            v                                    (NMR2D structural model)
 identical Bruker folder (SHA-256 checked)

 Vocabulary: nmrCV 1.1.0  +  NMR2D 0.1.0 (OWL 2)  +  UO, ChEBI (+ CHMO, IAO cross-references)
```

The intermediate decouples vendor parsing from nmrML writing. Another vendor needs only a new parser that fills the same `dataset` block (section 10.5). In the other direction, `nmrml2d.read` loads any nmrML document (1.0.rc1 or the extension, from any writer) into numpy arrays with their axes, for software that displays or processes the data.

---

## 5. Namespaces, versions and identifiers

| Item | Value |
|---|---|
| XML namespace | `http://nmrml.org/schema` (unchanged from 1.0.rc1) |
| `nmrML/@version` | `1.0.rc1` for 1D documents with raw data; `1.1.0-draft.1` for 2D documents and for documents without raw data (spectrum-only sources, X10 and S-12), which nmrML 1.0.rc1 cannot express because it requires `fidData` |
| Schema location (2D) | `http://nmrml.org/schema nmrML-2D.xsd` (to be replaced by a resolvable URL on publication) |
| NMR2D ontology IRI | `https://w3id.org/nmrml/nmr2d/nmr2d.owl`; version IRI `https://w3id.org/nmrml/nmr2d/0.1.0/nmr2d.owl` |
| NMR2D term IRI | `https://w3id.org/nmrml/nmr2d/NMR2D_nnnnnnn`; CURIE `NMR2D:nnnnnnn` |
| nmrCV term IRI | `http://nmrML.org/nmrCV#NMR:nnnnnnn`; CURIE `NMR:nnnnnnn` |
| cvList identifiers | `NMRCV` (nmrCV 1.1.0), `NMR2D` (this vocabulary), `UO`, `CHEBI` |
| Accession format | CURIE with a colon in every CV, e.g. `UO:0000169`, `CHEBI:36928` |
| Data set IRI (RDF) | `urn:nmrml2d:<manifest SHA-256>#dataset` by default: content-derived and stable across conversions |
| File extension | `.nmrML` for nmrML 1.0.rc1 documents (1D data, unchanged). `.2D.nmrML` for nmrML 2D extension documents. The final extension stays `.nmrML` because a 2D document is an nmrML document (the 2D schema is a superset of 1.0.rc1), so tools, file filters and format registries that key on the final extension recognise it. The `.2D` infix marks the use of the 2D extension. A 1D spectrum-only document keeps `.nmrML` and carries the extension version. Both are XML. Readers SHOULD select the schema from the `version` attribute, not from the file name. |

The w3id.org namespace is proposed; registration is part of the roadmap. NMR2D terms are candidates for nmrCV. If adopted there, each will keep its NMR2D IRI as an `owl:deprecated` alias with `obo:IAO_0100001` ("term replaced by") pointing to the nmrCV term.

---

## 6. XML Schema extension

### 6.1 Changes from nmrML 1.0.rc1

`spec/tools/build_schema.py` applies these edits to the unchanged official schema. Each edit must match exactly once, or the build fails. Every added construct carries the annotation `[nmrML-2D 1.1.0-draft.1]`.

| Id | Type changed | Change | Why it is backward compatible |
|---|---|---|---|
| X1 | `BinaryDataArrayType` | Optional attributes `arrayShape` (list of positive integers), `dataComponent` (pattern `[RI]{1,8}`), `sha256` (64 hex digits) | Optional attributes |
| X2 | `SpectrumListType` | `xs:choice(spectrum1D*, spectrumMultiD*)` → `xs:sequence(spectrum1D*, spectrumMultiD*)` | Every list allowed by the choice is allowed by the sequence |
| X3 | `SpectrumMultiDType` | Appended optional `spectrumDimensionList`, `intensityValueType`, `additionalSpectrumDataArray*`, `crossPeakList`, `processingStepList` | Optional elements after the existing sequence |
| X4 | `Spectrum1DType` | Appended optional `spectralProjectionParameterSet`, `processingStepList` | Same |
| X5 | `SpectralProjectionParameterSetType` | Optional attribute `sourceSpectrumRef` (IDREF) | Optional attribute (the type was unused in 1.0.rc1) |
| X6 | `AcquisitionDimensionParameterSetType` | Optional attributes `id`, `label`; appended optional `encodingMethod`, `dwellTime` | Optional |
| X7 | `SpectrumAnnotationListType` | Appended optional `crossPeakAssignment*` | Optional elements |
| X8 | `AtomType` | Optional attribute `z` | Optional attribute |
| X9 | New types | `ArrayShapeType`, `DataComponentType`, `DimensionRoleType`, `SpectrumDimensionListType`, `SpectrumDimensionType`, `PeakPositionType`, `CrossPeakType`, `CrossPeakListType`, `CrossPeakAssignmentType`, `ProcessingStepType`, `ProcessingStepListType` | New global types; nothing existing refers to them |
| X10 | `Acquisition1DType`, `AcquisitionMultiDType` | `fidData` optional (`minOccurs="0"`) | Relaxes a constraint; every 1.0.rc1 document still validates. Used only for spectrum-only documents (section 7.7, S-12) |

The existing multidimensional elements of 1.0.rc1 (`acquisitionMultiD`, `directDimensionParameterSet`, `encodingScheme`, `indirectDimensionParameterSet`, `spectrumMultiD`, `firstDimensionProcessingParameterSet`, `higherDimensionProcessingParameterSet`) are used **as defined in 1.0.rc1**. The extension adds only what they lack.

### 6.2 New and newly used elements

#### `spectrumDimension` (in `spectrumMultiD/spectrumDimensionList`)

One per axis of the spectrum array.

| Attribute / child | Card. | Content |
|---|---|---|
| `@id` | 1 | `xs:ID`, referenced by `peakPosition/@dimensionRef` |
| `@label` | 1 | Conventional label: `F2` (direct) and `F1` (indirect) for 2D |
| `@role` | 1 | `direct` or `indirect` |
| `@arrayAxis` | 1 | Index of this dimension in `arrayShape`, 0 = slowest-varying |
| `@numberOfDataPoints` | 1 | Points along this axis; MUST equal `arrayShape[arrayAxis]` |
| `@acquisitionDimensionRef` | 0..1 | `id` of the acquisition dimension (time domain) this axis was transformed from |
| `nucleus` | 1 | ChEBI atom term (`CHEBI:29236` protium atom, `CHEBI:36928` carbon-13 atom, `CHEBI:36934` nitrogen-15 atom, ...) |
| `axis` | 1 | `AxisWithUnitType`: unit (`UO:0000169` ppm or `UO:0000106` Hz), `startValue` = value at the first point, `endValue` = value at the last point |
| `spectrometerFrequency` | 1 | Frequency of 0 ppm for this dimension (MHz) |
| `spectralWidth` | 1 | Width covered by the points (Hz) |
| `referenceShift` | 0..1 | Referencing offset (Hz), e.g. Bruker SR |

#### `BinaryDataArrayType` attributes

| Attribute | Meaning |
|---|---|
| `arrayShape` | Axis sizes, slowest first, counted in values of `byteFormat`: a `Complex128` value counts once. Required on 2D arrays (S-2, S-7). |
| `dataComponent` | Hypercomplex component, one letter per spectral dimension starting with the **direct** dimension: `R` = real, `I` = imaginary. `RR`: real in F2 and F1. `IR`: imaginary in F2, real in F1. |
| `sha256` | SHA-256 of the array bytes after base64 decoding and zlib decompression. |

#### `additionalSpectrumDataArray`

Further components of the same spectrum (`RI`, `IR`, `II` for 2D), with the same `arrayShape` as `spectrumDataArray`, which holds the all-real component.

#### `intensityValueType`

A child of `NMR:1000202` *y-axis value type*: `NMR:1000205` *real value type* for phase-sensitive spectra, `NMR:1000204` *magnitude value type*, `NMR:1000203` *power value type*.

#### `acquisitionMultiD/acquisitionParameterSet` (1.0.rc1 element, now fully used)

- `directDimensionParameterSet` and each `indirectDimensionParameterSet` (`AcquisitionDimensionParameterSetType`) get `@id` (referenced by `spectrumDimension/@acquisitionDimensionRef`) and `@label`.
- `encodingMethod`: in the direct dimension, the detection mode (e.g. `NMR2D:0000023` *digital quadrature detection*); in an indirect dimension, the frequency-sign discrimination (e.g. `NMR:1400053` *States-TPPI*, `NMR:1400057` *echo anti-echo coherence selection*, `NMR2D:0000020` *States*, `NMR2D:0000021` *single-channel detection*).
- `dwellTime`: in the direct dimension, the dwell time; in an indirect dimension, the evolution-time increment between successive complex points (`NMR2D:0000081`).
- `encodingScheme` (1.0.rc1, required) MUST name the same method as the encodingMethod of the (single) indirect dimension of a 2D experiment.

#### `crossPeakList` / `crossPeak` / `peakPosition`

A cross peak has an optional `peakType` (`NMR2D:0000090` *cross peak*, `NMR2D:0000091` *diagonal peak*), optional `intensity` and `volume`, and one `peakPosition` per spectral dimension. A peak position has `dimensionRef`, `value` (in the dimension's axis unit unless a unit is given), an optional `width`, and optional `atoms/@atomRefs` for assignment.

#### `crossPeakAssignment` (in `spectrumAnnotationList`)

`chemicalCompound` (structure as in nmrML 1.0) plus a `crossPeakList` whose peak positions carry `atoms/@atomRefs`, so that each dimension of each cross peak is assigned to its own atoms. This replaces the ambiguous practice of listing pairs of 1D `multiplet` elements.

#### `processingStepList` / `processingStep`

An ordered processing history. Attributes: `order`, `timestamp`, `softwareRef`, `resultMd5` (vendor checksum of the data after the step). Children (from `ParamGroupType`): a `cvTerm` naming the operation when one exists (e.g. `NMR:1000070` FT, `NMR2D:0000052` tilt, `NMR2D:0000053` J-resolved symmetrisation, `NMR:1000225` polynomial baseline correction), and `userParam`s with the vendor command text.

#### `spectrum1D/spectralProjectionParameterSet`

Present when a 1D spectrum is a projection, row or column of a 2D spectrum: `projectionMethod` (child of `NMR:1400075` *spectral projection*, e.g. `NMR:1000100` *skyline projection*), `@projectionAxis` (dimension label kept) and `@sourceSpectrumRef`.

---

## 7. Data encoding rules

### 7.1 Binary arrays

1. Byte order MUST be little-endian. Arrays SHOULD be zlib-compressed (`compressed="true"`) and are base64-encoded, as in nmrML 1.0.
2. `byteFormat` names the value type. Writers SHOULD use `Complex128`, `Complex64`, `Float64`, `Float32`, `Integer32` or `Integer64`. Readers MUST compare it case-insensitively (nmrML 1.0 files use both `float64` and `Float64`).
3. Multidimensional arrays are stored in **row-major order** (`NMR2D:0000051`): the last axis of `arrayShape` varies fastest. The **direct dimension MUST be the last (fastest) axis** (S-3).
4. `encodedLength` MUST equal the number of base64 characters (S-8).
5. Writers MUST write `sha256` on every binary array of a 2D document. Validators in deep mode MUST check it (S-9).

### 7.2 Raw 2D data (`acquisitionMultiD/fidData`)

- `fidData` holds **every FID of the experiment in acquisition order**, one row per FID, as `Complex128`: `arrayShape = "<rows> <complex points per row>"`. For uniformly sampled 2D data, rows = `numberOfDataPoints` of the indirect dimension (TD1), and points = TD2/2.
- **One frequency-sign convention for all vendors.** `fidData` MUST be written so that numpy's `fftshift(fft(row))` (a forward discrete Fourier transform with the zero frequency moved to the centre) orders frequencies from lowest to highest: the convention of Bruker data. Agilent/Varian FIDs have the opposite sense and are written as the complex conjugate of the stored values (section 13.1); the document says so in a `fileContent` `userParam` ("FID frequency sign convention"). FIDs of unverified convention (JCAMP-DX FID blocks) are written as stored, with a note.
- Vendor row padding MUST be removed. Values MUST be the true signal intensities in float64: vendor integer scaling MUST be applied. For Bruker 32-bit integer data this is stored value × 2^NC (acqus NC), which is exact in float64. Evidence: rebuilding TopSpin's `1r` from the `fid` gives a fitted intensity ratio of 2^NC (log₂ = −5.99 for NC = −6, on two data sets with different NC_proc). Double-precision data (DTYPA = 2) are not scaled. The same applies to `acquisition1D/fidData`.
- The digital-filter group delay MUST NOT be removed. It is reported in `groupDelay` (points), as in nmrML 1.0.
- How rows combine into complex points of the indirect dimension is given by the indirect dimension's `encodingMethod` (e.g. for States and States-TPPI, consecutive row pairs are the cosine- and sine-modulated parts; for echo-antiecho, the echo and antiecho parts). Readers MUST NOT assume a combination scheme that is not stated.
- The indirect `dwellTime` is the evolution-time increment per complex point, 1/SW(F1). When the vendor gives it as a product of parameters (Bruker IN[0] × nd0, with nd0 in the pulse program), writers MUST check the product against 1/SW(F1). When the pulse program is not available, which is the case for most repository deposits, `dwellTime` MUST be derived from the spectral width and not from IN[0] alone, which is wrong whenever nd0 > 1 (HSQC, HMBC).
- **Non-uniform sampling.** Rows are the sampled points in acquisition order. The indirect dimension MUST have `samplingStrategy` = NMR:1000350 *non-uniform sampling*. When the sampling schedule is known it MUST be written as `samplingTimePoints` (Float64, the sampled evolution times in seconds = grid index × `dwellTime`), and the schedule file MUST be listed as a source file (NMR2D:0000097). The rows MUST be written as stored: when a stopped acquisition left allocated rows empty, they are kept and the integrity record says how many rows were acquired. A document whose schedule is unknown is valid, but it cannot be reconstructed: validators MUST warn.

### 7.3 Processed 2D spectra (`spectrumMultiD`)

- `spectrumDataArray` holds the all-real component (`dataComponent="RR"`). Other components go in `additionalSpectrumDataArray`, each with a distinct `dataComponent` (S-4).
- Intensities MUST be the actual values. Vendor integer scaling MUST be applied: for Bruker, stored integer × 2^NC_proc, which is exact in float64.
- Vendor storage layouts (e.g. Bruker submatrix tiling, `NMR2D:0000050`) MUST be undone. Arrays are always written in plain row-major order.

### 7.4 Axes

- Points along a dimension are equally spaced. `axis/@startValue` is the value at index 0 and `axis/@endValue` the value at index `numberOfDataPoints − 1`. For a chemical-shift axis, startValue is normally the highest ppm.
- Chemical-shift dimensions use ppm (`UO:0000169`) referenced to `spectrometerFrequency`. Dimensions without a chemical-shift scale use Hz (`UO:0000106`), relative to the carrier: in particular, **the J (indirect) dimension of a J-resolved spectrum MUST use Hz** (SHACL rule, section 11).
- `xAxis` (required by 1.0.rc1) MUST equal the `axis` of the direct dimension (S-5). It lets 1.0-aware readers find the direct axis.

### 7.5 Related 1D spectra

A 2D document MAY contain `spectrum1D` elements: projections, rows or columns (with `spectralProjectionParameterSet`, S-10), or reference spectra. They precede `spectrumMultiD` elements, because of the sequence order of X2.

### 7.7 Documents without raw data

Repositories hold processed spectra without their raw data: JCAMP-DX exports, and vendor folders whose raw files were not deposited. Such a source gives a **spectrum-only document**. It uses the extension version (`1.1.0-draft.1`) even for 1D data, omits `fidData` (X10), MUST declare NMR2D:0000102 *raw data not available* in `fileDescription/fileContent`, and MUST hold at least one spectrum (S-12). The acquisition parameter set is still written from whatever the source records (frequencies, nucleus, pulse sequence, temperature, solvent).

### 7.6 Vendor parameters and source files

- Writers SHOULD copy every vendor status parameter (Bruker `acqus`, `acqu2s`, `procs`, `proc2s`) into a `referenceableParamGroup`, one per file, as `userParam`s. Scalars get `valueType` `xsd:integer`, `xsd:double` or `xsd:string`; arrays get `list of <type> [lo..hi]`. This makes the nmrML document self-contained for parameters.
- Values that identify people, samples or computers are left out of these groups and of the processing history, matching the private fields of the other formats (sections 13.6 and 14.7). For Bruker data: `AUTOPOS` (sample barcode or changer position), `TI` (free-text title copy), `USERA1`–`USERA5` (user text) and any value holding an absolute path; in audit-trail entries, `user comment` text (e.g. an ICON-NMR user ID) and absolute paths (replaced by `[path removed]`). The JSON intermediate keeps them, because it is lossless. Titles are copied as written: a title that names a person has to be edited before the document is shared.
- Every file of the vendor data set SHOULD appear in `sourceFileList` with `@sha1` (1.0.rc1 attribute), a `userParam` `sha256`, a format term (`NMR:1400320` for Bruker) and a file-type term (section 12.3).

---

## 8. Semantic rules

These rules apply to nmrML 2D documents and cannot be expressed in XML Schema. The reference validator (`nmrml2d validate`) checks all of them. The test suite contains documents that break each one.

| Id | Rule (MUST) |
|---|---|
| S-1 | Every `spectrumMultiD` has a `spectrumDimensionList` and an `intensityValueType`. |
| S-2 | `spectrumDataArray` of a `spectrumMultiD` has `arrayShape`, and the product of its sizes equals `@numberOfDataPoints`. |
| S-3 | There is one `spectrumDimension` per axis of `arrayShape`, using array axes 0..n−1 once each. Each dimension's `numberOfDataPoints` equals `arrayShape[arrayAxis]`. Exactly one dimension has `role="direct"`, and it is the last (fastest) axis. `spectrometerFrequency` and `spectralWidth` are positive. |
| S-4 | `spectrumDataArray` holds the all-real component (`R` × n). Components are not repeated. Every `additionalSpectrumDataArray` has the same `arrayShape` and an n-letter `dataComponent`. |
| S-5 | `xAxis` has the same unit, start and end values as the direct dimension's `axis`. |
| S-6 | `acquisitionDimensionRef` names an acquisition dimension, and that dimension's `label` equals the spectral dimension's label. |
| S-7 | `fidData` of `acquisitionMultiD` has `arrayShape` with one axis per acquisition dimension. |
| S-8 | `encodedLength` equals the length of the base64 text. |
| S-9 | (Deep check) The decoded byte length equals the product of `arrayShape` × the size of `byteFormat`, and the SHA-256 of the decoded bytes equals `@sha256`. |
| S-10 | `spectralProjectionParameterSet/@sourceSpectrumRef` names a `spectrumMultiD`. |
| S-11 | A `crossPeak` gives at most one `peakPosition` per dimension, and only for dimensions of its own spectrum. |
| S-12 | A document without `fidData` declares NMR2D:0000102 *raw data not available* in `fileContent` and holds at least one spectrum. A document with `fidData` does not declare it. |

---

## 9. Controlled vocabulary

### 9.1 Vocabularies used

| cvList id | Vocabulary | Used for |
|---|---|---|
| `NMRCV` | nmrCV 1.1.0 | All terms that exist there: file types, software, instrument, processing, window functions, value types, TPPI / States-TPPI / echo-antiecho, HSQC and J-resolved spectra, ... |
| `NMR2D` | This specification, version 0.1.0 | Terms missing from nmrCV (section 9.3) |
| `UO` | Unit Ontology | ppm `UO:0000169`, Hz `UO:0000106`, MHz `UO:0000325`, s `UO:0000010`, µs `UO:0000029`, K `UO:0000012`, degree `UO:0000185`, T `UO:0000228`, dimensionless `UO:0000186` |
| `CHEBI` | ChEBI | Nuclides: `CHEBI:29236` protium atom (¹H), `CHEBI:29237` deuterium atom, `CHEBI:36928` carbon-13 atom, `CHEBI:36934` nitrogen-15 atom, `CHEBI:36940` fluorine-19 atom, `CHEBI:37971` phosphorus-31 atom |

CHMO (Chemical Methods Ontology) and IAO are referenced from the NMR2D ontology (`skos:closeMatch` / `skos:relatedMatch`, `rdfs:subClassOf`). They are not used in nmrML documents. All ChEBI, UO and CHMO identifiers in this specification were checked against the EBI Ontology Lookup Service.

1D documents use only `NMRCV`, `UO` and `CHEBI`, so that they conform to released vocabularies.

### 9.2 The NMR2D ontology

`spec/ontology/nmr2d.ttl` is an OWL 2 ontology:
- **Terms (61 classes):** each new class has a label, a textual definition (`IAO:0000115`), a curation status (`IAO:0000114`, currently *pending final vetting*), at least one parent in nmrCV or NMR2D, and, where useful, alternative labels, a definition source, the corresponding Bruker parameter (`nmr2d:brukerParameter`), the nmrML location (`nmr2d:nmrMLLocation`) and CHMO cross-references.
- **Structural model:** 2 classes (*NMR experiment data set* ⊑ IAO *data set*; *free induction decay data* ⊑ IAO *data item*), 12 object properties and 16 datatype properties. RDF metadata use them (section 11).
- **External terms** are declared MIREOT-style (IRI, label, parents as in the source) and are not imported. The file loads offline, and no axiom about another ontology's term is asserted (checked by the test suite).

The vocabulary keeps the modelling style of nmrCV (a taxonomy with existential restrictions only, OBO-compatible) so that terms can move into nmrCV unchanged.

### 9.3 NMR2D terms

| ID | Label | Parent(s) | Bruker | CHMO |
|---|---|---|---|---|
| NMR2D:0000001 | correlation spectroscopy spectrum | NMR:1000120 homonuclear chemical shift spectrum, NMR:1400162 2D spectrum | PULPROG = cosy* | CHMO:0002450 |
| NMR2D:0000002 | double-quantum-filtered correlation spectroscopy spectrum | NMR2D:0000001 correlation spectroscopy spectrum | PULPROG = cosydq* | CHMO:0002382 |
| NMR2D:0000003 | total correlation spectroscopy spectrum | NMR:1000120 homonuclear chemical shift spectrum, NMR:1400162 2D spectrum | PULPROG = dipsi2*, mlev* | CHMO:0000605 |
| NMR2D:0000004 | nuclear Overhauser effect spectroscopy spectrum | NMR:1000120 homonuclear chemical shift spectrum, NMR:1400162 2D spectrum | PULPROG = noesy* (2D) | CHMO:0000607 |
| NMR2D:0000005 | rotating-frame Overhauser effect spectroscopy spectrum | NMR:1000120 homonuclear chemical shift spectrum, NMR:1400162 2D spectrum |  | CHMO:0000610 |
| NMR2D:0000006 | heteronuclear multiple bond correlation spectrum | NMR:1000121 heteronuclear chemical shift spectrum, NMR:1400162 2D spectrum | PULPROG = hmbc* | CHMO:0000935 |
| NMR2D:0000007 | heteronuclear multiple quantum coherence spectrum | NMR:1000121 heteronuclear chemical shift spectrum, NMR:1400162 2D spectrum | PULPROG = hmqc* | CHMO:0000603 |
| NMR2D:0000008 | multiplicity-edited heteronuclear single quantum coherence spectrum | NMR:1000107 heteronuclear single quantum coherence spectrum | PULPROG = hsqced* |  |
| NMR2D:0000009 | heteronuclear single quantum coherence-total correlation spectroscopy spectrum | NMR:1000121 heteronuclear chemical shift spectrum, NMR:1400162 2D spectrum |  | CHMO:0001071 |
| NMR2D:0000010 | correlation spectroscopy pulse sequence | NMR:1000220 2D pulse sequence | PULPROG = cosy* |  |
| NMR2D:0000011 | nuclear Overhauser effect spectroscopy pulse sequence | NMR:1000220 2D pulse sequence |  |  |
| NMR2D:0000012 | heteronuclear single quantum coherence pulse sequence | NMR:1000220 2D pulse sequence | PULPROG = hsqc* |  |
| NMR2D:0000013 | sensitivity-improved echo-antiecho heteronuclear single quantum coherence pulse sequence | NMR2D:0000012 heteronuclear single quantum coherence pulse sequence | PULPROG = hsqcetgpsisp* |  |
| NMR2D:0000014 | heteronuclear multiple bond correlation pulse sequence | NMR:1000220 2D pulse sequence |  |  |
| NMR2D:0000015 | DIPSI-2 total correlation spectroscopy pulse sequence | NMR:1400168 total correlation spectroscopy pulse sequence | PULPROG = dipsi2* |  |
| NMR2D:0000016 | gradient-selected J-resolved pulse sequence | NMR:1400170 J-resolved pulse sequence | PULPROG = jresgp* |  |
| NMR2D:0000017 | rotating-frame Overhauser effect spectroscopy pulse sequence | NMR:1000220 2D pulse sequence |  |  |
| NMR2D:0000018 | heteronuclear multiple quantum coherence pulse sequence | NMR:1000220 2D pulse sequence |  |  |
| NMR2D:0000020 | States quadrature detection | NMR:1400048 data encoding | FnMODE = States (4); MC2 = States (3) |  |
| NMR2D:0000021 | single-channel detection | NMR:1400048 data encoding | FnMODE = QF (1); MC2 = QF (0); AQ_mod = qf (0) |  |
| NMR2D:0000022 | sequential quadrature detection | NMR:1000008 quadrature detection | FnMODE = QSEQ (2); MC2 = QSEQ (1); AQ_mod = qseq (2) |  |
| NMR2D:0000023 | digital quadrature detection | NMR:1000008 quadrature detection | AQ_mod = DQD (3) |  |
| NMR2D:0000024 | simultaneous quadrature detection | NMR:1000008 quadrature detection | AQ_mod = qsim (1) |  |
| NMR2D:0000030 | spectral dimension | NMR:1000201 2D spectrum coordinate system descriptor |  |  |
| NMR2D:0000031 | direct dimension | NMR2D:0000030 spectral dimension | acqus, procs |  |
| NMR2D:0000032 | indirect dimension | NMR2D:0000030 spectral dimension | acqu2s, proc2s |  |
| NMR2D:0000040 | hypercomplex data component | NMR:1000172 NMR spectrum descriptor |  |  |
| NMR2D:0000041 | real-real component | NMR2D:0000040 hypercomplex data component | file 2rr |  |
| NMR2D:0000042 | real-imaginary component | NMR2D:0000040 hypercomplex data component | file 2ri |  |
| NMR2D:0000043 | imaginary-real component | NMR2D:0000040 hypercomplex data component | file 2ir |  |
| NMR2D:0000044 | imaginary-imaginary component | NMR2D:0000040 hypercomplex data component | file 2ii |  |
| NMR2D:0000050 | submatrix storage layout | NMR:1000011 data file attribute | XDIM (procs, proc2s) |  |
| NMR2D:0000051 | row-major array storage | NMR:1000011 data file attribute |  |  |
| NMR2D:0000052 | spectrum tilt | NMR:1400038 frequency domain data processing | command tilt; TILT = yes |  |
| NMR2D:0000053 | J-resolved symmetrization | NMR:1400081 symmetrisation | command symj; SYMM = symj (3) |  |
| NMR2D:0000054 | magnitude calculation | NMR:1400038 frequency domain data processing | PH_mod = mc (2); commands xf2m, xf1m |  |
| NMR2D:0000060 | Bruker ser file | NMR:1000264 Bruker FID file | file ser; TD, DTYPA, BYTORDA |  |
| NMR2D:0000061 | Bruker 2rr file | NMR:1000318 Bruker NMR spectrum file |  |  |
| NMR2D:0000062 | Bruker 2ri file | NMR:1000318 Bruker NMR spectrum file |  |  |
| NMR2D:0000063 | Bruker 2ir file | NMR:1000318 Bruker NMR spectrum file |  |  |
| NMR2D:0000064 | Bruker 2ii file | NMR:1000318 Bruker NMR spectrum file |  |  |
| NMR2D:0000065 | Bruker 1i file | NMR:1000318 Bruker NMR spectrum file |  |  |
| NMR2D:0000066 | audit trail file | NMR:1400267 data file |  |  |
| NMR2D:0000067 | acquisition audit trail file | NMR2D:0000066 audit trail file, NMR:1000310 acquisition log file | file audita.txt |  |
| NMR2D:0000068 | processing audit trail file | NMR2D:0000066 audit trail file | file pdata/N/auditp.txt |  |
| NMR2D:0000069 | gradient shape file | NMR:1400122 pulse sequence file | files gpnam*, EA |  |
| NMR2D:0000070 | composite pulse decoupling program file | NMR:1400122 pulse sequence file | files cpdprg*; CPDPRG |  |
| NMR2D:0000071 | frequency list file | NMR:1400122 pulse sequence file | files fq1list ... fq8list |  |
| NMR2D:0000080 | number of increments | NMR:1400017 number of acquisition data points | TD (acqu2s) |  |
| NMR2D:0000081 | evolution time increment | NMR:1400023 dwell time | IN[0] x nd0 (2D) |  |
| NMR2D:0000082 | mixing time | NMR:1001954 NMR acquisition parameter | D[9] (TOCSY), D[8] (NOESY), as defined in the pulse program |  |
| NMR2D:0000083 | heteronuclear one-bond coupling constant setting | NMR:1001954 NMR acquisition parameter | CNST[2] = J(XH) |  |
| NMR2D:0000084 | receiver gain | NMR:1001954 NMR acquisition parameter | RG |  |
| NMR2D:0000085 | spectral reference frequency | NMR:1000201 2D spectrum coordinate system descriptor | SF (procs, proc2s) |  |
| NMR2D:0000086 | intensity scaling exponent | NMR:1000172 NMR spectrum descriptor | NC_proc |  |
| NMR2D:0000087 | radiofrequency nutation frequency | NMR:1400027 field strength |  |  |
| NMR2D:0000090 | cross peak | NMR:1000231 peak feature |  |  |
| NMR2D:0000091 | diagonal peak | NMR:1000231 peak feature |  |  |
| NMR2D:0000092 | cross peak volume | NMR:1000172 NMR spectrum descriptor |  |  |
| NMR2D:0000095 | audit trail checksum verification | NMR:1400116 NMR quality check |  |  |
| NMR2D:0000096 | SHA-256 | NMR:1000561 data file checksum type |  |  |
| NMR2D:0000097 | sampling schedule file | NMR:1400267 data file | file nuslist |  |
| NMR2D:0000098 | precompiled pulse program file | NMR:1400122 pulse sequence file | file pulseprogram.precomp (TopSpin 4.x) |  |
| NMR2D:0000099 | pulse program include file | NMR:1400122 pulse sequence file | files lists/pp/*.incl (TopSpin 4.x) |  |
| NMR2D:0000102 | raw data not available | NMR:1000524 data file content |  |  |
| NMR2D:0000103 | JCAMP-DX NMR data file | NMR:1400267 data file | (JCAMP-DX `.jdx`, `.dx`) |  |
| NMR2D:0000104 | heteronuclear two-bond correlation spectrum | NMR:1000121 heteronuclear chemical shift spectrum, NMR:1400162 2D spectrum | PULPROG = h2bc* (VnmrJ gH2BC) |  |
| NMR2D:0000105 | ADEQUATE spectrum | NMR:1000121, NMR:1400162 | PULPROG = adeq* |  |
| NMR2D:0000106 | INADEQUATE spectrum | NMR:1000120 homonuclear chemical shift spectrum, NMR:1400162 | PULPROG = inad* |  |
| NMR2D:0000107 | heteronuclear single quantum multiple bond correlation spectrum | NMR:1000121, NMR:1400162 | PULPROG = *hsqmbc* |  |
| NMR2D:0000108 | HETLOC spectrum | NMR:1400162 2D spectrum | PULPROG = hetloc* |  |
| NMR2D:0000109 | NOAH supersequence | NMR:1000220 2D pulse sequence | PULPROG = noah* |  |
| NMR2D:0000110 | DEPT pulse sequence | NMR:1400169 1D pulse sequence | PULPROG = dept* |  |
| NMR2D:0000111 | attached proton test pulse sequence | NMR:1400169 | PULPROG = jmod*, apt* |  |
| NMR2D:0000112 | selective 1D NOESY pulse sequence | NMR:1400169 | PULPROG = selno* |  |
| NMR2D:0000113 | selective 1D TOCSY pulse sequence | NMR:1400169 | PULPROG = selml*, seldi* |  |
| NMR2D:0000114 | selective 1D ROESY pulse sequence | NMR:1400169 | PULPROG = selro* |  |
| NMR2D:0000115 | OpenVnmrJ software | NMR:1000276 Varian NMR software | (procpar `parver`) |  |
| NMR2D:0000116 | acquisition completeness check | NMR:1400116 NMR quality check |  |  |
| NMR2D:0000117 | sampling schedule availability check | NMR:1400116 |  |  |
| NMR2D:0000118 | data file identity check | NMR:1400116 |  |  |

1D documents of version 1.0.rc1 use released nmrCV terms only; the pulse-sequence terms NMR2D:0000110–0000114 appear in extension documents (and in the JSON intermediate and RDF export).
| NMR2D:0000100 | NMR experiment data set | IAO:0000100 data set |  |  |
| NMR2D:0000101 | free induction decay data | IAO:0000027 data item |  |  |

Identifiers ending in 9 or left unused within a block (e.g. 0000019, 0000025–0000029) are reserved for related terms.

### 9.4 CV mapping rules

`spec/ontology/nmr2d-cv-mapping.xml` uses the PSI CvMapping format of nmrML 1.0 and validates against its `CvMapping.xsd`. A `CvTerm` with `useTerm="true"` allows that term; `allowChildren="true"` allows its descendants in nmrCV + NMR2D. For ChEBI and UO the validator checks that the accession belongs to the referenced CV.

| Rule | Location | Level | Allowed |
|---|---|---|---|
| fileContent_may | `fileDescription/fileContent/cvParam` | MAY | descendants of NMR:1000524 *data file content*, NMR:1400196 *NMR instrument parameter set* |
| sourceFile_format_must | `sourceFileList/sourceFile/cvParam` | MUST | descendants of NMR:1001459 *data file format*; NMR:1400267 *data file* and descendants |
| software_must | `softwareList/software` | MUST | NMR:1400213 *NMR software* and descendants |
| instrumentConfiguration_must | `instrumentConfiguration/cvParam` | MUST | NMR instrument, instrument model, manufacturer, NMR probe (and descendants) |
| instrumentConfiguration_unit_may | `instrumentConfiguration/cvParamWithUnit` | MAY | NMR:1400027 *field strength* and descendants |
| sampleContainer_must | `acquisitionMultiD/.../sampleContainer` | MUST | NMR sample tube, sample introduction parameter, NMR sample holder |
| pulseSequence_should | `acquisitionMultiD/.../pulseSequence/cvParam` | SHOULD | NMR:1000220 *2D pulse sequence* and descendants |
| encodingScheme_must | `acquisitionMultiD/.../encodingScheme` | MUST | descendants of NMR:1400048 *data encoding*; NMR:1000008 *quadrature detection* and descendants |
| direct_encodingMethod_should | `directDimensionParameterSet/encodingMethod` | SHOULD | same as above |
| indirect_encodingMethod_must | `indirectDimensionParameterSet/encodingMethod` | MUST | same as above |
| samplingStrategy_must | `indirectDimensionParameterSet/samplingStrategy` | MUST | descendants of NMR:1000348 *NMR sampling strategy* |
| (indirect_)acquisitionNucleus_must | `*DimensionParameterSet/acquisitionNucleus` | MUST | ChEBI atoms |
| dataTransformation_must | `spectrumMultiD/processingParameterSet/dataTransformationMethod` | MUST | descendants of NMR:1400042 *NMR data processing* |
| windowFunctionMethod_must | `spectrumMultiD/*/windowFunction/windowFunctionMethod` | MUST | descendants of NMR:1400068 *window function for apodization* |
| windowFunctionParameter_must | `.../windowFunction/windowFunctionParameter` | MUST | descendants of NMR:1400096 *window function parameter*; NMR:1400097 *line broadening* (see 14.2) |
| spectrumDimension_nucleus_must | `spectrumDimension/nucleus` | MUST | ChEBI atoms |
| spectrumDimension_axisUnit_must | `spectrumDimension/axis/@unitAccession` | MUST (XOR) | UO:0000169 ppm, UO:0000106 Hz |
| intensityValueType_must | `spectrumMultiD/intensityValueType` | MUST | descendants of NMR:1000202 *y-axis value type* |
| projectionMethod_must | `spectrum1D/spectralProjectionParameterSet/projectionMethod` | MUST | descendants of NMR:1400075 *spectral projection* |
| processingStep_may | `*/processingStepList/processingStep/cvTerm` | MAY | descendants of NMR:1400042 *NMR data processing* |
| crossPeak_type_must | `crossPeak/peakType` | MAY | descendants of NMR:1000231 *peak feature* |

Independently of the rules, every `cvRef` and `unitCvRef` MUST be declared in `cvList`. Every NMRCV / NMR2D accession MUST exist, and its `name` MUST equal the term label (compared after collapsing whitespace, see 14.2).

---

## 10. Lossless JSON intermediate

### 10.1 Purpose

The intermediate is the hand-over point between vendor parsing and nmrML writing, and an archival representation in its own right. It MUST lose nothing: `nmrml2d restore` rebuilds the original folder, and every file is checked against its SHA-256. There is one intermediate per source format with the same top-level structure and the same vendor-neutral `dataset` block: `nmrml2d-bruker-intermediate`, `nmrml2d-varian-intermediate` (section 13) and `nmrml2d-jcampdx-intermediate` (section 14). The JSON Schema of the Bruker intermediate is `spec/json-schema/nmrml2d-bruker-intermediate.schema.json` (JSON Schema 2020-12); the other two follow the same structure, and their `files[].parsed` content is described in sections 13 and 14. Values a scrub step should consider (personal names, hosts, paths) are listed in `source.private_fields` without being repeated; writers do not copy them into nmrML.

### 10.2 Top-level structure

| Key | Content |
|---|---|
| `schema`, `schema_version` | `"nmrml2d-bruker-intermediate"` (or `-varian-`, `-jcampdx-`), `"0.1.0"` |
| `generator`, `created` | Software name and versions; UTC timestamp |
| `source` | Vendor, folder name, file count, total bytes, excluded OS files (`.DS_Store`, `Thumbs.db`, `._*`), `manifest_sha256`, `lossless`, `binary_mode` |
| `context` | User-supplied information about the sample and experiment, e.g. from a dataset dictionary (`nmr_types.csv`): `sample_label`, `experiment_label` |
| `dataset` | The vendor-neutral description: `acquisition`, `processing[]`, `context_check` (10.5) |
| `integrity` | Results of all integrity checks (10.6) |
| `files[]` | One entry per file (10.3) |

`manifest_sha256` is the SHA-256 of the lines `<sha256>  <path>` of all files in path order, joined by newlines. It identifies the data set by content.

### 10.3 File entries

Every file has `path`, `size`, `sha256`, `sha1`, `md5`, `role` (e.g. `acquisition_status_parameters`, `raw_data_nd`, `processed_data_2d`, `pulse_program`, `rf_shape`, `processing_audit_trail`), `format`, `content`, and, where applicable, `parsed` and `binary`.

`content` is one of:
- `{"encoding": "text", "charset": "utf-8" | "latin-1", "text": ...}`: only if re-encoding the text gives the original bytes, with line endings kept;
- `{"encoding": "base64", "compression": "zlib" | null, "data": ...}`;
- `{"encoding": "external", "href": ...}`: bytes stored in a side file, still lossless;
- `{"encoding": "omitted"}`: only with `binary_mode = "none"`, in which case `source.lossless` is false.

### 10.4 Parsed content

| Format | Parsed into |
|---|---|
| JCAMP-DX parameter files (acqus, acqu2s, procs, proc2s, clevels, specpar, uxnmr.par, ...) | Header LDRs; `$$` comments with line numbers; TopSpin provenance (timestamp, user@host, original path, process); every `##$` parameter with type (`integer`, `float`, `string`, `word`, `array`, `empty`, `multiline_string`), value, array index range and element types, raw text, inline comment and line; record order; warnings (e.g. array count mismatch) |
| JCAMP-DX shapes (spnam*, gpnam*, EA) | Header, shape parameters, numeric table (`XYDATA` amplitudes or `XYPOINTS` amplitude/phase pairs) |
| Audit trails (audita.txt, auditp.txt) | Entries (number, when, who, where, process, version, what, first-line action), data hashes, configuration hash, session markers, verified self-hash |
| Pulse programs (pulseprogram, stanprogram*, cpdprg*) | Name, version, description, `$CLASS/$DIM/$TYPE/$SUBTYPE/$COMMENT` directives, include files, source files, parameter definitions (`;d1 : relaxation delay ...`), literature references |
| format.temp | Parameter editor definitions: type, class, range, relations, format and description per parameter |
| uxnmr.info, shimvalues, vtc_pid_settings, gradient_calib, fq1list, parm.txt, portf, precom.output, title | Key/value pairs, tables, XML blocks, lists |
| PNG / PDF | Signature, image size / PDF version and page count |
| fid, ser, 1r, 1i, 2rr, 2ri, 2ir, 2ii | Layout descriptor (below) and statistics |

Binary layout descriptors give the value type, byte order, NumPy dtype, shape (slowest first), row padding (raw data), submatrix shape and grid (processed 2D), intensity scaling (`2**NC_proc`), hypercomplex component per dimension, and statistics: min, max, mean and non-finite count; for raw 2D data, the number of all-zero FID rows.

### 10.5 The `dataset` block

The vendor-neutral description that the nmrML writer and the RDF export read. Derived values carry a parallel `sources` map back to the vendor parameter, e.g. `"spectral_width_Hz": "acqus:SW_h"`, `"increment_s": "acqus:IN[0] x nd0 (pulseprogram definition)"`.

- `acquisition`: dimensionality, pulse program (name, title, directives, references, parameter definitions with values), experiment classification (key, label, nuclei, display name such as "1H-13C HSQC", sequence features decoded from the program name), start time, scans, dummy scans, receiver gain, relaxation delay, mixing time, coupling constants, temperature, spinning rate, solvent, digital filter (mode, firmware, decimation, group delay), raw-data type, spectrometer channels, instrument (system, field, probe, cryoprobe and inverse flags), software, and `dimensions[]`. Each dimension has a label, role, parameter file, storage axis, nucleus, TD, spectral width, carrier and basic frequency, offset, the 90° pulse of its channel, the RF nutation frequency and B1, and, for the direct dimension, detection mode, dwell time, acquisition time and decoupling. Indirect dimensions add quadrature detection, increment and its consistency with the spectral width, sampling, and NUS parameters.
- `processing[]`, one per `pdata/N`: kind (1D spectrum, 2D spectrum, 1D projection), value type, tilt, symmetrisation, scaling exponent, projection details, and `dimensions[]`. Each dimension has size, reference frequency, spectral width, offset, ppm and Hz axes with their formula, preferred axis unit, reference shift, phase correction, window function, Fourier transform and indirect mode, baseline correction, linear prediction, strip and group-delay settings. Each `processing` entry also lists its data files with component and shape, and its processing history.
- `context_check`: whether the dictionary's experiment label agrees with the experiment inferred from the pulse program.

### 10.6 Integrity checks

| Check | Method |
|---|---|
| Raw file size | rows × padded row size = file size; rows = product of indirect TDs, or for non-uniform sampling the rows allocated for the schedule, NusTD(F1) × NusAMOUNT / 100 |
| NUS schedule acquired | For non-uniform sampling: TD(F1) (rows acquired) = rows allocated; fewer means the acquisition stopped before the schedule was complete |
| Processed file size | product of SI × item size; SI a multiple of XDIM |
| FID rows hold data | Counts all-zero rows of raw 2D data (empty rows after the last acquired row of a stopped NUS acquisition are reported as such, not as damage) |
| Audit-trail data hash | The latest `data hash MD5` (or `double data hash MD5`, TopSpin 4.x) of `audita.txt` must match the raw data file; that of `pdata/N/auditp.txt` must match a processed data file. All historical hashes are listed with any matching file. When the file the hash refers to is not in the source (a deposit that kept `pdata/N` parameters but not `1r`/`2rr`), the check is listed under `integrity.not_checkable`, not as a failure. |
| Audit-trail self-hash | The trailing `$$ hash MD5` of an audit file is the MD5 of all bytes before `##END=` (established on the reference data: 25 of 25 files) |
| Dictionary consistency | Dictionary experiment label vs. pulse-program classification |

---

## 11. Semantic web layer: RDF, JSON-LD, SHACL

`nmrml2d rdf` describes a data set in RDF with the NMR2D structural model. The description covers the data set, its raw data and time-domain dimensions, its spectra and their frequency dimensions, data components, projections and source files (path and SHA-256), using nmrCV / NMR2D classes as types and ChEBI / UO IRIs as values. Binary data are not exported, so the description can be published as FAIR metadata alongside the data (e.g. in a repository landing page).

`spec/ontology/nmr2d-shapes.ttl` constrains such descriptions. Validate with the ontology as ontology graph and RDFS inference (`pyshacl -s nmr2d-shapes.ttl -e nmr2d.ttl -i rdfs data.ttl`).

| Shape | Constraint |
|---|---|
| DatasetShape | One dimensionality (≤ 4), one pulse program, one raw data item, ≥ 1 source file. Raw data has as many dimensions as the dimensionality. |
| SourceFileShape | One path, one SHA-256 (64 hex digits) |
| RawDataShape / TimeDomainDimensionShape | Exactly one direct dimension. Every time-domain dimension has TD, spectral width and carrier frequency > 0 and one ChEBI nucleus. An indirect dimension has one encoding method and a positive evolution increment. |
| SpectrumDimensionShape | Label, positive integer point count, spectral width and reference frequency > 0, axis start/end, axis unit ppm or Hz, a nucleus. The axis range is within the spectral width. |
| TwoDimensionalSpectrumShape | Exactly two dimensions, exactly one direct, RR component present, array axes unique |
| HeteronuclearSpectrumShape | Different nuclei in the two dimensions (targets NMR:1000121 and NMR:1000107) |
| HomonuclearSpectrumShape | Same nucleus in both dimensions (NMR:1000120, NMR:1000086) |
| HSQCSpectrumShape | ¹H direct; ¹³C or ¹⁵N indirect |
| JResolvedSpectrumShape | J dimension in Hz |
| ProjectionShape | A projection is a 1D spectrum of exactly one 2D spectrum |

---

## 12. Bruker TopSpin mapping

### 12.1 Conventions established for this specification

| Convention | Source / evidence |
|---|---|
| Enumerated parameters are stored as the 0-based index into the parameter's list of values. | Bruker, *TopSpin 2.1 Processing Commands and Parameters*, §2.2 |
| Processed intensities = stored integer × 2^NC_proc | Same manual (NC_proc); nmrglue `scale_pdata` |
| OFFSET = ppm of the first data point; SR = SF − BF1 | Same manual (OFFSET, SR) |
| 2D processed files are stored in submatrices of XDIM(F1) × XDIM(F2), submatrices row-major | nmrglue `reorder_submatrix`; implementation cross-checked on synthetic tiled data |
| ser rows are padded to multiples of 1024 bytes, for int32 and float64 data | File sizes of all reference data sets and of TopSpin 1.3–4.5 deposits (NP-MRD survey, section 15.4) |
| Raw intensities = stored integer × 2^NC (acqus NC); float64 raw data are not scaled | Rebuild of TopSpin's 1r from the fid: fitted ratio 2^NC (log₂ −5.99 for NC = −6) on two data sets with NC_proc −5 and −1 |
| Digital-filter group delay: GRPDLY when DSPFVS ≥ 20; for DSPFVS 10–13 (XWIN-NMR, TopSpin 1.x/2.x consoles, GRPDLY = −1 or absent) from the published DSP table indexed by DSPFVS and DECIM | Table of W. M. Westler and F. Abildgaard as distributed with nmrglue; used for 4 % of the surveyed Bruker deposits |
| Non-uniformly sampled ser files are allocated for NusTD(F1) × NusAMOUNT/100 rows; TD(F1) counts the rows acquired; nuslist holds one sampled grid index per row (2D) | NP-MRD deposits 9283 (TopSpin 4.1, 128 of 256 points, nuslist 128 lines) and 32351 (TopSpin 3.6, 210 of 256 rows acquired, the rest zero) |
| The pulse program is `pulseprogram`; TopSpin 4.x writes `pulseprogram.precomp` (C-preprocessed) and copies `lists/pp/<PULPROG>` and its `*.incl` files instead | TopSpin 4.3–4.5 deposits; `lists/pp/<PULPROG>` is used first because it keeps the definition comments |
| The sine-bell shift SSB is a divisor: the window starts at π/SSB (SSB = 2: cosine; 0 or 1: sine). nmrML `angle of sinusoid` is written in degrees, 180/SSB | TopSpin Processing Reference (SSB) |
| The processing software version is the TITLE of procs, which can differ from the acquisition version in acqus | Deposits acquired in TopSpin 3.6 and processed in 4.0 (section 15.4) |
| In `2xy` processed files, `x` refers to F2 and `y` to F1 (`2ir` = imaginary in F2, real in F1) | Measured on HC_rep and HH_rep: the Hilbert transform of 2rr along F2 correlates with 2ir (\|r\| = 0.998, 0.970), and along F1 with 2ri (\|r\| = 1.000, 0.996) |
| Indirect evolution increment = IN[0] × nd0, with nd0 from the pulse program definitions; without a pulse program, 1/SW_h(acqu2s), with nd0 inferred as 1/(IN[0]·SW_h) when that is an integer | `nd0` defined in hsqcetgpsisp.2 (2), dipsi2esgpph (1), jresgpprqf (2); the product equals 1/SW(F1) within 0.5 % (IN is rounded to the console timing resolution) in all reference and surveyed 2D data |
| The 90° pulse of a dimension is the pulse the pulse program defines as "f*k* channel - 90 degree high power pulse" for the channel *k* carrying that nucleus | Pulse program definitions (p1 for f1 ¹H, p3 for f2 ¹³C in hsqcetgpsisp.2) |
| Sample spinning rate = RO; MASR is the magic-angle spinning rate (meaningless for liquids probes) | acqus of the reference data (RO = 0, MASR = 4200) |

### 12.2 Parameter mapping

| nmrML | Bruker source |
|---|---|
| `acquisitionParameterSet/@numberOfScans`, `@numberOfSteadyStateScans` | NS, DS |
| `sampleAcquisitionTemperature` (K) | TE |
| `spinningRate` (Hz) | RO |
| `relaxationDelay` (s) | D[1] |
| `pulseSequence/cvParam` | Pulse sequence class from PULPROG (section 9.3, nmrCV NMR:1400142 / NMR:1400167 for 1D NOESY / CPMG) |
| `pulseSequence/userParam` | PULPROG, and each pulse-program definition with its acquired value (D, P, PLW, CNST, SPW, GPZ, ... arrays) |
| `solventSuppressionMethod` | NMR:1400066 when the program uses presaturation |
| `groupDelay` (points) | GRPDLY; DSP table for DSPFVS 10–13 (12.1) |
| `*DimensionParameterSet/@numberOfDataPoints` | TD (acqus / acqu2s) |
| `acquisitionNucleus` | NUC1 (acqus / acqu2s), mapped to ChEBI |
| `sweepWidth` (Hz) | SW_h |
| `irradiationFrequency` (MHz) / `irradiationFrequencyOffset` (Hz) | SFO1 / O1 |
| `pulseWidth` (µs) | 90° pulse of the dimension's channel (12.1) |
| `effectiveExcitationField` (T) | B1 = 2π·ν1/\|γ\|, ν1 = 1/(4·p90) |
| `@decoupled`, `decouplingNucleus` | `cpd*:f`*k* statements of the pulse program, NUC*k* |
| `samplingStrategy` | FnTYPE (2 = non-uniform sampling) |
| `samplingTimePoints` (s) | nuslist grid indices × indirect dwellTime |
| `encodingScheme`, indirect `encodingMethod` | FnMODE (acqu2s); MC2 when FnMODE is undefined |
| direct `encodingMethod` | AQ_mod |
| `dwellTime` (s) | direct: 1/(2·SW_h); indirect: IN[0] × nd0, or 1/SW_h(acqu2s) without a pulse program |
| `fidData` | fid / ser (DTYPA, BYTORDA, × 2^NC for int32; row padding removed) |
| `spectrumDataArray`, `additionalSpectrumDataArray` | 2rr; 2ri, 2ir, 2ii (× 2^NC_proc, de-tiled); 1r for 1D |
| `arrayShape` | [SI(proc2s), SI(procs)] |
| `spectrumDimension/axis` | OFFSET, SW_p, SF, SI: first = OFFSET, last = OFFSET − (SI−1)·SW_p/(SF·SI) (ppm); Hz = ppm × SF |
| `spectrometerFrequency`, `spectralWidth`, `referenceShift` | SF, SW_p, (SF − BF1)·10⁶ |
| `zeroOrderPhaseCorrection`, `firstOrderPhaseCorrection` | PHC0, PHC1 (per dimension) |
| `windowFunction` | WDW with LB (em, gm), GB (gm), angle 180/SSB in degrees (sine, qsine, sinc) |
| `intensityValueType` | PH_mod (mc → magnitude; ps → power; otherwise real) |
| `processingStepList` | pdata/N/auditp.txt entries; tilt / symj / abs / pk / xfb mapped to CV terms |
| `spectrum1D` + `spectralProjectionParameterSet` | pdata/N with `used_from` (DETAILS, PROCNO) and AXNAME |
| `processingSoftwareRefList` | A software entry per processing program version (procs TITLE) when it differs from the acquisition version |
| `referenceableParamGroup` | Every parameter of acqus, acqu2s, procs, proc2s, except the private ones (section 7.6) |
| `sourceFile` | Every file, with SHA-1 and SHA-256 |

### 12.3 Files

| File | nmrCV / NMR2D terms |
|---|---|
| fid | NMR:1400119 FID file, NMR:1000262 fid file |
| ser | NMR:1400119 FID file, NMR2D:0000060 Bruker ser file |
| acqus, acqu2s | NMR:1002006 acquisition parameter file + NMR:1000229 acqus / NMR:1000313 acqu2s |
| procs, proc2s, title | NMR:1400123 processing parameter file + NMR:1000251 procs / NMR:1000315 proc2s / NMR:1000320 title file |
| 1r, 1i | NMR:1000318 Bruker NMR spectrum file + NMR:1000319 1R file / NMR2D:0000065 |
| 2rr, 2ri, 2ir, 2ii | NMR:1000318 + NMR2D:0000061 … 0000064 |
| pulseprogram, stanprogram*, cpdprg* | NMR:1400122 pulse sequence file (+ NMR2D:0000070 for CPD programs) |
| spnam* | NMR:1400121 shaped pulse file |
| gpnam*, EA | NMR:1400122 + NMR2D:0000069 gradient shape file |
| fq*list | NMR:1400122 + NMR2D:0000071 frequency list file |
| nuslist | NMR:1400267 + NMR2D:0000097 sampling schedule file |
| pulseprogram.precomp | NMR:1400122 + NMR2D:0000098 precompiled pulse program file |
| lists/pp/<name> / lists/pp/*.incl | NMR:1400122 / + NMR2D:0000099 pulse program include file |
| audita.txt / auditp.txt | NMR:1000310 + NMR2D:0000067 / NMR:1400267 + NMR2D:0000068 |
| any other file | NMR:1400267 data file |

1D documents use only the nmrCV terms of this table.

### 12.4 Enumerations

| Parameter | Codes (0, 1, 2, …) | Status |
|---|---|---|
| WDW | no, em, gm, sine, qsine, trap, user, sinc, qsinc, traf, trafs | Manual |
| PH_mod | no, pk, mc, ps | Manual |
| BC_mod | no, single, quad, spol, qpol, sfil, qfil | Manual |
| ME_mod | no, LPfr, LPfc, LPbr, LPbc, LPmifr, LPmifc | Manual |
| MC2 | QF, QSEQ, TPPI, States, States-TPPI, echo-antiecho | Manual |
| SYMM | no, sym, syma, symj | Manual |
| FT_mod | no, fsr, fqr, fsc, fqc, isr, iqr, iqc, isc | Manual; its list and table disagree on codes 7 and 8, which are reported as unverified |
| AQ_mod | qf, qsim, qseq, DQD | nmrglue / usage (acquisition manual not consulted) |
| FnMODE | undefined, QF, QSEQ, TPPI, States, States-TPPI, Echo-Antiecho | nmrglue / usage; consistent with MC2 on all reference data |
| DTYPA / DTYPP | int (0), double (2) | Bruker Acquisition Reference (2017, TopSpin 4.2.0). Code 1 appears in no Bruker manual and nmrglue rejects it; the reader refuses it |

The intermediate stores the integer code of every enumerated parameter, the label, and whether the label is verified, so the interpretation can be corrected without re-reading the data.

---

## 13. Agilent/Varian VnmrJ mapping

Implemented in `src/nmrml2d/varian/` (`parse_dataset`, `load_fid`); tested by `tests/test_varian.py` on 15 NP-MRD VnmrJ deposits (released data) and on synthetic files. Parameter values that identify people or hosts are not reproduced here.

A VnmrJ data set is a `.fid` folder holding `procpar` (every acquisition and processing parameter),
`fid` (raw data), and usually `log` (acquisition log) and `text` (title). The intermediate has the same
layout as the Bruker one (section 10), with `schema = "nmrml2d-varian-intermediate"`,
`source.vendor = "Agilent/Varian"` and `source.format = "VnmrJ .fid folder"`. The Bruker restore
functions (`restore_dataset`, `verify_folder`) rebuild and verify a VnmrJ folder unchanged.

### 13.1 Conventions established for this specification

| Convention | Source / evidence |
|---|---|
| procpar record: name line with 11 fields (`name subtype basictype max min step Ggroup Dgroup protection active intptr`), value line (count, then values), enumeration line (count, then allowed values). Reals all on one line (`%1.12g`); strings one per line in double quotes, `"` escaped as `\"`, newlines written raw (a string may span lines); after an empty string list no newline is written, so the enumeration count follows on the same line; `intptr` is always `64` (hex 100). | OpenVnmrJ `src/vnmr/pvars.c` (`storeOnDisk`). Re-writing the parsed parameters with this formatting reproduces all 15 procpar files byte for byte (test `test_procpar_reformats_to_identical_text`) |
| basictype 0 undefined, 1 real, 2 string; subtype 0 undefined, 1 real, 2 string, 3 delay (s), 4 flag, 5 frequency, 6 pulse (µs), 7 integer | OpenVnmrJ `src/vnmr/variables.h` (`T_*`, `ST_*`) |
| A parameter whose active flag is 0 (shown as "n" in VnmrJ) is not used: `temp` inactive = no temperature regulation, `lb`/`gf`/`sb`/`fn`… inactive = not applied | VnmrJ parameter semantics. `temp` is inactive in 5 of 15 sets (20543, 29545, 29775, 29951, 33305): those get no `temperature_K`, only `temperature_setpoint_C` and `temperature_regulated: false` |
| fid / data / phasefile container: 32-byte file header (`nblocks ntraces np ebytes tbytes bbytes` int32, `vers_id status` int16, `nbheaders` int32), then `nblocks` blocks of `bbytes`: `nbheaders` 28-byte block headers (`scale status index mode` int16, `ctcount` int32, `lpval rpval lvl tlt` float32; the second is the hypercomplex header), then `ntraces` traces of `np` values | OpenVnmrJ `src/vnmr/data.h`. Decoded arrays equal `nmrglue.varian.read_fid` on all 15 sets; file size = 32 + nblocks × bbytes on all 15 |
| Big-endian on every platform; the reader still detects the byte order from header consistency | 15 of 15 big-endian (VNMRS on Linux included); little-endian and int16 files tested on synthetic data |
| Value type: `ebytes` 2 → int16; 4 with `S_FLOAT` → float32; 4 with `S_32` → int32 | data.h status bits; int32 on INOVA/Mercury (status 0x45), float32 on VNMRS (status 0xC9) |
| Only `S_DATA`, `S_32`, `S_FLOAT` and `S_DDR` of the file-header status are meaningful in FIDs. All 15 FIDs have bit 0x40 (`S_BC`, "baseline corrected") set and `S_COMPLEX` clear although the data are complex; `vers_id` = 0 (no file-type bits) | Measured; the bits are decoded and stored but not used to read the data |
| A block that was never acquired has block-header status 0 (`S_DATA` = 0), index 0, `ctcount` 0. `ctcount` is the number of scans summed in that block | 29951 (aborted): blocks 755–799 status 0; block 754 `ctcount` 56 of `nt` 88. 29775 (stopped): `ctcount` 19832 = `ct` |
| Traces are in acquisition order: `ni` (t1 increment) slowest, then the `phase` array; for `array='phase'` the order is (increment, phase), the row order of a Bruker ser file | Echo-antiecho and States f1coef combinations operate on consecutive pairs; early-time signal of row 1 (phase 2 at t1 = 0, sine-modulated) is 11–23 % of row 0 in 32729, 28708, 28698 (64 % in 31886) |
| F1 quadrature detection from `phase` and `f1coef` (8 coefficients forming Re = a0·R1 + a1·I1 + a2·R2 + a3·I2 and Im = a4·R1 + a5·I1 + a6·R2 + a7·I2 from the two FIDs of an increment): Re from the real parts and Im from the imaginary parts of both FIDs (`1 0 1 0 0 -1 0 1`, `1 0 -1 0 0 -1 0 -1`, `1 0 -1 0 0 1 0 1`) → **echo-antiecho**; Re from FID 1, Im from FID 2 (`1 0 0 0 0 0 -1 0`) or no f1coef → **States**; `phase = 3` → **TPPI**; a single phase value (`f1coef = 1 0 0 1`) → one FID per increment (**QF**, gradient-selected magnitude data) | f1coef patterns of the dev data; OpenVnmrJ `src/psglib/gHSQCAD.c`, `gHMBCAD.c`, `gH2BC.c` set `icosel = -1` for `phase = 2` (gradient sign switch = echo/antiecho); `NOESY.c` ("States-TPPI in F1") shifts the t1 pulse by 90° for `phase = 2` |
| States-TPPI / FAD: NOESY.c, gHSQCAD.c, gHMBCAD.c and gH2BC.c add 180° to the t1 pulse **and** the receiver on odd increments (`d2·sw1` parity), whatever `fadflg` says. The data are therefore processed as States/echo-antiecho with no alternating sign, unlike Bruker States-TPPI | OpenVnmrJ psglib (`initval(2.0*(double)(((int)(d2*getval("sw1")+0.5)%2)),v14); add(v1,v14,v1); add(oph,v14,oph);`). The encoding is reported as States (the processing-relevant scheme) with a `fad` note |
| Indirect increment = 1/sw1 (1/(2·sw1) for TPPI); TD(F1) = ni × len(phase) (number of FIDs, as Bruker TD in acqu2s) | VnmrJ increments `d2` by 1/sw1 (the psglib parity expression uses d2·sw1) |
| Nucleus of an indirect dimension: `refsource1` (`sfrq` → tn, `dfrq` → dn, `dfrq2` → dn2), cross-checked with the 2nd letter of `axis` (`p` → tn, `d` → dn) and `apptype` (homo2D / hetero2D) | The three agree in all 12 2D sets |
| Spectral axis: right edge (lowest frequency) at `rfp − rfl` Hz from `reffrq`; first point (highest frequency) at `rfp − rfl + sw`; N = fn/2 points, step sw/N: ppm[i] = (rfp − rfl + sw − i·sw/N)/reffrq | Identity `rfp − rfl = (carrier − reffrq)·10⁶ − sw/2` holds within 0.0005 Hz for F2 and F1 of all 15 sets (carrier = sfrq, or dfrq for heteronuclear F1). `rfp` = 5955.06 Hz in 29775 = 39.50 ppm (DMSO-d6 13C) |
| Frequency sign: `fftshift(fft(fid))` of a VnmrJ fid already has the highest frequency first. Bruker fid/ser data have the opposite sense (the VnmrJ fid is the complex conjugate of the Bruker convention) | 13C solvent lines of 21163 (CDCl3), 33305 (CD3OD), 29775 (DMSO): expected −2756, −9199, −10158 Hz from the carrier, found at index > N/2 in fftshift(fft). A Bruker 13C zgpg fid (CDCl3, NP-MRD 2067) puts the line at its true offset. `load_fid(doc, convention='bruker')` returns the conjugate |
| `at = np/(2·sw)`; np counts real + imaginary values | Holds in 15 of 15 |
| `temp` is in °C; temperature_K = temp + 273.15 when `temp` is active | VnmrJ parameter reference |
| Times `time_run`, `time_submitted`, `time_complete` are `YYYYMMDDThhmmss` in spectrometer local time, no zone. `time_complete` is not updated by VnmrJ 4.2 on VNMRS (it precedes `time_run` in 7 sets); the end time comes from the log | 24935, 30669, 31866, 31876, 31886, 32729, 33305 |
| `acqstatus` done code (first value): 101 experiment complete, 12 block size complete (second value = blocks completed), 16 aborted; warnings 100 + n (101 low noise, 102 high noise, 103 ADC overflow, 104 receiver overflow) | Logs: 13 sets with 101 end "Acquisition complete"; 29951 `16 16` ends "Acquisition aborted" (OpenVnmrJ `errorcodes.h` `ABORTERROR 16`); 29775 `12 2479` ends with "BS 2479 completed" and ct = 2479 × bs (8) = 19832. Codes 11, 13–15, 17, 102 from the VnmrJ reference only (`done_label_verified: false`) |
| Sparse (non-uniform) sampling only when a sparse flag is set (`sampling` = s/sparse, `SPARSE` = y, `nus` = y) **and** fewer increments are acquired (CSdensity < 100, a `sampling.sch` with fewer than ni entries, or fewer FIDs than ni × len(phase)) | 29545 and 24935 (curated as "sparse NUS") and 28708, 28698 have `sampling = 's'`, `CSdensity = 100` and all ni increments in the fid: uniformly sampled. OpenVnmrJ `CSfuncs.c`: acquired points = round(ni·CSdensity/100), schedule file `sampling.sch`; master checks for the value "sparse" |
| `mult = 2` in gHSQC-family sequences = multiplicity editing (HSQC_EDITED) | gHSQCAD.c: `mult > 0.5` inserts the editing delay (`2*tau + tauC`) with a `mult*pw` (= 180° for mult = 2) 1H pulse. Not verified on spectra (a sign check of processed 31876 / 30669 was inconclusive). `mult` is present but unused in gHMBCAD / gH2BC parameter sets |
| Direct-dimension detection: DQD when `S_DDR` is set (digital direct receiver: VNMRS/DD2), otherwise simultaneous (analogue) quadrature | fid header; label unverified |
| No digital-filter group delay: VnmrJ stores FIDs with the filter delay removed (residual first-order phase is in `lp`) | var2pipe / nmrglue need no group-delay correction for VnmrJ data; `group_delay_points` is not set |

### 13.2 Parameter mapping

| Intermediate field (nmrML) | VnmrJ source |
|---|---|
| `dimensionality` | 1 + number of `ni`, `ni2`, `ni3` > 1 (arrayed 1D data: `pseudo_2d`) |
| `pulse_program` / `pulse_program_title` (`pulseSequence/userParam`) | `seqfil` / `pslabel` |
| `experiment.key` (`pulseSequence/cvParam`, spectrum type) | `seqfil` (then `pslabel`) by the rules of 13.4; `mult` for HSQC_EDITED |
| `number_of_scans` (`@numberOfScans`) | `nt`; `ct` when a single FID was stopped early (`ct < nt`) |
| `completed_scans` | `ct` (scans in the last FID); per-FID counts in the block headers (`ctcount`) |
| `number_of_dummy_scans` (`@numberOfSteadyStateScans`) | `ss` (> 0 before the first FID only, < 0 before every FID) |
| `receiver_gain` | `gain` |
| `relaxation_delay_s` (`relaxationDelay`) | `d1` |
| `mixing_time` | `mixN` (NOESY), `mixT` (TOCSY, ROESY, HSQC-TOCSY), else `mix` |
| `coupling_constants` | `j1xh` (heteronuclear), `jnxh` (HMBC, H2BC) |
| `temperature_K` (`sampleAcquisitionTemperature`) | `temp` + 273.15 if active |
| `spinning_rate_Hz` | `spin` |
| `solvent` | `solvent` |
| `started`, `completed`, `acquisition_ended` | `time_run`; log "Acquisition complete" (or `time_complete` > `time_run` without a log); last log entry otherwise |
| `operator` (private) | `operator_` (else `operator`) |
| `acquisition_status` | `acqstatus` |
| `array` | `array` (groups in parentheses are arrayed jointly), `arraydim`, `celem`, `acqcycles` |
| `channels[]` | tn/sfrq/tof/tpwr; dn/dfrq/dof/dpwr/dm/dmm/dseq; dn2…, dn3…; basic frequency = carrier − offset·10⁻⁶ |
| direct `time_domain_size` (`numberOfDataPoints`) | `np` |
| direct `spectral_width_Hz` (`sweepWidth`) | `sw` |
| `carrier_frequency_MHz` / `carrier_offset_Hz` (`irradiationFrequency` / `…Offset`) | `sfrq`/`tof` (direct); the channel of the indirect dimension (`dfrq`/`dof` for heteronuclear F1) |
| `acquisitionNucleus` | `tn` (direct); `tn`/`dn`/`dn2` by `refsource1` (indirect); VnmrJ names `H1`, `C13` → `1H`, `13C` |
| `pulse_width_90_us` (`pulseWidth`), `rf_field` (`effectiveExcitationField`) | `pw90` (tn); `pwx` (dn, ChemPack convention); B1 = 2π·ν1/\|γ\|, ν1 = 1/(4·p90) |
| `decoupling` (`@decoupled`, `decouplingNucleus`) | last letter of `dm` = y (acquisition period), modulation = last letter of `dmm`, program `dseq` when `dmm` = p |
| `dwell_time_s` (direct `dwellTime`) | 1/(2·sw) (time per stored value, as Bruker DW) |
| `acquisition_time_s` | np/(2·sw); `at` kept as `acquisition_time_parameter_s` |
| indirect `time_domain_size`, `complex_points` | ni × len(phase), ni |
| indirect `spectral_width_Hz` | `sw1` (`sw2`) |
| `quadrature_detection` (indirect `encodingMethod`, `encodingScheme`) | `phase`, `f1coef` (13.1) |
| `increment_s` (indirect `dwellTime`) | 1/sw1 (1/(2·sw1) for TPPI) |
| `sampling` (`samplingStrategy`), `nus` (`samplingTimePoints`) | `sampling`/`SPARSE`/`nus`, `CSdensity`, `CSseed`, `CStype`, `CSshape`, `CSreconmethod`, `sampling.sch` |
| `instrument` (`instrumentConfiguration`) | `console`, `systemname_` (private: host name), 1H basic frequency, `h1freq`, `probe_`, `numrfch`, `lockfreq_`, fid `S_DDR` |
| `software` (`software`) | `parver` ("VnmrJ VERSION 4.2 REVISION A", "OpenVnmrJ VERSION 2.1 REVISION A"); absent in 2 sets → name assumed VnmrJ, version unknown |
| `raw_data` (`fidData`) | fid header (value type, byte order), rows, row order |
| processing `size` (`arrayShape`) | fn/2, fn1/2 |
| processing `reference_frequency_MHz` (`spectrometerFrequency`) | `reffrq`, `reffrq1` |
| processing `axis_ppm`, `axis_Hz` (`spectrumDimension/axis`) | `rfl`, `rfp`, `sw`, `reffrq`, `fn` (13.1) |
| `phase_correction` | `rp`, `lp` (`rp1`, `lp1`), VnmrJ convention, not converted |
| `window_function` (`windowFunction`) | active `lb` (exponential, Hz), `gf`/`gfs` (Gaussian, s), `sb`/`sbs` (sinebell, s; negative sb = squared), `awc`; nearest TopSpin label reported as unverified |
| `linear_prediction` | `proc` = lp with `lpopt`, `lpfilt`, `lpnupts`, `strtlp`, `lpext`, `strtext` (same with suffix 1 for F1) |
| `value_type` (`intensityValueType`) | `dmg`/`dmg1`: av → magnitude, pwr → power, otherwise real |
| processed data (`spectrumDataArray`) | `datdir/phasefile` (phased spectrum), `datdir/data`; orientation not verified (no reference data) |
| `referenceableParamGroup` | every procpar parameter |
| `sourceFile` | every file, SHA-1 and SHA-256 |

### 13.3 Files

| File | Role / format in the intermediate | Parsed into | nmrCV / NMR2D terms |
|---|---|---|---|
| procpar | `acquisition_parameters` / `vnmrj_procpar` | every parameter: subtype, basictype, max, min, step, groups, protection, active, intptr, values, allowed values, line range; duplicates; line endings | NMR:1000228 procpar (nmrCV places it under NMR:1000252 *Varian processing parameter file*; it is also the acquisition parameter file, NMR:1000227) |
| fid | `raw_data_1d` / `raw_data_nd`, `vnmrj_fid` | layout descriptor (header fields and decoded status / vers_id bits, value type, byte order, shape), block-header summary (data flags, indices, ctcount per block when they differ), statistics, all-zero traces | NMR:1400119 FID file + NMR:1000263 Varian FID file; format NMR:1002003 Varian FID format |
| log | `acquisition_log` / `vnmrj_log` | events (started, completed, aborted, warnings such as "FID 1: ADC overflow"), block-size completions (count, first, last, restarts), final state | NMR:1000310 acquisition log file |
| text | `title` / `text` | title | NMR:1400267 data file (no generic title-file term; NMR:1000320 *title file* is Bruker) |
| sampling.sch | `sampling_schedule` / `vnmrj_sampling_schedule` | sampled grid indices per line | none (gap) |
| datdir/data, datdir/phasefile | `processed_data` / `vnmrj_data`, `vnmrj_phasefile` | layout descriptor (same container, `S_SPEC` set) | NMR:1000317 NMR spectrum file (no Varian-specific term) |
| curpar, datdir/procpar | `processing_parameters` / `vnmrj_procpar` | as procpar | NMR:1000252 Varian processing parameter file |
| any other file | `unclassified` | stored only | NMR:1400267 data file |

### 13.4 Enumerations and code tables

| Table | Values | Status |
|---|---|---|
| file-header status | S_DATA 0x1, S_SPEC 0x2, S_32 0x4, S_FLOAT 0x8, S_COMPLEX 0x10, S_HYPERCOMPLEX 0x20, S_BC 0x40, S_DDR 0x80, S_SECND 0x100, S_TRANSF 0x200, S_3D 0x400, S_NP 0x800, S_NF 0x1000, S_NI 0x2000, S_NI2 0x4000 | data.h (nmrglue labels 0x80 S_ACQPAR, data.h says S_DDR) |
| block-header status | bits 0–6 as above; MORE_BLOCKS 0x80, NP_CMPLX 0x100, NF_CMPLX 0x200, NI_CMPLX 0x400, NI2_CMPLX 0x800 | data.h; block status equals the file status in all dev data |
| block-header mode | NP_PHMODE 0x1, NP_AVMODE 0x2, NP_PWRMODE 0x4, NP_PAMODE 0x8, NF_* 0x10–0x80, NI_PHMODE 0x100, NI_AVMODE 0x200, NI_PWRMODE 0x400, NI2_PHMODE 0x800, NI2_AVMODE 0x1000, NI2_PWRMODE 0x2000, NI_PAMODE 0x4000, NI2_PAMODE 0x8000 | data.h (nmrglue's NI2 bits differ); mode = 0 in all dev FIDs |
| vers_id | bits 0–5 version; bits 6–10 file type (FID_FILE 0x40, DATA_FILE 0x80, PHAS_FILE 0xC0, DATA3D_FILE 0x100); bits 11–14 vendor (0 Varian, 0x800 Q-One, 0x1000 makefid, 0x2000 JEOL, 0x4000 Bruker, 0x1800 Magritek, 0x2800 Oxford) | data.h; 0 in all dev FIDs |
| dmm letters | c CW, f fm-fm, g GARP, m MLEV-16, n noise, p programmable (dseq), r square wave, u external, w WALTZ-16, x XY-32 | VnmrJ reference; unverified |
| dmg | ph phased, av absolute value, pwr power, pa phase angle | VnmrJ reference |
| axis letters | p ppm (sfrq), d/1 ppm (dfrq), 2 ppm (dfrq2), 3 ppm (dfrq3), h Hz, k kHz, n points, s/m/u time | VnmrJ reference; p and d confirmed by refsource1 in 12 sets |
| acqstatus | 13.1 | 12, 16, 101 confirmed |
| protection | integer bit mask (VnmrJ `setprotect`: 1 cannot array, 2 cannot change active status, 4 cannot change value, …) | stored as the integer; not decoded (OpenVnmrJ headers do not define the bits) |

Experiment keys (`seqfil`, case-insensitive, then `pslabel`): `^g?hsqc_?to[cx]sy` HSQC_TOCSY; `^(g|c)?hsqc` HSQC (HSQC_EDITED when mult = 2); `^g?hmqc` HMQC; `^g?h2bc` **H2BC**; `^(g|c)?hmbc` HMBC; `^(g?jres|homo2dj|hom2dj|g?2dj)` JRES; `^(z|wg|g|c)?tocsy` TOCSY; `^g?dq(f)?cosy` DQF_COSY; `^(g|c)?cosy` COSY; `^(g|t)?roesy` ROESY; `^g?noesy` NOESY (2D); `^tnnoesy` NOESY_1D; `^cpmg` CPMG; `^dept` **DEPT**; `^apt` **APT**; `^(s2pul|s2pulecho|presat|wet1d|proton|carbon|onepul)` ZG; selective 1D `tocsy1d`, `roesy1d`, `noesy1d`/`selnoesy` → **TOCSY_1D_SELECTIVE**, **ROESY_1D_SELECTIVE**, **NOESY_1D_SELECTIVE**. Bold keys are new (no Bruker counterpart in the reference data). Features: `g` prefix gradients, `AD` suffix adiabatic pulses, `z` prefix zero-quantum suppression, `satmode` = y presaturation, `wet` = y WET.

### 13.5 Integrity checks

| Check | Method |
|---|---|
| fid file size | 32 + nblocks × bbytes |
| fid header consistency | tbytes = np × ebytes; bbytes = ntraces × tbytes + nbheaders × 28; ebytes agrees with S_32 / S_FLOAT |
| procpar against fid | np equal; nblocks × ntraces = arraydim; arraydim = ∏ ni × ∏ array-group lengths |
| Completeness | every block header has S_DATA; ctcount = nt in every block; ct = nt; celem = arraydim; acqstatus = 101; log ends "Acquisition complete" |
| FID rows hold data | all-zero traces, told apart into blocks flagged "no data" and blocks flagged as holding data; blocks flagged "no data" must hold only zeros |
| Timing | at = np/(2·sw); time_complete ≥ time_run (warning) |
| Referencing | rfp − rfl = (carrier − reffrq)·10⁶ − sw/2 in every dimension |
| Indirect nucleus | refsource1, axis, apptype agree |
| Sampling | sampling schedule present when the data are non-uniformly sampled (warning + failed check otherwise) |
| Log warnings | e.g. "FID 1: ADC overflow" copied to `integrity.warnings` |
| Dictionary consistency | context experiment label vs. classification (as for Bruker) |

### 13.6 Private values

`source.private_fields` lists, without repeating the values, every procpar parameter a scrub step
should consider: person (`operator_`, `operator`, `studyowner`, `user`, `owner`, `investigator`),
e-mail (`emailaddr`, and any value containing an address), sample (`samplename`, `sample`, `notebook`,
`page`, `barcode`), study (`studyid_`), free text (`text_string`, and the `text` file), paths (`file`,
`filename`, `exppath`, `archivedir`, `adirtmplt`, `adir2tmplt`, `sdirtmplt`, `svfdir`, `userdir`,
`autodir`, `globalauto`, `nameprefix`, and any absolute path value) and host (`systemname_`, which
names the institution's spectrometer host). Each entry gives the file, the parameter, the line range
in procpar (name line to enumeration line) and the dataset fields that copy the value
(`/dataset/acquisition/operator`, `/dataset/acquisition/instrument/name`, `/dataset/processing/0/title`).
Scrubbing changes the stored bytes, so a scrubbed intermediate is no longer lossless and must say so.

### 13.7 Reference data (NP-MRD dev set)

| Id | seqfil | Key | Dims (TD) | F1 encoding | Sampling | Console, type | Findings |
|---|---|---|---|---|---|---|---|
| 33305 | s2pul | ZG (13C) | 65536 | – | – | vnmrs, float32 | temp inactive; time_complete stale |
| 21163 | s2pul | ZG (13C) | 99010 | – | – | inova, int32 | – |
| 20461 | gCOSY | COSY | 1342 × 256 | QF | uniform | mercury, int32 | curated as "1D mercury" but is a 2D gCOSY |
| 31866 | gCOSY | COSY | 3232 × 256 | QF | uniform | vnmrs, float32 | time_complete stale |
| 31876 | gHSQCAD | HSQC_EDITED | 3232 × 200 | Echo-Antiecho | uniform | vnmrs, float32 | time_complete stale |
| 29951 | gHMBCAD | HMBC | 2862 × 800 | Echo-Antiecho | uniform | vnmrs, float32 | **aborted**: acqstatus 16, log "Acquisition aborted", celem 755 of 800, block 754 has 56 of 88 scans, blocks 755–799 flagged no data (rows 755–798 zero; row 799 holds one stray value 1.6e-30); no parver; temp inactive; fadflg = y |
| 31886 | NOESY | NOESY | 3232 × 400 | States | uniform | vnmrs, float32 | time_complete stale |
| 32729 | ROESYAD | ROESY | 1624 × 400 | States | uniform | vnmrs, float32 | time_complete stale |
| 28708 | zTOCSY | TOCSY | 1800 × 800 | States | uniform (sampling = s, CSdensity 100) | inova, int32 | – |
| 28698 | ROESY | ROESY | 2400 × 800 | States | uniform (sampling = s, CSdensity 100) | inova, int32 | curated as "2D inova" |
| 29545 | gCOSY | COSY | 902 × 128 | QF | uniform (sampling = s, CSdensity 100) | vnmrs, float32 | curated as "sparse NUS" but all 128 increments acquired; temp inactive |
| 24935 | gCOSY | COSY | 1158 × 128 | QF | uniform (sampling = s, CSdensity 100) | vnmrs, float32 | curated as "sparse NUS", same; time_complete stale |
| 29775 | s2pul | ZG (13C) | 65536 | – | – | vnmrs, float32 | **stopped**: acqstatus 12 / 2479, log ends after block 2479, ct 19832 of nt 20000; "FID 1: ADC overflow"; OpenVnmrJ 2.1; temp inactive |
| 30669 | gHSQCAD | HSQC_EDITED | 2048 × 256 | Echo-Antiecho | uniform (`SPARSE = n`) | vnmrs, float32 | no parver; presaturation; time_complete stale |
| 20543 | gH2BC | H2BC | 1610 × 644 | Echo-Antiecho | uniform | vnmrs, float32 | OpenVnmrJ 2.1; temp inactive |

None of the folders holds a processed spectrum (`datdir`, `phasefile`) or a sampling schedule.

### 13.8 Vocabulary

Added to NMR2D (section 9.3): NMR2D:0000097 *sampling schedule file*, NMR2D:0000104 *heteronuclear two-bond correlation spectrum* (H2BC), NMR2D:0000110–0000114 (DEPT, APT, selective 1D NOESY / TOCSY / ROESY pulse sequences), NMR2D:0000115 *OpenVnmrJ software*, NMR2D:0000116 *acquisition completeness check*. Released nmrCV terms are used for the format (NMR:1400297 *Varian VNMR format*), files (NMR:1000263 *Varian FID file*, NMR:1000227 / NMR:1000228 procpar), software (NMR:1000277 *VnmrJ software*) and instruments (NMR:1000395 VNMRS, NMR:1400236 INOVA, NMR:1400235 MERCURY, NMR:1000237 *Varian liquid cold probe*). Still proposed:

| Proposed term | Parent | Used for |
|---|---|---|
| OpenVnmrJ software | NMR:1000276 Varian NMR software | `parver` = OpenVnmrJ … |
| VnmrJ text (title) file | NMR:1400267 data file | `text` |
| sampling schedule file | NMR:1400267 data file | VnmrJ `sampling.sch`, Bruker `nuslist` |
| VnmrJ phasefile / VnmrJ transformed data file | NMR:1000317 NMR spectrum file | `datdir/phasefile`, `datdir/data` |
| VnmrJ procpar as acquisition parameter file | (nmrCV fix: make NMR:1000228 also a child of NMR:1000227) | procpar holds acquisition parameters too |
| heteronuclear two-bond correlation (H2BC) spectrum / pulse sequence | NMR:1000121 heteronuclear chemical shift spectrum + NMR:1400162 2D spectrum / NMR:1000220 2D pulse sequence | gH2BC |
| gradient-selected (N-type) coherence selection, magnitude mode | NMR:1000008 quadrature detection | single-phase gradient COSY (gCOSY); currently mapped to NMR2D:0000021 single-channel detection |
| F1 axial displacement (FAD) | NMR:1400053 states-TPPI (narrower: receiver co-inverted) | VnmrJ States-TPPI implementation |
| adiabatic pulse sequence feature (adiabatic HSQC / HMBC) | NMR:1400037 NMR pulse sequence | `AD` sequences |
| DEPT spectrum, APT spectrum; selective 1D NOESY / TOCSY / ROESY | NMR:1400169 1D pulse sequence | new keys DEPT, APT, *_1D_SELECTIVE |
| digital direct receiver (DDR) acquisition | NMR2D:0000023 digital quadrature detection | `S_DDR` |
| incomplete acquisition (aborted / stopped) | NMR:1400116 NMR quality check | acqstatus 12/16, celem < arraydim, ct < nt |
| completed number of scans | NMR:1400087 number of scans | `ct`, block-header `ctcount` |
| temperature not regulated | NMR:1400262 sample temperature information | `temp` inactive |

### 13.9 Open issues

1. Orientation of VnmrJ processed files (`phasefile`, `datdir/data`, transposed 2D with `S_TRANSF`) is not verified; `load_component` requires `allow_unverified=True`.
2. Done codes 11, 13–15, 17, 102 of `acqstatus` and the second value after 101 (0, 18, 27, 235 in the dev data) are not interpreted.
3. `sampling = 's'` versus OpenVnmrJ master's check for "sparse": which VnmrJ versions write which value, and whether `sampling.sch` is always saved in the `.fid` folder, needs a real NUS deposit.
4. Order of rows for experiments with arrays besides `phase` (e.g. `array='phase,mixN'`) and for 3D data (`ni2`, `phase2`) is not verified.
5. `mult = 2` → multiplicity-edited HSQC rests on the gHSQCAD.c source, not on the data.
6. Resolved: `fidData` is written in the common frequency-sign convention (section 7.2), i.e. as the complex conjugate of the stored VnmrJ data, and the document says so in `fileContent`.

---

## 14. JCAMP-DX mapping (JEOL Delta, MestReNova and other exporters)

Implemented in `src/nmrml2d/jcampdx_nmr/` (`parse_dataset`, `load_component`); tested by `tests/test_jcampdx_nmr.py` on synthetic data and on 17 NP-MRD JCAMP-DX deposits (released data). Owner names, user paths and host names found in the headers are not reproduced here. JEOL data reach repositories mostly as JCAMP-DX exports: none of the 32,660 released NP-MRD spectra is a native JEOL `.jdf` file (section 15.4).

A JCAMP-DX NMR data set is one text file (`.jdx`, `.dx`) holding one or more blocks, each a list of
labelled data records (LDRs, `##LABEL=value`) and numeric tables. It holds **processed spectra**
(XYDATA, or NTUPLES pages), sometimes several components (real/imaginary), and only rarely an FID.
The intermediate has the layout of section 10 with `schema = "nmrml2d-jcampdx-intermediate"`,
`source.vendor` from `##ORIGIN=` (or `##$ORIGINAL FORMAT=` when the origin is the exporter),
`source.format = "JCAMP-DX <##JCAMP-DX= version>"` and `source.exporter` from the comment of
`##JCAMP-DX=` (e.g. `{name: "NMR Plug-in", version: "1.14", host: {name: "MestReNova", version: "12.0.1-20560"}}`).
The JCAMP-DX text is stored byte-exactly (section 10.3); its `parsed` content is the structure: blocks
and their LINK hierarchy, every header LDR in file order with its raw text, line number and `$$`
comment, NTUPLES variables and pages, embedded files, and for every numeric table a decoded-array
descriptor (points, form counts, Y-check results, abscissa check, first-value check). The arrays are
not stored; `load_component` decodes them again from the text. The Bruker restore functions
(`restore_dataset`, `verify_folder`) rebuild and verify the folder unchanged.

### 14.1 Reading rules (standards)

References: McDonald & Wilks, *Appl. Spectrosc.* 42 (1988) 151 (JCAMP-DX 4.24, compression forms);
Davies & Lampen, *Appl. Spectrosc.* 47 (1993) 1093 (JCAMP-DX for NMR); Lampen et al., *Appl. Spectrosc.*
53 (1999) 72A (JCAMP-DX 5.01); Davies et al., *Pure Appl. Chem.* 73 (2001) 1749 (JCAMP-DX for
multidimensional NMR, 6.00).

| Rule | Implementation |
|---|---|
| Labels are compared after removing blanks, `-`, `/`, `_` and folding case: `##DATA TYPE`, `##DATATYPE`, `##data_type` are one label (`DATATYPE`). `##$` labels are user-defined, `##.` labels data-type specific (NMR). | `parser.normalize_label`; the label is kept as written and sources cite it as written (`jcamp:##.OBSERVEFREQUENCY (line 8)` for the NMR Plug-in, `jcamp:##.OBSERVE FREQUENCY (line 27)` for MestReNova) |
| `$$` starts a comment anywhere on a line; whole `$$` lines are comment lines. Lines not starting with `##` continue the previous LDR (multi-line values) | JEOL writes units as comments (`##$X_SWEEP= 9.38438 $$kHz`), used for unit conversion; exporters put their name in the comment of `##JCAMP-DX=` |
| A block runs from `##TITLE=` to `##END=`. A block with `##DATA TYPE= LINK` holds child blocks (`##BLOCKS=` of them, identified by `##BLOCK_ID=`) | A `##TITLE=` inside an open non-LINK block closes it (finding). Unclosed blocks at the end of the file are findings |
| ASDF forms: SQZ `@A-I`/`a-i` (0, ±1..9 as the first digit), DIF `%J-R`/`j-r` (difference from the previous value), DUP `S-Z s` (1..9: the previous token used n times in total); AFFN free numbers, PAC sign-separated numbers, `?` missing value | `asdf.decode_line`; values kept as exact integers until the factor is applied in float64 |
| Y check: when a line ends with an ordinate in DIF form, the next line starts with that ordinate in SQZ form; it is verified and dropped. | `asdf.decode_xpp`; results per table (`checked`, `passed`, `passed_modulo_2_32`, `kept_as_new_point`, `failed`) |
| `(X++(Y..Y))`: each line starts with the abscissa of its first ordinate, divided by the X factor; ordinates are multiplied by the Y factor | The abscissa belongs to the first ordinate **including** the Y-check value (JEOL 1D: 12 ordinates on the first line, the next line's abscissa is 11 points further). Abscissas are only checked, never used to place points |
| `##FIRSTX`/`##LASTX` (`##FIRST`/`##LAST` per NTUPLES variable) are the abscissas of the first and last points; `##NPOINTS` (`##VAR_DIM`) their number | step = (LAST − FIRST)/(N − 1); spectral width = N × \|step\| (as Bruker SW_p = SI × step) |
| NTUPLES: `##VAR_NAME`, `##SYMBOL`, `##VAR_TYPE` (INDEPENDENT / DEPENDENT / PAGE), `##VAR_FORM`, `##VAR_DIM`, `##UNITS`, `##FIRST`, `##LAST`, `##MIN`, `##MAX`, `##FACTOR` are comma lists, one entry per variable; data-type lists (`##.NUCLEUS`, `##.OBSERVE FREQUENCY`) have one entry per independent variable. `##PAGE= N=1` or `##PAGE= F1=<value>` opens a page; page-level `##FIRST=` and `##DATA TABLE= (F2++(Y..Y)), PROFILE` follow; `##END NTUPLES=` closes the table | `layout.block_layouts`: a page variable that is an INDEPENDENT variable (F1) makes a 2D spectrum, one page per F1 row; a PAGE variable (N) makes 1D components, one per page, named by the ordinate (SPECTRUM/REAL → R, SPECTRUM/IMAG → I) |
| Hz abscissas are offsets from 0 ppm; ppm = Hz / `.OBSERVE FREQUENCY` (of that dimension) | Verified for the NMR Plug-in against embedded Bruker procs (14.2) |
| `##.SHIFT REFERENCE= (type, compound, data point, shift)`: the data point is counted from 1 | Checked against the axis, both countings reported (14.2: JEOL counts from 0) |

### 14.2 Conventions established for this specification

| Convention | Source / evidence |
|---|---|
| Values = stored number × `##FACTOR` (`##YFACTOR`), applied once | JCAMP-DX 4.24. 1D arrays are identical to `nmrglue.jcampdx.read` in 7 of 7 1D deposits (max difference 0); 11 241 2D pages (11 deposits) decode identically with nmrglue's ASDF parser (`_parse_data`); the remaining 23 pages hold the writer defects below, which nmrglue does not repair |
| Axes are reported highest frequency first (Bruker convention, `axis/@startValue` = highest ppm); data stored in ascending order are reversed by `load_component`, recorded per data item (`reverse_axes`) and per dimension (`storage_order`). 2D arrays are `[F1, F2]`, row 0 = F1 first, column 0 = F2 first | All 17 deposits store descending axes in both dimensions; reversal tested on synthetic ascending 1D and 2D files. Page order is checked against `##PAGE=` values (largest deviation reported) |
| Component codes: one letter per dimension, F2 first (`RI` = real in F2, imaginary in F1), as Bruker `2ri` | Section 12.1 |
| **JEOL Delta 2D exports with `$Y_FORMAT= COMPLEX` interleave real and imaginary F1 rows**: 2 × `##VAR_DIM`(F1) pages, page 2k = F1-real row k (RR), page 2k + 1 = F1-imaginary row k (RI). The `##PAGE= F1=` labels count every page as an F1 step and run past `##LAST` on the second half of the pages, so the F1 axis is taken from `##FIRST`, `##LAST`, `##VAR_DIM` | Correlation of the odd pages with the Hilbert transform along F1 of the even pages: r = −0.9990 (9400), −1.0000 (32010), −0.9972 (14988); same sign as Bruker 2ri vs 2rr (section 12.1). Raw even/odd correlation ≈ 0 while \|even\|/\|odd\| correlate (0.65, 0.53): a quadrature pair. 8993 (`$X_FORMAT`/`$Y_FORMAT = REAL`, magnitude COSY) has pages = VAR_DIM and r = −0.59 (no pair). The reader computes and stores this evidence (`interleave.evidence`) for every interleaved file and reports a failed check when \|r\| ≤ 0.9 |
| 32-bit DIF overflow is repaired by wrapping into int32 when the evidence says the writer summed in 32 bits | 14988 (JEOL 5.01, 4 tables, 18 values) and 32120 (MestReNova 15, 3 tables, 16 values): the Y-check value equals the DIF chain ± 2³² exactly, every absolutely written value fits in 32 bits, and after wrapping every check passes. Repair listed per table (`int32_wrap`) and as an integrity finding |
| JEOL Delta v1.10 omits the Y check after a line that ends in a DUP | 8993: all 15 lines ending in a DUP of a DIF are followed by a new value; only this reading gives the declared 1024 points per page (the standard reading gives 1023). One more line (5107) ends in a plain DIF without a check: it has 77 characters, JEOL's maximum, so a final DUP character did not fit; the next value continues the repeated difference (6185 = 6951 − 766). The decoder tries the standard reading first, then the JEOL reading, then single missing checks, and keeps the one that gives the declared point count (`y_check.reading_key`) |
| A failed Y check without evidence is an error-level finding; the check value is dropped and the DIF chain continues from it | Standard; none in the dev data |
| JEOL `##FIRST`/`##LAST` of dependent variables do not follow the standard: 1D (R, I) = stored × FACTOR² (FACTOR applied twice), 2D page `##FIRST` = stored number (FACTOR not applied) | 1D: 4 of 4 files, agreement to 7 significant digits for FIRST and LAST of R and I. 2D: every page of 4 of 4 files. The data are scaled once regardless (`first_value` per table: `scaled` / `unscaled` / `factor_twice` / `disagree`) |
| MestReNova and the NMR Plug-in quantise by truncation toward zero, and MestReNova 14 writes header numbers with 6 significant digits (`%g`): declared FIRST/MIN/MAX agree with the data within one FACTOR step plus 5·10⁻⁶ relative | Page `##FIRST` − first value ∈ [0, 1) FACTOR for positive, (−1, 0] for negative values (32469, 21426, 32050); `##MAX= 8.04073e+06`, `##FIRST= 7482.68` in 32469 |
| **NMR Plug-in 1.14**: `.OBSERVE FREQUENCY` = procs SF and Hz = ppm × SF exactly; **MestReNova 14**: `.OBSERVE FREQUENCY` = acqus SFO1 (the carrier) | Plug-in: `##FIRST` = OFFSET × SF to 1·10⁻⁷ relative in 32040, 32050, 32060 (F1 with proc2s SF). MestReNova 14: `.OBSERVE FREQUENCY` equals SFO1, not SF, in 32449 and 32459 (`observe_frequency_equals`). With SFO1 the ppm scale differs from TopSpin's by (SFO1 − SF)/SF (110 ppm relative in 32449, 0.026 ppm at 234 ppm) — see open issues |
| MestReNova re-references and may reprocess the spectrum: the embedded TopSpin procs then do not describe the exported data | 32449: Hz axis uniformly shifted by +18.507 Hz (38.8 points) from OFFSET × SF; 32469: −17.8 Hz (F2) and −19.3 Hz (F1); 32459: 131 072 points exported, procs SI = 65 536. The reader reports the JCAMP axis and the comparison (`embedded_parameter_check` with a diagnosis), never silently replaces one by the other |
| NMR Plug-in `##LAST` can be one step beyond the last point (LAST = FIRST − SW instead of FIRST − SW·(N−1)/N) | 32040: first point exact, last point exactly −1.000 point from the Bruker axis in F2 and F1. Not in 32050 / 32060 (same exporter version, last point exact). The file's own FIRST/LAST define the axis; the check flags the defect |
| JEOL `.SHIFT REFERENCE` counts the data point from 0 | 8993: point 512 → 5.000 ppm at index 512 (index 511 is 5.015 ppm); 14988: point 819 → 5 ppm at index 819 (F2) |
| JEOL `$Y_FREQ` (MHz) is the F1 reference frequency; F2 uses `.OBSERVE FREQUENCY` | `$X_FREQ` agrees with `.OBSERVE FREQUENCY` to the 7 digits written |
| Frequency of an indirect dimension, in this order: NTUPLES `##.OBSERVE FREQUENCY` list (MestReNova 15); embedded proc2s SF (Bruker origin); JEOL `$Y_FREQ`; Varian procpar `sfrq`/`dfrq`/`dfrq2` chosen by the nucleus (`tn`/`dn`/`dn2`); `.OBSERVE FREQUENCY` for a homonuclear dimension; otherwise **derived** = `.OBSERVE FREQUENCY` × Ξ(X)/Ξ(observed) with IUPAC 2001 frequency ratios (Harris et al., *Pure Appl. Chem.* 73 (2001) 1795), flagged under `derived` | 21426 (NMR Plug-in, JEOL origin) gives no F1 frequency: derived 150.9134 MHz for ¹³C. The error of a derived frequency is the 1H carrier offset relative to TMS (here < 10 ppm relative, < 0.002 ppm at 200 ppm) |
| Unit conversions of JEOL comments: kHz/Hz/mHz, s/ms/us/ks, ppm/ppb, dC → K (+273.15), T | JEOL writes `$$dC`, `$$kHz`, `$$us`, `$$ms`, `$$ks`, `$$mdB`, `$$ppb` |
| `dimensionality` = dimensions of the decoded data; `dimensionality_declared` = `##NUM DIM`, JEOL `$DIMENSIONS`, or the number of embedded acqu*s files. A difference is a warning ("the file holds less than the experiment"); the experiment is classified with the declared value | No such case in the dev set (the curated labels "mnova 1D NTUPLES" for 32060 and "2D-labelled XYDATA" for 8993 are wrong: both hold complete 2D NTUPLES spectra) |
| Value type: embedded procs/proc2s PH_mod (mc → magnitude, ps → power); else non-negative data with `.ACQUISITION SCHEME= NOT PHASE SENSITIVE` (or JEOL REAL/REAL 2D) → magnitude; else real (phase-sensitive) when an imaginary component is present or the scheme is phase sensitive; else real. The basis is stored (`value_type_basis`) | 8993 and 32469 magnitude, 32040 magnitude (PH_mod mc), ROESYs 32050 / 32060 phase-sensitive (PH_mod pk) |
| `.ACQUISITION SCHEME` is the exporter's statement and is checked against embedded acqu2s FnMODE when present | NMR Plug-in writes `NOT PHASESENSITIVE` for croesyphpr with FnMODE = 5 (States-TPPI) in 32050 and 32060 (finding); consistent (QF) in 32040, 32469 |
| `##LONG DATE` is local time without a zone (`2020/02/ 9 16:51:30`: JEOL pads the day with a blank) | Written as ISO 8601 without offset; the source says so |

### 14.3 Label mapping

| Intermediate field (nmrML) | JCAMP-DX source |
|---|---|
| `source.vendor` | `##ORIGIN=` (DELTA2_NMR, JEOL → JEOL; Bruker BioSpin GmbH; Varian → Agilent/Varian); `##$ORIGINAL FORMAT=` when ORIGIN names the exporter (Mestrelab) |
| `source.exporter` (`software`, `dataProcessing`) | comment of `##JCAMP-DX=` |
| `acquisition.pulse_program` (`pulseSequence/userParam`) | `##.PULSE SEQUENCE=` (first line; further lines kept as `pulse_sequence_text`, JEOL 31099), else JEOL `$EXPERIMENT`, embedded acqus PULPROG, procpar `pslabel`/`seqfil` |
| `acquisition.experiment.key` (`pulseSequence/cvParam`, spectrum class) | pulse-sequence name, rules of 14.4 |
| `acquisition.started` | `##LONG DATE=` (5.01 `##LONGDATE`), else embedded acqus DATE |
| `observe_frequency_MHz`, `observe_nucleus` (`acquisitionNucleus`, `irradiationFrequency`) | `##.OBSERVE FREQUENCY=`, `##.OBSERVE NUCLEUS=` (`^1H`, `^13C`) |
| `solvent` | `##.SOLVENT NAME=`, JEOL `$SOLVENT`, acqus SOLVENT |
| `acquisition_mode` (direct `encodingMethod`) | `##.ACQUISITION MODE=` (SIMULTANEOUS, SIMULTANEOUS (DQD), SEQUENTIAL) |
| indirect `quadrature_detection` (`encodingMethod`) | `##.ACQUISITION SCHEME=` (PHASE SENSITIVE, NOT PHASE SENSITIVE, ECHO-ANTIECHO, STATES, ...); embedded acqu2s FnMODE in `quadrature_detection_embedded` |
| `number_of_scans` | JEOL `$SCANS`; acqus NS; procpar `nt`; `##.AVERAGES`; JEOL experiment source `scans` |
| `number_of_dummy_scans` | JEOL `$X_PRESCANS`; acqus DS; procpar `ss` |
| `receiver_gain` | JEOL `$RECVR_GAIN`; acqus RG; procpar `gain` |
| `relaxation_delay_s` | JEOL `$RELAXATION_DELAY` (unit comment); acqus D[1]; procpar `d1`; JEOL experiment source `relaxation_delay` |
| `mixing_time_s` | JEOL `$MIX_TIME`; procpar `mixT` |
| `temperature_K` | JEOL `$TEMP_GET` (`$$dC`); acqus TE; procpar `temp` + 273.15 |
| `spinning_rate_Hz`, `magnetic_field_T` | `##.SPINNING RATE=`, JEOL `$SPIN_GET`; `##.FIELD=`, JEOL `$FIELD_STRENGTH` |
| `instrument` | JEOL `$INSTRUMENT` / `##SPECTROMETER/DATA SYSTEM`, `$INST_MODEL_NUMBER` (also `$INSTRUMENT_MODEL_NUMBER`), `$PROBE_ID` |
| `operator` (private) | `##OWNER`, else JEOL `$AUTHOR` |
| `software` | JEOL `$VERSION` (Delta); acqus TITLE (TopSpin version); `$ORIGINAL FORMAT` |
| acquisition `dimensions[]` | JEOL `$X_/$Y_SWEEP` (kHz), `_FREQ` (MHz), `_OFFSET` (ppm), `_POINTS`, `_ACQ_TIME`, `$X90`; embedded acqus/acqu2s TD, SW_h, SFO1, BF1, O1 |
| `source_acquisition` | the Bruker acquisition block (section 12) computed from the embedded acqus/acqu2s/pulseprogram |
| `raw_data` | present only for `##DATA TYPE= NMR FID` blocks; otherwise `present: false` |
| `processing[].dimensions[].size` (`numberOfDataPoints`) | `##NPOINTS=` / `##VAR_DIM=` |
| `axis_ppm`, `axis_Hz` (`spectrumDimension/axis`) | `##FIRSTX`, `##LASTX`, `##XUNITS` / `##FIRST`, `##LAST`, `##UNITS` of the variable; ppm ↔ Hz with the reference frequency |
| `reference_frequency_MHz` (`spectrometerFrequency`) | 14.2 order |
| `spectral_width_Hz` (`spectralWidth`) | N × \|step\| |
| `nucleus` | `##.NUCLEUS=` list (`Carbon13`, `Proton`, `13C`), `##.OBSERVE NUCLEUS` (direct), JEOL `$X_DOMAIN`/`$Y_DOMAIN`, procs AXNUC |
| `shift_reference` | `##.SHIFT REFERENCE=` |
| `data[]` (`spectrumDataArray`, `additionalSpectrumDataArray`) | XYDATA table (R), NTUPLES pages (R, I; RR, RI), × FACTOR |
| `intensity.units` | `##YUNITS` / `##UNITS` of the dependent variable (ARBITRARY UNITS; JEOL writes POWER for 2D) |
| `referenceableParamGroup` | every header LDR (JCAMP), and the embedded Bruker parameter files (section 12) |
| `sourceFile` | the JCAMP-DX file (and any other file of the folder) with SHA-1 and SHA-256 |

### 14.4 Exporters and their quirks

| Exporter | Structure | Quirks found |
|---|---|---|
| MestReNova 14.0 | LINK block (BLOCKS = 1, `$MNOVA/ITEM/POLYGON` layout) containing the data block (BLOCK_ID = 2): 1D `XYDATA`, 2D `nD NMR SPECTRUM` NTUPLES with Hz axes and FACTOR = 1 for F1/F2. Embeds the source files after `##$PARAMETER FILE=(name, ASCII, path, 0)` as `$$ ` lines: Bruker acqus, acqu2s, procs, proc2s, pulseprogram, audit trails, format.temp, uxnmr.par ...; Varian procpar, log, text and the 32-byte fid header (BASE64) | The outer LINK block is never closed (one `##END=` for two `##TITLE=`); header numbers with 6 significant digits; truncation instead of rounding; `.OBSERVE FREQUENCY` = SFO1; spectrum re-referenced (and possibly re-processed) relative to the embedded procs; `.ACQUISITIONSCHEME` written without blanks while other labels keep them; file and folder paths of the user's computer in every `PARAMETER FILE` label and inside the embedded TopSpin files |
| MestReNova 15.0 | As 14, but the LINK block has no `BLOCK_ID`, the data block has `BLOCK_ID= 1`, `##$MNOVA/METADATA=(DOCUMENT|ITEM, BASE64)` hold JSON layout, NTUPLES carry a per-dimension `##.OBSERVE FREQUENCY=` list, `##END=$$ nD NMR SPECTRUM` | LINK not closed; 32-bit DIF overflow (32120); for a JEOL source only the binary `.jdf` header is embedded (BASE64) |
| NMR Plug-in 1.14 of MestReNova 12.0 | One block, labels without blanks (`##DATATYPE=NDNMRSPECTRUM`, `##VARNAME=`, `##$PARAMETERFILE=`), 2D NTUPLES in Hz with FACTOR = step; embedded files as MestReNova; for a JEOL source the `.jdf` header and the experiment source ("footer") as BASE64 | `##LAST` one step too far in 32040; `.ACQUISITIONSCHEME` contradicts FnMODE (32050, 32060); no F1 frequency for a JEOL source (21426) |
| JEOL Delta, "JEOL NMR v1.10" writer (JCAMP-DX 5.01 and 6.00) | One block, `##DATA TYPE= NMR SPECTRUM` also for 2D (with `##NUM DIM= 2`), NTUPLES in ppm with FACTOR = step; 1D: two pages N=1 (R) and N=2 (I); 2D: one page per F1 row, real F2 points only (`$$ Real data points`); every Delta parameter as `##$NAME= value $$unit` (≈ 250–450 labels); lines ≤ 77 characters, each table ends with `$$ checkpoint` | Interleaved RR/RI pages with page labels past `##LAST`; Y check omitted after a DUP; `##FIRST` of dependent variables scaled 0 or 2 times; `.SHIFT REFERENCE` counted from 0; `##DATA CLASS= XYDATA` while the data are NTUPLES (8993); empty labels written without `=` (`##$SITE`, `##$CONTENT`); `##$FILENAME` wrapped onto a continuation line; `$X_STOP` given in ppb (31109); 32-bit DIF overflow (14988); `##LONG DATE` day padded with a blank |
| Bruker TopSpin | Not in the dev set (Bruker data reach NP-MRD through MestReNova and the NMR Plug-in, with the TopSpin parameter files embedded) | — |
| Varian/Agilent | Only through MestReNova 14 (24618: `##ORIGIN=Varian`, procpar embedded) | Varian `fid` header embedded but not the FID |

Experiment keys from the pulse-sequence name (`vocab.classify_sequence`): the name is normalised (lower case; `.jxp`, `.ex2`, `.ex` and Bruker `.N` suffixes removed; the Varian/JEOL gradient prefix `g` removed before hsqc/hmbc/hmqc/cosy/tocsy/noesy/roesy/h2bc; the `c` of croesy removed), then: `hsqc…(tocsy|dipsi|mlev)` HSQC_TOCSY; `^hsqced`, `hsqc…(edit|mult)` HSQC_EDITED; `hsqc` HSQC; `hmqc` HMQC; `hmbc` HMBC; `h2bc` H2BC; `jres` JRES; `^(tocsy|dipsi|mlev|clmlev|zqtocsy)` TOCSY; `dqf…cosy|cosydq|dqcosy` DQF_COSY; `cosy` COSY; `roesy` ROESY; `noe…1d…(dpfgse|sel)`, `dpfgse…noe`, `selno`, `^noe_?1d`, `selnoesy` **NOESY_1D_SELECTIVE**; `tocsy…1d`, `seltocsy`, `selmlgp` **TOCSY_1D_SELECTIVE**; `roesy…1d`, `selrogp` **ROESY_1D_SELECTIVE**; `noesy…1d` NOESY_1D; `^dept` **DEPT**; `^(apt|jmod)` **APT**; `cpmg` CPMG; `^(zg|s2pul|single…pulse|pulse…acquisition|onepulse)` ZG; `^presat` **PRESAT**. Bruker-style names whose key agrees with `nmrml2d.bruker.vocab.classify_experiment` keep the Bruker sequence features. Bold keys are new (names shared with the Varian draft). JEOL names seen: ghsqcad.jxp, hsqc_edit_dec_ph, cosy.jxp, noesy_phase_pfgz, single_pulse.ex2, PULSE ACQUISITION DEC, noe_1d_dpfgse.ex / .jxp.

### 14.5 Blocks, tables and embedded files

| Item | Parsed into |
|---|---|
| Block | index, parent/children (LINK), BLOCK_ID, title, data type, data class, JCAMP-DX version, first/end line, closed, every LDR (label as written, key, line, raw text, value, comment, continuation-line count), standalone `$$` comments |
| XYDATA / PEAK TABLE / XYPOINTS | format (`(X++(Y..Y))`, `(XY..XY)`), data line range; decoded descriptor (points, form counts, Y check, abscissa check) or tuples |
| NTUPLES | name, variables (one record per variable with all list entries and per-dimension lists), pages (page variables, page LDRs, table format, data line range, decoded descriptor) |
| Spectra (`blocks[].spectra[]`) | storage, dimensionality, axes, components (pages or table, factor, expected points, shape, statistics, aggregated decoding results), page layout, orientation, interleave evidence, R/I Hilbert relation (1D) |
| `##$PARAMETER FILE=(name, ASCII|BASE64, path, offset)` | name, encoding, original path (private), offset, content line range, size and SHA-256 of the reconstructed content, kind; parsed: Bruker acqus/acqu2s/procs/proc2s (section 12 parameter parser), pulse program, audit trail entry count and self-hash, Varian procpar (all parameters), Varian fid header, JEOL `.jdf` header signature/title, JEOL experiment source (sections header, instrument, acquisition, pulse: `name => value` editable, `=` fixed, `=?` derived) |
| `##$MNOVA/METADATA=(…, BASE64)` | decoded JSON |

The reconstructed ASCII content of an embedded file is the `$$ ` lines without the prefix joined with LF.
It is not claimed to be the original file byte for byte (line endings, trailing blanks).

### 14.6 Integrity checks

| Check | Method |
|---|---|
| Block structure | every block closed by `##END=`; `##BLOCKS=` = number of children; labels have `=`; no lines outside labels |
| Data class | `##DATA CLASS=` matches the tables present; multidimensional data declared `nD NMR SPECTRUM` (6.00, info) |
| Point count | every table has `##NPOINTS` / `##VAR_DIM` points (error) |
| Y checks | per component: checks, passed, passed modulo 2³², kept as new points, failed (error), reading used |
| 32-bit overflow | values repaired, with evidence |
| Abscissas | largest deviation of line abscissas from FIRST + index × step, tolerance 0.5 × \|factor/step\| + 0.5 points |
| Declared values | `##DELTAX` = (LASTX − FIRSTX)/(NPOINTS − 1); `##FIRSTY`, `##MINY`, `##MAXY`; NTUPLES `##MIN`/`##MAX` of the dependent variable; page `##FIRST` (scaled / unscaled / FACTOR² / disagree) |
| Page layout | pages = VAR_DIM of the page variable; page values follow FIRST/LAST (largest deviation); interleave evidence (Hilbert correlation) |
| Dimensionality | declared (NUM DIM, JEOL DIMENSIONS, embedded acqu*s) vs. decoded |
| Embedded parameters | JCAMP Hz axis vs. embedded procs/proc2s (OFFSET × SF, SW_p/SI, SI), with a diagnosis (re-processed, LAST one step beyond, shifted by x Hz); `.OBSERVE FREQUENCY` vs SFO1 / SF; `.PULSE SEQUENCE` vs PULPROG; `.ACQUISITION SCHEME` vs FnMODE |
| Shift reference | `.SHIFT REFERENCE` point against the axis, counting from 1 and from 0 |
| Dictionary | context experiment label vs. classification (as for Bruker) |

### 14.7 Private values

`source.private_fields` lists, without the values, the header fields a scrub step should consider: person or
account (`##OWNER`, JEOL `$AUTHOR`), computer (`$NODENAME`), site (`$SITE`), project (`$PROJECT_ID`),
instrument serial numbers (`$INST_SERIAL_NUMBER`, `$INSTRUMENT_SERIAL_NUMBER`), file paths
(`$FILENAME`, every `$PARAMETER FILE` label, and any LDR whose text contains a path, e.g. a TopSpin
title copied into `##TITLE` or JEOL `$EXPERIMENT_PATH`), and the embedded TopSpin files whose provenance
comments name user@host and the original path. Each entry gives the file, block, label as written, line
and reason, and `copied_to` when a dataset field copies the value (`/dataset/acquisition/operator`). Owner fields of the dev set hold personal names (romanised and in Chinese script) and
Windows user directories (`C:\Users\<name>\AppData\Local\Temp\delta\…`, `c:/Users/<name>/Downloads/…`).
Scrubbing changes the stored bytes, so a scrubbed intermediate is no longer lossless and must say so.

### 14.8 Reference data (NP-MRD dev set)

Forms: every data table uses SQZ + DIF (8993 also DUP); no AFFN/PAC data in the dev set (tested on synthetic data).

| Id | Exporter | JCAMP-DX | Storage | Data | Axes (ppm, first..last) | Key (sequence) | F1 frequency | Findings |
|---|---|---|---|---|---|---|---|---|
| 8993 | JEOL Delta NMR 1.10 | 6.00 | NTUPLES (DATA CLASS says XYDATA) | RR 1024 × 1024 | F2 ¹H 12.505..−2.490; F1 ¹H 12.502..−2.487 | COSY (cosy.jxp), magnitude | `$Y_FREQ` | 15 lines ending in DUP without Y check, 1 dropped DUP (line 5107); DATA CLASS wrong; SHIFT REFERENCE from 0; `##$SITE` without `=` |
| 9400 | JEOL Delta NMR 1.10 | 6.00 | NTUPLES, interleaved | RR, RI 512 × 819 | F2 ¹H 12.492..−2.492; F1 ¹H 12.501..−2.471 | NOESY (noesy_phase_pfgz) | `$Y_FREQ` | 1024 pages for VAR_DIM 512 (r = −0.9990) |
| 14988 | JEOL Delta NMR 1.10 | 5.01 | NTUPLES, interleaved | RR, RI 512 × 1638 | F2 ¹H 11.000..−0.993; F1 ¹³C 225.10..−24.61 | HSQC (ghsqcad.jxp) | `$Y_FREQ` | interleave (r = −0.9972); 32-bit overflow (18 values, 4 pages); SHIFT REFERENCE from 0; `.NUCLEUS= Carbon13, Proton` |
| 21426 | NMR Plug-in 1.14 (MestReNova 12.0.1) | 6.0 | NTUPLES | RR 1024 × 820 | F2 ¹H 11.031..−0.959; F1 ¹³C 176.44..−3.45 | HSQC (ghsqcad.jxp) | derived (Ξ) | JEOL origin: `.jdf` header and experiment source embedded (BASE64); no F1 frequency |
| 24618 | MestReNova 14.0.0 | 6.0 | NTUPLES | RR 1024 × 2048 | F2 ¹H 14.016..−2.016; F1 ¹³C 189.98..−9.99 | HSQC (gHSQCAD) | procpar `dfrq` | Varian origin; LINK not closed |
| 31099 | JEOL Delta NMR 1.10 | 6.00 | NTUPLES 1D | R, I 26 214 | ¹³C 225.019..−25.009 | ZG (PULSE ACQUISITION DEC) | – | multi-line `.PULSE SEQUENCE`; FIRST = stored × FACTOR² |
| 31109 | JEOL Delta NMR 1.10 | 6.00 | NTUPLES 1D | R, I 13 107 | ¹H 10.004..−0.002 | NOESY_1D_SELECTIVE (noe_1d_dpfgse.ex) | – | `$X_STOP` in ppb |
| 32010 | JEOL Delta NMR 1.10 | 5.01 | NTUPLES, interleaved | RR, RI 512 × 819 | F2 ¹H 8.996..−0.996; F1 ¹³C 170.02..0.31 | HSQC_EDITED (hsqc_edit_dec_ph) | `$Y_FREQ` | interleave (r = −1.0000) |
| 32040 | NMR Plug-in 1.14 | 6.0 | NTUPLES | RR 1024 × 2048 | F2 ¹H 10.905..−0.508; F1 ¹³C 225.03..−25.03 | HMBC (hmbcgpndqf), magnitude | proc2s SF | `##LAST` one step beyond in F1 and F2 |
| 32050 | NMR Plug-in 1.14 | 6.0 | NTUPLES | RR 1024 × 1024 | ¹H 9.854..−0.132 (both) | ROESY (croesyphpr) | proc2s SF | scheme NOT PHASESENSITIVE vs FnMODE States-TPPI |
| 32060 | NMR Plug-in 1.14 | 6.0 | NTUPLES | RR 1024 × 1024 | ¹H 9.853..−0.133 (both) | ROESY (croesyphpr) | proc2s SF | as 32050; curated as "1D NTUPLES" but 2D |
| 32120 | MestReNova 15.0.0 | 6.0 | NTUPLES | RR 1024 × 820 | F2 ¹H 13.697..0.186; F1 ¹³C 180.02..0.13 | HSQC_EDITED (hsqc_edit_dec_ph) | NTUPLES `.OBSERVE FREQUENCY` | 32-bit overflow (16 values, 3 pages); LINK not closed; JEOL origin |
| 32449 | MestReNova 14.0.0 | 6.0 | XYDATA | R 65 536 | ¹³C 234.368..−14.094 | ZG (zgpg30) | – | re-referenced (+18.507 Hz vs procs); OBSERVE FREQUENCY = SFO1; LINK not closed |
| 32459 | MestReNova 14.0.0 | 6.0 | XYDATA | R 131 072 | ¹H 16.227..−3.927 | ZG (zg30) | – | re-processed (N 131 072 vs SI 65 536); LINK not closed |
| 32469 | MestReNova 14.0.0 | 6.0 | NTUPLES | RR 1024 × 1024 | F2 ¹H 14.975..−1.031; F1 ¹H 14.961..−1.023 | COSY (cosygpmfppqf), magnitude | proc2s SF | re-referenced (−17.8 / −19.3 Hz); LINK not closed |
| 32982 | JEOL Delta NMR 1.10 | 5.01 | NTUPLES 1D | R, I 13 107 | ¹H 13.756..−1.253 | NOESY_1D_SELECTIVE (noe_1d_dpfgse.jxp) | – | `##$SITE` without `=` |
| 32992 | JEOL Delta NMR 1.10 | 5.01 | NTUPLES 1D | R, I 13 107 | ¹H 12.504..−2.504 | ZG (single_pulse.ex2) | – | – |

### 14.9 nmrML from a spectrum-only source

A JCAMP-DX spectrum gives a spectrum-only document (section 7.7):

- version `1.1.0-draft.1` even for 1D; no `fidData`; `fileDescription/fileContent` declares NMR2D:0000102
  *raw data not available*; at least one spectrum (S-12). An `##DATA TYPE= NMR FID` block is the exception:
  it is written as `fidData`.
- `acquisition1D`/`acquisitionMultiD`: the acquisition parameter set is written from what the header
  records (`.OBSERVE FREQUENCY`, nucleus, pulse sequence, solvent, temperature, scans, relaxation delay,
  JEOL `$` parameters, embedded Bruker/Varian parameters), each with its source. `numberOfDataPoints` of
  an acquisition dimension is written only when the source records it (JEOL `$X_POINTS`, acqus TD);
  `dwellTime` only when it follows from a recorded spectral width; no value is invented from the
  spectrum size.
- `spectrum1D` / `spectrumMultiD`: `spectrumDataArray` = R (1D) or RR (2D), `additionalSpectrumDataArray`
  = I or RI (JEOL), as Float64 values = stored × FACTOR, axes highest frequency first (`reverse_axes` applied).
  `spectrometerFrequency` = the reference frequency of the dimension; when it was derived (Ξ ratio), a
  `userParam` says so. `intensityValueType` from `value_type`.
- `dataProcessing` names the exporter (MestReNova, NMR Plug-in, JEOL Delta) as software; the JCAMP-DX file
  is the `sourceFile`, with SHA-1/SHA-256 and the JCAMP-DX format term (14.10). Embedded files are not
  separate source files (they are part of the JCAMP-DX file); their parameters may be copied into
  `referenceableParamGroup`s, marked as copies.
- Writer defects repaired on read (32-bit overflow, missing Y checks) are stated as processing notes so
  the document does not present repaired values as the exporter's.

### 14.10 Vocabulary

nmrCV already has NMR:1400300 *JCAMP DX format*, NMR:1400290 *Jeol Delta format*, NMR:1400230 *Delta NMR software*, NMR:1000239 *Mestrelab software* and NMR:1400226 *JEOL NMR instrument*; the writer uses them. Added to NMR2D: NMR2D:0000103 *JCAMP-DX NMR data file*, NMR2D:0000102 *raw data not available*, and the experiment terms shared with section 13 (NMR2D:0000104, 0000110–0000114). Still proposed:

| Proposed term | Parent | Used for |
|---|---|---|
| JCAMP-DX format (with versions 4.24, 5.01, 6.00 as values or subclasses) | NMR:1400285 (file format; parent of the NMR-STAR formats) | `source.format`, `sourceFile` format |
| JCAMP-DX NMR spectrum file | NMR:1000317 NMR spectrum file | the `.jdx` / `.dx` file |
| JCAMP-DX NTUPLES table; XYDATA table; LINK block | NMR:1000011 data file attribute | storage of the spectrum |
| ASDF compression (SQZ, DIF, DUP), with the Y-check rule | NMR:1000011 data file attribute | data encoding of the source |
| MestReNova software; NMR Plug-in of MestReNova | NMR:1000239 Mestrelab software | exporter |
| JEOL Delta software | NMR:1000168 NMR acquisition software | `$VERSION`, exporter "JEOL NMR v1.10" |
| JEOL Delta data file (.jdf) / JEOL experiment source | NMR:1400267 data file (JEOL FID file NMR:1000298 covers the FID only) | embedded `header`, `footer` |
| exporter re-referencing; exporter re-processing | NMR:1400038 frequency domain data processing | MestReNova axis shift / new size relative to the embedded procs |
| derived spectrometer frequency (from nuclear frequency ratios) | NMR2D:0000085 spectral reference frequency | Ξ-derived F1 frequencies |
| interleaved hypercomplex rows | NMR:1000011 data file attribute | JEOL RR/RI page interleaving |
| writer defect repaired on read (DIF integer overflow; missing Y check) | NMR:1400116 NMR quality check | integrity findings carried into nmrML |
| selective 1D NOE / TOCSY / ROESY spectrum and pulse sequence; DEPT; APT; H2BC | NMR:1400169 1D pulse sequence / NMR:1000220 2D pulse sequence | keys NOESY_1D_SELECTIVE, TOCSY_1D_SELECTIVE, ROESY_1D_SELECTIVE, DEPT, APT, H2BC (shared with the Varian draft) |
| acquisition scheme statement (JCAMP `.ACQUISITION SCHEME`) | NMR:1400048 data encoding | values PHASE SENSITIVE / NOT PHASE SENSITIVE map to existing quadrature terms only where unambiguous |

### 14.11 Open issues

1. Which frequency MestReNova uses for its own ppm scale: `.OBSERVE FREQUENCY` (= SFO1, standard reading,
   used here) or TopSpin's SF. A MestReNova-displayed peak position for 32449 would settle it.
2. JEOL `$ACTUAL_START_TIME` looks like seconds since 1990-01-01 (32992: 2025-05-19 10:16:13 against
   `##LONG DATE` 10:17:15; 8993: exactly 9 h earlier than `##LONG DATE`, i.e. UTC vs. local time in
   UTC+9; 9400 does not fit either). Not used until confirmed with JEOL documentation.
3. The NMR Plug-in's `##LAST` fencepost error appears in 32040 but not in 32050/32060 (same version).
   The trigger (data size, F1 zero filling, Mnova processing) is unknown; the embedded procs allow the
   check only for Bruker-origin files.
4. JEOL `$X_POINTS`/`$Y_POINTS` semantics (complex points vs. increments) and `$Y_POINTS` = 211 against
   `$Y_ACQ_TIME` = 256 points in 9400 (stopped acquisition?) are not interpreted.
5. Only JEOL 1D files carry an imaginary spectrum; JEOL 2D files carry RR and RI but not IR/II (F2 real
   points only). MestReNova and the Plug-in export RR only.
6. TopSpin's own JCAMP-DX export and ACD/Labs exports are not in the dev set; the reader handles their
   structure (XYDATA, NTUPLES R/I, `##$` parameters) but the conventions above are not verified on them.
7. The JEOL `.jdf` header embedded by MestReNova is not decoded beyond its signature and title; decoding it
   would give the F1 frequency of 21426 (now derived).
8. 3D NTUPLES (pages addressed by two variables) are not implemented: such files are parsed and stored,
   and the spectrum is reported with no components and a warning (tested only on the code path, no data).

---

## 15. Validation and reference results

### 15.1 Validation layers

1. **Syntax.** XML Schema: the official 1.0.rc1 schema for `version="1.0.rc1"`, `nmrML-2D.xsd` otherwise.
2. **Terms.** Declared CVs, existing terms, names equal to labels, deprecated terms (warning), and the CV mapping rules.
3. **Semantics.** Rules S-1 to S-11. With `--deep`, every binary array is decoded and its size and SHA-256 are checked.

The SHACL shapes add a fourth, format-independent layer for RDF metadata.

### 15.2 Reference datasets

Twelve Bruker data sets (Avance III HD 700 MHz, TCI cryoprobe, TopSpin 3.5 pl 6): canine cerebrospinal fluid (CSF) and two standards (glucose, alanine), each with 1D, J-resolved, TOCSY and HSQC experiments. The dataset dictionary `nmr_types.csv` gives sample and experiment per folder.

| Folder | Sample | Experiment | Pulse program | F1 (indirect) | F2 (direct) | NS | Processed | Files | nmrML | Integrity |
|---|---|---|---|---|---|---|---|---|---|---|
| 1H_rep | CSF | 1H CPMG | cpmgpr1d | - | 1H, TD 73728, SW 12019 Hz | 128 | pdata/1 1D spectrum 131072 | 9 | 1.0.rc1 valid | all checks pass |
| 24001220 | Glucose | 1H 1D NOESY | noesygppr1d | - | 1H, TD 65536, SW 12019 Hz | 32 | pdata/1 1D spectrum 131072 | 31 | 1.0.rc1 valid | all checks pass |
| 24001223 | Glucose | 1H-1H J-resolved | jresgpprqf | 1H, TD 40, SW 78 Hz, QF | 1H, TD 8192, SW 10027 Hz | 8 | pdata/1 2D spectrum 256x16384 | 34 | 2D valid | all checks pass |
| 24001224 | Glucose | 1H-1H TOCSY | dipsi2esgpph | 1H, TD 512, SW 8403 Hz, States-TPPI | 1H, TD 2048, SW 8403 Hz | 4 | pdata/1 2D spectrum 1024x1024; pdata/98 1D projection 1024 | 52 | 2D valid | all checks pass |
| 24001225 | Glucose | 1H-13C HSQC | hsqcetgpsisp.2 | 13C, TD 768, SW 21097 Hz, Echo-Antiecho | 1H, TD 1024, SW 7003 Hz | 4 | pdata/1 2D spectrum 2048x2048 | 41 | 2D valid | all checks pass |
| 24001610 | Alanine | 1H 1D NOESY | noesygppr1d | - | 1H, TD 65536, SW 12019 Hz | 32 | pdata/1 1D spectrum 131072 | 31 | 1.0.rc1 valid | all checks pass |
| 24001613 | Alanine | 1H-1H J-resolved | jresgpprqf | 1H, TD 40, SW 78 Hz, QF | 1H, TD 8192, SW 10027 Hz | 8 | pdata/1 2D spectrum 256x16384 | 34 | 2D valid | all checks pass |
| 24001614 | Alanine | 1H-1H TOCSY | dipsi2esgpph | 1H, TD 512, SW 8403 Hz, States-TPPI | 1H, TD 2048, SW 8403 Hz | 4 | pdata/1 2D spectrum 1024x1024; pdata/98 1D projection 1024 | 52 | 2D valid | all checks pass |
| 24001615 | Alanine | 1H-13C HSQC | hsqcetgpsisp.2 | 13C, TD 768, SW 21097 Hz, Echo-Antiecho | 1H, TD 1024, SW 7003 Hz | 4 | pdata/1 2D spectrum 2048x2048 | 42 | 2D valid | all checks pass |
| HC_rep | CSF | 1H-13C HSQC | hsqcetgpsisp.2 | 13C, TD 1536, SW 21097 Hz, Echo-Antiecho | 1H, TD 1024, SW 7003 Hz | 8 | pdata/1 2D spectrum 2048x2048 | 40 | 2D valid | ser: 997 all-zero FID rows; acquisition audit hash mismatch |
| HH_rep | CSF | 1H-1H TOCSY | dipsi2esgpph | 1H, TD 768, SW 8403 Hz, States-TPPI | 1H, TD 2048, SW 8403 Hz | 8 | pdata/1 2D spectrum 1024x1024; pdata/98 1D projection 1024 | 49 | 2D valid | all checks pass |
| HJ_rep | CSF | 1H-1H J-resolved | jresgpprqf | 1H, TD 40, SW 78 Hz, QF | 1H, TD 8192, SW 10027 Hz | 32 | pdata/1 2D spectrum 256x16384 | 34 | 2D valid | all checks pass |

### 15.3 Results

| Result | Value |
|---|---|
| Files parsed (12 data sets) | 449 files, 339.7 MB; every file classified; every non-binary file parsed without error |
| Lossless round trip | 12 of 12 folders restored byte-exactly from JSON (SHA-256 of every file) |
| Intermediate vs. JSON Schema | 12 of 12 valid |
| 1D nmrML vs. official nmrML 1.0.rc1 schema | 3 of 3 valid, with no NMR2D terms |
| 2D nmrML, all three layers including deep array checks | 9 of 9 valid, no warnings |
| Array fidelity | Decoded nmrML arrays equal the Bruker data exactly (2rr, 2ri, 2ir, 2ii × 2^NC_proc; ser rows) |
| RDF metadata vs. SHACL shapes | 12 of 12 conform |
| Backward compatibility | Every upstream nmrML example that is valid against 1.0.rc1 (18 of 41 files at commit 99b854e7) is valid against the extension schema |
| Audit trails | 25 of 25 audit files pass their self-hash. 24 of 25 latest data hashes match the current data file. |
| Negative tests | 7 kinds of broken nmrML (shape, component, label, unknown term, unit, reference, axis order) and a corrupted array are rejected; 4 kinds of inconsistent RDF metadata are rejected by SHACL |
| Automated tests | 121 passing (`pytest`), including the conversion lifecycle: JSON kept or deleted, logs on failure, no partial outputs |

**Integrity finding.** In HC_rep, 997 of 1536 FID rows of `ser` (rows 539–1535) are zero, and its MD5 differs from the one TopSpin recorded at the end of acquisition. The processing audit trail shows that the 2D spectrum was computed from the complete raw data (its first entries carry the acquisition hash), and `2rr` still matches its own latest audit hash. The raw file in this copy of the data set was therefore damaged after acquisition (e.g. by an interrupted transfer), while the processed spectrum is intact. This is the kind of silent corruption that the audit-trail verification (NMR2D:0000095) and the `sha256` attributes are designed to expose.

### 15.4 Real-world survey: NP-MRD deposits

The mappings and the converter were tested on the deposits of the Natural Products Magnetic Resonance Database (NP-MRD): a read-only scan of all 32,660 released spectra (from 4,864 compounds, deposited 2022–2026), and the conversion of a 708-deposit test corpus (a stratified sample in which every value of every format feature occurs at least five times, plus a simple random sample of 300). The full statistics are in `spec/survey/npmrd-survey.md`. Main results:

| Measure | Result |
|---|---|
| Source formats (from the file contents) | Bruker 26,963; JCAMP-DX 3,704 (MestReNova, JEOL Delta, NMR Plug-in); Agilent/Varian 1,881; no native JEOL `.jdf` |
| 2D share | 14,909 of 26,963 Bruker, 1,089 of 1,881 Varian, 1,611 of 3,704 JCAMP-DX spectra |
| Bruker software | 19 versions, XWIN-NMR 2.6 to TopSpin 4.5; legacy 3,005, 3.x 17,298, 4.x 6,660, 5.x none |
| Raw-data encodings | int32 22,810 (NC ≠ 0 in 21,988), float64 4,153; big-endian 1,232; legacy DSP firmware 928 |
| Completeness | 26,324 spectra with raw data only, 2,514 with raw data and spectrum, 3,698 spectrum only |
| Non-uniform sampling | 1,768 Bruker spectra, 1,394 without their schedule |
| Stopped 2D acquisitions | 642 |
| Audit trails | 4,027 of 4,730 stored with CRLF line endings; 43 altered |
| Duplicates | 1,668 groups of identical data files over 4,241 records; 262 groups attach the same data to different compounds |
| Corpus conversion | 738 of 755 datasets converted to valid nmrML (all layers, deep); the 17 others hold no data. 1.0.rc1: 259, extension: 479 (76 spectrum-only) |

The survey drove these parts of the specification: spectrum-only documents (X10, S-12), the common FID frequency-sign convention (7.2), vendor integer scaling and the legacy digital-filter table (12.1), the indirect dwell time without a pulse program (7.2), NUS schedules and checks (7.2, 10.6), the TopSpin 4.x file layout (12.3), the Agilent/Varian and JCAMP-DX mappings (13, 14), and sixteen NMR2D terms (NMR2D:0000103–0000118).

---

## 16. Issues found in nmrML 1.0.rc1 and nmrCV 1.1.0

These are reported here so that they can be raised with the nmrML maintainers. The extension works around them without depending on a fix.

### 16.1 Schema

1. `SpectrumType` has a single axis, `BinaryDataArrayType` has no shape, and `SpectrumListType` cannot mix 1D and multidimensional spectra (gaps G1–G4).
2. `AcquisitionIndirectDimensionParameterSetType` is defined but never used. `indirectDimensionParameterSet` uses the direct-dimension type.
3. `AtomType` has `x` and `y` but no `z`.
4. The documentation of `byteFormat` is a TODO, and examples use inconsistent tokens (`float64`, `Complex128`).
5. 23 of the 41 upstream example files do not validate against the schema (missing namespace, element order, obsolete elements).

### 16.2 Vocabulary

1. Labels with stray whitespace: NMR:1400168 `" total correlation spectroscopy pulse sequence"` (leading space) and NMR:1400057 `"echo anti-echo  coherence selection"` (double space). Writers here emit the whitespace-normalised label, and validators compare normalised labels.
2. NMR:1400097 *line broadening* is classed as a process (under *apodization*), but nmrML 1.0 uses it as a window-function parameter. A parameter term under NMR:1400096 is needed.
3. Quadrature methods sit under two parents: TPPI and States-TPPI under *data encoding*, echo-antiecho under *quadrature detection*. There are no terms for States, QF, QSEQ or DQD.
4. No spectrum classes for COSY, TOCSY, NOESY, ROESY, HMBC or HMQC (some pulse sequences exist), and no terms for multidimensional Bruker files or audit trails.
5. *skyline projection* (NMR:1000100) and *maximum intensity projection* (NMR:1400076) overlap. *spectral projection* is placed under *data encoding*.
6. The upstream 1D examples use `UO_0000169` (which is *parts per million*) as "dimensionless" for groupDelay and spinningRate, and megahertz for `irradiationFrequencyOffset`, which is in Hz. Upstream also mixes the accession forms `UO_0000012` and `NMR:1000349`. This specification uses CURIEs with a colon throughout.

---

## 17. Open issues and roadmap

| Item | Plan |
|---|---|
| Community review | Submit the schema delta, NMR2D terms and CV mapping to the nmrML / MSI NMR working group as a proposal for nmrML 1.1. Move accepted terms into nmrCV with IRI aliases (section 5). |
| Persistent identifiers | Register `https://w3id.org/nmrml/nmr2d/`. Publish the ontology on OLS / BioPortal. Assign a DOI to each release. |
| 3D and higher | The dimension model, `arrayShape` and `dataComponent` are already n-dimensional. Specify the 3D Bruker mapping (acqu3s/proc3s, `3rrr`) and SHACL shapes for 3D spectra. |
| Non-uniform sampling | Done for Bruker 2D (nuslist → `samplingTimePoints`, completeness checks). Open: nD schedules (column order per dimension), VnmrJ `sampling.sch` on real NUS deposits, and how reconstructed spectra reference the sampled data. |
| Other vendors | Done: Agilent/Varian VnmrJ (section 13) and JCAMP-DX from JEOL Delta, MestReNova and the NMR Plug-in (section 14). Open: native JEOL `.jdf` (no deposits found), VnmrJ processed files (orientation unverified), TopSpin and ACD/Labs JCAMP-DX exports, 3D NTUPLES, TopSpin 5.x data (no sample yet). |
| Repository data quality | Feed the survey findings back to deposition systems: keep pulse programs, processed data, audit trails and NUS schedules; use content hashes to detect duplicate deposits (section 15.4). |
| Peak lists and assignments | Read TopSpin `peaklist.xml` / Sparky / NMRPipe peak lists into `crossPeakList`. Define `crossPeakAssignment` examples for metabolite identification (HMDB / BMRB). |
| Readers | Reader libraries for Python and JavaScript (spectrum viewers), and conversion to NMR-STAR / BMRB and JCAMP-DX NTUPLES. |
| Validator service | Web validator implementing the three layers plus SHACL. |
| Repository integration | JSON-LD landing-page metadata for MetaboLights, NP-MRD and HMDB depositions. |

Open questions for reviewers:
1. Should the hypercomplex components be required for phase-sensitive data, or recommended? (Currently: writers write all they have.)
2. Should `encodingScheme` (1.0.rc1, one per acquisition) be deprecated in favour of per-dimension `encodingMethod`?
3. Should the vendor parameter groups be normative for archival profiles?

---

## 18. References

1. Schober D, Jacob D, Wilson M, et al. nmrML: A community supported open data standard for the description, storage, and exchange of NMR data. *Anal. Chem.* 2018, 90, 649–656.
2. nmrML schema and nmrCV, https://github.com/nmrML/nmrML (commit 99b854e7, 2021).
3. Wilkinson MD, Dumontier M, Aalbersberg IJ, et al. The FAIR Guiding Principles for scientific data management and stewardship. *Sci. Data* 2016, 3, 160018.
4. W3C. OWL 2 Web Ontology Language Document Overview (Second Edition), 2012. Shapes Constraint Language (SHACL), 2017. JSON-LD 1.1, 2020. XML Schema 1.0.
5. RFC 2119 / RFC 8174: Key words for use in RFCs to indicate requirement levels.
6. Bruker BioSpin. TopSpin Processing Commands and Parameters (TopSpin 2.1).
7. Helmus JJ, Jaroniec CP. Nmrglue: an open source Python package for the analysis of multidimensional NMR data. *J. Biomol. NMR* 2013, 55, 355–367.
8. States DJ, Haberkorn RA, Ruben DJ. *J. Magn. Reson.* 1982, 48, 286–292.
9. Palmer AG III, Cavanagh J, Wright PE, Rance M. *J. Magn. Reson.* 1991, 93, 151–170. Kay LE, Keifer P, Saarinen T. *J. Am. Chem. Soc.* 1992, 114, 10663–10665. Schleucher J, et al. *J. Biomol. NMR* 1994, 4, 301–306.
10. Ontologies: Unit Ontology (UO), ChEBI, Chemical Methods Ontology (CHMO), Information Artifact Ontology (IAO), via the EBI Ontology Lookup Service.

---

## Appendix A: Abridged 2D document

From `spec/examples/24001225.abridged.nmrML.xml` (¹H-¹³C HSQC of glucose). Binary data and long lists are elided. The full document is 81 MB.

```xml
<nmrML xmlns="http://nmrml.org/schema" version="1.1.0-draft.1" ...>
  <cvList> NMRCV 1.1.0, NMR2D 0.1.0, UO, CHEBI </cvList>
  <fileDescription><fileContent>
      <cvParam cvRef="NMRCV" accession="NMR:1400166" name="2D NMR acquisition parameter set"/>
      <cvParam cvRef="NMRCV" accession="NMR:1400162" name="2D spectrum"/>
      <cvParam cvRef="NMRCV" accession="NMR:1000107" name="heteronuclear single quantum coherence spectrum"/>
      <userParam name="sample label" value="Glucose"/> ...
  </fileContent></fileDescription>
  <referenceableParamGroupList> bruker_acqus (226 parameters), bruker_acqu2s, bruker_pdata_1_procs, bruker_pdata_1_proc2s </referenceableParamGroupList>
  <sourceFileList> 41 files, each with sha1, sha256, format and file-type terms </sourceFileList>
  ...
  <acquisition><acquisitionMultiD>
    <acquisitionParameterSet numberOfSteadyStateScans="16" numberOfScans="4">
      ... <pulseSequence><cvParam cvRef="NMR2D" accession="NMR2D:0000013"
            name="sensitivity-improved echo-antiecho heteronuclear single quantum coherence pulse sequence"/> ...
      <directDimensionParameterSet decoupled="true" numberOfDataPoints="1024" id="acq_F2" label="F2">
        <acquisitionNucleus cvRef="CHEBI" accession="CHEBI:29236" name="protium atom"/>
        ... <decouplingNucleus cvRef="CHEBI" accession="CHEBI:36928" name="carbon-13 atom"/>
        <encodingMethod cvRef="NMR2D" accession="NMR2D:0000023" name="digital quadrature detection"/>
        <dwellTime value="7.139999999999999e-05" unitAccession="UO:0000010" unitName="second" .../>
      </directDimensionParameterSet>
      <encodingScheme cvRef="NMRCV" accession="NMR:1400057" name="echo anti-echo coherence selection"/>
      <indirectDimensionParameterSet decoupled="false" numberOfDataPoints="768" id="acq_F1" label="F1">
        <acquisitionNucleus cvRef="CHEBI" accession="CHEBI:36928" name="carbon-13 atom"/> ...
        <encodingMethod cvRef="NMRCV" accession="NMR:1400057" name="echo anti-echo coherence selection"/>
        <dwellTime value="4.74e-05" unitAccession="UO:0000010" unitName="second" .../>
      </indirectDimensionParameterSet>
    </acquisitionParameterSet>
    <fidData compressed="true" byteFormat="Complex128" arrayShape="768 512" sha256="b93b…">…</fidData>
  </acquisitionMultiD></acquisition>
  <spectrumList>
    <spectrumMultiD numberOfDataPoints="4194304" id="spectrum_pdata_1" name="Glucose__3_">
      <spectrumDataArray byteFormat="Float64" arrayShape="2048 2048" dataComponent="RR" sha256="2ded…">…</spectrumDataArray>
      <xAxis unitAccession="UO:0000169" startValue="9.801845" endValue="-0.19484508139618306" .../>
      ... first/higherDimensionProcessingParameterSet: phases, sine-squared window (SSB 2, angle 90°) ...
      <spectrumDimensionList>
        <spectrumDimension id="spectrum_pdata_1_F2" label="F2" role="direct" arrayAxis="1" numberOfDataPoints="2048" acquisitionDimensionRef="acq_F2">
          <nucleus cvRef="CHEBI" accession="CHEBI:29236" name="protium atom"/>
          <axis unitAccession="UO:0000169" startValue="9.801845" endValue="-0.19484508139618306" .../>
          <spectrometerFrequency value="700.169928943725" unitName="megaHertz" .../>
          <spectralWidth value="7002.8011204482" unitName="hertz" .../>
          <referenceShift value="-71.05627..." unitName="hertz" .../>
        </spectrumDimension>
        <spectrumDimension id="spectrum_pdata_1_F1" label="F1" role="indirect" arrayAxis="0" ... acquisitionDimensionRef="acq_F1">
          <nucleus cvRef="CHEBI" accession="CHEBI:36928" name="carbon-13 atom"/>
          <axis unitAccession="UO:0000169" startValue="112.798" endValue="-6.9740040908275205" .../> ...
        </spectrumDimension>
      </spectrumDimensionList>
      <intensityValueType cvRef="NMRCV" accession="NMR:1000205" name="real value type"/>
      <additionalSpectrumDataArray ... arrayShape="2048 2048" dataComponent="RI" sha256="…">…</additionalSpectrumDataArray>
      <additionalSpectrumDataArray ... dataComponent="IR" …/>   <additionalSpectrumDataArray ... dataComponent="II" …/>
      <processingStepList> acquisition (zg), FT (xfb: SI 2K, WDW qsine, SSB 2, PHC0 212.3) with resultMd5 … </processingStepList>
    </spectrumMultiD>
  </spectrumList>
</nmrML>
```

`spec/examples/` also contains abridged documents for a 1D NOESY (nmrML 1.0.rc1), a TOCSY with its F2 projection and a J-resolved spectrum (tilted, symmetrised, Hz axis). It also has an excerpt of the JSON intermediate and the JSON-LD metadata for each.

## Appendix B: Reproducing the results

```bash
conda env create -f environment.yml && conda activate nmrML2D
python spec/tools/build_schema.py          # regenerates spec/schema/nmrML-2D.xsd (identical)
python spec/tools/build_ontology.py        # regenerates spec/ontology/nmr2d.owl
nmrml2d convert ../CSF_2D/24001225 -o out/ --dictionary ../CSF_2D/nmr_types.csv   # one 2D dataset -> out/24001225.2D.nmrML
nmrml2d batch ../CSF_2D -o out --dictionary ../CSF_2D/nmr_types.csv --keep-json --rdf
python spec/tools/make_examples.py out     # regenerates spec/examples
NMRML2D_TEST_DATA=../CSF_2D python -m pytest
```
