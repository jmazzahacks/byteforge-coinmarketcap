from copy import deepcopy
from dataclasses import asdict
import json
from typing import Any, Dict
from unittest.mock import Mock

import pytest

from coinmarketcap import (
    CryptocurrencyInfoBatchError,
    Market,
    MalformedResponseError,
    ServerException,
)
from coinmarketcap.types.cryptocurrency_info_factory import CryptocurrencyInfoFactory
from coinmarketcap.v2.cryptocurrency.info import _cryptocurrency_info

ETHEREUM_USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
ZKSYNC_USDC = "0x1d17CBcF0D6D143135aE902365D2E5e2A16538D4"


@pytest.fixture
def usdc_payload():
    # Reduced CMC response from 2026-09-15: zkSync precedes Ethereum.
    return {
        "id": 3408,
        "name": "USDC",
        "symbol": "USDC",
        "slug": "usd-coin",
        "platform": {
            "id": "24091",
            "name": "ZKsync",
            "symbol": "ZK",
            "slug": "zksync",
            "token_address": ZKSYNC_USDC,
        },
        "contract_address": [
            {
                "contract_address": ZKSYNC_USDC,
                "platform": {
                    "name": "zkSync Era",
                    "coin": {
                        "id": "24091",
                        "name": "ZKsync",
                        "symbol": "ZK",
                        "slug": "zksync",
                    },
                },
            },
            {
                "contract_address": ETHEREUM_USDC,
                "platform": {
                    "name": "Ethereum",
                    "coin": {
                        "id": "1027",
                        "name": "Ethereum",
                        "symbol": "ETH",
                        "slug": "ethereum",
                    },
                },
            },
        ],
    }


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("has_platform", [False, True])
def test_contracts_are_independent_of_platform_and_order(
    usdc_payload, reverse, has_platform
):
    if reverse:
        usdc_payload["contract_address"].reverse()
    if not has_platform:
        usdc_payload["platform"] = None
    original = deepcopy(usdc_payload)

    info = CryptocurrencyInfoFactory.from_dict(usdc_payload)

    assert usdc_payload == original
    assert len(info.contract_addresses) == 2
    assert [entry.id for entry in info.contract_addresses] == (
        [1027, 24091] if reverse else [24091, 1027]
    )
    ethereum = next(entry for entry in info.contract_addresses if entry.id == 1027)
    assert asdict(ethereum) == {
        "id": 1027,
        "name": "Ethereum",
        "symbol": "ETH",
        "slug": "ethereum",
        "token_address": ETHEREUM_USDC,
    }
    zksync = next(entry for entry in info.contract_addresses if entry.id == 24091)
    assert zksync.name == "ZKsync"  # coin.name, not the display name "zkSync Era"
    assert zksync.token_address == ZKSYNC_USDC  # Preserve address case.
    if has_platform:
        assert asdict(info.platform) == {**original["platform"], "id": 24091}
        assert info.platform is not zksync
    else:
        assert info.platform is None


@pytest.mark.parametrize("array_state", ["missing", "null", "empty"])
@pytest.mark.parametrize("has_platform", [False, True])
def test_unavailable_contracts_are_empty(usdc_payload, array_state, has_platform):
    if array_state == "missing":
        del usdc_payload["contract_address"]
    else:
        usdc_payload["contract_address"] = None if array_state == "null" else []
    if not has_platform:
        usdc_payload["platform"] = None

    info = CryptocurrencyInfoFactory.from_dict(usdc_payload)

    assert info.contract_addresses == []
    if has_platform:
        assert info.platform.token_address == ZKSYNC_USDC
    else:
        assert info.platform is None


@pytest.mark.parametrize("query", [{"ids": [3408]}, {"slugs": ["usd-coin"]}])
def test_info_endpoint_returns_contracts(usdc_payload, query):
    market = Mock()
    market._request.return_value = {"data": {"3408": usdc_payload}}

    result = _cryptocurrency_info(market, **query)

    assert set(result) == {3408}
    ethereum = next(
        entry for entry in result[3408].contract_addresses if entry.id == 1027
    )
    assert ethereum.token_address == ETHEREUM_USDC


# Synthetic regressions for 018cf38b; these do not represent captured live data.
@pytest.mark.parametrize("address_state", ["missing", None, "", "  "])
@pytest.mark.parametrize("has_contracts", [False, True])
def test_unavailable_primary_address_preserves_contracts(
    usdc_payload: Dict[str, Any], address_state: Any, has_contracts: bool
) -> None:
    if address_state == "missing":
        del usdc_payload["platform"]["token_address"]
    else:
        usdc_payload["platform"]["token_address"] = address_state
    if not has_contracts:
        usdc_payload["contract_address"] = []
    original = deepcopy(usdc_payload)

    info = CryptocurrencyInfoFactory.from_dict(usdc_payload)

    assert info.platform is None
    assert [contract.token_address for contract in info.contract_addresses] == (
        [ZKSYNC_USDC, ETHEREUM_USDC] if has_contracts else []
    )
    assert usdc_payload == original


