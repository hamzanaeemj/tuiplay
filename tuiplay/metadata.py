"""Reading tags, technical info and cover art into a Track."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

import mutagen
from mutagen.mp3 import MP3
from PIL import Image

from .colors import DEFAULT_THEME, Theme, extract_theme
from .cover import folder_cover, generated_cover

ID3_LABELS = [
    ("TPE2", "Album artist"), ("TDRC", "Year"), ("TYER", "Year"), ("TCON", "Genre"),
    ("TRCK", "Track"), ("TPOS", "Disc"), ("TCOM", "Composer"), ("TPE3", "Conductor"),
    ("TPUB", "Label"), ("TBPM", "BPM"), ("TKEY", "Key"), ("TLAN", "Language"),
    ("TSRC", "ISRC"), ("TCOP", "Copyright"), ("TENC", "Encoded by"), ("TSSE", "Encoder"),
]
EASY_LABELS = [
    ("albumartist", "Album artist"), ("date", "Year"), ("genre", "Genre"),
    ("tracknumber", "Track"), ("discnumber", "Disc"), ("composer", "Composer"),
    ("organization", "Label"), ("bpm", "BPM"), ("copyright", "Copyright"),
]


@dataclass
class Track:
    path: Path
    title: str
    artist: str
    album: str
    meta: list = field(default_factory=list)   # [(label, value)] in display order
    duration: float = 0.0
    cover: Image.Image | None = None
    has_art: bool = False
    theme: Theme = DEFAULT_THEME


def _read_mp3(path: Path, out: dict):
    audio = MP3(path)
    info, tags = audio.info, audio.tags

    def txt(key):
        f = tags.get(key) if tags else None
        return "; ".join(str(x) for x in f.text) if f is not None and getattr(f, "text", None) else ""

    out["title"] = txt("TIT2") or out["title"]
    out["artist"] = txt("TPE1") or out["artist"]
    out["album"] = txt("TALB") or out["album"]
    seen = set()
    for key, label in ID3_LABELS:
        v = txt(key)
        if v and label not in seen and not (label == "Album artist" and v == out["artist"]):
            out["meta"].append((label, v))
            seen.add(label)
    if tags:
        for f in tags.getall("COMM"):
            t = " ".join(str(x) for x in f.text).strip()
            if t:
                out["meta"].append(("Comment", t.replace("\n", " ")))
                break
        for f in tags.getall("USLT"):
            n = len([ln for ln in str(f.text).splitlines() if ln.strip()])
            if n:
                out["meta"].append(("Lyrics", f"embedded ({n} lines)"))
                break
        pics = tags.getall("APIC")
        if pics:
            pic = next((p for p in pics if p.type == 3), pics[0])
            out["cover"] = Image.open(io.BytesIO(pic.data)).convert("RGB")
    mode = getattr(getattr(info, "bitrate_mode", None), "name", "")
    out["tech"] = ["MP3", f"{info.bitrate // 1000} kbps" + (f" {mode}" if mode in ("VBR", "ABR") else "")]
    return info


def _read_generic(path: Path, out: dict):
    easy = mutagen.File(path, easy=True)
    info = easy.info if easy else None

    def etxt(k):
        v = easy.get(k) if easy else None
        return "; ".join(v) if v else ""

    out["title"] = etxt("title") or out["title"]
    out["artist"] = etxt("artist") or out["artist"]
    out["album"] = etxt("album") or out["album"]
    for key, label in EASY_LABELS:
        v = etxt(key)
        if v and not (label == "Album artist" and v == out["artist"]):
            out["meta"].append((label, v))
    if path.suffix.lower() == ".flac":
        from mutagen.flac import FLAC
        pics = FLAC(path).pictures
        if pics:
            out["cover"] = Image.open(io.BytesIO(pics[0].data)).convert("RGB")
    out["tech"] = [path.suffix[1:].upper()]
    if info is not None and getattr(info, "bitrate", 0):
        out["tech"].append(f"{info.bitrate // 1000} kbps")
    return info


def read_track(path: Path) -> Track:
    out = dict(title=path.stem, artist="Unknown Artist", album="Unknown Album",
               meta=[], cover=None, tech=[])
    duration = 0.0
    try:
        info = _read_mp3(path, out) if path.suffix.lower() == ".mp3" else _read_generic(path, out)
        if info is not None:
            duration = float(info.length)
            if getattr(info, "sample_rate", 0):
                out["tech"].append(f"{info.sample_rate / 1000:g} kHz")
            ch = getattr(info, "channels", 0)
            if ch:
                out["tech"].append({1: "Mono", 2: "Stereo"}.get(ch, f"{ch} ch"))
    except Exception:
        pass  # unreadable tags: fall back to filename + generated cover

    if out["tech"]:
        out["meta"].append(("Format", " · ".join(out["tech"])))
    try:
        out["meta"].append(("Size", f"{path.stat().st_size / 1e6:.1f} MB"))
    except OSError:
        pass

    cover = out["cover"] or folder_cover(path)
    has_art = cover is not None
    if cover is None:
        cover = generated_cover(f"{out['artist']}|{out['album']}|{out['title']}")
    return Track(path, out["title"], out["artist"], out["album"], out["meta"],
                 duration, cover, has_art, extract_theme(cover))


@dataclass(frozen=True)
class Summary:
    """Cheap per-file info for queue lists (no cover decoding)."""
    title: str
    artist: str
    duration: float | None


def read_summary(path: Path) -> Summary:
    title, artist, dur = path.stem, "", None
    try:
        if path.suffix.lower() == ".mp3":
            a = MP3(path)
            dur = float(a.info.length)
            t = a.tags
            if t:
                def txt(k):
                    f = t.get(k)
                    return "; ".join(str(x) for x in f.text) if f is not None and getattr(f, "text", None) else ""
                title, artist = txt("TIT2") or title, txt("TPE1")
        else:
            f = mutagen.File(path, easy=True)
            if f is not None:
                dur = float(f.info.length)
                title = "; ".join(f.get("title", [])) or title
                artist = "; ".join(f.get("artist", []))
    except Exception:
        pass
    return Summary(title, artist, dur)
