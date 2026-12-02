"""到站判定（指针 + 围栏 + 停留）的测试。

守的几件事：
  1. 只在围栏里不算到，**停留够久**才算 —— 路过不弹窗
  2. 只看「当前站 + 下一站」，不会因为下午要去的地方在附近就提前弹
  3. 商场里相隔几十米的两家店：谁停下算谁（半径小 + 停留）
  4. 确认过的不再重复弹；换站时停留时间从头算（不然一进门就"待够了"）
"""

import unittest

from fastapi.testclient import TestClient

from server import app as app_module
from server.app import app
from yingbian import cursor
from yingbian.cursor import GEOFENCE, confirm, geofence_for, tick
from yingbian.models import Node, Plan

DAY = "2026-12-01"
BASE_LAT = 23.1300
BASE_LNG = 113.3200


def offset(meters: float, north: bool = True) -> tuple[float, float]:
    """以 BASE 为原点，往北/南走 meters 米。"""
    delta = meters / 111_320.0
    return BASE_LAT + (delta if north else -delta), BASE_LNG


def node(
    node_id: str,
    title: str,
    category: str,
    meters_from_base: float,
    start_min: int,
    end_min: int,
) -> Node:
    lat, lng = offset(meters_from_base)
    return Node(
        id=node_id,
        type="place",
        title=title,
        start=start_min,
        end=end_min,
        indoor=True,
        confirmed=False,
        date=DAY,
        poi={"lat": lat, "lng": lng, "category": category},
    )


def make_plan(nodes: list[Node], plan_id: str = "p_cursor") -> Plan:
    return Plan(plan_id=plan_id, title="到站判定", date=DAY, nodes=nodes, edges=[])


def at(hhmm: str) -> int:
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


