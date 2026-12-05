import os
import socket
from pathlib import Path
from typing import Any, NoReturn

import pytest
from dotenv import load_dotenv

from coinmarketcap import Market

REPO_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(REPO_ROOT / ".env")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--offline",
        action="store_true",
        help="Skip live tests and block network access",
    )


def _network_disabled(*args: Any, **kwargs: Any) -> NoReturn:
    raise AssertionError("Network access is disabled by --offline")


@pytest.fixture(autouse=True)
def offline_network_guard(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if request.config.getoption("--offline"):
        monkeypatch.setattr(socket.socket, "connect", _network_disabled)
        monkeypatch.setattr(socket.socket, "connect_ex", _network_disabled)
        monkeypatch.setattr(socket, "getaddrinfo", _network_disabled)


@pytest.fixture
def market_instance(request: pytest.FixtureRequest) -> Market:
    """Shared Market instance for live-API tests.

    Reads COIN_MARKET_CAP_API_KEY from the repo-root .env file (see
    example.env). Skips the test if the key isn't set so the suite
    works in CI without credentials.
    """
    if request.config.getoption("--offline"):
        pytest.skip("Live API tests disabled by --offline")
    api_key = os.environ.get("COIN_MARKET_CAP_API_KEY")
    if not api_key:
        pytest.skip("COIN_MARKET_CAP_API_KEY not set in .env")
    return Market(api_key=api_key, debug_mode=True)
