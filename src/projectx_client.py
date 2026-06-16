from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import requests


BASE_URL = "https://api.topstepx.com"
MAX_BARS_PER_REQUEST = 20000

TIMEFRAME_MAP: Dict[str, Tuple[int, int, dt.timedelta]] = {
    "1m": (2, 1, dt.timedelta(minutes=1)),
    "5m": (2, 5, dt.timedelta(minutes=5)),
    "15m": (2, 15, dt.timedelta(minutes=15)),
    "1h": (3, 1, dt.timedelta(hours=1)),
    "1d": (4, 1, dt.timedelta(days=1)),
}


class ProjectXError(RuntimeError):
    """Raised for ProjectX data-import failures."""


@dataclass
class ProjectXClient:
    username: Optional[str] = None
    api_key: Optional[str] = None
    base_url: str = BASE_URL
    timeout: int = 30

    def __post_init__(self) -> None:
        self.username = self.username or os.getenv("PROJECT_X_USERNAME")
        self.api_key = self.api_key or os.getenv("PROJECT_X_API_KEY")
        self.token: Optional[str] = None
        self.session = requests.Session()

    def authenticate(self) -> str:
        if not self.username or not self.api_key:
            raise ProjectXError(
                "Missing PROJECT_X_USERNAME or PROJECT_X_API_KEY environment variable."
            )

        payload = {
            "userName": self.username,
            "apiKey": self.api_key,
        }
        data = self._post("/api/Auth/loginKey", payload, authenticated=False)
        token = data.get("token")
        if not token:
            raise ProjectXError("ProjectX authentication failed: no session token returned.")

        self.token = str(token)
        return self.token

    def search_contracts(self, search_text: str, live: bool = False) -> List[Dict[str, Any]]:
        data = self._post(
            "/api/Contract/search",
            {
                "searchText": search_text,
                "live": live,
            },
            authenticated=True,
        )
        return list(data.get("contracts") or [])

    def retrieve_bars(
        self,
        contract_id: str,
        start: str,
        end: str,
        timeframe: str,
        live: bool = False,
        include_partial_bar: bool = False,
    ) -> List[Dict[str, Any]]:
        if timeframe not in TIMEFRAME_MAP:
            supported = ", ".join(sorted(TIMEFRAME_MAP))
            raise ProjectXError(f"Unsupported timeframe '{timeframe}'. Supported: {supported}.")

        unit, unit_number, step = TIMEFRAME_MAP[timeframe]
        start_dt = _parse_datetime(start)
        end_dt = _parse_datetime(end, end_of_day=True)
        if end_dt <= start_dt:
            raise ProjectXError("End date/time must be after start date/time.")

        bars: List[Dict[str, Any]] = []
        chunk_start = start_dt
        max_span = step * (MAX_BARS_PER_REQUEST - 1)

        while chunk_start < end_dt:
            chunk_end = min(chunk_start + max_span, end_dt)
            data = self._post(
                "/api/History/retrieveBars",
                {
                    "contractId": contract_id,
                    "live": live,
                    "startTime": _to_api_timestamp(chunk_start),
                    "endTime": _to_api_timestamp(chunk_end),
                    "unit": unit,
                    "unitNumber": unit_number,
                    "limit": MAX_BARS_PER_REQUEST,
                    "includePartialBar": include_partial_bar,
                },
                authenticated=True,
            )
            bars.extend(data.get("bars") or [])

            # Advance by one bar to avoid repeatedly requesting the same boundary.
            chunk_start = chunk_end + step

        return bars

    def _post(
        self,
        path: str,
        payload: Dict[str, Any],
        authenticated: bool,
    ) -> Dict[str, Any]:
        headers = {
            "accept": "text/plain",
            "Content-Type": "application/json",
        }
        if authenticated:
            if not self.token:
                self.authenticate()
            headers["Authorization"] = f"Bearer {self.token}"

        url = f"{self.base_url}{path}"
        try:
            response = self.session.post(
                url,
                json=payload,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ProjectXError(f"ProjectX request failed: {exc}") from exc

        if response.status_code == 401:
            raise ProjectXError("ProjectX authentication failed or session token was rejected.")
        if response.status_code >= 400:
            raise ProjectXError(f"ProjectX request failed with HTTP {response.status_code}.")

        try:
            data = response.json()
        except ValueError as exc:
            raise ProjectXError("ProjectX returned a non-JSON response.") from exc

        if data.get("success") is False:
            message = data.get("errorMessage") or "unknown error"
            code = data.get("errorCode")
            raise ProjectXError(f"ProjectX API error {code}: {message}")

        return data


def _parse_datetime(value: str, end_of_day: bool = False) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        if len(value) == 10 and end_of_day:
            parsed = parsed.replace(hour=23, minute=59, second=59)
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _to_api_timestamp(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
