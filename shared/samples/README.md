# shared/samples：公开自建样例

本目录放可随仓库公开的**自建样例数据**（不含真实教辅、真实题库、用户上传资料或个人信息）。各子目录：

| 目录 | 内容 | 说明 |
| --- | --- | --- |
| [`eval-p1/`](eval-p1/README.md) | P1 评测黄金样例骨架 | 小规模自建评测样例（`cases.jsonl`、mock 预测与不完美预测），用于评测脚本冒烟；说明见其 README |
| [`teaching-paths/`](teaching-paths/physics-senior.json) | 教学路径样板 | 物理（[`physics-senior.json`](teaching-paths/physics-senior.json)）与数学（[`math-senior.json`](teaching-paths/math-senior.json)）教学路径配置样例 |
| [`demo-pack/`](demo-pack/README.md) | 双端 v0.1 预览版演示数据包（S3-F） | 全部自编的演示数据集（q1-import-v1 导入包 + q1-content-v1 内容补全包 + 3 条新题型）与演示库构建脚本说明：16 道题、13 个知识节点、18 条关系、4 条出处、11 条评分细则、4 张题型卡、3 条新题型；全部自编、可随仓库公开 |

- 数据边界：本目录样例全部自建，`sources` 口径为 `level=C`、`source_type=self_authored`；不读取 `corpus/`、`server/data/`、`docs/research/sources/` 或仓库外资料目录。真实本地数据只留在各自本地库，不进入本目录或公开构建。
- 演示库构建与演示账号见 [`demo-pack/README.md`](demo-pack/README.md)；构建脚本为 [`tools/demo_data/build_demo_db.py`](../../tools/demo_data/build_demo_db.py)，产出写在 `.cache/demo-build/`（本地、gitignored）。
- 样例格式口径：q1-import-v1 见 [`import-templates/README.md`](../import-templates/README.md)，q1-content-v1 见 [`content-pack-v1/README.md`](../import-templates/content-pack-v1/README.md) 与 [规范 08](../../docs/standards/08-content-processing-format.md)。