class CursorTickTest(unittest.TestCase):
    def setUp(self):
        cursor._STATES.clear()   # 状态是模块级内存，用例之间必须隔离

    def test_far_away_never_prompts(self):
        plan = make_plan([node("n_a", "购物中心", "购物", 0, at("10:00"), at("11:00"))])
        lat, lng = offset(500)        # 站在 500 米外
        result = tick(plan, plan.plan_id, lat, lng, at("10:02"), DAY)
        self.assertEqual(result["phase"], "outside")
        self.assertIsNone(result["candidate"])
        self.assertFalse(result["prompt"])

    def test_inside_but_not_long_enough(self):
        plan = make_plan([node("n_a", "购物中心", "购物", 0, at("10:00"), at("11:00"))])
        lat, lng = offset(0)
        first = tick(plan, plan.plan_id, lat, lng, at("10:00"), DAY)
        self.assertEqual(first["phase"], "inside")
        self.assertEqual(first["stayedMin"], 0)
        self.assertFalse(first["prompt"])

        # 商场要求停留 3 分钟，第 2 分钟还不能弹
        second = tick(plan, plan.plan_id, lat, lng, at("10:02"), DAY)
        self.assertEqual(second["phase"], "inside")
        self.assertFalse(second["prompt"])

    def test_prompts_after_dwell(self):
        plan = make_plan([node("n_a", "购物中心", "购物", 0, at("10:00"), at("11:00"))])
        lat, lng = offset(0)
        tick(plan, plan.plan_id, lat, lng, at("10:00"), DAY)
        result = tick(plan, plan.plan_id, lat, lng, at("10:04"), DAY)
        self.assertEqual(result["phase"], "dwell_ok")
        self.assertTrue(result["prompt"])
        self.assertEqual(result["candidate"], "n_a")
        self.assertEqual(result["stayedMin"], 4)
        self.assertEqual(result["radiusM"], GEOFENCE["mall"][0])
        self.assertIn("购物中心", result["message"])

    def test_confirm_stops_repeat_prompt(self):
        plan = make_plan([node("n_a", "购物中心", "购物", 0, at("10:00"), at("11:00"))])
        lat, lng = offset(0)
        tick(plan, plan.plan_id, lat, lng, at("10:00"), DAY)
        self.assertTrue(tick(plan, plan.plan_id, lat, lng, at("10:04"), DAY)["prompt"])

        confirm(plan.plan_id, "n_a")
        again = tick(plan, plan.plan_id, lat, lng, at("10:05"), DAY)
        self.assertFalse(again["prompt"])
        self.assertNotEqual(again["phase"], "dwell_ok")

    def test_switching_node_resets_dwell(self):
        """商场里相隔 55 米的两家店：从 A 换到 B，停留时间必须重新从 0 算。"""
        plan = make_plan(
            [
                node("n_a", "喜茶（正佳广场店）", "购物", 0, at("10:00"), at("10:20")),
                node("n_b", "优衣库（正佳广场店）", "购物", 55, at("10:20"), at("11:00")),
            ]
        )
        lat, lng = offset(0)          # 人站在 A 店门口
        tick(plan, plan.plan_id, lat, lng, at("10:00"), DAY)
        self.assertTrue(tick(plan, plan.plan_id, lat, lng, at("10:04"), DAY)["prompt"])

        confirm(plan.plan_id, "n_a")
        # 指针推进到 B 店；B 店 55 米内也算"在围栏里"，但刚进来，不算到
        switched = tick(plan, plan.plan_id, lat, lng, at("10:05"), DAY)
        self.assertEqual(switched["candidate"], "n_b")
        self.assertEqual(switched["stayedMin"], 0)
        self.assertFalse(switched["prompt"])

        # 3 分钟后（10:08）才算 B 店待够；如果沿用 A 店的进入时间，这里早就该弹了
        self.assertTrue(tick(plan, plan.plan_id, lat, lng, at("10:08"), DAY)["prompt"])

    def test_ignores_nodes_outside_the_window(self):
        """第三站就在脚下也不该弹 —— 行程是序列，前面两站还没走到。"""
        plan = make_plan(
            [
                node("n_a", "购物中心", "购物", 0, at("09:00"), at("09:30")),
                node("n_b", "商业街", "购物", 900, at("09:40"), at("10:10")),
                node("n_c", "购物中心二", "购物", 3000, at("10:20"), at("11:00")),
            ]
        )
        lat, lng = offset(3000)       # 站在第三站
        result = tick(plan, plan.plan_id, lat, lng, at("10:05"), DAY)
        self.assertEqual(result["phase"], "outside")
        self.assertIsNone(result["candidate"])
        self.assertFalse(result["prompt"])

    def test_meet_point_uses_short_dwell(self):
        """集合点是"人到了没有"，1 分钟就够，不用等 3 分钟。"""
        meet = node("n_meet", "南门地铁站集合", "交通", 0, at("09:20"), at("09:50"))
        plan = make_plan([meet])
        lat, lng = offset(120)        # 在集合点围栏内
        tick(plan, plan.plan_id, lat, lng, at("09:20"), DAY)
        result = tick(plan, plan.plan_id, lat, lng, at("09:22"), DAY)
        self.assertEqual(result["radiusM"], GEOFENCE["meet"][0])
        self.assertTrue(result["prompt"])

    def test_meet_fence_matches_location_module(self):
        """集合点半径必须和 location.py 一致：校区/景区一大片，150 米根本判不到。"""
        from yingbian.location import MEET_ARRIVE_RADIUS_M

        self.assertEqual(GEOFENCE["meet"][0], MEET_ARRIVE_RADIUS_M)
        campus = Node(
            id="n_x", type="place", title="华南理工大学（大学城校区）", start=0, end=0,
            indoor=False, confirmed=False, poi={"category": "教育"},
        )
        self.assertEqual(geofence_for(campus), GEOFENCE["campus"])

    def test_skipped_stop_does_not_block_later_arrival(self):
        """前面一站没打卡就往前走了，到了后面那站仍然要弹，不能永远卡在上一站。"""
        plan = make_plan(
            [
                node("n_a", "观景台", "风景名胜", 0, at("09:00"), at("09:30")),
                node("n_b", "商业街", "购物", 900, at("09:40"), at("10:10")),
                node("n_c", "博物馆", "博物馆", 3000, at("10:20"), at("11:00")),
            ]
        )
        lat, lng = offset(3000)       # 人已经到了第三站，但前两站没确认
        first = tick(plan, plan.plan_id, lat, lng, at("10:35"), DAY)
        self.assertEqual(first["candidate"], "n_c")
        self.assertFalse(first["prompt"])          # 刚进围栏，不算到
        result = tick(plan, plan.plan_id, lat, lng, at("10:38"), DAY)
        self.assertTrue(result["prompt"])
        self.assertEqual(result["candidate"], "n_c")

    def test_confirming_out_of_order_still_finds_next(self):
        """先勾了第二站，没勾第一站，也不能把第三站挡住。"""
        plan = make_plan(
            [
                node("n_a", "观景台", "风景名胜", 0, at("09:00"), at("09:30")),
                node("n_b", "商业街", "购物", 900, at("09:40"), at("10:10")),
                node("n_c", "博物馆", "博物馆", 3000, at("10:20"), at("11:00")),
            ]
        )
        confirm(plan.plan_id, "n_b")
        lat, lng = offset(3000)
        result = tick(plan, plan.plan_id, lat, lng, at("10:25"), DAY)
        self.assertEqual(result["candidate"], "n_c")

    def test_day_outside_trip_uses_first_day_only(self):
        """行程还没开始时，只按第一天判，不要把后面几天的点混进来。"""
        plan = make_plan(
            [
                Node(id="d1_a", type="place", title="第一天的点", start=at("09:00"),
                     end=at("10:00"), indoor=False, confirmed=False, date="2026-12-05",
                     poi={"lat": BASE_LAT, "lng": BASE_LNG, "category": "风景名胜"}),
                Node(id="d2_a", type="place", title="第二天的点", start=at("09:00"),
                     end=at("10:00"), indoor=False, confirmed=False, date="2026-12-06",
                     poi={"lat": BASE_LAT, "lng": BASE_LNG, "category": "风景名胜"}),
            ]
        )
        plan.date = "2026-12-05"
        plan.end_date = "2026-12-06"
        result = tick(plan, plan.plan_id, BASE_LAT, BASE_LNG, at("09:05"), DAY)
        self.assertEqual(result["cursor"], "d1_a")


