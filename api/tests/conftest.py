"""
Pytest configuration for API tests.

Fails fast with clear instructions if TestClient is incompatible (e.g. system
Python with httpx 0.27+ and older Starlette). Run tests with the project venv.
"""
from __future__ import annotations

import pytest


def pytest_configure(config: pytest.Config) -> None:
    try:
        from fastapi import FastAPI
        from starlette.testclient import TestClient
        TestClient(FastAPI())
    except TypeError as e:
        if "unexpected keyword argument 'app'" in str(e):
            pytest.exit(
                "TestClient is incompatible with this environment (likely system Python + httpx 0.27+). "
                "Run tests with the project venv:\n"
                "  ./venv/bin/python -m pytest api/tests\n"
                "or: source venv/bin/activate && pytest api/tests",
                returncode=2,
            )
            raise  # unreachable, for type checkers
