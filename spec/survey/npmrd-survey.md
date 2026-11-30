# NP-MRD deposits as a real-world test bed for nmrML 2D

Survey date: 2026-11-26. Scope: every **released** spectrum deposited to NP-MRD through its deposition system (32,660 of 38,097 spectra; embargoed and unreleased spectra were not opened). Method: a read-only scan on the production server of both attachment zips of every released spectrum (file list, CRC-32 and size of the data files from the zip directory, and a whitelist of header fields: no operator, owner or e-mail fields), joined with the database record; a second pass re-checked the audit-trail self-hashes; then a test corpus of 708 deposits (755 datasets) was copied and converted with nmrml2d. All numbers below are aggregates; no record contents are reproduced.

## 1. Summary

- **32,660 released spectra** from **4,864 compounds** in 1,369 deposition collections, deposited 2022-11-17 to 2026-11-23; 16,577 (50.8 %) are linked to a publication DOI.
- **Three source formats**: Bruker TopSpin folders 26,963 (82.6 %), JCAMP-DX files 3,704 (11.3 %; exported by MestReNova, JEOL Delta and the MestReNova NMR Plug-in), Agilent/Varian VnmrJ folders 1,881 (5.8 %). No native JEOL `.jdf` file: JEOL data arrive only as JCAMP-DX.
- **Half of the data are 2D**: 14,909 of 26,963 Bruker spectra, 1,089 of 1,881 Varian spectra and 1,611 of 3,704 JCAMP-DX spectra.
- **Twenty years of software**: Bruker data from 19 software versions (XWIN-NMR 2.6 to TopSpin 4.5), acquired between 2000 and 2026; 2,875 spectra were deposited more than 5 years after acquisition (303 more than 10). Format generations: legacy (XWIN-NMR, TopSpin 1.x/2.x) 3,005, TopSpin 3.x 17,298, TopSpin 4.x 6,660, TopSpin 5.x none.
- **Most deposits carry raw data only**: 26,324 spectra have the FID but no processed spectrum, 2,514 have both, 3,698 (JCAMP-DX) have a processed spectrum but no FID. The deposition pipeline drops pulse programs, processed data, audit trails and NUS schedules from recent deposits.
- **Real-world defects are common**: 642 2D acquisitions were stopped early; 1,394 of 1,768 non-uniformly sampled Bruker spectra have lost their sampling schedule; 559 JCAMP-DX files declare 2D data with a 1D data type; 1,668 groups of identical data files span 4,241 spectrum records (262 groups attach the same data to different compounds).
- **nmrml2d converts all of it**: in a 708-deposit test corpus (a stratified edge-case sample plus a simple random sample of 300), every dataset that holds data converts to an nmrML document that passes all validation layers (XML Schema, controlled vocabulary and mapping rules, semantic rules with SHA-256 checks): 738 of 755 datasets; the 17 others hold no data (refused with a clear message).

## 2. Deposits

| Measure | Value |
| --- | --- |
| Spectra deposited / released | 38,097 / 32,660 |
| Compounds (InChIKey) deposited / released | 5,644 / 4,864 |
| Deposit years | 2022: 2,088, 2023: 4,118, 2024: 14,770, 2025: 10,040, 2026: 7,081 |
| Linked to a publication DOI / PubMed ID | 16,577 / 8,683 |
| Database nmrML generated (1D, by the current NP-MRD pipeline) | 10,483 |
| Solvent spellings in the database | 17 (e.g. CDCl3 and CDCL3 counted separately) |

Submission types (released): deposition_system | presubmission_article | embargo_until_publication: 10,972; deposition_system | published_article | release_immediately: 7,841; NULL | NULL | NULL: 6,044; deposition_system | presubmission_article | release_immediately: 4,620; deposition_system | private_deposition | release_immediately: 2,033; deposition_system | presubmission_article | embargo_until_date: 601.

## 3. What the files are

Format is taken from the file contents, not from the database field.

| Content | Spectra | Share |
| --- | --- | --- |
| Bruker native | 26,963 | 82.6 % |
| JCAMP-DX | 3,704 | 11.3 % |
| Varian native | 1,881 | 5.8 % |
| other | 112 | 0.3 % |

Database vendor/filetype against content: 12 spectra recorded as Varian are Bruker folders; 112 Bruker records hold no recognisable data.

