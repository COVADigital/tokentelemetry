import os
import tempfile

import pytest

_VARS = ("TOKENTELEMETRY_DATA_DIR", "TOKENTELEMETRY_HOME")

# Before any module reads it: a test that sets no folder of its own must not write to the real one.
_DATA = tempfile.TemporaryDirectory(prefix="tt-tests-", ignore_cleanup_errors=True)
os.environ["TOKENTELEMETRY_HOME"] = _DATA.name


# A scan in a test must not start reading the real LM Studio and Ollama logs in the background.
import local_usage  # noqa: E402

local_usage.refresh = lambda: None


@pytest.fixture(autouse=True)
def _isolate_tt_data_dir():
    saved = {v: os.environ.get(v) for v in _VARS}
    yield
    for v, val in saved.items():
        if val is None:
            os.environ.pop(v, None)
        else:
            os.environ[v] = val
