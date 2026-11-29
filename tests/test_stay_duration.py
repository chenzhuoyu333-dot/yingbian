import unittest

from yingbian.poi import Poi, recommended_stay, stay_minutes_for


def _poi(name: str, category: str = "sight", type_text: str = "") -> Poi:
    return Poi(
        id="t",
        name=name,
        category=category,
        indoor=False,
        lng=113.3,
        lat=23.1,
        stay_min=90,
        type_text=type_text,
    )


class StayDurationTest(unittest.TestCase):
    def test_theme_park_gets_half_day(self):
        # 长隆这类：正常玩要大半天，不能 90 分钟
        for name in ("广州长隆旅游度假区", "长隆欢乐世界", "上海迪士尼乐园", "长隆野生动物世界"):
            minutes, _ = recommended_stay(_poi(name))
            self.assertGreaterEqual(minutes, 240, f"{name} 应该有至少 4 小时")

    def test_playground_type_counts_as_sight(self):
        # 高德把游乐场归在"体育休闲服务;休闲场所;游乐场"，
        # 以前这个 type 落到 other，长隆欢乐世界会被算成 45 分钟
        minutes, _ = recommended_stay(_poi("长隆欢乐世界", category="sight"))
        self.assertGreaterEqual(minutes, 240)

    def test_hotel_and_parking_are_not_half_day(self):
        # "长隆酒店""长隆1号停车场"含同样的关键词，不能被算成 4.5 小时
        for name in ("长隆酒店", "广州长隆度假区1号停车场", "长隆大厦", "汉溪长隆(地铁站)"):
            minutes, _ = recommended_stay(_poi(name, category="other"))
            self.assertLessEqual(minutes, 60, f"{name} 不该占用半天")

    def test_museum_and_park_and_temple(self):
        self.assertEqual(stay_minutes_for(_poi("广东省博物馆", "indoor_sight")), 120)
        self.assertEqual(stay_minutes_for(_poi("越秀公园")), 75)
        self.assertEqual(stay_minutes_for(_poi("光孝寺")), 50)

    def test_mountain_gets_more_than_a_plain_park(self):
        mountain = stay_minutes_for(_poi("广州市白云山风景名胜区"))
        park = stay_minutes_for(_poi("越秀公园"))
        self.assertGreater(mountain, park)

    def test_street_area_is_two_hours_even_if_other(self):
        # 高德把"沙面"归成其他，但常识上要逛两小时
        self.assertEqual(stay_minutes_for(_poi("沙面", category="other")), 120)

    def test_food_and_cafe_keep_their_own_tier(self):
        self.assertEqual(stay_minutes_for(_poi("某某餐厅", category="food")), 60)
        self.assertEqual(stay_minutes_for(_poi("某某咖啡馆", category="cafe")), 40)


if __name__ == "__main__":
    unittest.main()
