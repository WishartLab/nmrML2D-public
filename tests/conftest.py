"""Shared fixtures.

Tests marked `data` need the CSF_2D example datasets: set NMRML2D_TEST_DATA to the folder
holding the Bruker experiment folders (default: ../CSF_2D next to this repository). They
are skipped when the folder is missing.
"""
import os

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.abspath(os.environ.get('NMRML2D_TEST_DATA', os.path.join(os.path.dirname(REPO), 'CSF_2D')))
# NP-MRD deposits (released data) used by the Agilent/Varian and JCAMP-DX tests; kept outside the repository
# because their headers name people and hosts
NPMRD_DATA = os.path.abspath(os.environ.get('NMRML2D_NPMRD_DATA', os.path.join(os.path.dirname(REPO), 'npmrd-corpus', 'dev', 'data')))
SPEC = os.path.join(REPO, 'spec')
EXPERIMENTS_1D = ['1H_rep', '24001220', '24001610']
EXPERIMENTS_2D = ['24001223', '24001224', '24001225', '24001613', '24001614', '24001615', 'HC_rep', 'HH_rep', 'HJ_rep']


def _need_data():
    if not os.path.isdir(DATA):
        pytest.skip(f'example datasets not found at {DATA} (set NMRML2D_TEST_DATA)')


def pytest_runtest_setup(item):
    # every test marked `data` is skipped without the datasets, not only those using the fixtures below
    if item.get_closest_marker('data'):
        _need_data()


@pytest.fixture(scope='session')
def dictionary():
    _need_data()
    from nmrml2d.bruker import load_dictionary
    path = os.path.join(DATA, 'nmr_types.csv')
    return load_dictionary(path) if os.path.exists(path) else {}


@pytest.fixture(scope='session')
def parsed(dictionary):
    """Parsed intermediates (inline binaries), cached per session: parsed(name) -> dict."""
    from nmrml2d.bruker import parse_dataset
    cache = {}

    def get(name):
        if name not in cache:
            cache[name] = parse_dataset(os.path.join(DATA, name), context=dictionary.get(name))
        return cache[name]
    return get


@pytest.fixture(scope='session')
def nmrml_text(parsed):
    from nmrml2d.nmrml import write_nmrml
    cache = {}

    def get(name):
        if name not in cache:
            cache[name] = write_nmrml(parsed(name))
        return cache[name]
    return get