@pytest.mark.parametrize("contracts", [False, 0, "", {}, "bad", [None], [{}]])
def test_invalid_contract_lists_are_never_empty_successes(
    usdc_payload: Dict[str, Any], contracts: Any
) -> None:
    usdc_payload["contract_address"] = contracts
    with pytest.raises((KeyError, ValueError)):
        CryptocurrencyInfoFactory.from_dict(usdc_payload)


@pytest.mark.parametrize("address", [None, "", " ", 1, False, [], {}])
def test_invalid_contract_address_fails_record(
    usdc_payload: Dict[str, Any], address: Any
) -> None:
    usdc_payload["contract_address"][1]["contract_address"] = address
    with pytest.raises(ValueError, match="Contract address"):
        CryptocurrencyInfoFactory.from_dict(usdc_payload)


@pytest.mark.parametrize("coin", [None, [], {}, {"id": "bad"}])
def test_invalid_contract_identity_fails_record(
    usdc_payload: Dict[str, Any], coin: Any
) -> None:
    usdc_payload["contract_address"][1]["platform"]["coin"] = coin
    with pytest.raises((KeyError, ValueError)):
        CryptocurrencyInfoFactory.from_dict(usdc_payload)


@pytest.mark.parametrize("address", [False, 0, [], {}])
def test_invalid_primary_address_is_not_treated_as_unavailable(
    usdc_payload: Dict[str, Any], address: Any
) -> None:
    usdc_payload["platform"]["token_address"] = address
    with pytest.raises(ValueError, match="Contract address"):
        CryptocurrencyInfoFactory.from_dict(usdc_payload)


@pytest.fixture
def offline_market() -> Market:
    market = Market(api_key="offline-test-key")
    market._request = Mock()
    return market


@pytest.mark.parametrize("query", [{"ids": [3408]}, {"slugs": ["usd-coin"]}])
def test_public_client_accepts_missing_primary_address(
    offline_market: Market, usdc_payload: Dict[str, Any], query: Dict[str, Any]
) -> None:
    del usdc_payload["platform"]["token_address"]
    offline_market._request.return_value = {"data": {"3408": usdc_payload}}

    result = offline_market.cryptocurrency_info(
        **query, aux=["platform", "contract_address"]
    )

    assert isinstance(result, dict)
    assert result[3408].platform is None
    assert len(result[3408].contract_addresses) == 2
    selector = {"id": "3408"} if "ids" in query else {"slug": "usd-coin"}
    offline_market._request.assert_called_once_with(
        "v2/cryptocurrency/info",
        params={**selector, "aux": "platform,contract_address"},
        no_cache=True,
    )


@pytest.mark.parametrize(
    "query", [{"ids": [1, 2, 3408]}, {"slugs": ["one", "two", "usd-coin"]}]
)
def test_partial_batch_retains_records_before_and_after_failure(
    offline_market: Market, usdc_payload: Dict[str, Any], query: Dict[str, Any]
) -> None:
    first = {"id": 1, "name": "One", "symbol": "ONE", "slug": "one"}
    bad = deepcopy(usdc_payload)
    bad["id"] = 2
    # One invalid deployment must not silently erase another valid deployment.
    del bad["contract_address"][1]["contract_address"]
    offline_market._request.return_value = {
        "data": {"1": first, "2": bad, "3408": usdc_payload}
    }

    with pytest.raises(CryptocurrencyInfoBatchError) as caught:
        offline_market.cryptocurrency_info(**query)

    error = caught.value
    assert isinstance(error, MalformedResponseError)
    assert error.endpoint == "v2/cryptocurrency/info"
    assert set(error.result.records) == {1, 3408}
    assert (
        error.result.records[3408].contract_addresses[1].token_address == ETHEREUM_USDC
    )
    assert len(error.result.errors) == 1
    failure = error.result.errors[0]
    assert failure.cmc_id == 2
    assert failure.response_key == "2"
    assert "contract_address" in failure.reason
    offline_market._request.assert_called_once()


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {},
        {"id": 1},
        {"id": 2, "name": "Wrong", "symbol": "X", "slug": "wrong"},
    ],
)
def test_all_invalid_records_raise_with_failed_id(
    offline_market: Market, bad: Any
) -> None:
    offline_market._request.return_value = {"data": {"1": bad}}
    with pytest.raises(CryptocurrencyInfoBatchError) as caught:
        offline_market.cryptocurrency_info(ids=[1])
    assert caught.value.result.records == {}
    assert caught.value.result.errors[0].cmc_id == 1
    assert caught.value.result.errors[0].reason


