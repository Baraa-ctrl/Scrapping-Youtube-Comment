"""Script testing untuk mengambil komentar video berita via YouTube Data API v3.

Mendukung dua mode:
1. Dari URL / Video ID berita tertentu (--url)
2. Pencarian otomatis video berita Indonesia berdasarkan kata kunci (--query)

Simpan API key Anda di environment variable YOUTUBE_API_KEY atau file .env.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
import pandas as pd
import requests

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
NEWS_CATEGORY_ID = "25"  # YouTube category: News & Politics
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}


class YouTubeAPIError(RuntimeError):
    """Error terstruktur saat memanggil YouTube Data API v3."""

    def __init__(self, status_code: int, reason: str, message: str) -> None:
        self.status_code = status_code
        self.reason = reason
        self.message = message
        super().__init__(f"HTTP {status_code} ({reason}): {message}")


def extract_video_id(url_or_id: str) -> str:
    """Ekstrak video ID 11 karakter dari berbagai format URL YouTube atau ID langsung."""
    value = url_or_id.strip()
    if VIDEO_ID_PATTERN.fullmatch(value):
        return value

    parsed = urlparse(value)
    host = parsed.netloc.lower().split(":")[0]
    if host not in YOUTUBE_HOSTS:
        raise ValueError(f"URL bukan berasal dari YouTube atau ID tidak valid: {url_or_id}")

    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
        if VIDEO_ID_PATTERN.fullmatch(candidate):
            return candidate
        raise ValueError(f"Video ID tidak ditemukan pada URL: {url_or_id}")

    if parsed.path.rstrip("/") == "/watch":
        candidate = parse_qs(parsed.query).get("v", [""])[0]
        if VIDEO_ID_PATTERN.fullmatch(candidate):
            return candidate

    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) >= 2 and path_parts[0] in {"shorts", "live", "embed", "v"}:
        candidate = path_parts[1]
        if VIDEO_ID_PATTERN.fullmatch(candidate):
            return candidate

    raise ValueError(f"Video ID tidak ditemukan pada URL: {url_or_id}")


def _youtube_get(
    session: requests.Session,
    endpoint: str,
    params: dict[str, Any],
    api_key: str,
    timeout: int = 15,
) -> dict[str, Any]:
    """Kirim request GET ke YouTube Data API v3 dan tangani error respons secara seragam."""
    query_params = {**params, "key": api_key}
    try:
        response = session.get(f"{YOUTUBE_API_BASE}/{endpoint}", params=query_params, timeout=timeout)
    except requests.RequestException as exc:
        raise YouTubeAPIError(0, "networkError", str(exc)) from exc

    try:
        payload = response.json()
    except ValueError:
        payload = {}

    if response.ok:
        return payload

    error_info = payload.get("error", {})
    errors = error_info.get("errors", [])
    reason = errors[0].get("reason", "unknownError") if errors else "unknownError"
    message = error_info.get("message") or response.text or "Request gagal"
    raise YouTubeAPIError(response.status_code, reason, message)


def search_news_videos(
    session: requests.Session,
    api_key: str,
    query: str,
    max_videos: int = 3,
    order: str = "relevance",
) -> list[str]:
    """Cari video kategori News & Politics Indonesia berdasarkan kata kunci.

    Catatan kuota: endpoint search.list memakan 100 unit kuota per request.
    """
    max_results = max(1, min(max_videos, 50))
    payload = _youtube_get(
        session,
        "search",
        {
            "part": "snippet",
            "q": query,
            "type": "video",
            "videoCategoryId": NEWS_CATEGORY_ID,
            "regionCode": "ID",
            "relevanceLanguage": "id",
            "order": order,
            "maxResults": max_results,
        },
        api_key,
    )
    video_ids: list[str] = []
    for item in payload.get("items", []):
        video_id = item.get("id", {}).get("videoId")
        if video_id:
            video_ids.append(video_id)
    return video_ids


def get_video_metadata(
    session: requests.Session,
    api_key: str,
    video_id: str,
) -> dict[str, Any]:
    """Ambil metadata dasar dan statistik video dari endpoint videos.list (1 unit kuota)."""
    payload = _youtube_get(
        session,
        "videos",
        {"part": "snippet,statistics", "id": video_id},
        api_key,
    )
    items = payload.get("items", [])
    if not items:
        raise YouTubeAPIError(404, "videoNotFound", f"Video dengan ID '{video_id}' tidak ditemukan.")

    item = items[0]
    snippet = item.get("snippet", {})
    stats = item.get("statistics", {})
    return {
        "video_id": video_id,
        "video_title": snippet.get("title", ""),
        "channel_title": snippet.get("channelTitle", ""),
        "video_published_at": snippet.get("publishedAt", ""),
        "category_id": snippet.get("categoryId", ""),
        "comment_count": int(stats["commentCount"]) if "commentCount" in stats else None,
        "view_count": int(stats["viewCount"]) if "viewCount" in stats else None,
    }


def _build_comment_record(
    comment_item: dict[str, Any],
    video_meta: dict[str, Any],
    is_reply: bool,
    parent_id: str | None,
    reply_count: int,
) -> dict[str, Any]:
    """Ubah item komentar API YouTube menjadi dictionary datar siap analisis."""
    snippet = comment_item.get("snippet", {})
    return {
        "video_id": video_meta["video_id"],
        "video_title": video_meta["video_title"],
        "channel_title": video_meta["channel_title"],
        "comment_id": comment_item.get("id", ""),
        "parent_id": parent_id,
        "is_reply": is_reply,
        "author": snippet.get("authorDisplayName", ""),
        "text": snippet.get("textDisplay", ""),
        "like_count": int(snippet.get("likeCount", 0)),
        "reply_count": reply_count,
        "published_at": snippet.get("publishedAt", ""),
        "updated_at": snippet.get("updatedAt", ""),
    }


def fetch_video_comments(
    session: requests.Session,
    api_key: str,
    video_meta: dict[str, Any],
    max_comments: int = 100,
    order: str = "relevance",
    include_replies: bool = False,
) -> list[dict[str, Any]]:
    """Ambil komentar video via commentThreads.list dengan pagination (1 unit/halaman)."""
    comments: list[dict[str, Any]] = []
    page_token: str | None = None
    part = "snippet,replies" if include_replies else "snippet"

    while len(comments) < max_comments:
        remaining = max_comments - len(comments)
        params: dict[str, Any] = {
            "part": part,
            "videoId": video_meta["video_id"],
            "maxResults": min(100, remaining),
            "order": order,
            "textFormat": "plainText",
        }
        if page_token:
            params["pageToken"] = page_token

        payload = _youtube_get(session, "commentThreads", params, api_key)
        items = payload.get("items", [])
        if not items:
            break

        for thread in items:
            thread_snippet = thread.get("snippet", {})
            top_comment = thread_snippet.get("topLevelComment", {})
            reply_count = int(thread_snippet.get("totalReplyCount", 0))
            comments.append(
                _build_comment_record(
                    top_comment,
                    video_meta=video_meta,
                    is_reply=False,
                    parent_id=None,
                    reply_count=reply_count,
                )
            )
            if len(comments) >= max_comments:
                break

            if include_replies:
                inline_replies = thread.get("replies", {}).get("comments", [])
                for reply in inline_replies:
                    comments.append(
                        _build_comment_record(
                            reply,
                            video_meta=video_meta,
                            is_reply=True,
                            parent_id=top_comment.get("id"),
                            reply_count=0,
                        )
                    )
                    if len(comments) >= max_comments:
                        break

        page_token = payload.get("nextPageToken")
        if not page_token:
            break

    return comments


def save_results(
    comments: list[dict[str, Any]],
    output_dir: Path,
    prefix: str = "komentar_berita",
) -> tuple[Path, Path]:
    """Simpan hasil scraping ke file CSV (UTF-8 BOM untuk Excel) dan JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = output_dir / f"{prefix}_{timestamp}.csv"
    json_path = output_dir / f"{prefix}_{timestamp}.json"

    df = pd.DataFrame(comments)
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(comments, f, ensure_ascii=False, indent=2)

    return csv_path, json_path


