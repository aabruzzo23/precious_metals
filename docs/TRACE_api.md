# Annotated Source Trace — `data_access/api.py`

> Symbol-by-symbol trace of the HTTP fetch boundary. Same format as the other
> `TRACE_*.md` files. Low-altitude companion to `DEVELOPER.md` §7 (the
> precious_metals worked example).

## Overview

`data_access/api.py` is the **"get bytes in over HTTP"** boundary — the sibling of
`extract.py` (which reads files). Both are the same kind of thing: they bring raw data
to the edge of the platform, and **validation and saving happen above**, through the
same path a file upload uses. So an API row clears the same gate as an uploaded one.

Two design commitments:

1. **Provider-agnostic by construction.** Everything vendor-specific — URL, auth param,
   where the numbers live, how to map them — comes from a project's `API_SOURCES`
   config entry. Swapping vendors is a **config edit, not a code change**.
2. **One exception type, and it fails loud.** Every failure mode raises `ApiFetchError`
   with an operator-facing message, so the caller has exactly one thing to catch and
   show. The most important guard is the **inversion plausibility check** (see below).

Scope today is spot metal prices (Metals-API / MetalpriceAPI shaped). The *parser* is
spot-specific because a spot response has a specific shape; a different **kind** of
source would get its own parser here — which is not the same as being
provider-specific.

---

# Section 1 — Module docstring (lines 2–18)

- **What:** frames the file as the HTTP half of the ingest boundary and states the
  provider-agnostic principle.
- **Why it matters:** it draws the line between "provider-specific" (bad — lives in
  config) and "source-kind-specific" (fine — a spot parser parses spot responses).

---

# Section 2 — Imports & tuning constants (lines 21–38)

```python
from datetime import datetime, timezone
import pandas as pd
import requests

DEFAULT_TIMEOUT_SECONDS = 20                 # line 31
_MIN_PLAUSIBLE_USD_PER_OZ = 1.0              # line 37
_MAX_PLAUSIBLE_USD_PER_OZ = 1_000_000.0      # line 38
```

- `requests` — the HTTP client.
- **`DEFAULT_TIMEOUT_SECONDS = 20`:** a hard ceiling so a hung API can't block the
  caller forever. Even though fetch runs from a CLI/scheduled job, a bounded wait is
  the right default.
- **`_MIN/_MAX_PLAUSIBLE_USD_PER_OZ` (lines 33–38):** the plausibility window for a real
  per-troy-ounce USD price. **The lower bound is the important one:** `base=USD`
  responses commonly return **troy-ounces-per-USD** instead of USD-per-ounce, landing
  every price below 1. That inversion is the single most likely first-wiring mistake,
  so it's made to fail loud rather than silently store garbage.

---

# Section 3 — `ApiFetchError` (lines 41–42)

```python
class ApiFetchError(Exception):
    """A fetch failed in a way worth surfacing to the operator."""
```

- **What:** the one exception type every failure path raises. The caller (a `manage.py
  fetch` command or the fetch workflow) catches this single type and shows its message.

---

# Section 4 — Parser helpers (lines 45–82)

## `_dig(obj, dotted_path)` — lines 45–51

```python
for part in dotted_path.split("."):
    if not isinstance(obj, dict) or part not in obj:
        return None
    obj = obj[part]
return obj
```

- **What:** safely walks a dotted path (`"rates"`, or `"data.rates"`) into nested
  dicts, returning `None` if any step is missing. Lets `records_path` be **config** —
  the code doesn't hard-code where the rates live.

## `_as_of(data)` — lines 54–65

```python
ts = data.get("timestamp") if isinstance(data, dict) else None
if isinstance(ts, (int, float)):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
return datetime.now(timezone.utc).isoformat()
```

- **What:** the price's as-of time. **Prefers the response's own timestamp** (when the
  price was actually quoted) over fetch time, since that's what the row represents.
  Falls back to now only if the response carries no timestamp. UTC ISO-8601 either way.

## `_resolve_price(rate, invert)` — lines 68–70

```python
return (1.0 / rate) if invert else rate
```

- **What:** applies the optional inversion — the `1/rate` that turns oz-per-USD back
  into USD-per-oz when `invert_rates` is set.

## `_check_plausible(price, metal, invert)` — lines 73–82

```python
if _MIN_PLAUSIBLE_USD_PER_OZ < price < _MAX_PLAUSIBLE_USD_PER_OZ:
    return
direction = "unset" if invert else "set"
raise ApiFetchError(f"Implausible {metal} price … — {direction} 'invert_rates' …")
```

- **What:** the inversion guard. If a resolved price falls outside the plausible
  window, it raises — and the message **points at the fix**: it tells the operator to
  flip `invert_rates` (set it if currently unset, unset it if currently set) and refetch,
  rather than just reporting a bad number.

---

