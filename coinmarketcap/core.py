import os
import json
import logging
import requests
import tempfile
import time
import requests_cache
from typing import Optional, List, Dict, Union

from requests_ratelimiter import LimiterAdapter

from .errors import MalformedResponseError
from .v1.cryptocurrency.map import ListingStatus
from crypto_commons.types.token_state import TokenState
from crypto_commons.types.token_info import TokenInfo
from crypto_commons.types.cryptocurrency_info import CryptocurrencyInfo
from .v2.cryptocurrency.quotes.historical import _quotes_historical_v2
from .v2.cryptocurrency.quotes.latest import _quotes_latest
from .v2.cryptocurrency.info import _cryptocurrency_info
from .v3.cryptocurrency.quotes.historical_v3 import _quotes_historical_v3
from .v1.cryptocurrency.listings.latest import _listings_latest
from .v1.cryptocurrency.listings.common import (
    SortOption,
    AuxFields,
    SortDir,
    FilterOptions,
)
from .v1.key.info import _key_info
from .v1.key.info import _safe_daily_call_limit
from .v1.cryptocurrency.map import _map, MapSortOption, MapAuxFields
from .v3.fear_and_greed.historical import _fear_and_greed_historical
from .v4.dex.listings.info import _dex_listings_info, DexAuxFields
from .types.dex_info import DexInfo, DexUrls
from .v1.exchange.info import _exchange_info
from .types.exchange_info import ExchangeInfo


