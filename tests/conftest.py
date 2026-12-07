import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fakes import DictCache  # noqa: E402


@pytest.fixture
def cache():
    return DictCache()