Attachments: filtered_fids | readable data: 32,547; fid_files | zip without recognisable data (single parameter file): 20,475; fid_files | readable data: 9,473; fid_files | not a zip: 1,596; fid_files | zip without recognisable data: 720; fid_files | directory: 396; filtered_fids | zip without recognisable data: 113. The `fid_file` attachment of recent deposits is a single parameter file (`acqu2`, `procpar`); the data are in `filtered_fid`.

## 4. Bruker TopSpin deposits

26,963 spectra (14,909 2D, 12,054 1D; no 3D).

### 4.1 Software versions and format generations

| Generation | Spectra | Share |
| --- | --- | --- |
| B TopSpin 3.x | 17,298 | 64.2 % |
| C TopSpin 4.x | 6,660 | 24.7 % |
| A legacy (TopSpin 2.x) | 2,666 | 9.9 % |
| A legacy (XWIN-NMR/UXNMR) | 209 | 0.8 % |
| A legacy (TopSpin 1.x) | 130 | 0.5 % |

Versions: TopSpin 3.5: 6,098; TopSpin 3.6: 5,962; TopSpin 3.2: 3,909; TopSpin 4.1: 3,768; TopSpin 2.1: 2,605; TopSpin 4.0: 2,353; TopSpin 3.0: 643; TopSpin 3.7: 506; TopSpin 4.4: 301; XWIN-NMR 3.5: 197; TopSpin 3.1: 168; TopSpin 1.3: 130; TopSpin 4.2: 102; TopSpin 4.5: 83; TopSpin 2.0: 61; TopSpin 4.3: 53; XWIN-NMR 2.6: 12; TopSpin 3.8: 10; TopSpin 3.x: 2.

Processed with a different program version than acquired: 761 of the spectra with processed data in the top 20 combinations, e.g. acquired TopSpin 2.1 -> processed TopSpin 4.0: 177; acquired TopSpin 2.1 -> processed TopSpin 3.5: 92; acquired TopSpin 3.5 -> processed TopSpin 4.1: 91; acquired TopSpin 3.5 -> processed TopSpin 4.0: 77; acquired TopSpin 3.6 -> processed TopSpin 4.0: 31.

### 4.2 Raw data encodings

| Property | Value | Spectra |
| --- | --- | --- |
| acquisition mode AQ_mod | DQD | 26,606 |
| digital filter | GRPDLY recorded (DSPFVS >= 20) | 25,959 |
| byte order | little-endian | 25,731 |
| data type | int32 | 22,810 |
| int32 scaling exponent NC | NC != 0 (scaling required) | 21,988 |
| data type | float64 | 4,153 |
| byte order | big-endian | 1,232 |
| int32 scaling exponent NC | NC = 0 | 822 |
| digital filter | legacy firmware: delay from DSP table (DSPFVS 12) | 686 |
| acquisition mode AQ_mod | qsim | 357 |
| digital filter | legacy firmware: delay from DSP table (DSPFVS 10) | 242 |

Digital-filter delay: recorded (GRPDLY) for 25,959; taken from the DSP firmware table for 928 legacy spectra (DSPFVS 10/12); 76 carry DSPFVS −1 or 0 (firmware not recorded) with a GRPDLY value.

Indirect-dimension quadrature (2D): QF (magnitude): 6,542; Echo-Antiecho: 5,230; States-TPPI: 2,891; TPPI: 239; FnMODE None (absent: older TopSpin): 7.

### 4.3 Non-uniform sampling

1,768 spectra are non-uniformly sampled (11.9 % of Bruker 2D); 374 keep their sampling schedule (`nuslist`), 1,394 do not and cannot be reconstructed from the deposit. Sampling amounts (%): 50: 658; 25: 601; 40: 132; 19.921875: 120; 20: 67; 35: 50; 32: 38; 31.25: 25.

### 4.4 Completeness and integrity

| Finding | Spectra or files |
| --- | --- |
| Raw data and TopSpin spectrum | 2,514 |
| Raw data only | 24,443 |
| Parameters only (no data) | 6 |
| Pulse program present (`pulseprogram`) / TopSpin 4.x copies (`lists/pp`, `pulseprogram.precomp`) / absent | 3,711 / 156 / 23,096 |
| Acquisition audit trail present | 3,871 |
| Audit trails with a dataset UUID (TopSpin 4.x) | 739 |
| 2D complete (rows = TD(F1)) | 12,462 |
| 2D stopped early (TD(F1) lowered, rows after it empty) | 554 |
| 2D truncated file (fewer rows than acquired) | 10 |
| NUS complete / stopped before the schedule completed | 1,649 / 88 |
| NUS flag set but the full grid acquired | 14 |
| Folders holding both fid and ser | 49 |
| Deposits holding several experiments in one zip | 167 |