def load_api_key() -> str:
    """Ambil YOUTUBE_API_KEY dari environment atau file .env lokal."""
    load_dotenv()
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        raise SystemExit(
            "Error: YOUTUBE_API_KEY belum diset.\n"
            "Set melalui PowerShell: $env:YOUTUBE_API_KEY='API_KEY_ANDA'\n"
            "Atau buat file .env berisi: YOUTUBE_API_KEY=API_KEY_ANDA"
        )
    return api_key


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse argumen CLI untuk testing scraper komentar berita."""
    parser = argparse.ArgumentParser(
        description="Testing scraper komentar berita YouTube menggunakan YouTube Data API v3.",
        epilog=(
            "Contoh:\n"
            "  python scrape_news_comments.py --url \"https://www.youtube.com/watch?v=VIDEO_ID\" --max-comments 100\n"
            "  python scrape_news_comments.py --query \"berita terbaru hari ini\" --max-videos 3 --max-comments 50"
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("--url", nargs="+", help="Satu atau beberapa URL / ID video berita YouTube.")
    parser.add_argument("--query", help="Kata kunci untuk mencari video berita (kategori News & Politics).")
    parser.add_argument("--max-videos", type=int, default=3, help="Jumlah video jika memakai --query (default: 3).")
    parser.add_argument("--max-comments", type=int, default=100, help="Maksimal komentar per video (default: 100).")
    parser.add_argument(
        "--order",
        choices=["relevance", "time"],
        default="relevance",
        help="Urutan komentar: relevance (teratas) atau time (terbaru).",
    )
    parser.add_argument(
        "--include-replies",
        action="store_true",
        help="Sertakan balasan (inline replies) yang tersedia dari thread komentar.",
    )
    parser.add_argument("--output-dir", default="data", help="Folder output CSV & JSON (default: data).")
    return parser.parse_args(argv)


def _resolve_target_videos(
    session: requests.Session,
    api_key: str,
    args: argparse.Namespace,
) -> list[str]:
    """Tentukan daftar video_id dari argumen CLI atau input interaktif."""
    if args.url:
        return [extract_video_id(item) for item in args.url]

    if args.query:
        print(f"Mencari hingga {args.max_videos} video berita untuk kata kunci: '{args.query}'...")
        return search_news_videos(session, api_key, args.query, max_videos=args.max_videos)

    print("Pilih mode testing:")
    print("1. Masukkan URL / ID video berita YouTube")
    print("2. Cari otomatis video berita berdasarkan kata kunci")
    choice = input("Pilihan (1/2) [1]: ").strip() or "1"

    if choice == "2":
        query = input("Kata kunci berita (contoh: berita ekonomi terkini): ").strip()
        if not query:
            raise SystemExit("Kata kunci tidak boleh kosong.")
        return search_news_videos(session, api_key, query, max_videos=args.max_videos)

    url = input("Tempelkan URL atau Video ID YouTube berita: ").strip()
    if not url:
        raise SystemExit("URL / Video ID tidak boleh kosong.")
    return [extract_video_id(url)]


def main(argv: list[str] | None = None) -> int:
    """Entry point CLI scraper pengujian YouTube Data API v3."""
    args = parse_args(argv)
    api_key = load_api_key()
    all_comments: list[dict[str, Any]] = []

    with requests.Session() as session:
        try:
            video_ids = _resolve_target_videos(session, api_key, args)
        except (ValueError, YouTubeAPIError) as exc:
            print(f"[GAGAL] {exc}", file=sys.stderr)
            return 1

        if not video_ids:
            print("Tidak ada video berita yang ditemukan.")
            return 0

        for video_id in video_ids:
            try:
                meta = get_video_metadata(session, api_key, video_id)
                print(f"\nVideo : {meta['video_title']}")
                print(f"Channel: {meta['channel_title']} | Total komentar di YT: {meta['comment_count']}")

                comments = fetch_video_comments(
                    session,
                    api_key,
                    meta,
                    max_comments=args.max_comments,
                    order=args.order,
                    include_replies=args.include_replies,
                )
                print(f"Berhasil mengambil {len(comments)} komentar.")
                all_comments.extend(comments)
            except YouTubeAPIError as exc:
                if exc.reason == "commentsDisabled":
                    print(f"[LEWATI] Kolom komentar dinonaktifkan pada video {video_id}.")
                    continue
                print(f"[ERROR API] Video {video_id}: {exc}", file=sys.stderr)
                if exc.status_code in {400, 401, 403}:
                    return 1

    if not all_comments:
        print("\nTidak ada komentar yang berhasil diambil.")
        return 0

    csv_path, json_path = save_results(all_comments, Path(args.output_dir))
    print(f"\n=== Ringkasan ({len(all_comments)} komentar) ===")
    for idx, item in enumerate(all_comments[:5], start=1):
        preview = item["text"].replace("\n", " ")[:90]
        print(f"{idx}. [{item['author']} | {item['like_count']} likes] {preview}")

    print(f"\nFile tersimpan:\n- {csv_path}\n- {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
