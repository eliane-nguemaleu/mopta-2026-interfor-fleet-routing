import ast
import unittest
import zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1] / "AIMMS_MOPTA_2026"


class ProjectTests(unittest.TestCase):
    def test_workbook(self):
        with zipfile.ZipFile(ROOT / "AIMMS-MOPTA Interfor data.xlsx") as book:
            xml = ElementTree.fromstring(book.read("xl/workbook.xml"))
        names = {sheet.get("name") for sheet in xml.findall(".//{*}sheet")}
        self.assertTrue({"Locations_Edited", "Order_Edited", "Lanes_Edited", "Carriers"} <= names)

    def test_assignment_respects_week_and_capacity(self):
        # Load only the pure function, avoiding the AIMMS bridge at import time.
        path = ROOT / "post_solve.py"
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name == "assign_orders"]
        scope = {"defaultdict": defaultdict}
        exec(compile(tree, str(path), "exec"), scope)
        data = {"order_mill": dict.fromkeys("BAC", "M"),
                "order_cust": dict.fromkeys("BAC", "D"),
                "order_week": {"A": 1, "B": 1, "C": 2}}
        arc = dict(driver="T", day=1, tour=1, sequence=1)
        result = scope["assign_orders"](data, {("M", "D", 1): [arc]})
        self.assertEqual(result["A"], dict(status="Dedicated", **arc))
        for key in "BC":
            self.assertEqual(result[key], {"status": "Open Market"})
