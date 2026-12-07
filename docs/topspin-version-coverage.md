# TopSpin version coverage for the Bruker reader

Which Bruker TopSpin versions the reader (`src/nmrml2d/bruker`) needs to support, the reasons, what changes between versions, what has been tested, and what is still open.

- Release research: 2026-11-19.
- Code status checked: 2026-12-01, against `nmrml2d` 0.1.0b1.
- Corpus counts come from [`spec/survey/npmrd-survey.md`](../spec/survey/npmrd-survey.md), section 4.1.

## Summary

- **Scope support by format generation, not by version number.** Bruker's folder layout and JCAMP-DX parameter files have barely changed since XWIN-NMR. What changes is a short list of features, and those group into four generations, A to D (table below).
- **"Last 3 releases or the last 12 months, whichever is shorter" selects only TopSpin 5.0.0 and 5.1.0.** No NP-MRD deposit and no dataset we hold comes from 5.x, so that rule alone would cover none of the real data.
- **Real data spans about 20 years.** The NP-MRD deposits contain 19 Bruker software versions:
  - TopSpin 3.x: 64 %
  - TopSpin 4.x: 25 %
  - legacy XWIN-NMR and TopSpin 1.x/2.x: 11 %
  - TopSpin 5.x: none
- **Recommended support claim:**
  - full support for generations B, C and D (D once we have a sample);
  - best-effort reading for generation A.
  - That covers every version that runs on a Bruker console Bruker still supports, plus archived legacy data.

## Release timeline

Bruker publishes no release dates. Release letters and manuals for 4.3 and later sit behind a MyBruker login. The dates below come from public posts and say how they were sourced.

| Version | Released | Source | Consoles and notes |
|---|---|---|---|
| 3.5 pl 6 / pl 7 | 2016–2017 | Facility pages | Avance III / III HD. CSF_2D test data is pl 6. |
| 3.6.0 – 3.6.5 | about 2018–2022 | Vanderbilt-hosted release letters (dates not checked) | Avance III / III HD. |
| 3.7.0 | announced 2024-02-13 (built Dec 2023) | Bruker-linked post on X | Maintenance release for Avance III / III HD. Adds AlmaLinux 9.2 and Windows 11. |
| 3.8.0 | unknown | Bruker archive (open-source package files only); 10 NP-MRD spectra | Highest 3.x seen. |
| 4.0 | announced at ENC, April 2017 | Ohio State facility post | First release for AVANCE NEO. |
| 4.1.4 | 2022 | WPI software listing | NEO, AvanceCore, Fourier 80. |
| 4.2.0 | about Oct 2022 | Software Informer; public manual set built Aug 2022 | Same consoles. Facility managers on AMMRL describe it as unstable; some labs skipped it. |
| 4.3.0 | mid-2023 | AMMRL: in service at McMaster from early Aug 2023 | |
| 4.4.0 | 2024-04-19 | Utrecht NMR KB post | Last release for CentOS 7 and Windows 10. |
| 4.4.1 | between Apr 2024 and Mar 2025 | UChicago facility post, 2025-03-05 | |
| 4.5.0 | about Apr 2025 | AMMRL posts, May 2025 | |
| 5.0.0 | 2026-02-26 | Bruker announcement on X | NEO, NEO-X, Fourier 80. Introduces SpinPilot and BioSpin IAM user management. Runs on a TopSpin 4 licence. |
| 5.1.0 | 2026, after 5.0.0 | Bruker TopSpin product page | Adds the TopChat assistant. Validated on AlmaLinux 9.8, so mid-2026 or later. |

## Why version numbers are the wrong unit

- **The console caps the version.** Avance III and III HD consoles cannot run TopSpin 4 or later, so new 3.x data will keep appearing for years.
- **Labs upgrade late or skip releases.** One NEO site kept 4.1.4 in May 2025 after a failed upgrade. McMaster skipped 4.2.
- **One folder can hold two versions.** Processing often happens on a newer TopSpin than acquisition.
  - The NP-MRD survey counts 761 such spectra, e.g. acquired in 2.1 and processed in 4.0.
  - `serum.fid` (listed below) was acquired in 3.6.2 and processed in 4.0.6.
  - The reader records both versions: `acquisition.software` from `acqus`, and `processing[].software` from each `procs`.
- **Archives receive old data.** 2,875 NP-MRD spectra were deposited more than 5 years after acquisition.

## What changes between generations

### A. Legacy: XWIN-NMR and TopSpin 1.x/2.x

Consoles: DRX, Avance I and II.

- **Group delay (DSPFVS 10–13, no GRPDLY recorded):**
  - The delay is looked up from DECIM and DSPFVS in `vocab.DSP_GROUP_DELAY`.
  - The JSON records `group_delay_source` naming the table.
