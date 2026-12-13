"""Probe youtubei/player with several innertube clients for caption tracks."""
from __future__ import annotations

import httpx

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
VIDEO = "jNQXAC9IVRw"

CLIENTS = [
    ("WEB", "2.20241204.01.00", None),
    ("ANDROID", "19.45.38", "ANDROID"),
    ("IOS", "19.45.4", "IOS"),
    ("TVHTML5_SIMPLY_EMBEDDED_PLAYER", "2.0", None),
    ("WEB_EMBEDDED_PLAYER", "1.20241204.01.00", None),
    ("MWEB", "2.20241204.01.00", "MWEB"),
]

with httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": UA}) as client:
    for name, version, extra in CLIENTS:
        context: dict = {"client": {"clientName": name, "clientVersion": version, "hl": "id"}}
        if extra:
            context["client"]["androidSdkVersion"] = 30
        response = client.post(
            "https://www.youtube.com/youtubei/v1/player",
            params={"key": "AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8", "prettyPrint": "false"},
            json={"context": context, "videoId": VIDEO, "contentCheckOk": True, "racyCheckOk": True},
        )
        try:
            payload = response.json()
        except ValueError:
            print(f"{name:32} {response.status_code} non-json")
            continue
        status = (payload.get("playabilityStatus") or {}).get("status")
        reason = ((payload.get("playabilityStatus") or {}).get("reason") or "")[:60]
        tracks = (
            payload.get("captions", {})
            .get("playerCaptionsTracklistRenderer", {})
            .get("captionTracks")
        )
        formats = payload.get("streamingData", {}).get("adaptiveFormats") or []
        print(
            f"{name:32} {response.status_code} status={status} tracks={None if tracks is None else len(tracks)} "
            f"formats={len(formats)} reason={reason}"
        )
