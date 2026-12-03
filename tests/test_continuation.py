import unittest

from ani365_bot.continuation import choose_quality, match_translation, unavailable_reason


def row(identifier, kind, name, language="ru"):
    return {"id": identifier, "typeKind": kind, "typeLang": language, "authorsSummary": name}


class StudioMatchTests(unittest.TestCase):
    def test_studio_name_variants_stay_in_the_same_kind(self):
        rows = [
            row(1, "sub", "[AniLibria]"),
            row(2, "voice", "AniLibria.TV"),
            row(3, "voice", "AniStar"),
            row(4, "voice", "AniLibria (Субтитры)"),
        ]
        chosen = match_translation(rows, kind="voice", language="ru", studio="AniLibria")
        self.assertIn(chosen["id"], (2, 4))
        self.assertEqual(chosen["typeKind"], "voice")
        self.assertEqual(match_translation(rows, kind="sub", language="ru", studio="AniLibria")["id"], 1)
        self.assertIsNone(match_translation(rows, kind="voice", language="ru", studio="Дубляжная"))

    def test_quality_steps_down_and_returns_to_the_saved_height(self):
        self.assertEqual(choose_quality([1080, 720, 480], 1080), 1080)
        self.assertEqual(choose_quality([720, 480], 1080), 720)
        self.assertEqual(choose_quality([1080, 720], 720), 720)
        self.assertIsNone(choose_quality([2160], 1080))

    def test_missing_studio_names_the_saved_kind(self):
        self.assertIn("AniLibria", unavailable_reason("voice", "AniLibria"))
        self.assertIn("Озвучка", unavailable_reason("voice", "AniLibria"))
        self.assertNotIn("Субтитры", unavailable_reason("voice", "AniLibria"))
