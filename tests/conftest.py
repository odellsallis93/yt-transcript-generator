import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class FakeResponse:
    def __init__(self, body: str = "", status_code: int = 200):
        self.text = body
        self.status_code = status_code

    def json(self):
        return json.loads(self.text)


class FakeSession:
    """Stands in for requests.Session; serves queued responses and records requests."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.requests = []
        self.kwargs = []
        self.cookies = _FakeCookieJar()

    def _next(self):
        assert self._responses, "FakeSession ran out of queued responses"
        return self._responses.pop(0)

    def get(self, url, **kwargs):
        self.requests.append(("GET", url, None))
        self.kwargs.append(kwargs)
        return self._next()

    def post(self, url, json=None, **kwargs):
        self.requests.append(("POST", url, json))
        self.kwargs.append(kwargs)
        return self._next()


class _FakeCookieJar:
    def __init__(self):
        self.set_calls = []

    def set(self, name, value, **kwargs):
        self.set_calls.append((name, value, kwargs))


@pytest.fixture
def fixtures():
    return load_fixture
