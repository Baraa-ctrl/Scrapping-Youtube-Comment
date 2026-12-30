"""Unit test untuk scrape_news_comments.py menggunakan mock HTTP response."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import scrape_news_comments as scraper


def _mock_response(status_code: int, json_data: dict) -> Mock:
    response = Mock()
    response.status_code = status_code
    response.ok = 200 <= status_code < 300
    response.json.return_value = json_data
    response.text = str(json_data)
    return response


class ExtractVideoIdTests(unittest.TestCase):
    def test_valid_url_formats_and_raw_id(self) -> None:
        expected = "dQw4w9WgXcQ"
        samples = [
            expected,
            f"https://www.youtube.com/watch?v={expected}",
            f"https://m.youtube.com/watch/?v={expected}&t=30s",
            f"https://youtu.be/{expected}?si=abc123",
            f"https://www.youtube.com/live/{expected}?feature=share",
            f"https://www.youtube.com/shorts/{expected}",
            f"https://www.youtube.com/embed/{expected}",
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertEqual(scraper.extract_video_id(sample), expected)

    def test_invalid_urls_raise_value_error(self) -> None:
        for bad in ["", "https://example.com/watch?v=dQw4w9WgXcQ", "https://www.youtube.com/watch?v=short"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    scraper.extract_video_id(bad)


class YouTubeApiScraperTests(unittest.TestCase):
    def test_fetch_comments_pagination_and_replies(self) -> None:
        session = Mock()
        page_1 = _mock_response(
            200,
            {
                "nextPageToken": "PAGE_2",
                "items": [
                    {
                        "snippet": {
                            "totalReplyCount": 1,
                            "topLevelComment": {
                                "id": "c1",
                                "snippet": {
                                    "authorDisplayName": "Pembaca 1",
                                    "textDisplay": "Beritanya informatif!",
                                    "likeCount": 12,
                                    "publishedAt": "2026-12-30T01:00:00Z",
                                    "updatedAt": "2026-12-30T01:00:00Z",
                                },
                            },
                        },
                        "replies": {
                            "comments": [
                                {
                                    "id": "r1",
                                    "snippet": {
                                        "authorDisplayName": "Pembaca 2",
                                        "textDisplay": "Setuju sekali.",
                                        "likeCount": 3,
                                        "publishedAt": "2026-12-30T01:05:00Z",
                                        "updatedAt": "2026-12-30T01:05:00Z",
                                    },
                                }
                            ]
                        },
                    }
                ],
            },
        )
        page_2 = _mock_response(
            200,
            {
                "items": [
                    {
                        "snippet": {
                            "totalReplyCount": 0,
                            "topLevelComment": {
                                "id": "c2",
                                "snippet": {
                                    "authorDisplayName": "Pembaca 3",
                                    "textDisplay": "Semoga cepat ditindaklanjuti.",
                                    "likeCount": 5,
                                    "publishedAt": "2026-12-30T01:10:00Z",
                                    "updatedAt": "2026-12-30T01:10:00Z",
                                },
                            },
                        }
                    }
                ]
            },
        )
        session.get.side_effect = [page_1, page_2]

        meta = {
            "video_id": "dQw4w9WgXcQ",
            "video_title": "Berita Nasional Hari Ini",
            "channel_title": "Berita TV",
        }
        comments = scraper.fetch_video_comments(
            session,
            api_key="dummy-key",
            video_meta=meta,
            max_comments=10,
            include_replies=True,
        )

        self.assertEqual(len(comments), 3)
        self.assertEqual(comments[0]["comment_id"], "c1")
        self.assertFalse(comments[0]["is_reply"])
        self.assertEqual(comments[1]["comment_id"], "r1")
        self.assertTrue(comments[1]["is_reply"])
        self.assertEqual(comments[1]["parent_id"], "c1")
        self.assertEqual(comments[2]["comment_id"], "c2")

    def test_comments_disabled_raises_structured_error(self) -> None:
        session = Mock()
        session.get.return_value = _mock_response(
            403,
            {
                "error": {
                    "message": "The video identified by the videoId parameter has disabled comments.",
                    "errors": [{"reason": "commentsDisabled"}],
                }
            },
        )
        meta = {
            "video_id": "dQw4w9WgXcQ",
            "video_title": "Berita TV",
            "channel_title": "Channel Berita",
        }
        with self.assertRaises(scraper.YouTubeAPIError) as ctx:
            scraper.fetch_video_comments(session, "dummy-key", meta)

        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.reason, "commentsDisabled")

    def test_save_results_creates_csv_and_json(self) -> None:
        sample = [
            {
                "video_id": "dQw4w9WgXcQ",
                "video_title": "Berita Pagi",
                "channel_title": "Media Berita",
                "comment_id": "c1",
                "parent_id": None,
                "is_reply": False,
                "author": "Budi",
                "text": "Berita yang bagus!",
                "like_count": 4,
                "reply_count": 0,
                "published_at": "2026-12-30T01:00:00Z",
                "updated_at": "2026-12-30T01:00:00Z",
            }
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path, json_path = scraper.save_results(sample, Path(tmpdir))
            self.assertTrue(csv_path.exists())
            self.assertTrue(json_path.exists())
            self.assertIn("Berita yang bagus!", json_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
