import hashlib

from nmrml2d.bruker import jcampdx, textformats

PARAMS = """##TITLE= Parameter file, TopSpin 3.5 pl 6
##JCAMPDX= 5.0
##NPOINTS= 14\t$$ modification sequence number
##OWNER= someone
$$ 2025-11-18 23:15:07.575 +0000  someone@host
$$ /data/exp/acqus
$$ process /opt/topspin/prog/mod/go4
##$AMP= (0..3)
100 100
100 100
##$AUNM= <au_zg>
##$BF1= 700.17
##$CPDPRG= (0..2)
<> <bi_p5m4sp_4sp.2> <>
##$NS= 32
##$REVERSE= no
##$EMPTY= <>
##END=
"""


def test_parameter_file_typed_values():
    p = jcampdx.parse_parameter_file(PARAMS)
    v = {k: e['value'] for k, e in p['parameters'].items()}
    assert v['AMP'] == [100, 100, 100, 100]
    assert p['parameters']['AMP']['index_range'] == [0, 3]
    assert v['AUNM'] == 'au_zg' and p['parameters']['AUNM']['type'] == 'string'
    assert v['BF1'] == 700.17 and isinstance(v['BF1'], float)
    assert v['NS'] == 32 and isinstance(v['NS'], int)
    assert v['CPDPRG'] == ['', 'bi_p5m4sp_4sp.2', '']
    assert v['REVERSE'] == 'no' and p['parameters']['REVERSE']['type'] == 'word'
    assert v['EMPTY'] == ''
    assert p['header']['NPOINTS']['value'] == 14
    assert p['header']['NPOINTS']['comment'] == 'modification sequence number'
    assert p['provenance'] == {'written': '2025-11-18 23:15:07.575 +0000', 'user_host': 'someone@host',
                               'original_path': '/data/exp/acqus', 'process': '/opt/topspin/prog/mod/go4'}
    assert not p['warnings']


def test_array_count_mismatch_is_reported():
    p = jcampdx.parse_parameter_file('##$X= (0..3)\n1 2 3\n##END=\n')
    assert p['parameters']['X']['count_mismatch'] == {'expected': 4, 'found': 3}
    assert p['warnings']


def test_shape_file_without_equals_on_end():
    text = ('##TITLE= test\n##$SHAPE_PARAMETERS= Type: SmoothedChirp ; Total Sweep-Width [Hz] 80000.0\n'
            '##NPOINTS= 3\n##XYDATA= (X++(Y..Y))\n0.0\n0.5\n1.0\n##END\n')
    s = jcampdx.parse_shape_file(text)
    assert s['table']['y'] == [0.0, 0.5, 1.0]
    assert s['shape_parameters']['Type'] == 'SmoothedChirp'
    assert not s['warnings']


def _audit(body):
    head = b'##TITLE= Audit trail\n##AUDIT TRAIL=  $$ (NUMBER, WHEN, WHO, WHERE, PROCESS, VERSION, WHAT)\n' + body
    return head + b'##END=\n\n$$ hash MD5\n$$ ' + ' '.join(f'{b:02X}' for b in hashlib.md5(head).digest()).encode() + b'\n'


def test_audit_trail_entries_hashes_and_session_markers():
    body = (b'(   1,<2024-03-03 21:35:20 +0000>,<u>,<h>,<go4>,<TopSpin 3.5.6>,\n      <created by zg\n'
            b'       data hash MD5: 2K * 768\n       98 52 4B DB 27 CE 06 B1 19 CD 09 75 22 0C 5C 7A>)\n'
            b'$$ E:/other/computer/auditp.txt\n'
            b'(   2,<2025-12-08 20:52:56 +0000>,<u2>,<h2>,<proc2d>,<TopSpin 4.0.9>,\n      <pk2 fgphup F2: PHC0 = 168.2\n'
            b'       data hash MD5: 1K * 1K\n       A0 C8 BB E6 73 2B D7 4A 83 82 DF B2 65 69 57 FD>)\n')
    a = jcampdx.parse_audit_trail(_audit(body))
    assert [e['number'] for e in a['entries']] == [1, 2]
    assert a['entries'][1]['data_hashes'] == [{'dimensions': '1K * 1K', 'md5': 'a0c8bbe6732bd74a8382dfb2656957fd'}]
    assert a['session_markers'] == [{'after_entry': 1, 'text': 'E:/other/computer/auditp.txt'}]
    assert a['self_hash']['match'] is True
    assert not a['warnings']


def test_pulse_program_definitions():
    pp = textformats.parse_pulse_program(
        ';hsqcetgpsisp.2\n;avance-version (12/01/11)\n;HSQC\n;$CLASS=HighRes\n;$DIM=2D\n'
        '#include <Avance.incl>\n"d4=1s/(cnst2*4)"\n1 ze\n go=2 ph31 cpd2:f2\n'
        ';p1 : f1 channel -  90 degree high power pulse\n;p3 : f2 channel -  90 degree high power pulse\n'
        ';d9 : TOCSY mixing time\n;nd0: 2\n')
    assert pp['name'] == 'hsqcetgpsisp.2'
    assert pp['directives'] == {'CLASS': 'HighRes', 'DIM': '2D'}
    assert pp['includes'] == ['Avance.incl']
    assert pp['definitions']['p3'].startswith('f2 channel')
    assert pp['definitions']['nd0'] == '2'