@pytest.mark.parametrize("key", ["bad", "0", "1.5"])
def test_invalid_response_keys_remain_identifiable(
    offline_market: Market, usdc_payload: Dict[str, Any], key: str
) -> None:
    offline_market._request.return_value = {
        "data": {key: usdc_payload, "3408": usdc_payload}
    }
    with pytest.raises(CryptocurrencyInfoBatchError) as caught:
        offline_market.cryptocurrency_info(ids=[3408])
    assert set(caught.value.result.records) == {3408}
    assert caught.value.result.errors[0].cmc_id is None
    assert caught.value.result.errors[0].response_key == key


@pytest.mark.parametrize(
    "payload", [None, [], {}, {"data": None}, {"data": []}, {"data": False}]
)
def test_invalid_metadata_maps_are_not_empty_successes(
    offline_market: Market, payload: Any
) -> None:
    offline_market._request.return_value = payload
    with pytest.raises(MalformedResponseError, match="Expected a cryptocurrency map"):
        offline_market.cryptocurrency_info(ids=[1])


def test_http_errors_propagate_without_retry(offline_market: Market) -> None:
    failure = ServerException(500, "Upstream error")
    offline_market._request.side_effect = failure
    with pytest.raises(ServerException) as caught:
        offline_market.cryptocurrency_info(ids=[1])
    assert caught.value is failure
    offline_market._request.assert_called_once()


def test_empty_response_map_retains_existing_contract(offline_market: Market) -> None:
    offline_market._request.return_value = {"data": {}}
    assert offline_market.cryptocurrency_info(ids=[1]) == {}


@pytest.mark.parametrize("payload", [None, False, 0, 1.5, "data", [], ["data"]])
def test_non_object_json_raises_sdk_error_through_http_client(payload: Any) -> None:
    market = Market(api_key="offline-test-key")
    market._session = Mock()
    response = market._session.get.return_value
    response.status_code = 200
    response.text = json.dumps(payload)
    response.json.return_value = payload

    with pytest.raises(
        MalformedResponseError, match="Expected a JSON object"
    ) as caught:
        market.cryptocurrency_info(ids=[1])

    assert caught.value.endpoint == "v2/cryptocurrency/info"
    assert caught.value.raw_body == response.text
    market._session.get.assert_called_once()


@pytest.mark.parametrize("invalid_entry", [None, "first", "second", "both"])
@pytest.mark.parametrize("reverse_keys", [False, True])
def test_duplicate_cmc_ids_never_overwrite_or_enter_partial_results(
    usdc_payload: Dict[str, Any], invalid_entry: Any, reverse_keys: bool
) -> None:
    first = {"id": 1, "name": "One", "symbol": "ONE", "slug": "one"}
    second = {**first, "name": "Conflicting"}
    if invalid_entry in ("first", "both"):
        del first["name"]
    if invalid_entry in ("second", "both"):
        del second["name"]
    keys = ["01", "1"] if reverse_keys else ["1", "01"]
    market = Market(api_key="offline-test-key")
    market._session = Mock()
    response = market._session.get.return_value
    response.status_code = 200
    response.json.return_value = {
        "data": {keys[0]: first, "3408": usdc_payload, keys[1]: second}
    }

    with pytest.raises(CryptocurrencyInfoBatchError) as caught:
        market.cryptocurrency_info(ids=[1, 3408])

    result = caught.value.result
    assert set(result.records) == {3408}
    assert result.records[3408].contract_addresses[1].token_address == ETHEREUM_USDC
    assert {failure.response_key for failure in result.errors} == {"1", "01"}
    assert len(result.errors) == 2
    assert all(failure.cmc_id == 1 for failure in result.errors)
    assert all(failure.reason for failure in result.errors)
    market._session.get.assert_called_once()


def test_repeated_aliases_cannot_restore_an_ambiguous_record(
    offline_market: Market,
) -> None:
    record = {"id": 1, "name": "One", "symbol": "ONE", "slug": "one"}
    offline_market._request.return_value = {
        "data": {"1": record, "01": record, "001": record}
    }

    with pytest.raises(CryptocurrencyInfoBatchError) as caught:
        offline_market.cryptocurrency_info(ids=[1])

    assert caught.value.result.records == {}
    assert [failure.response_key for failure in caught.value.result.errors] == [
        "1",
        "01",
        "001",
    ]
