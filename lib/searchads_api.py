#!/usr/bin/env python3
"""
Apple Search Ads API Client for ASO

Provides real search-volume signals for keywords from your own Apple Search
Ads campaigns (keyword-level impressions), used to upgrade the heuristic
volume estimates in keyword_engine.

Honest scope note: the public Campaign Management API does NOT expose
Apple's "search popularity" score for arbitrary keywords — that is only in
the Search Ads UI. What it does expose (documented) is keyword-level
reporting for keywords you bid on. Impressions are a real demand signal for
those keywords; everything else falls back to the heuristic estimator.

Auth: OAuth2 client credentials. The client secret is an ES256-signed JWT
(same PyJWT dependency as asc_api).

Credentials at ~/.aso/searchads.json:
    {
      "clientId": "SEARCHADS.xxxxxxxx-...",
      "teamId": "SEARCHADS.xxxxxxxx-...",
      "keyId": "xxxxxxxx-...",
      "privateKeyPath": "~/.aso/searchads-private-key.pem",
      "orgId": 123456
    }

Usage:
    from lib.searchads_api import SearchAdsClient, VolumeProvider

    client = SearchAdsClient()
    volumes = client.keyword_impressions(campaign_id=123, days=30)

    provider = VolumeProvider(client)
    provider.volume_for("todo list")  # "high" | "medium" | "low" | None
"""

import json
import os
import time
import urllib.request
import urllib.error
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

TOKEN_URL = "https://appleid.apple.com/auth/oauth2/token"
API_BASE = "https://api.searchads.apple.com/api/v5"
AUDIENCE = "https://appleid.apple.com"
SCOPE = "searchadsorg"

CREDS_PATH = "~/.aso/searchads.json"

# Impression thresholds (30-day) → volume buckets used by keyword_engine
VOLUME_THRESHOLDS = [
    (10_000, "high"),
    (1_000, "medium"),
    (0, "low"),
]


class SearchAdsError(Exception):
    """Raised for Search Ads API errors."""
    pass


def _load_credentials(path: str = CREDS_PATH) -> Dict[str, Any]:
    creds_path = os.path.expanduser(path)
    if not os.path.exists(creds_path):
        raise FileNotFoundError(
            f"No Search Ads credentials at {path}. "
            "Create an API user in the Search Ads UI (Account Settings → API) "
            "and save clientId/teamId/keyId/privateKeyPath/orgId there."
        )
    with open(creds_path) as f:
        return json.load(f)


def generate_client_secret(creds: Dict[str, Any]) -> str:
    """Build the ES256 JWT client secret for the OAuth2 flow."""
    try:
        import jwt
    except ImportError:
        raise ImportError("PyJWT required. Install with: pip3 install PyJWT cryptography")

    pk_path = os.path.expanduser(creds["privateKeyPath"])
    with open(pk_path) as f:
        private_key = f.read()

    now = int(time.time())
    payload = {
        "sub": creds["clientId"],
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + 86400 * 180,  # max 180 days
        "iss": creds["teamId"],
    }
    return jwt.encode(
        payload,
        private_key,
        algorithm="ES256",
        headers={"kid": creds["keyId"]},
    )


