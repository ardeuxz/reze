"""Download user-supplied, public HTTPS video files into Reze's local project library."""
from email.message import Message
import ipaddress
import re
import socket
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from app.core.storage import LocalStorage

MAX_SOURCE_UPLOAD_BYTES = 20 * 1024 * 1024 * 1024
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
_MIME_EXT = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/x-matroska": ".mkv",
             "video/webm": ".webm", "video/x-msvideo": ".avi", "video/x-m4v": ".m4v"}


def _validate_url(value: str) -> str:
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError as exc:
        raise ValueError("That video link is not a valid HTTPS URL.") from exc
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use a public HTTPS video link without embedded credentials.")
    if port not in (None, 443):
        raise ValueError("Video links must use the standard HTTPS port.")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("Reze only downloads from public internet hosts.")
    try:
        addresses = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except (OSError, ValueError) as exc:
        raise ValueError("Reze could not resolve that public video link.") from exc
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Reze only downloads from public internet hosts.")
    return value


class _PublicRedirects(HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _google_drive_download_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.hostname not in {"drive.google.com", "www.drive.google.com"}:
        return value
    file_id = re.search(r"/file/d/([\w-]+)", parsed.path)
    ident = file_id.group(1) if file_id else parse_qs(parsed.query).get("id", [None])[0]
    if not ident:
        return value
    return "https://drive.google.com/uc?" + urlencode({"export": "download", "id": ident})


def download_video(value: str, storage: LocalStorage, pid: str) -> tuple[str, str, int]:
    """Fetch one video object only; HTML/login pages and streaming playlists are not accepted."""
    url = _google_drive_download_url(value.strip())
    _validate_url(url)
    request = Request(url, headers={"User-Agent": "RezeLocal/1.0", "Accept": "video/*,application/octet-stream;q=0.9"})
    opener = build_opener(_PublicRedirects())
    try:
        response = opener.open(request, timeout=30)
    except HTTPError as exc:
        raise ValueError(f"The video host returned HTTP {exc.code}. Open the link in your browser to check access.") from exc
    except URLError as exc:
        raise ValueError(f"Reze could not download that link: {exc.reason}") from exc
    with response:
        content_type = response.headers.get_content_type().lower()
        disposition = Message()
        disposition["content-disposition"] = response.headers.get("Content-Disposition", "")
        supplied_name = disposition.get_filename()
        final_url = response.geturl()
        url_name = PurePosixPath(urlsplit(final_url).path).name
        filename = str(supplied_name or url_name or "")
        filename = PurePosixPath(filename.replace("\\", "/")).name
        ext = PurePosixPath(filename).suffix.lower()
        if ext not in VIDEO_EXT:
            ext = _MIME_EXT.get(content_type, "")
        if content_type.startswith(("text/", "application/json")) or (
            not content_type.startswith("video/") and not (content_type == "application/octet-stream" and ext in VIDEO_EXT)
        ):
            raise ValueError("That link opened a web page instead of a downloadable video. For Whop or private Drive pages, open the link in your browser, download the file, then drag it into Reze.")
        if ext not in VIDEO_EXT:
            raise ValueError("The downloaded file is not a supported video type.")
        stem = re.sub(r'[<>:"|?*\x00-\x1f]', "_", PurePosixPath(filename).stem)[:140].rstrip(" .") or "campaign-video"
        safe_name = f"{stem}{ext}"
        length = response.headers.get("Content-Length")
        if length and length.isdecimal() and int(length) > MAX_SOURCE_UPLOAD_BYTES:
            raise ValueError("Video downloads are limited to 20 GiB.")
        rel = f"uploads/{pid}/{uuid4().hex}_{safe_name}"
        destination = storage.ensure_parent(rel)
        temporary = destination.with_name(destination.name + ".downloading")
        size = 0
        signature = bytearray()
        try:
            with temporary.open("xb") as output:
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_SOURCE_UPLOAD_BYTES:
                        raise ValueError("Video downloads are limited to 20 GiB.")
                    if len(signature) < 16:
                        signature.extend(chunk[:16 - len(signature)])
                    output.write(chunk)
            if not size:
                raise ValueError("The downloaded video was empty.")
            valid_header = ((ext in {".mp4", ".mov", ".m4v"} and b"ftyp" in signature[:16]) or
                            (ext in {".mkv", ".webm"} and signature.startswith(b"\x1a\x45\xdf\xa3")) or
                            (ext == ".avi" and signature.startswith(b"RIFF") and signature[8:12] == b"AVI "))
            if not valid_header:
                raise ValueError("The downloaded response did not look like a supported video file.")
            temporary.replace(destination)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
    return str(destination.resolve()), safe_name, size


MAX_LINK_DURATION_S = 3 * 3600


def display_name(path: str) -> str:
    """File stem without the 32-hex id Reze prefixes to uploads and downloads ("<id>_Title.mp4" -> "Title")."""
    stem = PurePosixPath(str(path).replace("\\", "/")).stem
    head, sep, tail = stem.partition("_")
    return tail if sep and len(head) == 32 and all(c in "0123456789abcdef" for c in head) and tail else stem  # longer videos take hours to transcribe on this laptop


def is_direct_file(url: str) -> bool:
    parsed = urlsplit(url.strip())
    return (parsed.hostname or "").endswith("drive.google.com") or \
        PurePosixPath(parsed.path).suffix.lower() in VIDEO_EXT


def fetch_link(url: str, storage: LocalStorage, pid: str, ffmpeg_dir: str | None,
               progress=lambda f: None, check_cancel=lambda: None) -> tuple[str, str, int, str]:
    """One pasted video page (YouTube, TikTok, Instagram, X, Vimeo, Twitch VODs and other yt-dlp sites) -> local MP4.
    Returns (path, file name, bytes, title). Never follows playlists or channels; no account, cookies or API key."""
    url = url.strip()
    if is_direct_file(url):
        path, name, size = download_video(url, storage, pid)
        return path, name, size, PurePosixPath(name).stem
    _validate_url(url)
    import yt_dlp

    folder = storage.abs_path(f"uploads/{pid}")
    folder.mkdir(parents=True, exist_ok=True)
    ident = uuid4().hex

    def hook(d: dict) -> None:
        check_cancel()  # raising inside the hook stops yt-dlp and leaves only .part files, removed below
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if d.get("status") == "downloading" and total:
            progress(min(0.99, d.get("downloaded_bytes", 0) / total))

    def too_long(info: dict, *, incomplete: bool) -> str | None:
        if info.get("is_live"):
            return "Live streams can't be clipped until they have ended."
        if (info.get("duration") or 0) > MAX_LINK_DURATION_S:
            return "That video is longer than 3 hours; trim or split it first."
        return None

    opts = {
        # H.264 + AAC up to 1080p: fast to decode for proxies and renders; falls back to the best single file
        "format": "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4", "outtmpl": str(folder / f"{ident}_%(title).80B.%(ext)s"),
        "windowsfilenames": True, "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True,
        "max_filesize": MAX_SOURCE_UPLOAD_BYTES, "match_filter": too_long, "progress_hooks": [hook],
        "js_runtimes": {"node": {}},  # YouTube needs a JS runtime for its signatures; Node is already installed
    }
    if ffmpeg_dir:
        opts["ffmpeg_location"] = ffmpeg_dir

    def cleanup() -> None:
        for leftover in folder.glob(f"{ident}_*"):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass  # still held by a download thread; the next start-up scan or the owner can remove it

    try:
        # Look before downloading: "noplaylist" only covers video links that also carry a list, so a bare
        # playlist or channel link would otherwise download every video in it.
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": "in_playlist",
                               "noplaylist": True, "js_runtimes": {"node": {}}}) as probe:
            head = probe.extract_info(url, download=False, process=False)
        if head and head.get("_type") in ("playlist", "multi_video"):
            raise ValueError("Paste a link to one video, not a playlist or channel.")
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as exc:
        cleanup()
        msg = str(exc).replace("ERROR: ", "")
        if "Sign in" in msg or "private" in msg.lower() or "login" in msg.lower():
            msg = "That video needs a sign-in. Download it yourself, then drop the file into Reze."
        raise ValueError(msg[:300]) from exc
    except BaseException:
        cleanup()
        raise
    if info is None or info.get("_type") == "playlist":
        raise ValueError("Paste a link to one video, not a playlist or channel.")
    if (reason := too_long(info, incomplete=False)):
        raise ValueError(reason)
    files = [Path(d["filepath"]) for d in info.get("requested_downloads") or [] if d.get("filepath")]
    if not files or not files[0].is_file():
        raise ValueError("The download finished without a video file.")
    progress(1.0)
    return str(files[0].resolve()), files[0].name, files[0].stat().st_size, str(info.get("title") or files[0].stem)
