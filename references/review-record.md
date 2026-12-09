# 记录本轮验证

文件名与示例键见 [demo-profile.json](../examples/demo-profile.json) 和 [demo-review.json](../examples/demo-review.json)。示例中的刊物、哈希及观察为合成教学数据。

1. 先为本稿建立完整规则表，再将已解析到当前栏目、编辑阶段、版本（盲审或署名）的全部适用硬性条款录入 profile。给每条规则稳定 id，记录原始条款定位。kind=format 用于版式和技术硬项，kind=author_input 仅用于须作者提供或确认的材料。建议项、不适用项及理由留在总表。未决的适用硬项记录 unchecked。防止漏录规则，还要人工核对表中每个条款与原始文件。
2. 在 review 的 artifacts 中写入本轮源文件、排版输出和渲染成品的实际 SHA-256。多文件原稿先创建明确记录文件相对路径及哈希的源清单，并把源清单作为 source。可用 PowerShell `Get-FileHash -Algorithm SHA256 文件` 或系统 SHA-256 工具，登记小写十六进制。用渲染器实测总页数填 page_count。没有渲染时 render_sha256、page_count 均填 null，pages 为空。
3. 执行 `python scripts/evaluate_review.py profile.json review.json --run-key`。在每条本轮观察的 run 中填返回值。它绑定本轮规则、三个文件指纹和页数；重排、换图、更换模板或校样后重新取证。不要把旧结论改签成新结论。
4. 在 checks.structure、checks.content_fidelity 记录带位置的具体观察。pages 对每一页记录一次，rules 对 profile 中的每条硬项记录一次。status 可为 pass、fail、unchecked。比如“渲染 p.3：式(4)分母根号覆盖两项，式号未换行”。遇到无法看的页记录原因。
5. 原稿本来缺作者资料时，status 可取 source_pending，仅用于 author_input，并填写 source_evidence、output_evidence，说明原件及本次输出各自在何处证实该判断。另附待补对象、责任人、用途、下次核对位置。源稿已有却排丢的内容记 fail。匿名版有意遮去的字段按匿名规则核验，不能登记为资料缺失。
6. 执行 `python scripts/evaluate_review.py profile.json review.json --mode draft`。完整投稿候选用 `python scripts/evaluate_review.py profile.json review.json --mode submission --files source.docx output.docx proof.pdf`。多文件源用源清单替换 source.docx。审阅程序核对所填证据，目视结论来自实际阅页人或有视觉能力的工具。

| 状态 | 解释 |
|---|---|
| draft_ready | 所声明范围的硬项有证据，允许清楚记录原稿既有的作者待补事项；供内部审阅。 |
| submission_candidate | 当前版本各项已具备所填证据，投稿候选文件还须符合项目专用检查的全部门槛；未进行在线投稿。 |
| blocked | 存在失败、未查、缺页证据，或投稿版仍缺必填材料。可提供诊断材料并标明限制。 |
| invalid_record | 输入记录结构无效、引用了过期核验或数据字段冲突。修正数据或重新核验后再作判定。 |

对已登记期刊，生成 run key 和给出结论均可追加 `--journal <期刊ID>`。实际交稿优先使用此参数，例如 `python scripts/evaluate_review.py profile.json review.json --mode submission --journal tynxb --files source.docx output.docx proof.pdf`。程序核对所选刊与规则表中的 `journal` 是否指向同一登记项；跨刊规则表需要纠正后重新取证。同刊规则表的条款、专刊编译器的本次 QA 报告和实际页图仍按指南审核。

同一文稿不同交付件各自建记录。对于局部中间稿，明确标“局部审阅”并限定输入或记录范围。要给整稿出具上述状态，页审覆盖必须对应整份渲染成品。
