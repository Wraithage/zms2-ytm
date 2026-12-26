# zms2-ytm

YouTube Music on-demand service module for ZazzBot Music Suite 2.0 (ZMS2).

Provides song search, direct video ID and URL playback, playlist unpacking, metadata resolution, and live 48 kHz PCM audio streaming via `ytmusicapi`, `yt-dlp`, and `ffmpeg`.

## Requirements

- ZMS2 host environment (provides `core.base.ZazzService` and `disnake`)
- Python packages (installed in your ZMS2 virtual environment):
  - `ytmusicapi`
  - `yt-dlp`
- System binaries on `PATH`:
  - `ffmpeg` (decodes and normalizes audio to `s16le` 48 kHz stereo PCM with `loudnorm=I=-16:TP=-1.5:LRA=11`)
  - `deno` (used by `yt-dlp` via `--remote-components ejs:github` to solve YouTube JS challenges)

## Installation

1. Install the Python dependencies in the ZMS2 virtual environment:

   ```bash
   pip install ytmusicapi yt-dlp
   ```

2. Ensure `ffmpeg` and `deno` are installed and available on `PATH`.

3. Copy or clone this repository into your ZMS2 `services/` directory as `services/ytm/`:

   ```bash
   services/ytm/
   ├── manifest.json
   ├── help_gen.py
   └── service.py
   ```

4. Restart ZMS2 so it discovers the service from `manifest.json`.

## Optional Authentication (`cookies.txt`)

YouTube may throttle or block unauthenticated requests with 403 or bot-check errors. If `services/ytm/cookies.txt` exists (Netscape cookie format), `service.py` automatically passes `--cookies` to `yt-dlp`.

- Export cookies from your own browser session into `services/ytm/cookies.txt`.
- Restrict file permissions appropriately on your host.
- Never commit `cookies.txt` to version control.

## Usage

Commands use your ZMS2 bot prefix (shown below as `!`):

- `!ytm` — Posts the quick help embed in-channel.
- `!ytm help` — Sends the full YouTube Music command manual via DM.
- `!ytm q` or `!ytm queue` — Displays the unified ZMS2 queue.
- `!ytm <search query>` — Searches YouTube Music songs and plays or enqueues the top result (e.g. `!ytm Ozzy Osbourne Time After Time`).
- `!ytm <video_id>` — Plays or enqueues an exact 11-character YouTube video ID.
- `!ytm <playlist_id>` — Unpacks and enqueues a standalone public YouTube Music playlist ID.
- `!ytm <url>` — Plays or enqueues a YouTube Music track URL or a URL containing a `list=` playlist parameter.

Invalid URLs, empty/private playlists, and playlist resolution failures send a concise error notice to the requesting user via DM to keep the channel UI clean.

## Security & Architecture Notes

- Video IDs are validated against `^[0-9A-Za-z_-]{11}$` before playback.
- `yt-dlp` and `ffmpeg` are launched directly with `asyncio.create_subprocess_exec()` and connected over an OS pipe (`os.pipe()`). No shell is invoked.
- `yt-dlp` is invoked via `sys.executable -m yt_dlp` so it resolves inside the active ZMS2 virtual environment.
- Audio playback runs in-memory with a buffered frame reader and async `stderr` draining for both subprocesses to prevent pipe deadlocks.

## Disclaimer & Maintenance Expectations

This module is an unofficial client integration built on top of `ytmusicapi` and `yt-dlp` for self-hosted use with your own account. It does not bundle credentials, run a shared proxy, or bypass DRM.

Because YouTube frequently changes its anti-bot and extraction behavior, playback may break without warning. When that happens, updating `yt-dlp`, verifying `deno` is current, or refreshing `cookies.txt` is typically the first step. Provided as-is with no warranty and no guarantee of tracking every upstream YouTube change.

## License

MIT