Audit-trail self-hash: TopSpin hashes the file with LF line endings. 4,027 of 4,730 acquisition audit trails are stored with CRLF line endings (passed through Windows); after normalisation 4,696 of 4,730 verify and 34 have been altered; processing audit trails: 5,312 of 5,321 verify.

### 4.5 Instruments, probes and data age

1H frequency (MHz): 300: 113; 400: 4,382; 500: 5,186; 600: 14,492; 700: 1,454; 800: 1,060; 850: 58; 900: 198; 950: 18.

Probes: cryoprobe: 16,172; room-temperature probe: 10,695; types TCI: 7,946; PABBO: 6,601; other: 3,999; CPP: 1,608; DCH: 1,227; CPTCI: 1,063; BBO: 866; CPP1: 843; TXO: 676; BBI: 475.

Acquisition years: 2000: 8; 2001: 4; 2007: 8; 2008: 18; 2009: 34; 2010: 30; 2011: 66; 2012: 92; 2013: 81; 2014: 359; 2015: 227; 2016: 217; 2017: 556; 2018: 936; 2019: 1,619; 2020: 1,991; 2021: 3,567; 2022: 4,526; 2023: 6,090; 2024: 4,779; 2025: 1,567; 2026: 182.

Years between acquisition and deposit: median 1.98, 75th percentile 3.25, 90th percentile 5.08, maximum 14.76.

### 4.6 Experiment types

| Dimensions | Experiment (classified from the pulse program) | Spectra |
| --- | --- | --- |
| 1D | ZG | 9,690 |
| 2D | HMBC | 3,947 |
| 2D | COSY | 3,713 |
| 2D | HSQC_EDITED | 2,159 |
| 2D | HSQC | 1,810 |
| 2D | NOESY | 1,604 |
| 1D | DEPT | 1,555 |
| 2D | ROESY | 1,056 |
| 1D | NOESY_1D_SELECTIVE | 496 |
| 2D | TOCSY | 357 |
| 1D | APT | 173 |
| 2D | PSEUDO_2D | 113 |
| 1D | TOCSY_1D_SELECTIVE | 43 |
| 1D | UNKNOWN_1D | 38 |
| 1D | ROESY_1D_SELECTIVE | 35 |
| 2D | HMQC | 32 |
| 2D | H2BC | 32 |
| 1D | NOESY_1D | 24 |
| 2D | NOAH | 24 |
| 2D | JRES | 17 |
| 2D | ADEQUATE | 17 |
| 2D | UNKNOWN_2D | 14 |
| 2D | HSQMBC | 13 |
| 2D | HSQC_TOCSY | 1 |

Unclassified pulse programs: 52 spectra (0.2 %), mostly calibration programs and 2D programs run as 1D.

## 5. Agilent/Varian VnmrJ deposits

1,881 spectra; consoles vnmrs: 1,144; inova: 653; mercury: 84; software VnmrJ VERSION 4.2 REVISION A: 1,404; (no parver: older VNMR): 356; OpenVnmrJ VERSION 2.1 REVISION A: 67; OpenVnmrJ VERSION 3.1 REVISION A: 37; VnmrJ VERSION 4.0 REVISION A: 17.

| Property | Values |
| --- | --- |
| Dimensionality | 2D: 1,089; 1D: 792 |
| FID value type | float32: 1,158; int32: 715; int16: 7 |
| FID byte order | big-endian: 1,880 |
| FID size consistent with its header | consistent: 1,880 |
| Sampling flag | not recorded: 1,057; uniform: 647; sparse (NUS): 177 |
| F1 phase array (2D) | 1 2: 758; 1: 264; 0: 67 |
| Processed spectrum in the folder | raw only (fid + procpar): 1,881 |
| Pulse sequences (top) | 1, s2pul: 654; 2, gCOSY: 236; 2, gHMBCAD: 157; 2, gHSQCAD: 128; 2, NOESY: 118; 2, gHSQC: 78; 2, gHMBC: 57; 1, DEPT: 56; 2, ROESY: 44; 2, gChsqc: 42; 2, gHMBC61c: 41; 2, TOCSY: 30 |

