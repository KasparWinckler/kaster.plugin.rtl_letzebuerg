# SPDX-FileCopyrightText: 2026-present Kaspar Winckler
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import re

import kaster

NEXT_DATA_RE = re.compile(
    r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL
)

CATEGORIES = {
    "video": ("Télé", "video_playback"),
    "audio": ("Radio", "audio_playback"),
}


def _get_category(content_type):
    if content_type not in CATEGORIES:
        raise ValueError("Dës Kategorie ass net disponibel.")
    return CATEGORIES[content_type]


def dig(data, *path, default=None):
    for step in path:
        if not isinstance(data, list | dict):
            return default
        try:
            data = data[step]
        except (IndexError, KeyError, TypeError):
            return default
    return default if data is None else data


def fetch_raw_livestreams():
    url = "https://play.rtl.lu/live"
    with kaster.HttpCache() as session:
        response = session.get(url, timeout=15)
    response.raise_for_status()

    match = NEXT_DATA_RE.search(response.text)
    if not match:
        raise ValueError("D'Livestream-Donnéeë konnten net geluede ginn.")

    data = json.loads(match.group(1))
    return dig(
        data,
        "props",
        "pageProps",
        "initialState",
        "data",
        "livestreams",
        "active",
        "items",
        default=(),
    )


def get_livestreams(content_type="video", channel_id=None):
    _, playback_key = _get_category(content_type)
    livestreams = {}

    for raw in fetch_raw_livestreams():
        if not isinstance(raw, dict) or raw.get("type") != "livestream":
            continue

        cid = raw.get("channel_id")
        if not cid or (channel_id is not None and cid != channel_id):
            continue

        playback = raw.get(playback_key) or {}
        source = next(
            (
                (fmt, playback[fmt])
                for fmt in ("dash", "hls", "mp3")
                if playback.get(fmt)
            ),
            None,
        )
        if source is None:
            continue

        fmt, url = source
        channel = raw.get("channel") or raw.get("name")
        show = raw.get("name") if raw.get("name") != channel else None
        on_air = " ".join(filter(None, (raw.get("timeslot"), show)))
        description = "\n\n".join(
            dict.fromkeys(
                filter(None, (on_air, raw.get("tagline"), raw.get("description")))
            )
        )

        stream = {
            "channel_id": cid,
            "channel": channel,
            "description": description,
            "image_url": raw.get("image_url"),
            "image_square_url": raw.get("image_square_url"),
            "format": fmt,
            "url": url,
            "drm": playback.get("drm"),
            "content_id": playback.get("content_id"),
            "radio": content_type == "audio",
        }
        if channel_id is not None:
            return {cid: stream}
        livestreams[cid] = stream

    return dict(
        sorted(
            livestreams.items(),
            key=lambda kv: (kv[1]["channel"] or "").lower(),
        )
    )


def item(stream):
    label = stream["channel"] or stream["channel_id"]
    square = stream["image_square_url"]
    cover = stream["image_url"]

    return kaster.addon_item(
        {
            "label": label,
            "art": {
                "icon": square or cover,
                "thumb": cover or square,
                "landscape": cover,
                "fanart": cover,
            },
            "properties": {
                "iptv.radio": "true" if stream["radio"] else "false",
            },
            "videoinfotag": {
                "mediatype": "video",
                "title": label,
                "plot": stream["description"] or None,
            },
        }
    )


@kaster.folder
def root(folder, content_type=""):
    if content_type in CATEGORIES:
        channels(folder, content_type=content_type)
        return

    for media_type, (label, _) in CATEGORIES.items():
        folder.add_link(kaster.addon_item(label), channels, content_type=media_type)


@kaster.folder
def channels(folder, content_type="video"):
    label, _ = _get_category(content_type)
    folder.content = "videos"
    folder.category = label

    for channel_id, stream in get_livestreams(content_type).items():
        folder.add_link(
            item(stream),
            play,
            channel_id=channel_id,
            content_type=content_type,
        )


@kaster.folder(iptv={"countries": "LU", "languages": "lb"})
def iptv(folder):
    channels(folder, content_type="video")
    channels(folder, content_type="audio")


@kaster.playable
def play(channel_id="", content_type="video"):
    _get_category(content_type)

    stream = get_livestreams(content_type, channel_id).get(channel_id)
    if stream is None:
        raise ValueError("Dëse Sender ass net disponibel.")

    fmt = stream["format"]
    url = stream["url"]
    list_item = item(stream)

    if stream["drm"]:
        raise ValueError("DRM gëtt nach net ënnerstëtzt.")
        # TODO: Implement RTL login + Widevine license flow using stream["content_id"]
        # return list_item.mpd_widevine(url, license_url=..., headers=...)

    if fmt == "dash":
        return list_item.mpd(url)

    if fmt == "hls":
        return list_item.hls(url)

    list_item.update(path=url, mimetype="audio/mpeg", contentlookup=False)
    return list_item


def run():
    kaster.run(root)
