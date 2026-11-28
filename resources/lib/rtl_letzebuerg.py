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


def get_livestreams(radio=False, raw_items=None):
    """Return a dict of TV (radio=False) or radio (radio=True) livestreams sorted by channel."""
    if raw_items is None:
        raw_items = fetch_raw_livestreams()

    livestreams = {}

    for item in raw_items:
        if not isinstance(item, dict) or item.get("type") != "livestream":
            continue

        channel_id = item.get("channel_id")
        if not channel_id:
            continue

        if radio:
            playback = item.get("audio_playback") or {}
            hls = playback.get("hls")
            mp3 = playback.get("mp3")
            url = hls or mp3
            if not url:
                continue
            drm = None
            is_hls = bool(hls)
            mimetype = "application/vnd.apple.mpegurl" if hls else "audio/mpeg"
        else:
            playback = item.get("video_playback") or {}
            url = playback.get("hls")
            if not url:
                continue
            drm = playback.get("drm")
            is_hls = True
            mimetype = "application/vnd.apple.mpegurl"

        livestreams[channel_id] = {
            "channel_id": channel_id,
            "channel": item.get("channel"),
            "description": item.get("description") or item.get("tagline"),
            "image_url": item.get("image_url"),
            "image_square_url": item.get("image_square_url"),
            "url": url,
            "drm": drm,
            "is_hls": is_hls,
            "mimetype": mimetype,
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

    return {
        "label": label,
        "art": {
            "icon": square or ICON,
            "thumb": square or cover,
            "landscape": cover,
            "fanart": cover,
        },
        "videoinfotag": {
            "title": label,
            "plot": stream["description"],
        },
    }


@kaster.folder
def root(folder, content_type=""):
    if content_type == "video":
        channels(folder, media="tv")
        return
    if content_type == "audio":
        channels(folder, media="radio")
        return

    art = {"icon": ICON, "thumb": ICON}
    folder.add_link({"label": "Télé", "art": art}, channels, media="tv")
    folder.add_link({"label": "Radio", "art": art}, channels, media="radio")


@kaster.folder
def channels(folder, media="tv"):
    is_radio = media == "radio"

    folder.content = "videos"
    folder.category = "Radio" if is_radio else "Télé"

    for channel_id, stream in get_livestreams(radio=is_radio).items():
        folder.add_link(
            item(stream),
            play,
            channel_id=channel_id,
            media=media,
        )


@kaster.playable
def play(channel_id="", media="tv"):
    stream = get_livestreams(radio=media == "radio").get(channel_id)

    if stream is None:
        raise ValueError("Dëse Sender ass net disponibel.")

    use_isa = stream["is_hls"] and kaster.check_inputstream("hls")

    return {
        **item(stream),
        "path": stream["url"],
        "mimetype": stream["mimetype"],
        "properties": {"inputstream": "inputstream.adaptive"} if use_isa else None,
    }


def run():
    kaster.run(root)


if __name__ == "__main__":
    run()
