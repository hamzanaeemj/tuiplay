# tuiplay

A spotify_player-inspired terminal player for local files: ASCII cover art, full
metadata, a live spectrum equalizer, and a colour theme taken from the artwork.

    pip install -r requirements.txt
    python -m tuiplay song.mp3            # or: pip install . && tuiplay song.mp3
    python -m tuiplay ~/Music/Album --mode blocks --repeat

Keys: `space` pause · `← →` seek 5s · `↑ ↓` volume · `n/p` next/prev · `a` art style · `r` repeat · `q` quit

## Layout

| module            | responsibility                                                     |
|-------------------|--------------------------------------------------------------------|
| `config.py`       | shared constants (FPS, sample rate, extensions)                    |
| `colors.py`       | colour maths, `Theme`, theme extraction from an image              |
| `cover.py`        | generated fallback artwork, folder-cover lookup                    |
| `metadata.py`     | `Track` + tag/cover reading (mutagen)                              |
| `art.py`          | image -> ASCII / half-block / mono segments                        |
| `spectrum.py`     | FFT analyser + equalizer bar rows (no I/O)                         |
| `audio.py`        | decoding + playback engine (miniaudio)                             |
| `terminal.py`     | raw key input and the diff-based screen writer                     |
| `ui.py`           | pure rendering: `ViewState` + `Layout` -> lines of `Segment`s      |
| `library.py`      | expands files/folders into a play queue                            |
| `app.py`          | controller: state, key handling, main loop                         |
| `cli.py`          | argument parsing / entry point                                     |

Dependencies point one way: `cli -> app -> {ui, terminal, audio, spectrum, metadata, art}`
and everything leaf-level (`colors`, `config`) knows nothing about the rest, so each piece
can be tested or swapped on its own (e.g. a different audio backend only touches `audio.py`).

## Tests

    pip install pytest && pytest
