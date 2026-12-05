"""SDK response errors, shared without importing the client."""

from coinmarketcap.types.cryptocurrency_info_batch import CryptocurrencyInfoBatchResult


class MalformedResponseError(Exception):
    def __init__(self, endpoint: str, message: str, raw_body: str = "") -> None:
        self.endpoint = endpoint
        self.raw_body = raw_body
        super().__init__(f"Malformed response from {endpoint}: {message}")


class CryptocurrencyInfoBatchError(MalformedResponseError):
    """Metadata parsing failed; ``result`` retains good records and failures."""

    def __init__(self, result: CryptocurrencyInfoBatchResult) -> None:
        self.result = result
        failed_keys = ", ".join(error.response_key for error in result.errors)
        super().__init__(
            "v2/cryptocurrency/info",
            f"Invalid cryptocurrency records: {failed_keys}. "
            "Inspect result.records and result.errors for partial results.",
        )
