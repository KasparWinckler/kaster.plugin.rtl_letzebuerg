# SPDX-FileCopyrightText: 2026-present Kaspar Winckler
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import re

import kaster

ICON = os.path.join(
    kaster.get_info("path"), "resources", "images", "rtl_letzebuerg.png"
)

NEXT_DATA_RE = re.compile(
    r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL
)

CATEGORIES = {
    "video": ("Télé", "video_playback"),
    "audio": ("Radio", "audio_playback"),
}


def dig(data, *path, default=None):
    for step in path:
        try:
            if (isinstance(step, int) and isinstance(data, list)) or isinstance(
                data, dict
            ):
                data = data[step]
            else:
                return default
        except (IndexError, KeyError):
            return default
    return default if data is None else data


def fetch_raw_livestreams():
    url = "https://play.rtl.lu/live"
    with kaster.http_cache() as session:
        response = session.get(url, timeout=15)
    response.raise_for_status()

    match = NEXT_DATA_RE.search(response.text)
    if not match:
        raise ValueError("Could not find __NEXT_DATA__ payload")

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


def get_livestreams(content_type="video"):
    _, playback_key = CATEGORIES[content_type]
    livestreams = {}

    for raw in fetch_raw_livestreams():
        if not isinstance(raw, dict) or raw.get("type") != "livestream":
            continue

        channel_id = raw.get("channel_id")
        if not channel_id:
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

        livestreams[channel_id] = {
            "channel_id": channel_id,
            "channel": raw.get("channel") or raw.get("name"),
            "description": raw.get("description") or raw.get("tagline"),
            "image_url": raw.get("image_url"),
            "image_square_url": raw.get("image_square_url"),
            "format": fmt,
            "url": url,
            "drm": playback.get("drm"),
            "content_id": playback.get("content_id"),
        }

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

    return kaster.ListItem(
        label=label,
        art={
            "icon": square or ICON,
            "thumb": square or cover,
            "landscape": cover,
            "fanart": cover,
        },
        videoinfotag={
            "title": label,
            "plot": stream["description"],
        },
    )


@kaster.folder
def root(folder, content_type=""):
    if content_type in CATEGORIES:
        channels(folder, content_type=content_type)
        return

    art = {"icon": ICON, "thumb": ICON}
    for media_type, (label, _) in CATEGORIES.items():
        folder.add_link({"label": label, "art": art}, channels, content_type=media_type)


@kaster.folder
def channels(folder, content_type="video"):
    if content_type not in CATEGORIES:
        raise ValueError("Dës Kategorie ass net disponibel.")

    label, _ = CATEGORIES[content_type]
    folder.content = "videos"
    folder.category = label

    for channel_id, stream in get_livestreams(content_type).items():
        folder.add_link(
            item(stream),
            play,
            channel_id=channel_id,
            content_type=content_type,
        )


@kaster.playable
def play(channel_id="", content_type="video"):
    if content_type not in CATEGORIES:
        raise ValueError("Dës Kategorie ass net disponibel.")

    stream = get_livestreams(content_type).get(channel_id)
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
    kaster.purge_http_cache()


if __name__ == "__main__":
    run()