The sparse-sampling flag is set on spectra that were uniformly sampled (all increments acquired) in every development deposit examined; the flag alone does not identify NUS data.

## 6. JCAMP-DX deposits

3,704 spectra, all processed spectra except 6 FIDs; no deposit holds more than one JCAMP-DX file.

| Property | Values |
| --- | --- |
| Exporter | MestReNova: 2,236; JEOL Delta: 1,017; MestReNova NMR Plug-in (JEOL): 451 |
| Exporter versions | MestReNova 14.2.0-26256: 1,099; JEOL Delta 1.10: 1,017; MestReNova 14.0.0-23239: 453; MestReNova NMR Plug-in (JEOL) 1.14: 324; MestReNova 14.2.1-27684: 189; MestReNova 15.0.0-34764: 178; MestReNova 14.1.2-25024: 95; MestReNova NMR Plug-in (JEOL) 1.4: 72; MestReNova 14.3.3-33362: 66; MestReNova 14.2.3-29241: 64 |
| JCAMP-DX version | 6.0: 2,687; 6.00: 879; 5.01: 132; 5.00: 6 |
| Data class | XYDATA: 2,026; NTUPLES: 1,678 |
| Content | spectrum, 1D: 2,087; spectrum, 2D: 1,611; FID, 1D: 6 |
| Origin | JEOL: 1,294; Bruker BioSpin GmbH: 1,277; DELTA2_NMR: 1,017; Varian: 98; UXNMR, Bruker Analytische Mess: 16; Bruker BioSpin GmbH & Co. KG: 1; Mestrelab Predictor, Modgraph : 1 |
| 2D data declared with a 1D data type | 559 |
| Embedded vendor parameter files ($PARAMETER FILE) | 2,687 |

Exporter defects found in the development set and handled by the reader (section 14 of the specification): JEOL interleaves real and imaginary F1 rows; JEOL omits the DIF check value after lines ending in a DUP; MestReNova 15 and JEOL write 32-bit-overflowing DIF sums; the MestReNova NMR Plug-in sets `##LAST` one point beyond the data; MestReNova re-references (and may re-process) spectra relative to the embedded TopSpin parameters; the NMR Plug-in writes "^Unknown" as the observed nucleus; uploads truncated mid-file.

## 7. Duplicates and identity

| Measure | Value |
| --- | --- |
| Groups of identical data files (same CRC-32 and size) | 1,668 |
| Spectrum records in such groups | 4,241 |
| Largest group | 61 records (one compound re-ingested about 60 times in three days) |
| Groups spanning different submissions | 903 |
| Groups attaching the same data to different compounds | 262 (593 records) |

Content-derived identifiers (the specification derives the dataset IRI from the SHA-256 manifest of the source files, section 5) make such duplicates detectable at deposition.

## 8. Database metadata against the files

Experiment type: 265 Bruker spectra disagree with their pulse program (file is 2D, database says 1D: 67; file is 2D, database says FAILED_TO_DETECT: 38; file is 2D, database says HSQC: 36; file is 2D, database says HMBC: 36; file is 2D, database says COSY: 29; file is 2D, database says ROESY: 16; file is 2D, database says NOESY: 11; file is 2D, database says 1H_1H: 8; file is 1D, database says COSY: 4; file is 1D, database says HSQC: 4; file is 1D, database says HMBC: 3; file is 2D, database says (blank): 2; file is 2D, database says DEPT: 2; file is 2D, database says HETLOC: 2; file is 1D, database says 13C_13C: 1; file is 2D, database says HOMO2DJ: 1; file is 2). Nucleus: match: 26,934; database 1H vs file 13C: 16; database 13C vs file 1H: 13. Frequency: within 1 MHz: 26,934; differs > 1 MHz: 29.

## 9. Conversion of the test corpus

Corpus: 708 deposits (755 datasets: multi-experiment deposits hold several) = a stratified sample in which every value of every feature (format, software generation, data type, byte order, digital-filter firmware, quadrature mode, sampling, completeness, pulse-program availability, experiment type, console, exporter, JCAMP-DX version and data type) occurs at least five times, rare edge cases always, plus a simple random sample of 300 released deposits (seed 20261126).

| Format | Datasets | Converted and valid |
| --- | --- | --- |
| bruker | 467 | 461 |
| varian | 197 | 196 |
| jcampdx | 82 | 81 |
| None | 9 | 0 |

