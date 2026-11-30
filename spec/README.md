# nmrML 2D extension: specification files

| File | What it is |
|---|---|
| [`nmrML-2D-specification.md`](nmrML-2D-specification.md) | The specification (normative text) |
| [`schema/nmrML-2D.xsd`](schema/nmrML-2D.xsd) | XML Schema, version 1.1.0-draft.1: nmrML 1.0.rc1 plus additive changes X1–X9 |
| [`ontology/nmr2d.ttl`](ontology/nmr2d.ttl) | NMR2D vocabulary and structural model, OWL 2 in Turtle (source) |
| [`ontology/nmr2d.owl`](ontology/nmr2d.owl) | The same in RDF/XML, for Protégé and OBO tools (generated) |
| [`ontology/nmr2d-shapes.ttl`](ontology/nmr2d-shapes.ttl) | SHACL shapes for RDF metadata of a data set |
| [`ontology/nmr2d-cv-mapping.xml`](ontology/nmr2d-cv-mapping.xml) | CV mapping rules in the PSI CvMapping format |
| [`json-schema/nmrml2d-bruker-intermediate.schema.json`](json-schema/nmrml2d-bruker-intermediate.schema.json) | JSON Schema of the lossless intermediate |
| [`examples/`](examples/) | Abridged nmrML documents (1D NOESY, HSQC, TOCSY with projection, J-resolved), intermediate excerpts and JSON-LD. Binary data elided; for reading only. |
| [`survey/npmrd-survey.md`](survey/npmrd-survey.md) | Statistics of the released NP-MRD deposits and the conversion of the test corpus |
| [`upstream/`](upstream/) | Official nmrML files the extension builds on (unchanged) |
| [`LICENSE`](LICENSE) | CC BY 4.0 for the specification text, vocabulary, shapes, mapping rules, survey and examples |
| [`tools/`](tools/) | `build_schema.py` (schema from upstream), `build_ontology.py` (OWL export), `make_examples.py` (examples) |

Rebuild the generated files after editing their sources:

```bash
python spec/tools/build_schema.py
python spec/tools/build_ontology.py
```

The test suite fails if a generated file is out of date.
