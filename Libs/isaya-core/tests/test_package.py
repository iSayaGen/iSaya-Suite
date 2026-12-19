"""The package imports, and states its API as (major, minor)."""
import isaya_core


def test_api_is_major_minor():
    assert isaya_core.API == (1, 10)
    assert all(isinstance(n, int) for n in isaya_core.API)
