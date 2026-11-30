"""回归：生成时的数量型警告不能挂在已经改过的行程上。"""

import unittest

from server.app import _refresh_generation_warnings
from yingbian.models import Node, Plan


def _stop(index: int) -> Node:
    return Node(
        id=f"n{index}",
        type="place",
        title=f"地点{index}",
        start=600 + index * 60,
        end=660 + index * 60,
        indoor=False,
        confirmed=False,
        poi={"name": f"地点{index}", "lat": 23.1, "lng": 113.3},
    )


def _plan(stops: int, lodging: str = "") -> Plan:
    nodes = [_stop(i) for i in range(stops)]
    if lodging:
        nodes.append(
            Node(
                id="d1_hotel",
                type="place",
                title="住宿",
                start=1200,
                end=1260,
                indoor=True,
                confirmed=False,
                overnight=True,
                place=lodging,
            )
        )
    plan = Plan(plan_id="t", title="t", date="2026-12-01", nodes=nodes, edges=[])
    plan.generation = {
        "warnings": [
            "这次只排到 1 个地点：起点较远或时间太短。计划仍然保留……",
            "住宿未指定：只放了过夜占位……",
            "必去点「某某」没搜到，已标记为待确认",
        ]
    }
    return plan


class WarningRefreshTest(unittest.TestCase):
    def test_stale_count_warning_removed_when_more_stops(self):
        plan = _plan(5)
        _refresh_generation_warnings(plan)
        warnings = plan.generation["warnings"]
        self.assertFalse([w for w in warnings if w.startswith("这次只排到")])

    def test_count_warning_added_when_too_few_stops(self):
        plan = _plan(1)
        plan.generation["warnings"] = []
        _refresh_generation_warnings(plan)
        self.assertTrue(
            [w for w in plan.generation["warnings"] if w.startswith("这次只排到")]
        )

    def test_lodging_warning_removed_once_lodging_known(self):
        plan = _plan(4, lodging="如家酒店")
        _refresh_generation_warnings(plan)
        self.assertFalse(
            [w for w in plan.generation["warnings"] if w.startswith("住宿未指定")]
        )

    def test_other_warnings_are_kept(self):
        # 与数量无关的警告（必去点没搜到）不能被顺手删掉
        plan = _plan(4)
        _refresh_generation_warnings(plan)
        self.assertTrue(
            [w for w in plan.generation["warnings"] if "必去点" in w]
        )


if __name__ == "__main__":
    unittest.main()
