# 中文期刊排版

给已有论文换刊、排中间稿、制作匿名稿和验收投稿文件的 Agent Skill。核心入口为 [SKILL.md](SKILL.md)。它将目标期刊、栏目、稿件阶段与原稿一并作为输入，输出可编辑稿、可复查的校样，以及具体到对象和页码的结论。

## 使用

将整个仓库作为名为 `chinese-journal-typesetting` 的技能目录交给支持 Agent Skills 的宿主。可在客户端配置的 skills 目录中放置该文件夹，保留 scripts、references、examples 等相对路径。如果客户端只允许上传文件或读取 Markdown，可以让它阅读 SKILL.md 与对应参考文件；要实际生成并核验 Word/PDF，仍需能读写文件、运行所用编译器并查看渲染页的环境。[Agent Skills 格式](https://agentskills.io/specification)

给 AI 的两个任务示例：

> 这是组内讨论稿。保留 Word 批注和域，按附件须知先排正文和图表。通信邮箱还没定，保留待办。交付可编辑 Word、PDF 校样及本轮检查范围。

> 用这次编辑来信和最新投稿模板，将已定稿的论文生成署名版及匿名版。分别检查正文和文档属性中的身份信息，复核每条引用、每张图、每个公式以及交付附件。

## 选择期刊与稿件阶段

```sh
python scripts/resolve_journal.py --list
python scripts/resolve_journal.py "太阳能学报" --mode submission
python scripts/resolve_journal.py "可再生能源" --mode draft
```

已登记[《太阳能学报》](journals/tynxb/guide.md)和[《可再生能源》](journals/renewable-energy/guide.md)的专用工程接口。讨论稿优先保留作者母稿、批注和引用域；投稿稿按本刊指南调用外部编译器，并核对本轮对象和校样。选择器只定位指南。专用工程、模板和渲染环境由实际排版环境提供。

后续增加一本期刊，在 `journals/<id>/` 放入登记文件和指南即可。仅有官方稿约或模板的期刊也可以接入。两刊目前的验证范围均为接口登记。[添加新刊与验证](journals/README.md)

## 从已有文章排版中应保留的五条经验

| 经验 | 怎么验 |
|---|---|
| 先分清哪一版、投哪一刊 | 对照用户最新稿、栏目、返修通知和模板。明确页眉、图源、作者信息属于哪一版，建立本轮规则表。 |
| 一次重建可能丢掉作者工作 | 有修订和域的 Word 从副本起步。逐项对照批注、修订、脚注、公式、嵌入图表、引用域和文后条目。 |
| 对象数量相等也会出错 | 交换图1、图2后，图数和图题数仍然正确；同一公式把指数 2 改成 3，公式数量也正确。逐对象核对图源、公式结构和引文指向。 |
| 页面才暴露一批排版错误 | 跨栏处分节可能出现意外空白，图段套用固定行距可能裁图，替代字体可能改变分页。生成本轮 PDF，打开每一页，对问题写出页码。 |
| 给中间稿留出反复修改的空间 | 输入原本缺邮箱，可保留待办供组内流转；排版丢失原有图片或改动数值则需修复。下一版重新对账，只关闭确已补齐的项目。 |

## 本版能独立完成什么

Python 标准库工具可定位期刊指南，从 DOCX 模板提取样式、字体继承和分节，列出稿件对象及疑似公式源码，修改既有段落样式的中西文字体、字号和页边距，并汇总可核验的审阅记录。更复杂的页眉、分栏、图表、数学对象与引文样式由适用的期刊编译器或文档编辑工具落地，再进行结构及逐页验收。没有排版要求来源时，技能可先形成规则缺口清单。

| 路径 | 用途 |
|---|---|
| [新刊建档](references/journal-profiles.md) | 从投稿须知、模板、编辑来信提取规则，含两种中文期刊的实际条款 |
| [排版校样要点](references/typesetting-and-proof.md) | 对照中文混排、图表公式、脚注文献、匿名与返修场景 |
| [审阅记录](references/review-record.md) | 数据格式、稿次指纹、证据、延期与交付结论 |
| [期刊包与接入约定](journals/README.md) | 自动发现已登记期刊，按刊名与本轮用途进入对应指南 |

## 重跑验证

在仓库根目录执行。首条运行自动回归；后两条用同一个缺通信邮箱的合成记录演示交付判定。

```sh
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/evaluate_review.py examples/demo-profile.json examples/demo-review.json --mode draft
python scripts/evaluate_review.py examples/demo-profile.json examples/demo-review.json --mode submission
```

两次示例判定的预期分别为 `draft_ready` 和 `blocked`。测试样稿为合成数据；两个官方条款示例不代表整本期刊已完成适配。新增期刊时，记录其实际通过的稿型、阶段、渲染器和复杂对象，保留失败样例，用于下次模板变化后的回归。
