"""加一站时，节点必须真的插入到选定的位置。

只把时间算对、却把节点 append 到列表末尾，会让界面把新站显示在
行程最后——用户看到的顺序和实际时间对不上。这里守住列表顺序。
"""

import unittest
from unittest.mock import patch

from yingbian import load_plan
from yingbian.edit import add_node
from yingbian.poi import Poi


class AddNodeOrderTest(unittest.TestCase):
    def setUp(self):
        self.plan = load_plan()
        self.poi = Poi(
            id="test-poi",
            name="测试站",
            category="sight",
            indoor=False,
            lng=120.16,
            lat=30.25,
            stay_min=60,
        )

    def test_inserts_before_the_next_node(self):
        with patch("yingbian.edit.find_by_name", return_value=self.poi), patch(
            "yingbian.edit.route_plan", return_value={"durationMin": 10, "source": "amap"}
        ):
            result = add_node(self.plan, "测试站", "古镇", after_node_id="n_town")

        nodes = result["plan"].nodes
        ids = [node.id for node in nodes]
        self.assertEqual(ids.index(result["nodeId"]), ids.index("n_lunch") - 1)
        self.assertLess(
            next(node.start for node in nodes if node.id == result["nodeId"]),
            next(node.start for node in nodes if node.id == "n_lunch"),
        )

    def test_default_keeps_new_node_at_end_of_day(self):
        with patch("yingbian.edit.find_by_name", return_value=self.poi), patch(
            "yingbian.edit.route_plan", return_value={"durationMin": 10, "source": "amap"}
        ):
            result = add_node(self.plan, "测试站", "古镇")

        ids = [node.id for node in result["plan"].nodes]
        self.assertEqual(ids[-1], result["nodeId"])


if __name__ == "__main__":
    unittest.main()
