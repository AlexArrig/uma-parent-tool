"""Client for the uma.moe inheritance search (``GET /api/v3/search``).

Spec: https://uma.moe/api/docs. Server-to-server calls need an ``X-API-Key``
header; users create their key on their uma.moe account.
"""

from __future__ import annotations

import requests

from .i18n import Translatable

SEARCH_URL = "https://uma.moe/api/v3/search"
PAGE_SIZE = 100  # the API's maximum
MAX_PAGES = 5
TIMEOUT = 15


class UmaMoeError(Translatable):
    def __init__(self, message: str, status: int = 502, **params: object):
        super().__init__(message, **params)
        self.status = status


def search_inheritance(
    api_key: str,
    *,
    pages: int = 2,
    min_white_count: int | None = None,
    min_main_white_count: int | None = None,
    sort_by: str = "white_count",
    player_chara_id: int | None = None,
    session: requests.Session | None = None,
) -> list[dict]:
    """Fetch inheritance records sorted by ``sort_by`` (desc), up to ``pages`` pages."""
    if not api_key:
        raise UmaMoeError("An uma.moe API key is required for rental search.", 400)
    pages = max(1, min(int(pages), MAX_PAGES))
    http = session or requests
    headers = {
        "Accept": "application/json",
        "X-API-Key": api_key,
        "User-Agent": "uma-parent-tool",
    }
    items: list[dict] = []
    for page in range(pages):
        params: dict[str, object] = {
            "page": page,
            "limit": PAGE_SIZE,
            "search_type": "inheritance",
            "max_follower_num": 999,  # 999 = can still receive friend requests
            "sort_by": sort_by,
            "sort_order": "desc",
        }
        if min_white_count:
            params["min_white_count"] = int(min_white_count)
        if min_main_white_count:
            params["min_main_white_count"] = int(min_main_white_count)
        if player_chara_id:
            # The uma to train: uma.moe then reports affinity_score for it.
            params["player_chara_id"] = int(player_chara_id)

        try:
            res = http.get(SEARCH_URL, params=params, headers=headers, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise UmaMoeError("Could not reach uma.moe: {error}.", error=e.__class__.__name__) from e

        if res.status_code in (401, 403):
            raise UmaMoeError("uma.moe refused the request: check your API key.", 401)
        if res.status_code == 429:
            raise UmaMoeError("uma.moe rate limit reached: wait a bit and retry.", 429)
        if res.status_code != 200:
            raise UmaMoeError("uma.moe answered with HTTP {code}.", code=res.status_code)
        try:
            data = res.json()
        except ValueError as e:
            raise UmaMoeError("uma.moe sent a response that is not JSON.") from e

        batch = data.get("items") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            raise UmaMoeError("Unexpected response format from uma.moe.")
        items.extend(i for i in batch if isinstance(i, dict))

        total_pages = data.get("total_pages")
        if len(batch) < PAGE_SIZE or (isinstance(total_pages, int) and page + 1 >= total_pages):
            break
    return items
