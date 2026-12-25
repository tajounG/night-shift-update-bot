import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import bot

GAME = {"name": "Test Game", "rootPlaceId": 111, "updated": "2026-01-02T10:00:00.123Z"}
NOW = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)
CONFIG = {
    "place_id": 111, "ping_role_id": "222", "bot_name": "Bot", "bot_avatar_url": None,
    "color": "#6C4BFF", "default_text": "Default", "settle_minutes": 10,
}


class LogicTests(unittest.TestCase):
    def test_time_decimals(self):
        self.assertEqual(bot.parse_time("2026-01-02T10:00:00Z").microsecond, 0)
        self.assertEqual(bot.parse_time("2026-01-02T10:00:00.78Z").microsecond, 780000)
        self.assertEqual(bot.parse_time("2026-01-02T10:00:00.1234567Z").microsecond, 123456)

    def test_decide(self):
        old = {"updated": "2026-01-01T00:00:00Z"}
        self.assertEqual(bot.decide(None, GAME["updated"], NOW, 10), "baseline")
        self.assertEqual(bot.decide({"updated": GAME["updated"]}, GAME["updated"], NOW, 10), "nothing")
        self.assertEqual(bot.decide(old, "2026-01-02T11:55:00Z", NOW, 10), "wait")
        self.assertEqual(bot.decide(old, GAME["updated"], NOW, 10), "announce")

    def test_notes(self):
        self.assertEqual(bot.clean_notes("// hint\n\n- New map\n"), "- New map")
        self.assertLessEqual(len(bot.clean_notes("x" * 9000)), bot.MAX_NOTES_LENGTH)

    def test_only_chosen_role_can_be_pinged(self):
        message = bot.build_message(GAME, "@everyone hi", CONFIG)
        self.assertEqual(message["allowed_mentions"], {"parse": [], "roles": ["222"]})
        self.assertEqual(message["content"], "<@&222>")

    def test_unset_place_id(self):
        for bad in (None, 0, "111", True):
            with self.assertRaises(bot.BotError):
                bot.check_config({**CONFIG, "place_id": bad})


class TikTokTests(unittest.TestCase):
    def test_links(self):
        full = "https://www.tiktok.com/@graveyardshiftstudios/video/123"
        self.assertEqual(bot.clean_tiktok_url(full + "?_r=1&_t=abc"), full)
        self.assertEqual(bot.clean_tiktok_url("https://vm.tiktok.com/ZM123/"), "https://vm.tiktok.com/ZM123")
        self.assertEqual(bot.clean_tiktok_url("https://www.tiktok.com/t/ZT123/"), "https://www.tiktok.com/t/ZT123")
        for bad in ("", "hello", "http://www.tiktok.com/t/a", "https://eviltiktok.com/t/a",
                    "https://vm.tiktok.com/", "https://www.tiktok.com/@graveyardshiftstudios?_r=1",
                    "https://vm.tiktok.com/a @everyone"):
            with self.assertRaises(bot.BotError, msg=bad):
                bot.clean_tiktok_url(bad)

    def test_message(self):
        message = bot.build_tiktok_message("https://vm.tiktok.com/a", CONFIG)
        self.assertEqual(message["allowed_mentions"], {"parse": []})


class RunTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.config, self.notes, self.state = root / "c.json", root / "n.txt", root / "state.json"
        self.config.write_text(json.dumps(CONFIG))
        self.notes.write_text("- New map")
        self.game = dict(GAME)
        self.posts = []
        self.fail_post = False

        def fake(url, body=None):
            if "/universe" in url and body is None and "places" in url:
                return {"universeId": 5}
            if body is None:
                return {"data": [self.game]}
            if self.fail_post:
                raise bot.BotError("down")
            self.posts.append(body)

        for patch in (
            mock.patch.object(bot, "CONFIG_FILE", self.config),
            mock.patch.object(bot, "NOTES_FILE", self.notes),
            mock.patch.object(bot, "STATE_FILE", self.state),
            mock.patch.object(bot, "request_json", fake),
            mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/1/x"}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_full_cycle(self):
        bot.run(False)
        bot.run(False)
        self.assertEqual(self.posts, [])
        self.game["updated"] = "2026-01-03T10:00:00Z"
        bot.run(False)
        bot.run(False)
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(self.posts[0]["embeds"][0]["description"], "- New map")
        self.game["updated"] = "2026-01-04T10:00:00Z"
        bot.run(False)
        self.assertEqual(self.posts[1]["embeds"][0]["description"], "Default")

    def test_failed_post_is_tried_again(self):
        bot.run(False)
        self.game["updated"] = "2026-01-03T10:00:00Z"
        self.fail_post = True
        with self.assertRaises(bot.BotError):
            bot.run(False)
        self.fail_post = False
        bot.run(False)
        self.assertEqual(len(self.posts), 1)

    def test_test_mode_pings_nobody_and_saves_nothing(self):
        bot.run(True)
        self.assertEqual(self.posts[0]["allowed_mentions"]["roles"], [])
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main()
