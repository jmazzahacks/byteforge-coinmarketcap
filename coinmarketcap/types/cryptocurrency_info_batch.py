"""Partial metadata results; failed records must not overwrite stored metadata."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from crypto_commons.types.cryptocurrency_info import CryptocurrencyInfo


@dataclass
class CryptocurrencyInfoRecordError:
    """One failed response entry, with its CMC ID when the map key is valid."""

    response_key: str
    cmc_id: Optional[int]
    reason: str


@dataclass
class CryptocurrencyInfoBatchResult:
    records: Dict[int, CryptocurrencyInfo] = field(default_factory=dict)
    errors: List[CryptocurrencyInfoRecordError] = field(default_factory=list)