class SearchAdsClient:
    """Minimal Apple Search Ads Campaign Management API client."""

    def __init__(self, creds_path: str = CREDS_PATH):
        self.creds = _load_credentials(creds_path)
        self.org_id = self.creds.get("orgId")
        self._access_token: Optional[str] = None
        self._token_expiry: float = 0

    # -------------------------------------------------------------------------
    # Auth
    # -------------------------------------------------------------------------

    def _get_access_token(self) -> str:
        if self._access_token and time.time() < self._token_expiry - 60:
            return self._access_token

        secret = generate_client_secret(self.creds)
        body = (
            f"grant_type=client_credentials"
            f"&client_id={self.creds['clientId']}"
            f"&client_secret={secret}"
            f"&scope={SCOPE}"
        ).encode()

        req = urllib.request.Request(
            TOKEN_URL,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise SearchAdsError(f"OAuth token request failed: {e.code} {e.read().decode()[:200]}")

        self._access_token = data["access_token"]
        self._token_expiry = time.time() + data.get("expires_in", 3600)
        return self._access_token

    def _request(
        self,
        method: str,
        endpoint: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        token = self._get_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        if self.org_id:
            headers["X-AP-Context"] = f"orgId={self.org_id}"

        req = urllib.request.Request(
            f"{API_BASE}/{endpoint}",
            data=json.dumps(payload).encode() if payload is not None else None,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise SearchAdsError(f"{method} {endpoint} failed: {e.code} {e.read().decode()[:300]}")

    # -------------------------------------------------------------------------
    # Campaigns & keyword reports
    # -------------------------------------------------------------------------

    def list_campaigns(self) -> List[Dict[str, Any]]:
        """List campaigns in the org."""
        return self._request("GET", "campaigns").get("data", [])

    def keyword_report(
        self,
        campaign_id: int,
        days: int = 30,
    ) -> List[Dict[str, Any]]:
        """
        Keyword-level report rows for a campaign over the last `days` days.

        Each row contains keyword metadata and totals (impressions, taps, ...).
        """
        end = date.today()
        start = end - timedelta(days=days)
        payload = {
            "startTime": start.isoformat(),
            "endTime": end.isoformat(),
            "selector": {
                "orderBy": [{"field": "impressions", "sortOrder": "DESCENDING"}],
                "pagination": {"offset": 0, "limit": 1000},
            },
            "returnRowTotals": False,
            "returnRecordsWithNoMetrics": True,
        }
        response = self._request(
            "POST", f"reports/campaigns/{campaign_id}/keywords", payload
        )
        return response.get("data", {}).get("reportingDataResponse", {}).get("row", [])

    def keyword_impressions(
        self,
        campaign_id: Optional[int] = None,
        days: int = 30,
    ) -> Dict[str, int]:
        """
        Map of keyword text → total impressions over the window.

        With no campaign_id, aggregates across all campaigns in the org.
        """
        campaign_ids: List[int]
        if campaign_id is not None:
            campaign_ids = [campaign_id]
        else:
            campaign_ids = [c["id"] for c in self.list_campaigns()]

        impressions: Dict[str, int] = {}
        for cid in campaign_ids:
            for row in self.keyword_report(cid, days=days):
                keyword = (row.get("metadata", {}).get("keyword") or "").lower().strip()
                if not keyword:
                    continue
                total = row.get("total", {}).get("impressions", 0) or 0
                impressions[keyword] = impressions.get(keyword, 0) + total
        return impressions


class VolumeProvider:
    """
    Adapter that turns Search Ads impression data into the volume buckets
    ("high"/"medium"/"low") used by keyword_engine.

    Returns None for keywords with no campaign data, so the engine can fall
    back to its heuristic estimate.
    """

    def __init__(self, client: SearchAdsClient, days: int = 30):
        self._impressions = client.keyword_impressions(days=days)

    def volume_for(self, keyword: str) -> Optional[str]:
        count = self._impressions.get(keyword.lower().strip())
        if count is None:
            return None
        for threshold, bucket in VOLUME_THRESHOLDS:
            if count >= threshold:
                return bucket
        return "low"

    @property
    def keyword_count(self) -> int:
        return len(self._impressions)


def check_credentials() -> bool:
    """True if Search Ads credentials file exists."""
    return os.path.exists(os.path.expanduser(CREDS_PATH))


def main():
    """CLI: python3 searchads_api.py [--impressions [campaign_id]]"""
    import sys

    print("Apple Search Ads API Client")
    print("-" * 50)

    if not check_credentials():
        print("❌ No credentials at ~/.aso/searchads.json")
        print("   Create an API user in Search Ads UI → Account Settings → API")
        sys.exit(1)

    client = SearchAdsClient()
    campaigns = client.list_campaigns()
    print(f"✅ Connected — {len(campaigns)} campaign(s)")

    if "--impressions" in sys.argv:
        idx = sys.argv.index("--impressions")
        cid = int(sys.argv[idx + 1]) if len(sys.argv) > idx + 1 else None
        data = client.keyword_impressions(campaign_id=cid)
        for kw, imp in sorted(data.items(), key=lambda x: -x[1])[:30]:
            print(f"  {imp:>10,}  {kw}")


if __name__ == "__main__":
    main()
