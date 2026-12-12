import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "generate_weekly_report", ROOT / "Script" / "generate_weekly_report.py"
)
generate_weekly_report = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = generate_weekly_report
SPEC.loader.exec_module(generate_weekly_report)


class GenerateWeeklyReportTest(unittest.TestCase):
    def make_ticket(self, folder_name, title, readme, bucket="active"):
        return generate_weekly_report.Ticket(
            Path(folder_name), bucket, title, readme
        )

    def test_default_inputs_use_weekly_data_directory(self):
        expected_dir = ROOT / "周报" / ".data"

        self.assertEqual(generate_weekly_report.WEEKLY_DATA_DIR, expected_dir)
        self.assertEqual(
            generate_weekly_report.DEFAULT_TEMPLATE,
            expected_dir / "团队周报模板.xlsx",
        )
        self.assertEqual(
            generate_weekly_report.DEFAULT_AI_FIELDS,
            expected_dir / "weekly_report_ai_fields.json",
        )

    def test_ticket_key_prefers_requirement_number(self):
        ticket = self.make_ticket(
            "116_[R10001] 测试",
            "[R10001] 测试",
            "- **需求编号**: R10001",
        )

        self.assertEqual(generate_weekly_report.ticket_key(ticket), "R10001")

    def test_ticket_key_uses_folder_id_without_requirement_number(self):
        ticket = self.make_ticket(
            "LOCAL-20250101-001_示例审批功能",
            "示例审批功能",
            "- **需求编号**:",
        )

        self.assertEqual(
            generate_weekly_report.ticket_key(ticket), "LOCAL-20250101-001"
        )

    def test_ticket_row_only_uses_explicit_ai_fields(self):
        ticket = self.make_ticket(
            "123_财务付款需求",
            "财务付款需求",
            "- **需求编号**:",
        )

        missing_fields_row = generate_weekly_report.ticket_row(ticket)
        explicit_fields_row = generate_weekly_report.ticket_row(
            ticket,
            ai_fields={"123": {"source": "OA", "remark": "本地工单备注"}},
        )

        self.assertEqual(missing_fields_row[2], "")
        self.assertEqual(missing_fields_row[6], "")
        self.assertEqual(explicit_fields_row[2], "OA")
        self.assertEqual(explicit_fields_row[6], "本地工单备注")

    def test_load_ai_fields_rejects_invalid_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "ai-fields.json"
            path.write_text(
                json.dumps({"R1": {"source": "未知", "remark": ""}}),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(SystemExit, "AI 需求来源存在无效值"):
                generate_weekly_report.load_ai_fields(path)

    def test_load_ai_fields_requires_source_and_remark(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "ai-fields.json"
            path.write_text(
                json.dumps({"R1": {"source": "OA"}}), encoding="utf-8"
            )

            with self.assertRaisesRegex(SystemExit, "AI 字段条目结构无效"):
                generate_weekly_report.load_ai_fields(path)

    def test_strict_ai_fields_rejects_missing_ticket_before_writing(self):
        ticket = self.make_ticket(
            "LOCAL-20250101-001_示例审批功能",
            "示例审批功能",
            "- **需求编号**:",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            fields_path = Path(temp_dir) / "ai-fields.json"
            fields_path.write_text("{}", encoding="utf-8")

            with patch.object(
                generate_weekly_report, "collect_tickets", return_value=[ticket]
            ):
                with self.assertRaisesRegex(
                    SystemExit, "AI 字段文件未覆盖这些工单"
                ):
                    generate_weekly_report.build_report(
                        {},
                        Path(temp_dir) / "unused-template.xlsx",
                        Path(temp_dir) / "unused-output.xlsx",
                        (
                            generate_weekly_report.date(2026, 8, 17),
                            generate_weekly_report.date(2026, 8, 21),
                            generate_weekly_report.date(2026, 8, 24),
                            generate_weekly_report.date(2026, 8, 28),
                        ),
                        ai_fields_path=fields_path,
                        strict_ai_fields=True,
                    )


if __name__ == "__main__":
    unittest.main()
