# ---------------------------------------------------------
"""
HTTP fetch for API-sourced tables.

Sits beside extract.py as the other way raw data lands: extract.py reads files,
this reads an HTTP API. Both are the "get bytes in" boundary — validation and
saving happen above, through the same path a file upload uses, so an API row
clears the same gate as an uploaded one.

Provider-agnostic by construction: everything specific to the API lives in a
project's API_SOURCES config entry (url, auth, where the numbers are, how to map
them). Swapping vendors is a config edit, not a code change.

Scope today: spot metal prices (Metals-API shaped). The parser is spot-specific
because a spot response has a specific shape — a rates dict keyed by symbol. A
different KIND of source would get its own parser here; that is not the same as
being provider-specific.
"""
# ---------------------------------------------------------

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import requests

# A hard ceiling so a hung or slow API cannot block the caller forever. The
# fetch runs from a CLI command or a scheduled job, not a request thread, but a
# bounded wait is still the right default.
DEFAULT_TIMEOUT_SECONDS = 20

# A real per-troy-ounce metal price in USD sits between these. The lower bound is
# the important one: base=USD responses commonly return troy-ounces-per-USD
# instead of USD-per-ounce, which lands every price below 1. That inversion is
# the single most likely thing to be wrong on first wiring, so it fails loud.
_MIN_PLAUSIBLE_USD_PER_OZ = 1.0
_MAX_PLAUSIBLE_USD_PER_OZ = 1_000_000.0


class ApiFetchError(Exception):
    """A fetch failed in a way worth surfacing to the operator."""


def _dig(obj, dotted_path: str):
    """Walk a dotted path into nested dicts; None if any step is missing."""
    for part in dotted_path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return None
        obj = obj[part]
    return obj


def _as_of(data: dict) -> str:
    """
    The price's as-of time.

    Prefer the response's own timestamp (when the price was quoted) over fetch
    time, since that is what the row actually represents. Falls back to now only
    if the response carries no timestamp.
    """
    ts = data.get("timestamp") if isinstance(data, dict) else None
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    return datetime.now(timezone.utc).isoformat()


def _resolve_price(rate: float, invert: bool) -> float:
    """Apply the optional inversion. See _MIN_PLAUSIBLE note for why it exists."""
    return (1.0 / rate) if invert else rate


def _check_plausible(price: float, metal: str, invert: bool) -> None:
    if _MIN_PLAUSIBLE_USD_PER_OZ < price < _MAX_PLAUSIBLE_USD_PER_OZ:
        return
    # Point at the fix rather than just reporting the bad number.
    direction = "unset" if invert else "set"
    raise ApiFetchError(
        f"Implausible {metal} price {price:g} USD/oz. This almost always means "
        f"the API returned inverted rates — {direction} 'invert_rates' in this "
        f"project's API_SOURCES entry and fetch again."
    )


def fetch_spot_source(
    source_config: dict,
    api_key: str,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> pd.DataFrame:
    """
    Fetch one spot-price API source into a spot_prices_raw-shaped frame.

    Returns
    -------
    DataFrame with columns METAL, AS_OF, SPOT_USD_PER_OZ — one row per symbol in
    the config's symbol_map.

    Raises
    ------
    ApiFetchError
        For a missing key, a transport/HTTP failure, an API-reported error, a
        malformed response, a missing symbol, or an implausible (likely
        inverted) price. Every failure is one exception type the caller can show.

    Config keys read (from a project's API_SOURCES entry)
    ----------------------------------------------------
    url           : endpoint
    params        : query params sent as-is (e.g. {"base": "USD"})
    auth_env_var  : name of the env var holding the key (read by the caller)
    records_path  : dotted path to the rates dict (e.g. "rates")
    symbol_map    : {source_symbol: METAL} (e.g. {"USDXAU": "Gold"})
    invert_rates  : optional bool; True if the API returns oz-per-USD
    """
    if not api_key:
        env_var = source_config.get("auth_env_var", "the API key env var")
        raise ApiFetchError(
            f"No API key. Set {env_var} in .env before fetching."
        )

    url = source_config["url"]
    params = dict(source_config.get("params", {}))
    # Authenticate by query parameter (both Metals-API and MetalpriceAPI do,
    # rather than a header) under whatever name the provider uses — Metals-API
    # calls it access_key, MetalpriceAPI calls it api_key.
    auth_param = source_config.get("auth_param", "access_key")
    params[auth_param] = api_key

    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ApiFetchError(f"Request to {url} failed: {exc}") from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise ApiFetchError(f"Response from {url} was not JSON: {exc}") from exc

    # Metals-API reports failures in the body with HTTP 200, so raise_for_status
    # above does not catch them.
    if isinstance(data, dict) and data.get("success") is False:
        raise ApiFetchError(f"API returned an error: {data.get('error', data)}")

    records_path = source_config["records_path"]
    rates = _dig(data, records_path)
    if not isinstance(rates, dict):
        raise ApiFetchError(
            f"Expected a rates object at '{records_path}' in the response, "
            f"got {type(rates).__name__}."
        )

    as_of = _as_of(data)
    invert = bool(source_config.get("invert_rates", False))
    symbol_map = source_config["symbol_map"]

    rows = []
    for symbol, metal in symbol_map.items():
        if symbol not in rates:
            raise ApiFetchError(
                f"Symbol '{symbol}' (for {metal}) is missing from the response "
                f"rates. Present: {sorted(rates)[:10]}"
            )
        try:
            rate = float(rates[symbol])
        except (TypeError, ValueError) as exc:
            raise ApiFetchError(
                f"Rate for '{symbol}' is not a number: {rates[symbol]!r}"
            ) from exc
        if rate == 0:
            raise ApiFetchError(f"Rate for '{symbol}' is zero — cannot use it.")

        price = _resolve_price(rate, invert)
        _check_plausible(price, metal, invert)
        rows.append(
            {"METAL": metal, "AS_OF": as_of, "SPOT_USD_PER_OZ": round(price, 2)}
        )

    return pd.DataFrame(rows, columns=["METAL", "AS_OF", "SPOT_USD_PER_OZ"])
