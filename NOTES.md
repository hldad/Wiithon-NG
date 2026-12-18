# Code review notes

本文件记录每次提交前的代码审查结果。审查范围为该次提交包含的代码变更，
重点关注代码结构与可维护性、性能、正确性与潜在缺陷，以及设计是否合理简洁。
优先保证代码易读；性能优化应有测试或测量依据，不记录未经验证的性能提升。

提交前按以下格式追加记录；没有发现问题时也应明确写明。问题应包含严重程度、
文件及行号；修复后重新验证，并记录实际执行的测试或构建结果。

## 审查记录

### 初始化审查记录规范

- **范围：** 新增仓库级提交审查约定与本记录文件；未修改程序代码。
- **结果：** 本次没有需要审查的程序代码变更，未发现代码问题。
- **验证：** 文档内容与格式已检查，`git diff --cached --check` 通过；仅文档变更，不适用程序测试。

### `docs: make the public documentation bilingual` 审查

- **Scope:** Replace `README.md` with the English edition, add `README_CN.md`
  as the Chinese edition and cross-link both; split `CHANGELOG.md` into
  `### English` / `### 中文` sections per version and add `0.3`; put complete
  English versions ahead of the Chinese text in `docs/TODO-pyside6.md`,
  `docs/TESTING.md` and `docs/ACCEPTANCE-hardware.md`. Documentation only, no
  code changes.
- **范围：** README 拆分为英文 `README.md` 与中文 `README_CN.md` 并加互跳链接；
  CHANGELOG 每个版本分 `### English` / `### 中文` 并新增 `0.3`；`docs/` 三篇
  在中文正文前给出完整英文版本。仅文档变更，未修改程序代码。
- **结果：** 未发现代码问题，也未发现文档事实错误。核对项：README 的命令与
  路径与原文档逐条一致；CHANGELOG `0.3` 与 `0.2` 的 English/中文内容对应；
  docs 三篇英文部分可独立读懂且中文细节保留；相对链接与语言导航锚点全部可
  解析（脚本校验 0 处失效）。保持项：`.bzr` 未触碰，未翻译内部历史文档
  （`NOTES.md` 旧记录）。
- **验证：** `make qt-check`（compileall + 无头冒烟，2 passed）、
  `QT_QPA_PLATFORM=offscreen pytest -q`（488 passed, 1 skipped）、
  文档链接与锚点校验脚本、`git diff --check` 均通过。
- **未解决：** 无。

<!-- 后续记录按时间倒序或顺序追加；勿覆盖既有记录。 -->
