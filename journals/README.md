# 新增一本中文期刊

每刊在 `journals/<id>/` 维护资料。选择器扫描其中的 `journal.json`，添加一本期刊无须改选择器、中央名单或主 SKILL。内容保真、稿件阶段、结构和逐页审阅由各刊共用，专刊格式及编译要求归本刊维护。

## 第一次接入

1. 复制[合成期刊示例](../examples/journals/example-journal/)整个目录到 `journals/<新刊id>/`。填写正式刊名、唯一标识与已核实且无歧义的别名。标识与目录名相同，别名可为空。
2. 在 `guide.md` 写明稿约、模板或编辑通知的来源、版本、适用栏目和稿型；按中间稿、初投、返修或清稿写清操作、要交的文件和核验位置。记录实际验证过的输入、成品格式、渲染器、日期和对象。多年或多栏目的规则可在本刊目录分文件维护，从指南链接。[刊规取证](../references/journal-profiles.md)
3. 在仓库根目录运行 `python scripts/resolve_journal.py --check`，再用正式刊名分别试 `--mode draft` 与 `--mode submission`。运行 `python -m unittest discover -s tests -v`。为本刊选择一段含难排对象的样稿，按当前稿型与阶段试排，核对原件和本轮页图后登记结论。
4. 实际交稿时，把该阶段和版别的全部适用硬项写入审阅用 profile。按[审阅记录](../references/review-record.md)核验，并保存专刊 QA 的本轮证据。复现测试可用合成稿，真实论文留在作者工程。

## 登记字段

| 字段 | 说明 |
| --- | --- |
| `id`、`title`、`aliases` | 目录标识、正式全称、已核实的别名或刊号列表。跨刊重名会报告错误。 |
| `guide` | 相对本刊目录的 Markdown 指南路径。 |
| `integration` | `editorial-rules` 表示用可查证稿约配合合适的文档编辑工具；`external-compiler` 表示投稿稿须按指南调用专刊编译器。指南列出外部依赖、输入、命令依据和缺少工程时可交付的范围。 |
| `validation` | `documented` 表示已登记说明；`fixture-tested` 表示本刊流程已用合成样稿验证；`manuscript-verified` 表示实际稿件已通过指南所列范围的验收。升级前登记证据和适用边界。 |

期刊登记文件负责选刊。专刊编译器的 profile 控制专用排版；局部 Word 工具的规则文件只描述此次改哪些属性；交稿审阅用 profile 声明本稿有哪些条款须按证据验收。三种用途的文件分别维护。

## 验收难例

| 场景 | 核对内容 |
| --- | --- |
| 同稿换刊 | 题注、引注、页眉与专刊入口均对应本刊；用另一刊规则表验收时能指出错配。 |
| 带批注的中间稿 | 批注锚点、修订、引文域可继续编辑，原件已有的缺项被记录；排版丢失对象时登记为错误。 |
| 专刊交稿 | 对照原图与公式结构，复核宽图表、跨栏和本轮页图，分别读取专用与通用检查结果。 |
| 外部编译器缺席 | 仍能定位指南、整理输入或检查已有稿，准确说明未运行的编译与视觉核验。 |

结构设计参考了 Quarto JSS 将期刊扩展、示例稿与测试分设的做法。CSL 的期刊标识和父样式引用可借鉴于共用引文规则，选择时仍须核对刊物身份。这两类项目属于设计参考，本刊要求以编辑部资料为准。[Quarto JSS](https://github.com/quarto-journals/jss) · [CSL 样式质检](https://github.com/citation-style-language/styles/blob/master/QUALITY_CONTROL.md)
