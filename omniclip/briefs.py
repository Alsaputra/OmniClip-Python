"""Campaign brief fetching, ported from App\\Services\\CampaignBriefFetcher."""
from __future__ import annotations

import html as html_lib
import ipaddress
import re
import socket
from typing import Any

import httpx

MAX_BYTES = 2_000_000
MAX_CHARACTERS = 20_000


class BriefError(RuntimeError):
    pass


def normalize_url(url: str) -> tuple[str, str]:
    url = url.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url.lstrip("/")
    match = re.match(r"^https?://docs\.google\.com/document/d/e/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
    if match:
        return f"https://docs.google.com/document/d/e/{match.group(1)}/pub?output=txt", "google_doc"
    match = re.match(r"^https?://docs\.google\.com/document/(?:u/\d+/)?d/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
    if match:
        return f"https://docs.google.com/document/d/{match.group(1)}/export?format=txt", "google_doc"
    match = re.match(r"^https?://docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
    if match:
        return f"https://docs.google.com/spreadsheets/d/{match.group(1)}/export?format=csv", "google_sheet"
    return url, "html"


def assert_public_url(url: str) -> None:
    parsed = httpx.URL(url)
    if parsed.scheme not in {"http", "https"} or not parsed.host:
        raise BriefError("Link brief harus berupa URL http/https yang valid.")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parsed.host, None)}
    except socket.gaierror as exc:
        raise BriefError(f"Host brief '{parsed.host}' tidak dapat ditemukan.") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_reserved or ip.is_link_local:
            raise BriefError("Link brief tidak boleh mengarah ke alamat internal/private.")


def clean_plain_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<script\b[^>]*>.*?</script>", " ", raw)
    raw = re.sub(r"(?is)<style\b[^>]*>.*?</style>", " ", raw)
    raw = re.sub(r"(?i)<(br|hr)\s*/?>", "\n", raw)
    raw = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|section|article)>", "\n", raw)
    text = re.sub(r"<[^>]+>", "", raw)
    text = html_lib.unescape(text)
    text = text.replace("\u00a0", " ").replace("\u200b", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def fetch(url: str) -> str:
    if not url.strip():
        raise BriefError("Link brief kosong.")
    normalized, kind = normalize_url(url)
    assert_public_url(normalized)

    try:
        response = httpx.get(
            normalized,
            headers={"User-Agent": "OmniClipBriefFetcher/1.0", "Accept": "text/html,text/plain,text/csv,*/*"},
            timeout=30,
            follow_redirects=True,
        )
    except httpx.HTTPError as exc:
        raise BriefError(f"Gagal mengambil brief: {exc}") from exc

    body = response.text
    login_wall = any(
        marker in body
        for marker in ("accounts.google.com/ServiceLogin", "Sign in - Google Accounts", "You need permission")
    )
    if login_wall:
        raise BriefError('Brief tidak dapat diakses publik. Setel akses menjadi "Anyone with the link can view".')
    if response.status_code >= 300:
        raise BriefError(f"Gagal mengambil brief (HTTP {response.status_code}). Pastikan link publik.")
    if len(body.encode("utf-8", "replace")) > MAX_BYTES:
        raise BriefError("Ukuran brief terlalu besar (maksimal 2 MB).")

    text = html_to_text(body) if kind == "html" else clean_plain_text(body)
    if not text:
        raise BriefError("Brief berhasil diunduh tetapi isinya kosong.")
    if len(text) > MAX_CHARACTERS:
        text = text[:MAX_CHARACTERS] + "\n\n[... brief dipotong karena terlalu panjang ...]"
    return text
