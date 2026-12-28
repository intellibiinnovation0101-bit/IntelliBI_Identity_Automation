import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world import *  # noqa: E402,F401,F403  (PEOPLE, SECRETS, PW, Clock, fast_hash, HERE, make_hr_db)
from world import build  # noqa: E402


@pytest.fixture
def env(tmp_path):
    return build(tmp_path)
