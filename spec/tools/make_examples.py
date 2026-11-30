"""Write the abridged examples in spec/examples from converted datasets.

    nmrml2d batch ../CSF_2D -o out --dictionary ../CSF_2D/nmr_types.csv --keep-json --rdf
    python spec/tools/make_examples.py out

Binary payloads are replaced by a note giving their length; the long vendor-parameter
and source-file lists are shortened. Operator, host and location fields are left out of
the dataset excerpts, and so are titles, free-text audit comments and absolute paths. The abridged files are for reading, not for validation.
"""
import json
import os
import re
import sys
from xml.sax.saxutils import escape

from nmrml2d.nmrml.writer import _without_paths

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(HERE, '..', 'examples')
PICK = {'24001220': '1D NOESY (Glucose), nmrML 1.0.rc1', '24001225': '1H-13C HSQC (Glucose), nmrML 2D',
        '24001224': '1H-1H TOCSY with F2 projection (Glucose), nmrML 2D', 'HJ_rep': '1H-1H J-resolved (CSF), nmrML 2D'}
PRIVATE = {'operator', 'location', 'user_host', 'original_path', 'sample_position'}


def abridge_xml(text):
    text = re.sub(r'>([A-Za-z0-9+/=]{200,})<', lambda m: f'>[{len(m.group(1))} base64 characters elided]<', text)

    def cut(tag, keep):
        def repl(m):
            items = re.findall(rf'<{tag}\b.*?(?:/>|</{tag}>)', m.group(2), flags=re.S)
            shown = ''.join(f'\n      {x.strip()}' for x in items[:keep])
            more = f'\n      <!-- ... {len(items) - keep} more {tag} elements ... -->' if len(items) > keep else ''
            return m.group(1) + shown + more + '\n    ' + m.group(3)
        return repl
    text = re.sub(r'(<referenceableParamGroup id="[^"]+">)(.*?)(</referenceableParamGroup>)', cut('userParam', 6), text, flags=re.S)
    text = re.sub(r'(<sourceFileList>)(.*?)(</sourceFileList>)', cut('sourceFile', 4), text, flags=re.S)
    text = re.sub(r'(<pulseSequence>)(.*?)(</pulseSequence>)', cut('(?:cvParam|userParam)', 8), text, flags=re.S)
    return text.replace('<?xml version="1.0" encoding="UTF-8"?>',
                        '<?xml version="1.0" encoding="UTF-8"?>\n<!-- ABRIDGED EXAMPLE: binary data and long lists elided; not schema-valid as shown. -->', 1)


def scrub(o):
    if isinstance(o, dict):
        comment = str(o.get('action') or '').startswith('user comment')  # free text, e.g. an instrument user ID
        return {k: scrub(v) for k, v in o.items() if k not in PRIVATE and not (comment and k == 'details')}
    if isinstance(o, list):
        return [scrub(v) for v in o]
    if isinstance(o, str):
        return _without_paths(o)  # data directories name users and accounts
    return o


def main(src):
    os.makedirs(EXAMPLES, exist_ok=True)
    for name, title in PICK.items():
        nmrml = next(os.path.join(src, name + ext) for ext in ('.2D.nmrML', '.nmrML')
                     if os.path.exists(os.path.join(src, name + ext)))
        with open(nmrml, encoding='utf-8') as f:
            xml = abridge_xml(f.read())
        with open(os.path.join(src, name + '.json'), encoding='utf-8') as f:
            doc = json.load(f)
        excerpt = json.loads(json.dumps({k: doc[k] for k in ('schema', 'schema_version', 'source', 'context', 'dataset', 'integrity')}))
        excerpt['files'] = [{k: v for k, v in e.items() if k in ('path', 'size', 'sha256', 'role', 'format', 'binary')}
                            for e in doc['files']]
        # titles are free text and can name people; the example shows the dataset's label instead
        titles = {str(pr.get('title')) for pr in doc['dataset'].get('processing') or [] if pr.get('title')}
        for t in titles:
            xml = xml.replace(f'name="{escape(t, {chr(34): "&quot;"})}"', f'name="[title removed: {name}]"')
        with open(os.path.join(EXAMPLES, f'{name}.abridged.nmrML.xml'), 'w', encoding='utf-8') as f:
            f.write(xml)
        for pr in excerpt['dataset'].get('processing') or []:
            if pr.get('title'):
                pr['title'] = f'[title removed: {name}]'
        excerpt['_note'] = ('Excerpt: file contents and parsed file details omitted, operator/host fields, titles, '
                            'free-text audit comments and absolute paths removed. '
                            'The full intermediate stores every file byte-exactly.')
        with open(os.path.join(EXAMPLES, f'{name}.intermediate-excerpt.json'), 'w', encoding='utf-8') as f:
            json.dump(scrub(excerpt), f, indent=1)
        jl = os.path.join(src, name + '.jsonld')
        if os.path.exists(jl):
            with open(jl, encoding='utf-8') as f, open(os.path.join(EXAMPLES, f'{name}.jsonld'), 'w', encoding='utf-8') as g:
                g.write(f.read())
        print(f'{name}: {title}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'out')
