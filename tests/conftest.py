from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "examples" / "data"


@pytest.fixture
def copy_a():
    return DATA / "EXAMPLE_synthetic_corpus_copyA.csv"


@pytest.fixture
def copy_b():
    return DATA / "EXAMPLE_synthetic_corpus_copyB.csv"


@pytest.fixture
def sample_config():
    return ROOT / "examples" / "config.sample.toml"