Every dataset that holds data converts (738 of 738); the 17 refusals are deposits with no recognisable data, parameters only, or no decodable spectrum. Documents written: nmrML 1.0.rc1 (1D with raw data) 259, 2D extension 479, of which 76 spectrum-only (rule S-12). Time per dataset: median 0.18 s, 95th percentile 3.51 s; output size median 0.76 MB, largest 76.5 MB.

Before these fixes the first corpus run converted 83.7 % of the random sample; the failures exposed integration defects that are now covered by regression tests (element order in `fileContent`, processing entries without a folder path, truncated processed files, non-finite parameter values, 1D folders with leftover 2D parameter files, single-row 2D FIDs, projections without their 2D spectrum, unknown nuclei).

Integrity findings raised on the corpus (161 of 708 deposits have at least one):

| Check | Datasets |
| --- | --- |
| every block ends with ##END= | 43 |
| acquisition complete | 29 |
| every FID holds nt scans (block header ctcount = nt) | 27 |
| acqstatus done code = 101 (experiment complete) | 25 |
| acquisition log ends with "Acquisition complete" | 25 |
| ct = nt (the last FID received all requested scans) | 21 |
| latest audit-trail data hash matches a current data file | 17 |
| celem = arraydim (all array elements / increments completed) | 17 |
| labelled data records have the form ##LABEL=value | 16 |
| F1 axis agrees with the embedded procs (OFFSET, SW_p, SF, SI) | 15 |
| F2 axis agrees with the embedded procs (OFFSET, SW_p, SF, SI) | 12 |
| sampling schedule present for non-uniformly sampled data | 11 |
| every block header has the data flag (S_DATA) set | 11 |
| multidimensional data have ##DATA TYPE= nD NMR SPECTRUM (JCAMP-DX 6.00) | 11 |
| F1 axis agrees with the embedded proc2s (OFFSET, SW_p, SF, SI) | 10 |
| ##DATA CLASS= describes the data in the block | 9 |
| arraydim = product of ni and of the arrayed parameter lengths | 6 |
| processed file size = product of SI x item size | 4 |
| ##PAGE= F1 values follow ##FIRST/##LAST/##VAR_DIM | 4 |
| number of pages = ##VAR_DIM of the page variable | 3 |
| .SHIFT REFERENCE data point (counted from 1) matches the axis | 3 |
| ##NTUPLES= ends with ##END NTUPLES= | 2 |
| raw file size = rows x padded row size | 2 |
| referencing consistent: rfp1 - rfl1 = (carrier - reffrq1) * 1e6 - sw1/2 | 1 |

## 10. Consequences for the specification and vocabulary

- Spectrum-only documents (schema change X10, rule S-12, NMR2D:0000102) for JCAMP-DX sources and folders without raw data.
- One frequency-sign convention for `fidData` across vendors (Agilent/Varian FIDs are written as the complex conjugate of the stored data).
- Vendor integer scaling of raw data (Bruker 2^NC), the legacy DSP firmware table for the digital-filter delay, and the indirect dwell time from the spectral width when the pulse program is missing.
- Non-uniform sampling: `samplingTimePoints` from the schedule, the schedule file as a source file (NMR2D:0000097), checks for missing schedules (NMR2D:0000117) and stopped acquisitions (NMR2D:0000116).
- Mappings for Agilent/Varian VnmrJ (section 13) and JCAMP-DX with exporter quirks (section 14); TopSpin 4.x file layout; processing software recorded per spectrum.
- Sixteen new NMR2D terms (NMR2D:0000103–0000118): JCAMP-DX file, H2BC, ADEQUATE, INADEQUATE, HSQMBC and HETLOC spectra, NOAH supersequence, DEPT, APT and selective 1D NOESY/TOCSY/ROESY pulse sequences, OpenVnmrJ, and three quality checks (acquisition completeness, sampling-schedule availability, data-file identity).

## 11. Limitations

- Embargoed spectra (5,437) were not examined.
- Integrity of the raw data against TopSpin's acquisition hashes was checked on the corpus only (reading every data file on the production server was avoided).
- The NP-MRD deposition pipeline filters uploads; the original uploads (with processed data and pulse programs) are held by the deposition system and were not accessed.
- No TopSpin 5.x, native JEOL `.jdf`, 3D or Agilent processed-spectrum data occur in the deposits.