class GeofenceTest(unittest.TestCase):
    def test_radius_and_dwell_by_place_type(self):
        cases = [
            ("喜茶（正佳广场店）", "购物", "mall"),
            ("北京路步行街", "风景名胜", "street"),
            ("长隆野生动物园", "风景名胜", "resort"),
            # 名字里带“中心”的公园不能被当成商场：80 米围栏在湖边永远判不到
            ("中心湖公园", "sight", "resort"),
            ("随便一家小馆子", "餐饮", "default"),
        ]
        for title, category, expected in cases:
            with self.subTest(title=title):
                got = geofence_for(Node(
                    id="n_x", type="place", title=title, start=0, end=0,
                    indoor=False, confirmed=False, poi={"category": category},
                ))
                self.assertEqual(got, GEOFENCE[expected])

    def test_meet_id_wins_over_title(self):
        meet = Node(
            id="n_meet", type="place", title="正佳广场集合", start=0, end=0,
            indoor=False, confirmed=False, poi={"category": "购物"},
        )
        self.assertEqual(geofence_for(meet), GEOFENCE["meet"])

    def test_plan_can_pin_fence(self):
        """「大学城北(地铁站)」名字里带“大学”会被当成校园 500 米；
        点位里写死围栏后必须以点位为准。"""
        station = Node(
            id="n_x", type="place", title="大学城北(地铁站)", start=0, end=0,
            indoor=True, confirmed=False,
            poi={"category": "other", "fence": {"radiusM": 120, "dwellMin": 2}},
        )
        self.assertEqual(geofence_for(station), (120, 2))

    def test_bad_fence_falls_back_to_keywords(self):
        node = Node(
            id="n_x", type="place", title="喜茶（正佳广场店）", start=0, end=0,
            indoor=True, confirmed=False,
            poi={"category": "购物", "fence": {"radiusM": 0, "dwellMin": "x"}},
        )
        self.assertEqual(geofence_for(node), GEOFENCE["mall"])

    def test_tick_reports_pinned_fence(self):
        cursor._STATES.clear()
        station = Node(
            id="n_x", type="place", title="大学城北(地铁站)", start=at("10:00"), end=at("10:30"),
            indoor=True, confirmed=False, date=DAY,
            poi={
                "lat": BASE_LAT, "lng": BASE_LNG, "category": "other",
                "fence": {"radiusM": 120, "dwellMin": 2},
            },
        )
        plan = make_plan([station], plan_id="p_pin")
        lat, lng = offset(100)          # 120 米内
        first = tick(plan, plan.plan_id, lat, lng, at("10:01"), DAY)
        self.assertEqual(first["radiusM"], 120)
        self.assertFalse(first["prompt"])
        second = tick(plan, plan.plan_id, lat, lng, at("10:03"), DAY)
        self.assertTrue(second["prompt"])


class CursorApiTest(unittest.TestCase):
    def setUp(self):
        cursor._STATES.clear()
        self.plan = make_plan(
            [node("n_a", "购物中心", "购物", 0, at("10:00"), at("11:00"))],
            plan_id="p_cursor_api",
        )
        app_module.PLANS = {self.plan.plan_id: self.plan.clone()}
        self.client = TestClient(app)
        self.lat, self.lng = offset(0)

    def test_get_then_confirm(self):
        url = f"/api/plan/{self.plan.plan_id}/cursor"
        params = {"lat": self.lat, "lng": self.lng, "now": "10:00", "today": DAY}
        body = self.client.get(url, params=params).json()
        self.assertTrue(body["ok"], body)
        self.assertFalse(body["data"]["prompt"])
        self.assertEqual(body["data"]["phase"], "inside")

        body = self.client.get(url, params={**params, "now": "10:05"}).json()
        self.assertTrue(body["data"]["prompt"])
        self.assertEqual(body["data"]["candidate"], "n_a")

        confirmed = self.client.post(
            f"/api/plan/{self.plan.plan_id}/cursor/confirm", json={"nodeId": "n_a"}
        ).json()
        self.assertTrue(confirmed["ok"], confirmed)

        body = self.client.get(url, params={**params, "now": "10:06"}).json()
        self.assertFalse(body["data"]["prompt"])


if __name__ == "__main__":
    unittest.main()

