from typing import Any, Dict, List, Optional
from dateutil import parser

from crypto_commons.types.cryptocurrency_info import CryptocurrencyInfo
from crypto_commons.types.cryptocurrency_platform import CryptocurrencyPlatform
from crypto_commons.types.cryptocurrency_urls import CryptocurrencyUrls


def _iso_to_unix(value: Optional[str]) -> Optional[int]:
    if value is None:
        return None
    return int(parser.parse(value).timestamp())


def _cmc_id(value: Any) -> int:
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    if type(value) is not int or value <= 0:
        raise ValueError("CMC ID must be a positive integer")
    return value


def _platform(data: Any, address: Any) -> CryptocurrencyPlatform:
    if not isinstance(data, dict):
        raise ValueError("Platform identity must be an object")
    if not isinstance(address, str) or not address.strip():
        raise ValueError("Contract address must be a nonempty string")
    for field in ("name", "symbol", "slug"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ValueError(f"Platform {field} must be a nonempty string")
    return CryptocurrencyPlatform(
        id=_cmc_id(data["id"]),
        name=data["name"],
        symbol=data["symbol"],
        slug=data["slug"],
        token_address=address,
    )


def _primary_platform(data: Any) -> Optional[CryptocurrencyPlatform]:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("Primary platform must be an object or null")
    address = data.get("token_address")
    # The shared model requires an address; never invent one from another chain.
    if address is None or (isinstance(address, str) and not address.strip()):
        return None
    return _platform(data, address)


def _contract_addresses(data: Any) -> List[CryptocurrencyPlatform]:
    if data is None:
        return []
    if not isinstance(data, list):
        raise ValueError("contract_address must be a list or null")
    contracts = []
    for entry in data:
        if not isinstance(entry, dict) or not isinstance(entry.get("platform"), dict):
            raise ValueError(
                "Each contract_address entry must contain a platform object"
            )
        # Use CMC coin identity, not the platform display name or EVM chain ID.
        contracts.append(
            _platform(entry["platform"]["coin"], entry["contract_address"])
        )
    return contracts


def _urls(data: Any) -> Optional[CryptocurrencyUrls]:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("urls must be an object or null")
    return CryptocurrencyUrls(
        website=data.get("website") or [],
        technical_doc=data.get("technical_doc") or [],
        explorer=data.get("explorer") or [],
        source_code=data.get("source_code") or [],
        message_board=data.get("message_board") or [],
        chat=data.get("chat") or [],
        announcement=data.get("announcement") or [],
        reddit=data.get("reddit") or [],
        twitter=data.get("twitter") or [],
        facebook=data.get("facebook") or [],
    )


class CryptocurrencyInfoFactory:
    """Builds CryptocurrencyInfo dataclasses from raw CMC API payloads."""

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> CryptocurrencyInfo:
        if not isinstance(data, dict):
            raise ValueError("Cryptocurrency metadata must be an object")
        return CryptocurrencyInfo(
            id=_cmc_id(data["id"]),
            name=data["name"],
            symbol=data["symbol"],
            slug=data["slug"],
            description=data.get("description"),
            category=data.get("category"),
            logo=data.get("logo"),
            date_added=_iso_to_unix(data.get("date_added")),
            date_launched=_iso_to_unix(data.get("date_launched")),
            notice=data.get("notice"),
            tags=data.get("tags") or [],
            platform=_primary_platform(data.get("platform")),
            urls=_urls(data.get("urls")),
            contract_addresses=_contract_addresses(data.get("contract_address")),
        )