class ServerException(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(f"Server returned {status_code} - {message}")


class Market(object):

    _session = None
    _caching_session = None
    _debug_mode = False
    _api_key = None
    _limiter = None
    __DEFAULT_BASE_URL = "https://pro-api.coinmarketcap.com/"
    __DEFAULT_TIMEOUT = 30
    __TEMPDIR_CACHE = True

    def __init__(
        self,
        api_key=None,
        base_url=__DEFAULT_BASE_URL,
        request_timeout=__DEFAULT_TIMEOUT,
        tempdir_cache=__TEMPDIR_CACHE,
        rate_limit_per_minute=-1,
        debug_mode=False,
    ):

        self._api_key = api_key
        self.base_url = base_url
        self.request_timeout = request_timeout
        self._debug_mode = debug_mode
        self.cache_filename = "coinmarketcap_cache"
        self.cache_name = (
            os.path.join(tempfile.gettempdir(), self.cache_filename)
            if tempdir_cache
            else self.cache_filename
        )

        if not self._api_key:
            raise ValueError(
                "An API key is required for using the coinmarketcap API. Please visit https://pro.coinmarketcap.com/signup/ for more information."
            )

        if rate_limit_per_minute > 0:
            self._limiter = LimiterAdapter(per_minute=rate_limit_per_minute)

    @property
    def caching_session(self):
        if not self._caching_session:
            # define a a session with caching
            self._caching_session = requests_cache.CachedSession(
                cache_name=self.cache_name, backend="sqlite", expire_after=120
            )

            if self._limiter:
                self._caching_session.mount("https://", self._limiter)

            self._caching_session.headers.update(
                {
                    "Accept": "application/json",
                    "X-CMC_PRO_API_KEY": self._api_key,
                }
            )

        return self._caching_session

    @property
    def session(self):
        if not self._session:

            # and a normal (non-caching) session
            self._session = requests.Session()

            self._session.headers.update(
                {
                    "Accept": "application/json",
                    "X-CMC_PRO_API_KEY": self._api_key,
                }
            )

            if self._limiter:
                self._session.mount("https://", self._limiter)

        return self._session

    def _request(self, endpoint, params=None, no_cache=False):
        if params is None:
            params = {}
        url = self.base_url.rstrip("/") + "/" + endpoint.lstrip("/")

        if self._debug_mode:
            print("Request URL: " + url)
            if params:
                print("Request Payload:\n" + json.dumps(params, indent=4))

        if no_cache:
            response_object = self.session.get(
                url, params=params, timeout=self.request_timeout
            )
        else:
            response_object = self.caching_session.get(
                url, params=params, timeout=self.request_timeout
            )

        if self._debug_mode:
            print("Response Code: " + str(response_object.status_code))
            if hasattr(response_object, "from_cache"):
                print("From Cache?: " + str(response_object.from_cache))

        if response_object.status_code != requests.codes.ok:
            raise ServerException(response_object.status_code, response_object.text)

        try:
            response_json = response_object.json()
        except (json.JSONDecodeError, ValueError):
            logging.error(
                "Non-JSON response from %s: %s", endpoint, response_object.text[:500]
            )
            raise MalformedResponseError(
                endpoint, "Response is not valid JSON", response_object.text[:500]
            )

        if self._debug_mode:
            print("Response Payload:\n" + json.dumps(response_json, indent=4))

        if not isinstance(response_json, dict):
            raise MalformedResponseError(
                endpoint, "Expected a JSON object", response_object.text[:500]
            )

        if "data" not in response_json:
            logging.warning(
                "Response from %s missing 'data' key: %s",
                endpoint,
                json.dumps(response_json)[:500],
            )

        return response_json

    def fear_and_greed_historical(
        self, start: int, limit: int
    ) -> List[Dict[str, Union[str, int]]]:
        """
        Retrieves historical fear and greed index data from the CoinMarketCap API.

        Returns:
                List[Dict[str, Union[str, int]]]: A list of dictionaries containing:
                        - timestamp (str): Unix timestamp of the measurement
                        - value (int): The fear and greed index value (0-100)
                        - value_classification (str): Classification of the value (e.g., 'Greed', 'Fear', etc.)
        """
        return _fear_and_greed_historical(self, start, limit)

    def map(
        self,
        listing_status: ListingStatus = ListingStatus.ACTIVE,
        start: int = 1,
        limit: int = 100,
        symbols: List[str] = None,
        sort: MapSortOption = MapSortOption.ID,
        aux_fields: List[MapAuxFields] = None,
    ) -> List[TokenInfo]:
        """Returns a mapping of all cryptocurrencies to their CoinMarketCap IDs.

        This method provides a mapping of all cryptocurrencies to their CoinMarketCap IDs,
        which can be used to make other API calls. The mapping includes basic information
        about each cryptocurrency.

        Args:
                listing_status (ListingStatus, optional): Filter by listing status.
                        Can be ACTIVE, INACTIVE, or UNTRACKED. Defaults to ACTIVE.
                start (int, optional): Starting point for pagination. Defaults to 1.
                limit (int, optional): Number of results to return. Defaults to 100.
                symbols (List[str], optional): List of cryptocurrency symbols to filter by.
                        If None, returns all cryptocurrencies. Defaults to None.
                sort (MapSortOption, optional): Field to sort results by. Can be ID or CMC_RANK.
                        Defaults to ID.
                aux_fields (List[MapAuxFields], optional): Additional fields to include in response.
                        Can include PLATFORM, FIRST_HISTORICAL_DATA, LAST_HISTORICAL_DATA, IS_ACTIVE.
                        Defaults to None.

        Returns:
                List[TokenInfo]: List of TokenInfo objects containing cryptocurrency mapping data.

        Raises:
                ServerException: If the API request fails.
        """

        return _map(self, listing_status, start, limit, symbols, sort, aux_fields)

    def quotes_historical(
        self,
        id: Optional[str] = None,
        ticker: Optional[str] = None,
        timestamp_start: Optional[int] = None,
        timestamp_end: Optional[int] = None,
        interval: str = "hourly",
        convert: Optional[List[str]] = None,
    ) -> List[TokenState]:
        # Resolve time-window defaults at call time, not import time.
        now = int(time.time())
        if timestamp_end is None:
            timestamp_end = now
        if timestamp_start is None:
            timestamp_start = timestamp_end - 60 * 60 * 24
        if convert is None:
            convert = ["USD"]

        return _quotes_historical_v2(
            self,
            id=id,
            ticker=ticker,
            timestamp_start=timestamp_start,
            timestamp_end=timestamp_end,
            interval=interval,
            convert=convert,
        )

    def quotes_historical_v3(
        self,
        id: Optional[str] = None,
        ticker: Optional[str] = None,
        timestamp_start: Optional[int] = None,
        timestamp_end: Optional[int] = None,
        interval: str = "hourly",
        convert: Optional[List[str]] = None,
    ) -> List[TokenState]:
        # Resolve time-window defaults at call time, not import time.
        now = int(time.time())
        if timestamp_end is None:
            timestamp_end = now
        if timestamp_start is None:
            timestamp_start = timestamp_end - 60 * 60 * 24
        if convert is None:
            convert = ["USD"]

        return _quotes_historical_v3(
            self,
            id=id,
            ticker=ticker,
            timestamp_start=timestamp_start,
            timestamp_end=timestamp_end,
            interval=interval,
            convert=convert,
        )

    def quotes_latest(
        self,
        ids: List[int],
        convert: Optional[List[str]] = None,
    ) -> List[TokenState]:
        """Get the latest market quote for one or more cryptocurrencies by CMC ID.

        Wraps the /v2/cryptocurrency/quotes/latest endpoint. Unlike
        listings_latest, this returns any token by ID — including wrapped
        tokens (e.g. WBTC id 3717, WETH id 2396) that CMC excludes from
        ranked listings. Costs 1 credit per 100 IDs per convert option.

        Responses are never served from the request cache: the purpose of
        this endpoint is a fresh spot price.

        Args:
                ids (List[int]): CMC IDs of the cryptocurrencies to quote.
                        At least one is required.
                convert (List[str], optional): Currencies to convert values to
                        (max 3). Defaults to ['USD'].

        Returns:
                List[TokenState]: One TokenState per requested ID, each with
                        current price data in quote_map and last_updated as a
                        unix timestamp int.

        Raises:
                ValueError: If no IDs are provided or more than 3 conversion
                        currencies are specified.
                ServerException: If the API request fails.
        """
        return _quotes_latest(self, ids=ids, convert=convert)

    def listings_latest(
        self,
        sort_by: SortOption = SortOption.MARKET_CAP,
        sort_dir: SortDir = SortDir.DESC,
        start: int = 1,
        limit: int = 100,
        convert: Optional[List[str]] = None,
        aux_fields: AuxFields = None,
        filters: FilterOptions = None,
    ) -> List[TokenState]:
        if convert is None:
            convert = ["USD"]
        return _listings_latest(
            self, sort_by, sort_dir, start, limit, convert, aux_fields, filters
        )

    def safe_daily_call_limit(self):
        """
        Calculates how many API calls are left for today, based on the service plan's monthly call limit.

        This function takes the user's API call limit and subtracts the number of calls used to date,
        providing a simple ratio to estimate daily available calls until the reset date. Note that
        this is an approximation based on equal usage each day until the reset.

        Parameters:
                market (Market): An instance of the Market class, which handles the API communications.

        Returns:
                int: Approximate number of API calls left for the current day, based on daily usage
                        till the reset date and a monthly limit.
        """
        return _safe_daily_call_limit(self)

    def cryptocurrency_info(
        self,
        ids: Optional[List[int]] = None,
        slugs: Optional[List[str]] = None,
        aux: Optional[List[str]] = None,
    ) -> Dict[int, CryptocurrencyInfo]:
        """Fetch rich token metadata from CMC's /v2/cryptocurrency/info endpoint.

        Returns a dict keyed by CMC ID, with CryptocurrencyInfo values containing
        name, symbol, slug, description, logo, tags, platform (with on-chain
        contract address for cross-chain tokens), and URLs. Exactly one of
        (ids, slugs) must be provided; both batch up to 100 items per call.
        contract_addresses contains all deployments returned by CMC; select
        the desired chain explicitly. platform retains CMC's original value.

        A missing/null/blank primary token address yields platform=None.
        Invalid records raise CryptocurrencyInfoBatchError with valid records
        in result.records and per-record failures in result.errors. Missing or
        invalid response maps raise MalformedResponseError.

        See _cryptocurrency_info for full docs.
        """
        return _cryptocurrency_info(self, ids=ids, slugs=slugs, aux=aux)

    def exchange_info(
        self,
        ids: Optional[Union[int, List[int]]] = None,
        slugs: Optional[List[str]] = None,
        aux: Optional[List[str]] = None,
    ) -> Dict[int, ExchangeInfo]:
        """Fetch CEX or DEX metadata from /v1/exchange/info.

        Provide exactly one selector: a positive ID, a nonempty list of IDs,
        or a nonempty list of slugs. Returns ExchangeInfo objects keyed by
        integer CMC ID in both query modes. Requests bypass the local cache.

        aux=None uses CMC's defaults: urls, logo, description, date_launched,
        notice. An explicit list selects fields from those names plus status;
        aux=[] requests no auxiliary fields. Status remains None if omitted
        by CMC. Dates and retrieval timestamp are Unix seconds.

        This method supports centralized and decentralized exchanges and is
        separate from dex_listings_info(); it does not fall back between APIs.
        HTTP errors propagate as ServerException; invalid response maps or
        unparseable records raise MalformedResponseError.
        """
        return _exchange_info(self, ids=ids, slugs=slugs, aux=aux)

    def dex_listings_info(
        self,
        ids: Union[int, List[int]],
        aux_fields: Optional[List[DexAuxFields]] = None,
    ) -> List[DexInfo]:
        """
        Get information about specific DEX (Decentralized Exchanges) by their IDs.

        This method retrieves detailed information about specific decentralized exchanges
        from the CoinMarketCap API. Unlike other listings endpoints, this requires specific
        DEX IDs and does not support pagination, sorting, or filtering.

        Args:
                ids (Union[int, List[int]]): Single DEX ID or list of DEX IDs to retrieve
                        information for. At least one ID is required.
                aux_fields (List[DexAuxFields], optional): Additional fields to include in response.
                        Can include URLS, LOGO, DESCRIPTION, DATE_LAUNCHED, NOTICE.
                        Defaults to None (returns only basic fields: id, name, slug, status).

        Returns:
                List[DexInfo]: List of DexInfo objects containing DEX information including
                        ID, name, slug, status, and any requested auxiliary fields.

        Raises:
                ValueError: If no IDs are provided.
                ServerException: If the API request fails.

        Example:
                # Get info for a single DEX with all auxiliary fields
                dex_info = market.dex_listings_info(
                        ids=11955,
                        aux_fields=[DexAuxFields.URLS, DexAuxFields.LOGO, DexAuxFields.DESCRIPTION]
                )

                # Get info for multiple DEXs
                dex_info = market.dex_listings_info(ids=[11955, 12345])
        """
        return _dex_listings_info(self, ids, aux_fields)
