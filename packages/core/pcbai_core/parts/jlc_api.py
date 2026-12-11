"""Minimal JLC Open Platform client.

JLC's documented request-signing scheme signs five newline-terminated lines::

    <HTTP METHOD>\n
    <request path including query string>\n
    <unix timestamp seconds>\n
    <32-character alphanumeric nonce>\n
    <raw request body, empty for GET>\n

The signature is ``base64(HMAC-SHA256(secret_key, string_to_sign))`` and is
sent in a ``JOP`` Authorization header with the application id, access key,
timestamp, and nonce. Component endpoint paths are configurable because this
repository has no live Open Platform access; tests use recorded transport
fixtures only and do not claim live API validation.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import string
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from pcbai_core.models import LibraryType, Part, PartSource, PriceTier

Transport = Callable[[str, str, dict[str, Any] | None, dict[str, str], bytes], dict[str, Any]]

MAX_COMPONENT_DETAIL_BATCH = 1000


class JlcOpenApiError(RuntimeError):
    """Base error for JLC Open Platform failures."""


class JlcOpenApiBusinessError(JlcOpenApiError):
    """The API returned a JSON business error such as a permission denial."""


def signature_string(
    method: str, path_with_query: str, timestamp: int | str, nonce: str, body: bytes | str = b""
) -> str:
    text_body = body.decode("utf-8") if isinstance(body, bytes) else body
    return f"{method.upper()}\n{path_with_query}\n{timestamp}\n{nonce}\n{text_body}\n"


def sign_request(
    method: str,
    path_with_query: str,
    secret_key: str,
    timestamp: int | str,
    nonce: str,
    body: bytes | str = b"",
) -> str:
    msg = signature_string(method, path_with_query, timestamp, nonce, body).encode("utf-8")
    return base64.b64encode(
        hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).digest()
    ).decode("ascii")


def authorization_header(
    app_id: str, access_key: str, timestamp: int | str, nonce: str, signature: str
) -> str:
    def quoted(value: object) -> str:
        return str(value).replace("\\", "\\\\").replace('"', '\\"')

    return (
        f'JOP appid="{quoted(app_id)}",accesskey="{quoted(access_key)}",'
        f'nonce="{quoted(nonce)}",timestamp="{quoted(timestamp)}",signature="{quoted(signature)}"'
    )


def new_nonce() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(32))


@dataclass
class JlcOpenApiClient:
    app_id: str = field(repr=False)
    access_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    base_url: str = "https://open.jlcpcb.com"
    detail_path: str = "/overseas/openapi/component/getComponentDetailByCode"
    transport: Transport | None = None

    name: str = "jlc-open-api"

    def signed_headers(
        self,
        method: str,
        path_with_query: str,
        body: bytes = b"",
        timestamp: int | None = None,
        nonce: str | None = None,
    ) -> dict[str, str]:
        timestamp = int(time.time()) if timestamp is None else timestamp
        nonce = nonce or new_nonce()
        signature = sign_request(method, path_with_query, self.secret_key, timestamp, nonce, body)
        return {
            "Authorization": authorization_header(
                self.app_id, self.access_key, timestamp, nonce, signature
            ),
            "Content-Type": "application/json",
        }

    def request(
        self, path: str, params: dict[str, Any] | None = None, method: str = "GET"
    ) -> dict[str, Any]:
        method = method.upper()
        params = params or {}
        query = urllib.parse.urlencode(params) if method == "GET" else ""
        path_with_query = path + ("?" + query if query else "")
        body = b"" if method == "GET" else json.dumps(params, separators=(",", ":")).encode("utf-8")
        headers = self.signed_headers(method, path_with_query, body)
        url = self.base_url.rstrip("/") + path_with_query
        http_status: int | None = None
        if self.transport:
            parsed = self.transport(url, method, params if method != "GET" else None, headers, body)
        else:
            request = urllib.request.Request(
                url, data=None if method == "GET" else body, headers=headers, method=method
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    parsed = json.loads(response.read().decode())
            except urllib.error.HTTPError as exc:
                http_status = exc.code
                try:
                    parsed = json.loads(exc.read().decode())
                except (UnicodeDecodeError, json.JSONDecodeError) as json_exc:
                    raise JlcOpenApiError(f"JLC Open Platform HTTP {exc.code} response was not valid JSON") from json_exc
        if not isinstance(parsed, dict):
            raise JlcOpenApiError("JLC Open Platform response was not a JSON object")
        code = parsed.get("code")
        if code is not None and str(code) != "200":
            message = parsed.get("message") or parsed.get("msg") or "request failed"
            raise JlcOpenApiBusinessError(f"JLC Open Platform API error {code}: {message}")
        if http_status is not None:
            raise JlcOpenApiError(f"JLC Open Platform HTTP {http_status} without a provider error code")
        return parsed

    def get_parts(self, lcsc_codes: list[str]) -> list[Part]:
        cleaned = [code.strip() for code in lcsc_codes if code and code.strip()]
        if not cleaned:
            raise ValueError("componentCodes must contain at least one non-empty code")
        if len(cleaned) > MAX_COMPONENT_DETAIL_BATCH:
            raise ValueError(f"componentCodes is limited to {MAX_COMPONENT_DETAIL_BATCH} codes per request")
        data = self.request(self.detail_path, {"componentCodes": cleaned}, method="POST")
        payload = data.get("data") or data.get("result") or {}
        rows: list[Any]
        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, dict):
            nested_marker = object()
            nested: Any = nested_marker
            for key in ("componentDetailResponseVOList", "componentDetailList", "list", "componentDetails", "components"):
                if key in payload:
                    nested = payload[key]
                    break
            if isinstance(nested, list):
                rows = nested
            elif nested is nested_marker:
                rows = [payload]
            else:
                rows = []
        else:
            rows = []
        parts: list[Part] = []
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or not row:
                continue
            fallback = str(row.get("componentCode") or row.get("lcsc") or (cleaned[index] if index < len(cleaned) else ""))
            parts.append(part_from_api(row, fallback))
        return parts

    def get_part(self, lcsc: str) -> Part | None:
        parts = self.get_parts([lcsc])
        return parts[0] if parts else None

    def search(
        self,
        query: str,
        limit: int = 10,
        package: str | None = None,
        part_class: str | None = None,
        in_stock: bool | None = None,
    ) -> list[Part]:
        raise NotImplementedError(
            "JLC Open Platform component lookup is detail-by-code; keyword search must use a snapshot or fixture provider"
        )


def part_from_api(row: dict[str, Any], fallback_lcsc: str = "") -> Part:
    prices = row.get("priceList") or row.get("priceRanges") or row.get("prices") or []
    tiers = []
    for p in prices:
        price = next((p[key] for key in ("price", "usd", "unitPrice", "productPrice") if p.get(key) is not None), None)
        if price is None:
            continue
        try:
            raw_end = next((p[key] for key in ("endQuantity", "endQty", "end_quantity") if p.get(key) is not None), None)
            end_qty = int(raw_end) if raw_end is not None else None
            if end_qty is not None and end_qty < 0:
                end_qty = None
            tiers.append(
                PriceTier(
                    qty=int(p.get("qty", p.get("quantity", p.get("startQuantity", p.get("startNumber", 1))))),
                    usd=float(price),
                    end_qty=end_qty,
                )
            )
        except (TypeError, ValueError):
            continue
    lib = str(row.get("libraryType") or row.get("componentLibraryType") or "Unknown")
    if lib.lower() == "base":
        lib = "Basic"
    elif lib.lower() == "preferred":
        lib = "Preferred"
    elif lib.lower() == "expand":
        lib = "Extended"
    if lib not in {"Basic", "Preferred", "Extended"}:
        lib = "Unknown"
    first_type = str(row.get("firstTypeName") or "")
    second_type = str(row.get("secondTypeName") or "")
    live_category = " / ".join(part for part in (first_type, second_type) if part)
    pin_count = row.get("pinCount") if row.get("pinCount") is not None else row.get("solderJointCount")
    return Part(
        lcsc=str(row.get("componentCode") or row.get("lcsc") or fallback_lcsc),
        mpn=str(row.get("componentModel") or row.get("mpn") or ""),
        manufacturer=str(row.get("brandName") or row.get("manufacturer") or ""),
        description=str(row.get("description") or row.get("componentDescription") or ""),
        package=str(row.get("componentSpecification") or row.get("package") or ""),
        category=str(row.get("componentType") or row.get("category") or live_category),
        library_type=LibraryType(lib),
        stock=row.get("stockCount") if row.get("stockCount") is not None else row.get("stock"),
        price_tiers=tiers,
        datasheet_url=row.get("dataManualUrl") or row.get("datasheetUrl"),
        pin_count=pin_count,
        source=PartSource(
            provider="jlc-open-api", fetched_at=datetime.now(timezone.utc), fixture=False
        ),
    )