- **FID scaling:** FIDs are int32 scaled by `2^NC`. `reader.py` passes `acqus` NC to the decoder.
- **Byte order:** big-endian files (`BYTORDA = 1`) are common.
- **Version title:** `##TITLE= Parameter file, XWIN-NMR<TAB>Version 3.1`, with a tab before "Version".

### B. TopSpin 3.x

Consoles: Avance III and III HD.

- **FID data type:** int32 FIDs. Since TopSpin 2.0, a 1D FID may be stored as double if the integers would overflow.
- **Group delay:** DSPFVS 20–23 with GRPDLY recorded. GRPDLY is fractional for DSPFVS 20 (e.g. 67.99) and an integer for 21 (e.g. 76).
- **NUS:** `FnTYPE`, `NusTD`, `NusAMOUNT` and a `nuslist` schedule.

### C. TopSpin 4.x

Consoles: AVANCE NEO, AvanceCore, Fourier 80.

- **Raw data:**
  - NEO FIDs are float64 (`DTYPA = 2`).
  - `ser` rows stay aligned to 1024 bytes, which is 128 doubles (256 for int32).
  - nmrglue changed to this rule in April 2025. The reader aligns rows by bytes, which is equivalent.
- **Processed data:**
  - The 4.2.0 Processing Reference adds a rule: "If the DTYPP is 0 ("int"), the stored value represents a mantissa ... NC_proc is the exponent".
  - The 4.2.0 Acquisition Reference still says processed data are always integer.
  - The reader handles `DTYPP = 2`, but every 4.x processed dataset seen so far has `DTYPP = 0`.
- **Pulse program:**
  - There is no `pulseprogram` file.
  - The readable program is at `lists/pp/<PULPROG>`, with its `*.incl` files alongside.
  - `pulseprogram.precomp` is a C-preprocessed copy.
  - Decoupling (CPD) programs are in `lists/cpd/`.
  - `model.py` looks for `pulseprogram`, then `lists/pp/<PULPROG>`, then `pulseprogram.precomp`.
- **New files:**
  - `adcInfo_*.xml`
  - `topshimreport`
  - `pdata/N/peaks`
  - `pdata/N/peakrng`
  - `pdata/N/assocs`
  - All are classified in `vocab.py`.
- **Audit trails** (`audita.txt`):
  - Timestamps are ISO-8601 with milliseconds, e.g. `<2026-01-11T00:39:26.619+0000>`.
  - WHO is `<HOST\user>`.
  - A new `acquisition in progress` entry appears.
  - The WHAT text contains `data set with UUID '…'`, a persistent dataset ID; 739 NP-MRD audit trails carry one.
- **Header:** `##ORIGIN` changed from `Bruker BioSpin GmbH` to `Bruker BioSpin GmbH & Co. KG`.

### D. TopSpin 5.x

Consoles: NEO, NEO-X, Fourier 80.

- Nothing is verified: there is no sample dataset, and the release letters need a Bruker login.
- Things to check first:
  - the audit-trail WHO field under BioSpin IAM;
  - any new files that SpinPilot writes into the experiment folder;
  - whether `lists/pp` and `pulseprogram.precomp` are unchanged.

### Quirks in every generation

These come from the corpus and from nmrglue's Bruker fixes in 2025–2026:

- **Text encoding:** JCAMP-DX files may be cp1252 rather than UTF-8. Windows hosts write non-ASCII characters in cp1252.
- **CRLF audit trails:** most audit trails have passed through Windows and have CRLF line endings. TopSpin computes the self-hash over LF text, so normalise line endings before checking it.
- **Stopped acquisitions:** an nD acquisition stopped early leaves fewer rows than TD1.
- **Magnitude indirect dimensions:** FnMODE QF (magnitude) indirect dimensions are real, not complex.

## Test data by version

**Data used by the test suite:**
- `NMRML2D_TEST_DATA`: CSF_2D, 12 folders, all TopSpin 3.5 pl 6.
- `NMRML2D_NPMRD_DATA`: the NP-MRD development corpus (`../npmrd-corpus/dev/data`), from legacy to 4.5.

**Extra single-version folders held by the maintainers** (not distributed: the vendor files contain operator and host names). All converted and validated with `nmrml2d` 0.1.0b1 on 2026-12-01:

| Version | Dataset | Content | Checked |
|---|---|---|---|
| XWIN-NMR 3.1 (processed in 3.5 pl 7) | nmrglue's test data, `nmrglue/fileio/tests/bruker_test_data/1` | `acqus` and pdata only, no FID; DSPFVS 12 | DSP-table delay 71.625; spectrum-only output (rule S-12) |
| 3.6.2 | 1D NOESY | FID with pdata | |
| 3.6.2, processed in 4.0.6 | 1D NOESY of serum | FID with pdata | Both versions recorded |
| 3.6.5 | 1H-13C HMBC | `ser` only, fractional GRPDLY | |
| 4.1.4 | 1H-13C HSQC | float64 `ser` only, TD 1024 | Doubles decode; row padding not exercised |
| 4.5.0 | 13C 1D on a NEO 400 | float64 FID, int32 pdata, `lists/pp` | All files classified |

