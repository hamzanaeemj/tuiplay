# tuiplay

A spotify_player-inspired terminal player for local files: ASCII cover art, full metadata,
a live spectrum equalizer, a colour theme taken from the artwork, shuffle / repeat and a
navigable play queue.

    pip install -r requirements.txt
    python -m tuiplay song.mp3                  # or: pip install . && tuiplay song.mp3
    python -m tuiplay ~/Music/Album --shuffle
    python -m tuiplay a.mp3 b.mp3 folder/ --mode blocks --repeat one

Options: `--mode ascii|blocks|mono`, `--volume 0-1`, `--shuffle/--no-shuffle`,
`--repeat [off|all|one]`, `--truecolor`. Volume, art style, shuffle and repeat are remembered
between runs (`~/.config/tuiplay/settings.json`); flags override them.

![tuiplay screenshot](docs/screenshot.png)
## Keys

| player page                    |                                 | queue page (`tab`)                          |                          |
|--------------------------------|---------------------------------|---------------------------------------------|--------------------------|
| `space` / `enter` pause        | `s` shuffle on/off              | `↑ ↓` / `j k` move, `PgUp PgDn`, `g G`      | select a track           |
| `← →` seek 5 s, `[ ]` 30 s     | `r` repeat off → all → one      | `enter`                                     | **play it now**          |
| `↑ ↓` / `+ -` volume, `m` mute | `tab` open the queue            | `t`                                         | **play it next**         |
| `n` next, `p` previous/restart | `a` art style, `q` quit         | `x` / `del`                                 | remove from queue        |
|                                |                                 | `J K` / `shift-↑ ↓`                         | move the track down / up |
|                                |                                 | `tab` / `esc`                               | back to the player       |

The queue page always shows the real play order, so with shuffle on you see (and can edit)
exactly what will play. `»` marks the next track, `▶` the current one, played tracks are dimmed.

## Behaviour notes

* **Shuffle** keeps the current track first and shuffles the rest; turning it off restores the
  original order and continues from the current track. When the queue wraps with repeat-all,
  it reshuffles and never plays the same track twice in a row.
* **Repeat one** loops on its own, but `n` still skips to the next track.
* **Preloading**: the next track is decoded in the background, so track changes are instant.
* Titles, artists and durations for the whole queue are read on a background thread.
* The terminal title shows "♫ Artist – Title" and is restored on exit.

## Layout

| module            | responsibility                                                     |
|-------------------|--------------------------------------------------------------------|
| `config.py`       | shared constants (FPS, sample rate, extensions)                    |
| `colors.py`       | colour maths, `Theme`, theme extraction from an image              |
| `cover.py`        | generated fallback artwork, folder-cover lookup                    |
| `metadata.py`     | `Track` / `Summary` + tag and cover reading (mutagen)              |
| `art.py`          | image -> ASCII / half-block / mono segments                        |
| `spectrum.py`     | FFT analyser + equalizer bar rows (no I/O)                         |
| `audio.py`        | decoding, playback, mute, background preloading (miniaudio)        |
| `playlist.py`     | queue logic: shuffle, repeat, play-next, move, remove (pure)       |
| `queueview.py`    | cursor / scroll state of the queue page                            |
| `library.py`      | expands files/folders; background `LibraryIndex` of titles         |
| `settings.py`     | persisted preferences                                              |
| `terminal.py`     | raw key input (arrows, PgUp, shift-arrows ...) and the diff-based screen writer |
| `ui.py`           | pure rendering: `ViewState` + `Layout` -> lines of `Segment`s      |
| `app.py`          | controller: playback state, key handling, main loop                |
| `cli.py`          | argument parsing / entry point                                     |

Dependencies point one way (`cli -> app -> {ui, terminal, audio, playlist, ...}`) and the leaf
modules (`colors`, `config`, `playlist`) know nothing about the rest, so each piece can be tested
or swapped alone.

## Tests

    pip install pytest && pytest
