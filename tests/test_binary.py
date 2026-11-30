import numpy as np
import pytest

from nmrml2d.bruker import binary
from nmrml2d.bruker.vocab import enum_label


def test_submatrix_round_trip_and_agreement_with_nmrglue():
    rng = np.random.default_rng(1)
    natural = rng.integers(-2 ** 20, 2 ** 20, size=(64, 96)).astype('<i4')
    stored = binary.tile(natural, (16, 32)).astype('<i4')
    desc, findings = binary.processed_descriptor(stored.nbytes, 0, 0, 0, [64, 96], [16, 32])
    assert desc['tiled'] and all(f['ok'] for f in findings)
    assert np.array_equal(binary.decode_processed(stored.tobytes(), desc), natural)
    ng = pytest.importorskip('nmrglue')
    assert np.array_equal(ng.fileio.bruker.reorder_submatrix(stored.copy(), natural.shape, (16, 32)), natural)


def test_intensity_scaling_is_exact():
    stored = np.array([1, -3, 2 ** 30], dtype='<i4')
    desc, _ = binary.processed_descriptor(stored.nbytes, 0, 0, -9, [3])
    assert binary.decode_processed(stored.tobytes(), desc).tolist() == [2 ** -9, -3 * 2 ** -9, 2 ** 21]


def test_ser_rows_are_padded_to_1024_bytes():
    td, rows = 100, 3                       # 100 int32 = 400 bytes -> padded to 1024 per row
    data = np.zeros((rows, 256), dtype='<i4')
    data[:, :td] = np.arange(td)
    desc, findings = binary.raw_descriptor(data.nbytes, 0, 0, td, [rows])
    assert desc['row_bytes_stored'] == 1024 and desc['row_padding_bytes'] == 624
    assert all(f['ok'] for f in findings)
    fid = binary.decode_raw(data.tobytes(), desc)
    assert fid.shape == (3, 50) and fid[0, 1] == 2 + 3j


def test_enum_labels_follow_the_topspin_lists():
    assert enum_label('WDW', 4) == {'code': 4, 'label': 'qsine', 'label_verified': True}
    assert enum_label('MC2', 5)['label'] == 'echo-antiecho'
    assert enum_label('FT_mod', 7)['label_verified'] is False          # list/table order differs in the manual
    assert enum_label('FnMODE', 6) == {'code': 6, 'label': 'Echo-Antiecho', 'label_verified': False}
