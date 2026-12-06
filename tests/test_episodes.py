import unittest

from ani365_bot.episodes import availability_episode, order_episodes, whole_story_episodes

# Anime365 series 24177, «Реинкарнация безработного … Часть 2», returns this
# shape: empty type=other rows labelled «Другой N серия», then a trailer, then
# the real tv episodes 1–12 including 6.5. The other rows have no translations.
MUSHOKU_PART_2 = [
    {"id": 279016, "episodeType": "other", "episodeInt": 2, "episodeFull": "Другой 2 серия"},
    {"id": 279003, "episodeType": "other", "episodeInt": 3, "episodeFull": "Другой 3 серия"},
    {"id": 279002, "episodeType": "other", "episodeInt": 4, "episodeFull": "Другой 4 серия"},
    {"id": 279019, "episodeType": "other", "episodeInt": 5, "episodeFull": "Другой 5 серия"},
    {"id": 279017, "episodeType": "other", "episodeInt": 6, "episodeFull": "Другой 6 серия"},
    {"id": 279018, "episodeType": "other", "episodeInt": 7, "episodeFull": "Другой 7 серия"},
    {"id": 279011, "episodeType": "other", "episodeInt": 12, "episodeFull": "Другой 12 серия"},
    {"id": 279006, "episodeType": "other", "episodeInt": 13, "episodeFull": "Другой 13 серия"},
    {"id": 279009, "episodeType": "other", "episodeInt": 23, "episodeFull": "Другой 23 серия"},
    {"id": 280504, "episodeType": "preview", "episodeInt": 1, "episodeFull": "Трейлер"},
    {"id": 260582, "episodeType": "tv", "episodeInt": 1, "episodeFull": "1 серия"},
    {"id": 261108, "episodeType": "tv", "episodeInt": 2, "episodeFull": "2 серия"},
    {"id": 262169, "episodeType": "tv", "episodeInt": 3, "episodeFull": "3 серия"},
    {"id": 262513, "episodeType": "tv", "episodeInt": 4, "episodeFull": "4 серия"},
    {"id": 262623, "episodeType": "tv", "episodeInt": 5, "episodeFull": "5 серия"},
    {"id": 262801, "episodeType": "tv", "episodeInt": 6, "episodeFull": "6 серия"},
    {"id": 277201, "episodeType": "tv", "episodeInt": 6.5, "episodeFull": "6.5 серия"},
    {"id": 263343, "episodeType": "tv", "episodeInt": 7, "episodeFull": "7 серия"},
    {"id": 263675, "episodeType": "tv", "episodeInt": 8, "episodeFull": "8 серия"},
    {"id": 264020, "episodeType": "tv", "episodeInt": 9, "episodeFull": "9 серия"},
    {"id": 264282, "episodeType": "tv", "episodeInt": 10, "episodeFull": "10 серия"},
    {"id": 264817, "episodeType": "tv", "episodeInt": 11, "episodeFull": "11 серия"},
    {"id": 261705, "episodeType": "tv", "episodeInt": 12, "episodeFull": "12 серия"},
]


class EpisodeOrderTests(unittest.TestCase):
    def test_mushoku_part_2_drops_empty_other_rows_and_puts_the_trailer_last(self):
        ordered = order_episodes(MUSHOKU_PART_2)
        self.assertEqual([row["episodeFull"] for row in ordered], [
            "1 серия", "2 серия", "3 серия", "4 серия", "5 серия", "6 серия", "6.5 серия",
            "7 серия", "8 серия", "9 серия", "10 серия", "11 серия", "12 серия", "Трейлер",
        ])
        self.assertEqual(availability_episode(ordered)["id"], 261705)
        self.assertNotIn("other", {row["episodeType"] for row in ordered})
        self.assertEqual(len(whole_story_episodes(MUSHOKU_PART_2)), 12)
        self.assertNotIn(6.5, [row["episodeInt"] for row in whole_story_episodes(MUSHOKU_PART_2)])

    def test_a_normal_title_keeps_numeric_order_and_a_real_second_cour(self):
        plain = [
            {"id": 3, "episodeType": "tv", "episodeInt": 3, "episodeFull": "3 серия"},
            {"id": 1, "episodeType": "preview", "episodeInt": 1, "episodeFull": "Трейлер"},
            {"id": 2, "episodeType": "tv", "episodeInt": 1, "episodeFull": "1 серия"},
            {"id": 4, "episodeType": "tv", "episodeInt": 2, "episodeFull": "2 серия"},
        ]
        self.assertEqual([row["id"] for row in order_episodes(plain)], [2, 4, 3, 1])
        cours = [
            {"id": 13, "episodeType": "tv", "episodeInt": 13, "episodeFull": "13 серия"},
            {"id": 1, "episodeType": "tv", "episodeInt": 1, "episodeFull": "1 серия"},
            {"id": 23, "episodeType": "tv", "episodeInt": 23, "episodeFull": "23 серия"},
        ]
        self.assertEqual([row["id"] for row in order_episodes(cours)], [1, 13, 23])

    def test_other_rows_stay_when_they_are_the_only_episodes(self):
        only = [{"id": 9, "episodeType": "other", "episodeInt": 1, "episodeFull": "Другой 1 серия"}]
        self.assertEqual(order_episodes(only)[0]["id"], 9)
