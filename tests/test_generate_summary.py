import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "generate_summary", ROOT / "Script" / "generate_summary.py"
)
generate_summary = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(generate_summary)


class GenerateSummaryTest(unittest.TestCase):
    def test_empty_field_does_not_consume_next_heading(self):
        content = "- **总耗时**:\n\n## 工单描述\n内容\n"

        self.assertEqual(generate_summary.extract_field(content, "总耗时", "未统计"), "未统计")

    def test_section_alias_prefers_current_contract(self):
        content = "## 修改清单\n新清单\n\n## 代码修改详情\n旧清单\n"

        self.assertEqual(
            generate_summary.extract_first_section(content, ("修改清单", "代码修改详情")),
            "新清单",
        )

    def test_legacy_labeled_validation_and_nested_route_cache_are_supported(self):
        content = """## 工作日志
**验证结果**:

- 类型检查通过。
- 构建通过。

---

## 备注

### Verified Route Cache
- route.test 已校验。
"""

        self.assertIn("类型检查通过", generate_summary.extract_section_or_label(
            content, ("验证结果",), ("验证结果",)
        ))
        self.assertEqual(
            generate_summary.extract_heading_section(
                content, "Verified Route Cache", allowed_levels=(2, 3)
            ),
            "- route.test 已校验。",
        )

    def test_generate_summary_supports_completed_directory_and_current_sections(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            completed = root / "已完成"
            ticket_dir = completed / "123_测试工单"
            ticket_dir.mkdir(parents=True)
            (ticket_dir / "README.md").write_text(
                """# 工单 #123 - 测试工单

## 基本信息
- **标题**: 测试工单

## 时间记录
- **开始时间**: 2026-08-01
- **实际完成**: 2026-08-10
- **总耗时**:

## 工单描述
完成消息通知。

## 实现方案
复用现有接口。

## 修改清单
| 项目 | 文件 | 修改内容 | 提交 |
| --- | --- | --- | --- |
| OA | a.vue | 增加铃铛 | abc123 |

## 验证结果
- 类型检查通过。

## 接口调用流程
页面 -> 接口。

## 工作日志
- 已完成开发。

## 备注
- 无遗留风险。

## Verified Route Cache
- route.test 已校验。
""",
                encoding="utf-8",
            )
            config = {
                "paths": {
                    "tickets_completed": str(completed),
                    "tickets_active": str(root / "进行中"),
                    "tickets_pending": str(root / "待处理"),
                }
            }

            with patch.object(generate_summary, "load_config", return_value=config):
                output = generate_summary.generate_summary("123")

            self.assertEqual(output, ticket_dir / "123_summary.md")
            self.assertFalse((completed / "123_summary.md").exists())
            summary = output.read_text(encoding="utf-8")
            self.assertIn("- **耗时**: 未统计", summary)
            self.assertIn("| OA | a.vue | 增加铃铛 | abc123 |", summary)
            self.assertIn("- 类型检查通过。", summary)
            self.assertIn("页面 -> 接口。", summary)
            self.assertNotIn("{DURATION}", summary)
            self.assertNotIn("耗时**: ##", summary)


if __name__ == "__main__":
    unittest.main()
