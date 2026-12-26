import asyncio
import os
import subprocess
import re
import sys
import collections
from ytmusicapi import YTMusic
from core.base import ZazzService

class YtmService(ZazzService):
    """
    YouTube Music JIT Service.
    Handles surgical metadata cleaning, local vocabulary parsing, playlist unpacking, and high-fidelity PCM streaming.
    """
    def __init__(self, bot):
        super().__init__(bot)
        self.ytm = YTMusic()
        self.topic_pattern = re.compile(r"\s-\sTopic|-Topic", re.IGNORECASE)
        self.yt_id_pattern = re.compile(r"(?:v=|/)([0-9A-Za-z_-]{11})")
        self.strict_yt_id_pattern = re.compile(r"^[0-9A-Za-z_-]{11}$")
        
        # Playlist Recognition Patterns: Matches standalone playlist IDs or list parameters inside web links
        # FIXED: Removed strict 32-character length limit to support shorter user-created YTM playlists.
        self.playlist_id_pattern = re.compile(r"^([A-Za-z0-9_-]+)$")
        self.playlist_url_pattern = re.compile(r"[?&]list=([A-Za-z0-9_-]+)")
        
        # Resilient Buffer Framework
        self.frame_buffer = collections.deque()
        self.drain_mode = False
        self.is_active = False
        self.bitstream_finished = False
        self.ytdlp_process = None
        self.jit_process = None
        self.consumer_task = None
        self.stderr_task = None
        self.ytdlp_stderr_task = None

    def clean_metadata(self, text: str) -> str:
        if not text:
            return ""
        return self.topic_pattern.sub("", text).strip()

    async def process_command(self, ctx, query: str):
        """Cog-level command vocabulary router for the YouTube Music subsystem."""
        if not query or not query.strip():
            await self.dispatch_dynamic_help(ctx, target="channel")
            return

        clean_query = query.strip()
        tokens = clean_query.split()
        first_token = tokens[0].lower()

        # Intercept unified queue requests (e.g., !ytm q)
        if first_token in ["q", "queue"]:
            if hasattr(self.bot, "display_queue"):
                await self.bot.display_queue(ctx)
            return

        # Intercept service-specific private manual requests
        if first_token == "help":
            await self.dispatch_dynamic_help(ctx, target="dm")
            return

        # Direct 11-character YouTube video ID (must precede playlist ID detection)
        if self.strict_yt_id_pattern.match(clean_query):
            normalized_url = f"https://music.youtube.com/watch?v={clean_query}"
            if hasattr(self.bot, "orchestrate_playback"):
                await self.bot.orchestrate_playback(ctx, "ytm", normalized_url, instant_override=False)
            return

        # --- PLAYLIST DETECTION & FAN-OUT PROCESSING ---
        playlist_id = None
        lower_query = clean_query.lower()

        # Check scenario A: Is it an explicit standalone playlist ID?
        id_match = self.playlist_id_pattern.match(clean_query)
        # Avoid matching generic search terms or 11-char video IDs as playlist IDs
        if id_match and len(clean_query) > 11 and " " not in clean_query and "http" not in lower_query:
            playlist_id = id_match.group(1)
        else:
            # Check scenario B: Is it a URL containing a playlist parameter?
            url_match = self.playlist_url_pattern.search(clean_query)
            if url_match:
                playlist_id = url_match.group(1)

        if playlist_id:
            await self._process_playlist_unpacking(ctx, playlist_id)
            return

        # Reject malformed URLs upfront with concise DM feedback before orchestrating
        if "http" in lower_query and not self.yt_id_pattern.search(clean_query):
            await self._send_error_dm(
                ctx,
                "Invalid YouTube Music URL. Provide a valid track link, playlist link, 11-character video ID, or search query."
            )
            return

        # Forward standard text queries or single track URLs to the core orchestrator
        if hasattr(self.bot, "orchestrate_playback"):
            await self.bot.orchestrate_playback(ctx, "ytm", clean_query, instant_override=False)

    async def _send_error_dm(self, ctx, message: str):
        """Sends a concise error notice via DM without cluttering the channel UI."""
        try:
            if ctx and getattr(ctx, "author", None):
                await ctx.author.send(f"⚠️ **YTM:** {message}")
        except Exception as e:
            print(f"[WARNING] YTM failed to send error DM: {e}")

    async def _process_playlist_unpacking(self, ctx, playlist_id: str):
        """Resolves playlist tracks out-of-band and rolls them through the orchestrator sequentially."""
        status_msg = await self.send_status(ctx, "🔍 **Resolving YouTube Music playlist contents...**")
        loop = asyncio.get_event_loop()
        
        try:
            # Call get_playlist() with limit=None to retrieve all tracks from the API natively
            playlist_data = await loop.run_in_executor(
                None, lambda: self.ytm.get_playlist(playlist_id, limit=None)
            )
            
            playlist_items = playlist_data.get('tracks', []) if playlist_data else []
            
            if not playlist_items:
                await status_msg.edit(content="⚠️ Target playlist appears to be empty or private.")
                await self._send_error_dm(ctx, "Target playlist appears to be empty or private.")
                return

            await status_msg.edit(content=f"📦 **Unpacking {len(playlist_items)} tracks into the orchestrator...**")
            
            if hasattr(self.bot, "orchestrate_playback"):
                for item in playlist_items:
                    video_id = item.get('videoId')
                    if not video_id or not self.strict_yt_id_pattern.match(video_id):
                        continue
                    
                    # Package each element as a direct video ID track payload
                    track_query = f"https://music.youtube.com/watch?v={video_id}"
                    await self.bot.orchestrate_playback(ctx, "ytm", track_query, instant_override=False)
                    
                    # Yield execution briefly back to the loop to ensure clean state array insertions
                    await asyncio.sleep(0.05)
                    
            await status_msg.edit(content=f"✅ Successfully enqueued playlist contents. ({len(playlist_items)} tracks added)")
            
        except Exception as e:
            print(f"[ERROR] Playlist resolution exception: {e}")
            await status_msg.edit(content="⚠️ Failed to unpack playlist structure: Context invalid or restricted.")
            await self._send_error_dm(ctx, "Failed to unpack playlist. Check that the ID or link is valid and public.")

    async def resolve_metadata(self, query: str) -> str:
        """Pre-fetches a formatted 'Artist - Track' string for the queue UI embed display."""
        loop = asyncio.get_event_loop()
        
        if "http" in query:
            match = self.yt_id_pattern.search(query)
            if not match:
                return "Direct YouTube Music Stream"
            video_id = match.group(1)
            try:
                song_data = await loop.run_in_executor(None, self.ytm.get_song, video_id)
                details = song_data.get('videoDetails', {})
                artist = self.clean_metadata(details.get('author', 'Unknown Artist'))
                track = self.clean_metadata(details.get('title', 'Unknown Track'))
                return f"{artist} - {track}"
            except Exception:
                return "Direct YouTube Music Stream"
        else:
            try:
                search_results = await loop.run_in_executor(
                    None, lambda: self.ytm.search(query, filter="songs", limit=1)
                )
                if search_results:
                    artist = self.clean_metadata(search_results[0]['artists'][0]['name'])
                    track = self.clean_metadata(search_results[0].get('title', 'Unknown Track'))
                    return f"{artist} - {track}"
            except Exception:
                pass
        return query

    async def start_jit_worker(self, query: str):
        """JIT Initialization with High-Res metadata extraction."""
        video_id = None
        loop = asyncio.get_event_loop()
        
        await self.stop_jit_worker()
        
        self.frame_buffer.clear()
        self.bitstream_finished = False
        self.drain_mode = False
        
        if "http" in query:
            match = self.yt_id_pattern.search(query)
            if not match:
                raise ValueError("Invalid YouTube Music URL: could not extract a valid 11-character video ID.")
            video_id = match.group(1)
            try:
                song_data = await loop.run_in_executor(None, self.ytm.get_song, video_id)
                details = song_data.get('videoDetails', {})
                thumbs = details.get('thumbnail', {}).get('thumbnails', [])
                art = thumbs[-1]['url'] if thumbs else None
                if hasattr(self, 'update_metadata'):
                    self.update_metadata(
                        self.clean_metadata(details.get('author', 'Unknown Artist')),
                        self.clean_metadata(details.get('title', 'Unknown Track')),
                        cover_art=art
                    )
            except Exception:
                if hasattr(self, 'update_metadata'):
                    self.update_metadata("YouTube Music", "Direct Stream")
        else:
            search_results = await loop.run_in_executor(
                None, lambda: self.ytm.search(query, filter="songs")
            )
            if not search_results:
                raise Exception("No results found.")
            video_id = search_results[0]['videoId']
            thumbs = search_results[0].get('thumbnails', [])
            art = thumbs[-1]['url'] if thumbs else None
            if hasattr(self, 'update_metadata'):
                self.update_metadata(
                    self.clean_metadata(search_results[0]['artists'][0]['name']),
                    self.clean_metadata(search_results[0].get('title')),
                    cover_art=art
                )

        if not video_id or not self.strict_yt_id_pattern.match(video_id):
            raise ValueError(f"Invalid YouTube video ID: {video_id!r}")

        # Explicitly call sys.executable to ensure we hit the .venv python binaries,
        # pass Netscape cookies.txt when present, and enable ejs:github for deno JS challenge solving.
        # Connect yt-dlp stdout directly to ffmpeg stdin via an OS pipe with no shell invocation.
        cookies_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cookies.txt")
        ytdlp_cmd = [
            sys.executable, "-m", "yt_dlp",
            "-q", "--no-warnings",
        ]
        if os.path.isfile(cookies_path):
            ytdlp_cmd.extend(["--cookies", cookies_path])
        ytdlp_cmd.extend([
            "--remote-components", "ejs:github",
            "-f", "ba/bestaudio/best",
            "--no-playlist",
            "-o", "-",
            f"https://music.youtube.com/watch?v={video_id}",
        ])
        ffmpeg_cmd = [
            "ffmpeg",
            "-i", "pipe:0",
            "-vn",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-f", "s16le",
            "-ar", "48000",
            "-ac", "2",
            "-loglevel", "warning",
            "pipe:1",
        ]

        r_fd, w_fd = os.pipe()
        try:
            self.ytdlp_process = await asyncio.create_subprocess_exec(
                *ytdlp_cmd,
                stdout=w_fd,
                stderr=subprocess.PIPE,
            )
            os.close(w_fd)
            w_fd = -1

            self.jit_process = await asyncio.create_subprocess_exec(
                *ffmpeg_cmd,
                stdin=r_fd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            os.close(r_fd)
            r_fd = -1
        except Exception:
            if w_fd != -1:
                os.close(w_fd)
            if r_fd != -1:
                os.close(r_fd)
            await self.stop_jit_worker()
            raise

        self.is_active = True
        
        self.consumer_task = self.bot.loop.create_task(self._stream_consumer())
        self.stderr_task = self.bot.loop.create_task(self._stderr_consumer(self.jit_process, "FFMPEG"))
        self.ytdlp_stderr_task = self.bot.loop.create_task(self._stderr_consumer(self.ytdlp_process, "YT-DLP"))

    async def _stderr_consumer(self, process, label: str):
        """Asynchronously drains stderr to prevent OS deadlocks and exposes underlying subprocess crashes."""
        try:
            while self.is_active and process and process.stderr:
                line = await process.stderr.readline()
                if not line:
                    break
                decoded_line = line.decode('utf-8', errors='ignore').strip()
                if decoded_line:
                    print(f"[YTM {label}] {decoded_line}")
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[WARNING] YTM {label} stderr reader exception: {e}")

    async def _stream_consumer(self):
        """Decoupled background task pulling frames continuously from the process stdout handle."""
        try:
            await asyncio.sleep(0.25)
            
            while self.is_active and self.jit_process:
                try:
                    frame = await self.jit_process.stdout.readexactly(3840)
                    self.frame_buffer.append(frame)
                except asyncio.IncompleteReadError as e:
                    print("[SYSTEM] YouTube Music Engine: Boundary edge encountered. Tripping drainage sentinel.")
                    if e.partial:
                        padded = e.partial + b'\x00' * (3840 - len(e.partial))
                        self.frame_buffer.append(padded)
                    break

            self.drain_mode = True
            if hasattr(self.bot, "look_ahead_prime"):
                self.bot.loop.create_task(self.bot.look_ahead_prime())

            while self.frame_buffer and self.is_active:
                await asyncio.sleep(0.05)

            self.bitstream_finished = True
            
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[WARNING] YTM pipe reader exception: {e}")

    async def get_audio_frame(self):
        """Instantly yields PCM frames from the memory buffer to completely eliminate thread-blocking timeouts."""
        if not self.is_active:
            return None

        if self.frame_buffer:
            return self.frame_buffer.popleft()

        if self.bitstream_finished:
            self.is_active = False
            return None

        return b'\x00' * 3840

    async def stop_jit_worker(self):
        """Gracefully terminates active processing subprocess handles and flushes memory caches."""
        self.is_active = False
        self.bitstream_finished = True
        self.drain_mode = False
        self.frame_buffer.clear()
        
        for task_attr in ("consumer_task", "stderr_task", "ytdlp_stderr_task"):
            task = getattr(self, task_attr, None)
            if task:
                task.cancel()
                setattr(self, task_attr, None)

        terminated = False
        for proc_attr in ("ytdlp_process", "jit_process"):
            proc = getattr(self, proc_attr, None)
            if proc:
                try:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()
                    terminated = True
                except Exception:
                    pass
                setattr(self, proc_attr, None)

        if terminated:
            print("[SYSTEM] YouTube Music Worker: Terminated active pipe process infrastructure.")

    def cog_unload(self):
        asyncio.create_task(self.stop_jit_worker())
        super().cog_unload()
