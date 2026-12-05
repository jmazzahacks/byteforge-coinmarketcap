from typing import Any, Dict, List, Optional, Protocol

from crypto_commons.types.cryptocurrency_info import CryptocurrencyInfo
from coinmarketcap.errors import CryptocurrencyInfoBatchError, MalformedResponseError
from coinmarketcap.types.cryptocurrency_info_batch import (
    CryptocurrencyInfoBatchResult,
    CryptocurrencyInfoRecordError,
)
from coinmarketcap.types.cryptocurrency_info_factory import (
    CryptocurrencyInfoFactory,
    _cmc_id,
)


class _MetadataMarket(Protocol):
    def _request(
        self, endpoint: str, *, params: Dict[str, str], no_cache: bool
    ) -> Any: ...


def _parse_response(response: Any) -> Dict[int, CryptocurrencyInfo]:
    raw_data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(raw_data, dict):
        raise MalformedResponseError(
            "v2/cryptocurrency/info", "Expected a cryptocurrency map in 'data'"
        )
    result = CryptocurrencyInfoBatchResult()
    seen_ids: Dict[int, str] = {}
    for key, token_data in raw_data.items():
        cmc_id = None
        try:
            cmc_id = _cmc_id(key)
            if cmc_id in seen_ids:
                reason = "Multiple response keys identify the same CMC ID"
                if cmc_id in result.records:
                    del result.records[cmc_id]
                    result.errors.append(
                        CryptocurrencyInfoRecordError(
                            response_key=seen_ids[cmc_id], cmc_id=cmc_id, reason=reason
                        )
                    )
                raise ValueError(reason)
            seen_ids[cmc_id] = str(key)
            info = CryptocurrencyInfoFactory.from_dict(token_data)
            if info.id != cmc_id:
                raise ValueError("Record ID does not match response key")
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            result.errors.append(
                CryptocurrencyInfoRecordError(
                    response_key=str(key), cmc_id=cmc_id, reason=str(exc)
                )
            )
        else:
            result.records[cmc_id] = info
    if result.errors:
        raise CryptocurrencyInfoBatchError(result)
    return result.records


def _cryptocurrency_info(
    market: _MetadataMarket,
    ids: Optional[List[int]] = None,
    slugs: Optional[List[str]] = None,
    aux: Optional[List[str]] = None,
) -> Dict[int, CryptocurrencyInfo]:
    """
    Fetch rich token metadata from CMC's /v2/cryptocurrency/info endpoint.

    Returns a dict keyed by CMC ID, with CryptocurrencyInfo values
    containing name, symbol, slug, description, logo, tags, platform,
    contract_addresses (all deployments returned by CMC), and URLs.
    The original platform is preserved; select a chain explicitly from
    contract_addresses instead of assuming platform refers to Ethereum.

    Exactly one of (ids, slugs) must be provided. Batches up to 100 items
    per request — caller chunks if more are needed. Both query modes
    return data keyed by CMC ID.

    Invalid records raise CryptocurrencyInfoBatchError after parsing the entire
    map. Its result.records contains valid records, and result.errors identifies
    failed entries by response_key and cmc_id (None for invalid map keys).
    Missing/null/blank primary addresses yield platform=None. Malformed per-chain
    contracts fail that record; they never become an authoritative empty list.

    Note: CMC's endpoint also accepts symbol= and address= query modes,
    but their response shapes differ (symbol returns lists because of
    ticker collisions); not supported here until there's a consumer.

    Costs 1 credit per call regardless of batch size.
    """
    provided = sum(x is not None for x in (ids, slugs))
    if provided != 1:
        raise ValueError("Exactly one of ids, slugs must be provided")

    params: Dict[str, str] = {}
    if ids is not None:
        if len(ids) > 100:
            raise ValueError("CMC info endpoint accepts up to 100 IDs per call")
        params["id"] = ",".join(str(i) for i in ids)
    elif slugs is not None:
        params["slug"] = ",".join(slugs)

    if aux is not None:
        params["aux"] = ",".join(aux)

    response = market._request("v2/cryptocurrency/info", params=params, no_cache=True)
    return _parse_response(response)