# Section 5 — `fetch_spot_source(source_config, api_key, timeout)` (lines 85–178)

The public entry point: fetch one spot source into a `spot_prices_raw`-shaped frame
(`METAL`, `AS_OF`, `SPOT_USD_PER_OZ`), one row per symbol.

## Config keys it reads (from an `API_SOURCES` entry)

| Key | Meaning |
|---|---|
| `url` | endpoint |
| `params` | query params sent as-is (e.g. `{"base": "USD"}`) |
| `auth_env_var` | name of the env var holding the key (read by the *caller*) |
| `auth_param` | query-param name for the key (default `"access_key"`) |
| `records_path` | dotted path to the rates dict (e.g. `"rates"`) |
| `symbol_map` | `{source_symbol: METAL}` (e.g. `{"USDXAU": "Gold"}`) |
| `invert_rates` | optional bool; `True` if the API returns oz-per-USD |

## The flow, guard by guard (lines 114–178)

```python
if not api_key: raise ApiFetchError("No API key. Set … in .env …")   # 114
url = source_config["url"]
params = dict(source_config.get("params", {}))
auth_param = source_config.get("auth_param", "access_key")           # 125
params[auth_param] = api_key                                          # auth by query param
try:
    response = requests.get(url, params=params, timeout=timeout)
    response.raise_for_status()
except requests.RequestException as exc:
    raise ApiFetchError(f"Request to {url} failed: {exc}") from exc   # transport/HTTP
try:
    data = response.json()
except ValueError as exc:
    raise ApiFetchError(f"Response … was not JSON: {exc}") from exc   # bad body
if isinstance(data, dict) and data.get("success") is False:          # 141
    raise ApiFetchError(f"API returned an error: …")                 # 200-with-error
rates = _dig(data, source_config["records_path"])
if not isinstance(rates, dict): raise ApiFetchError(…)               # wrong shape
as_of = _as_of(data); invert = bool(source_config.get("invert_rates", False))
for symbol, metal in source_config["symbol_map"].items():
    if symbol not in rates: raise ApiFetchError("Symbol … missing …")# 158
    rate = float(rates[symbol])   # non-number → ApiFetchError        # 163–168
    if rate == 0: raise ApiFetchError("Rate … is zero …")            # 169
    price = _resolve_price(rate, invert)
    _check_plausible(price, metal, invert)                            # inversion guard
    rows.append({"METAL": metal, "AS_OF": as_of, "SPOT_USD_PER_OZ": round(price, 2)})
return pd.DataFrame(rows, columns=["METAL", "AS_OF", "SPOT_USD_PER_OZ"])
```

- **Authentication by query param (lines 122–126):** both Metals-API and MetalpriceAPI
  authenticate via a query parameter rather than a header — under **different names**
  (`access_key` vs `api_key`), so the name is `auth_param` config, defaulting to
  `access_key`.
- **The `success is False` check (line 141) — a real gotcha:** Metals-API reports
  failures **in the body with HTTP 200**, so `raise_for_status()` doesn't catch them.
  This explicit check does.
- **Per-symbol strictness:** a missing symbol, a non-numeric rate, or a zero rate each
  raises — no silent skipping. `symbol_map` drives which symbols are required and what
  `METAL` label each becomes.
- **Every failure is one `ApiFetchError`**, as the docstring promises — missing key,
  transport failure, non-JSON, API-reported error, malformed shape, missing symbol,
  bad/zero/implausible rate.
- **Output shape:** exactly `spot_prices_raw`'s columns, so the returned frame flows
  straight into the same validate→save path as any other source.
- **Trace map:**
  ```
  fetch_spot_source(source_config, api_key)
     ├─ no key → ApiFetchError
     ├─ requests.get(url, params + auth_param=key)  → raise_for_status (transport)
     ├─ .json()  → success is False? (200-with-error)
     ├─ _dig(data, records_path) → rates dict (shape check)
     └─ per symbol_map entry:
          symbol present? · float? · non-zero? · _resolve_price(invert) · _check_plausible
             → row {METAL, AS_OF, SPOT_USD_PER_OZ}
     → DataFrame[METAL, AS_OF, SPOT_USD_PER_OZ]  → (caller) validate + save
  ```

---

# Appendix — Where the pieces live (provider-agnostic in practice)

| Concern | Lives in |
|---|---|
| Which vendor, URL, auth param, symbol map, inversion | project `API_SOURCES` config |
| The API key value | `.env` (named by `auth_env_var`, read by the caller) |
| How to parse a **spot** response | this file's parser |
| Validation & persistence | the layer above (same path as a file upload) |

Swapping MetalpriceAPI for Metals-API is a config edit (`url`, `auth_param`,
`symbol_map`, maybe `invert_rates`). Adding a *different kind* of source (not spot
prices) means a new parser here — but still no per-vendor branching.

*Trust the symbol names over the line numbers if the file has moved.*
