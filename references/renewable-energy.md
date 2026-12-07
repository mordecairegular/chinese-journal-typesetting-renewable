# 《可再生能源》中文期刊的已有项目

确认目标为中文期刊《可再生能源》，并定位使用者提供的 journal_docx_compiler 项目。不同机器通过用户提供的项目根目录和解释器找到入口。外部项目先读该工程 journal_docx_compiler/docs/CROSS_PROJECT_HANDOFF.md。运行位置与依赖按工程说明设置。在本项目的固定 Windows 工作区，使用 AGENTS.md 指定的 Python、profile 路径和工作目录。以下参数中的尖括号为说明，执行前替换。

```text
"<项目指定的 Python>" -m journal_docx_compiler agent-run --paper-dir "<本轮源稿目录>" --profile "<项目根目录>/journal_docx_compiler/journal_profiles/renewable_energy/profile.json" --out "<本轮新输出目录>"
```

外部已生成 DOCX 的审计使用工程的工具。

```text
"<项目指定的 Python>" "<项目根目录>/journal_docx_compiler/tools/audit_external_docx.py" "<外来稿.docx>" --profile "<项目根目录>/journal_docx_compiler/journal_profiles/renewable_energy/profile.json"
```

检查 final.docx、final.pdf、page_images/、qa_report.md、qa_failures.json、workflow_status.json、submission_manifest.json 是否都是本轮结果。读取 qa_failures.json；错误阻断交付，内部审阅标记不能覆盖编译器报错。核对 PDF 和页图对应。查有无其他期刊中英文页眉、遗留署名标题和可见页眉图形。配置要求 OMML 的公式无裸 TeX 残留。逐一确认图题对应实际 Word 绘图对象。作者、单位、邮编、电邮、资助编号、仓库链接、DOI、数据可得性声明均须有来源。

本文件记录特定工程交接要求，并不替代编辑部当期的完整投稿须知。该工程或专用渲染环境不可用时，说明被阻断的步骤；普通 DOCX 样式改写器只能辅助诊断和处理其支持的局部任务。
