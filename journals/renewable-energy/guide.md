# 《可再生能源》中文期刊排版指南

## 确认刊名和交稿阶段

本包对应辽宁省能源研究所有限公司主办的《可再生能源》，ISSN 1671-5292，CN 21-1469/TK。只收到英文名称 Renewable Energy 时，先核对刊名、ISSN 或官网，再选择适配器。记录本轮使用的编辑通知、官网模板、稿型和阶段。[期刊信息](https://coaa.istic.ac.cn/openjournal/periodical/ncny) · [征稿简则及模板入口](https://kzsny.com/info.php?id=28)

本刊采编系统的《投稿须知》在初审段落中列出 Word 2003 格式及不分栏要求，并指出黑白印刷时曲线要能区分。投稿前用当期模板、当前上传界面与稿件专属通知核对适用要求。若需交旧版 Word 格式，保留可编辑母稿，执行实际转换后在交付文件上复核公式、图表、分页；更改文件扩展名不会转换格式。刊物页面与本地工程的文件格式或栏数有差异时，记录采用的依据及交付版本。[采编系统投稿须知](https://ncny.cbpt.cnki.net/EditorEN/PromptPageInfo.aspx?c=1&t=v) · [规则建档](../../references/journal-profiles.md)

## 使用已有工程

定位用户提供的 `journal_docx_compiler` 工程。跨项目先读 `journal_docx_compiler/docs/CROSS_PROJECT_HANDOFF.md`。从当前工程的 `AGENTS.md` 和交接说明确认工作目录、解释器及配置。以下是该工程已有的接口。将尖括号改为本机实际取值，先核对配置身份和本轮输入，给每轮设置新输出目录。

```text
"<项目指定的 Python>" -m journal_docx_compiler agent-run --paper-dir "<本轮源稿目录>" --profile "<项目根目录>/journal_docx_compiler/journal_profiles/renewable_energy/profile.json" --out "<本轮新输出目录>"
```

对既有外来 DOCX 只做审计时，使用同一工程的审计工具。

```text
"<项目指定的 Python>" "<项目根目录>/journal_docx_compiler/tools/audit_external_docx.py" "<外来稿.docx>" --profile "<项目根目录>/journal_docx_compiler/journal_profiles/renewable_energy/profile.json"
```

## 交付前检查

1. 检查 `final.docx`、`final.pdf`、`page_images/`、`qa_report.md`、`qa_failures.json`、`workflow_status.json`、`submission_manifest.json` 是否均为本轮结果。读取失败清单及当前状态。错误须修复或明示其阻断的交付，内部审阅标签不能覆盖编译器报错。
2. 检查各节页眉页脚及可见页眉图形，排除其他刊物中英文名、旧署名和模板题名。逐项核对正文图号、图源、实际 Word 绘图对象与题注，核对表格数据和公式的数学结构。按项目配置要求检查 OMML、编号与裸 TeX 残留。作者、单位、邮编、电邮、资助编号、仓库链接、DOI 和数据可得性声明均需来自可追溯的输入。
3. 核对 PDF 与页图属于本轮交付版本，再逐页检查图表、字号、续表、公式、页码与栏切换。初审要求黑白区分曲线时，检查线型、点型与图例在实际尺寸下的辨识度。[校样检查](../../references/typesetting-and-proof.md)
4. 中间稿按本次审阅范围登记原有缺项、修订、保留的编号及可用页面。投稿稿另核投稿系统所收文件、编辑通知和全部适用规则。交付时列出生成版本、保真差异、结构和页面分别核到哪里；没有本轮渲染与逐页记录时写“未完成视觉 QA”。[验收记录](../../references/review-record.md)

本包保留已有工程的命令和验收约定，2026-12-09 核对了公开期刊信息及采编系统说明。外部编译器和专用渲染环境须在实际运行时定位，本次登记未执行它们。工程缺失时可以先做源稿清点、现有 DOCX 审计或获授权的局部样式调整，并标明未执行的环节和本轮适用范围。
