"""Background download/link-extraction worker built on yt-dlp."""

import os
import re

from PyQt6.QtCore import QThread, pyqtSignal
import yt_dlp

# Quality choices shown in the UI, mapped to yt-dlp format selectors.
QUALITY_PRESETS = {
    "Best (video+audio)": "bestvideo*+bestaudio/best",
    "2160p (4K)": "bestvideo[height<=2160]+bestaudio/best[height<=2160]",
    "1440p": "bestvideo[height<=1440]+bestaudio/best[height<=1440]",
    "1080p": "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
    "720p": "bestvideo[height<=720]+bestaudio/best[height<=720]",
    "480p": "bestvideo[height<=480]+bestaudio/best[height<=480]",
    "360p": "bestvideo[height<=360]+bestaudio/best[height<=360]",
    "Audio only (MP3)": "bestaudio/best",
}

_ILLEGAL_CHARS = re.compile(r'[<>:"/\\|?*]')


def sanitize_filename(name: str) -> str:
    return _ILLEGAL_CHARS.sub("_", name).strip()


class DownloadWorker(QThread):
    """Runs a single yt-dlp job (download or link-grab-only) off the UI thread."""

    status = pyqtSignal(str)              # human readable status text
    progress = pyqtSignal(float, str, str)  # percent, speed, eta
    title_known = pyqtSignal(str)         # video title once resolved
    links_ready = pyqtSignal(list)        # list of (label, direct_url) for link-grab mode
    finished_ok = pyqtSignal(str)         # success message
    finished_err = pyqtSignal(str)        # error message

    def __init__(self, url: str, out_dir: str, quality_label: str,
                 grab_links_only: bool = False, download_playlist: bool = False,
                 embed_subs: bool = False, embed_thumbnail: bool = False, parent=None):
        super().__init__(parent)
        self.url = url
        self.out_dir = out_dir
        self.quality_label = quality_label
        self.grab_links_only = grab_links_only
        self.download_playlist = download_playlist
        self.embed_subs = embed_subs
        self.embed_thumbnail = embed_thumbnail
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def _progress_hook(self, d):
        if self._cancelled:
            raise yt_dlp.utils.DownloadError("Cancelled by user")
        if d["status"] == "downloading":
            title = d.get("info_dict", {}).get("title")
            if title:
                self.title_known.emit(title)
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            downloaded = d.get("downloaded_bytes", 0)
            pct = (downloaded / total * 100) if total else 0.0
            speed = d.get("_speed_str", "") or ""
            eta = d.get("_eta_str", "") or ""
            self.progress.emit(pct, speed, eta)
        elif d["status"] == "finished":
            self.status.emit("Merging/post-processing...")

    def _build_opts(self):
        os.makedirs(self.out_dir, exist_ok=True)
        outtmpl = os.path.join(self.out_dir, "%(title).150B [%(id)s].%(ext)s")

        opts = {
            "outtmpl": outtmpl,
            "noplaylist": not self.download_playlist,
            "progress_hooks": [self._progress_hook],
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": False,
            "merge_output_format": "mp4",
        }

        if self.quality_label == "Audio only (MP3)":
            opts["format"] = QUALITY_PRESETS[self.quality_label]
            opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]
        else:
            opts["format"] = QUALITY_PRESETS.get(self.quality_label, QUALITY_PRESETS["Best (video+audio)"])
            postprocessors = []
            if self.embed_subs:
                opts["writesubtitles"] = True
                opts["subtitleslangs"] = ["en"]
                postprocessors.append({"key": "FFmpegEmbedSubtitle"})
            if self.embed_thumbnail:
                opts["writethumbnail"] = True
                postprocessors.append({"key": "EmbedThumbnail"})
            if postprocessors:
                opts["postprocessors"] = postprocessors

        return opts

    def run(self):
        try:
            if self.grab_links_only:
                self._run_grab_links()
            else:
                self._run_download()
        except yt_dlp.utils.DownloadError as e:
            self.finished_err.emit(str(e))
        except Exception as e:  # noqa: BLE001 - surface any failure to the UI
            self.finished_err.emit(f"Unexpected error: {e}")

    def _run_download(self):
        opts = self._build_opts()
        self.status.emit("Fetching info...")
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([self.url])
        self.finished_ok.emit("Download complete")

    def _run_grab_links(self):
        self.status.emit("Extracting stream links...")
        opts = {"quiet": True, "no_warnings": True, "noplaylist": not self.download_playlist}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(self.url, download=False)

        entries = info["entries"] if "entries" in info and info["entries"] else [info]
        results = []
        for entry in entries:
            if entry is None:
                continue
            title = entry.get("title", "Untitled")
            formats = entry.get("formats") or ([entry] if entry.get("url") else [])
            for f in formats:
                direct_url = f.get("url")
                if not direct_url:
                    continue
                height = f.get("height")
                ext = f.get("ext", "")
                acodec = f.get("acodec")
                vcodec = f.get("vcodec")
                kind = "audio" if vcodec in (None, "none") else (f"{height}p" if height else "video")
                label = f"{title} - {kind} ({ext})"
                results.append((label, direct_url))

        self.links_ready.emit(results)
        self.finished_ok.emit(f"Found {len(results)} stream link(s)")