## Status of the gaps found on 2026-11-19

| Gap | Status in 0.1.0b1 |
|---|---|
| 4.x folders have no `pulseprogram` | Fixed: fallback to `lists/pp/<PULPROG>`, then `pulseprogram.precomp` |
| Processing version not recorded | Fixed: `processing[].software` read from each `procs` title |
| A folder without a FID crashed the writer (`KeyError: 'file'`) | Fixed: spectrum-only documents (NMR2D:0000102, rule S-12) |
| New 4.x files and `nuslist` were unclassified | Fixed in `vocab.py` |
| DTYPA = 1 had an unverified label | Dropped. Only 0 = int and 2 = double appear in Bruker's manuals. |
| NC not applied to int32 FIDs | Fixed |
| No group delay for DSPFVS < 20 | Fixed: `DSP_GROUP_DELAY` table |

## Open items

1. **No TopSpin 5.x dataset.** This is the main gap. Ask a facility that runs 5.0 or 5.1 for one 1D and one 2D folder with pdata and audit trails.
2. **Release letters and manuals for 4.3.0 to 5.1.0.**
   - They are available from Bruker's TopSpin archive with a MyBruker login.
   - Read their data-format and parameter sections, and check the reader against them.
3. **`DTYPP = 2` never observed.** It is handled in code but untested on real data.
4. **Double-precision row padding is not exercised by a local folder.** The 4.1.4 HSQC has TD 1024. The NP-MRD corpus has about 13 % `DTYPA = 2` data; confirm it includes a TD that is not a multiple of 128.
5. **Unverified enumeration labels.** AQ_mod, FnMODE, FnTYPE and DIGMOD still have `label_verified = False`. The public 4.2.0 Acquisition and Processing References (Sources below) can verify them.

## Sources

**Manuals (public copies):**
- Acquisition Reference, version 003, 2017: <https://imserc.northwestern.edu/downloads/nmr-acquisition-reference.pdf>
- Processing Reference, version 007, 2020: <https://nmr.chem.ucsb.edu/docs/Bruker_NMR_Manuals/processing-reference_v007.pdf>
- Manual set for TopSpin 4.2.0 (Processing Reference 006, Acquisition Reference 018): <https://nmrcore.chem.kuleuven.be/media/files/guides/bruker_manuals_4.2.0/processing-reference.pdf> and `…/acquisition-reference.pdf`
- Release letters for 3.5.6, 3.6.0 and 4.0.5: <https://newreef.csb.vanderbilt.edu/nmr/software/downloads/ReleaseLetters/> (often times out)

**Release dates and deployment:**
- Bruker TopSpin product page (5.0.0 and 5.1.0): <https://www.bruker.com/en/products-and-solutions/mr/nmr-software/topspin.html>
- TopSpin 5 announcement: <https://x.com/bruker/status/2026915220271083690>
- TopSpin 3.7 announcement: <https://x.com/nmr900/status/1757491783787827464>
- 4.4.0 released: <https://nmr-kb.science.uu.nl/t/topspin-4-4-0-released/17>
- 4.4.1 at UChicago: <https://chemnmrlab.uchicago.edu/2025/03/05/upgrade-to-ts441>
- AMMRL threads:
  - 4.3.0 upgrade: <https://www.ammrl.org/archives/October-2023/0061.html>
  - 4.3.0 / 4.4.0 on Mac: <https://ammrl.org/archives/February-2024/0014.html>
  - 4.5.0 on CentOS 7: <https://ammrl.org/archives/May-2025/0066.html>
  - 4.5.0 on Alma 9: <https://ammrl.org/archives/August-2025/0069.html>

**Other readers:**
- nmrglue Bruker reader and its commit history, for DTYPA padding, encoding, NUS, stopped acquisitions and magnitude dimensions: <https://github.com/jjhelmus/nmrglue/blob/master/nmrglue/fileio/bruker.py>

## Keeping this current

When a new TopSpin release appears, or a sample from an uncovered version arrives:

1. Add a row to the release timeline.
2. Run `nmrml2d convert <folder> --json out.json` on the sample. Check:
   - `files[].role` contains no `unclassified` entries;
   - `acquisition.software` and `processing[].software` are both filled;
   - `digital_filter.group_delay_source` names where the delay came from;
   - the integrity checks pass.
3. Update the generation section and the open items.
