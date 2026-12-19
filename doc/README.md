# doc/

**English** | [中文](#中文)

This directory holds the runtime version metadata read by the application and
by the packaging/CI scripts:

- `VERSION` maps a revision number to a version string.
- `REVISION` is the current revision number.

User and developer documentation lives in `docs/` (testing guide, hardware
acceptance checklist, core-library guide and the translator credit). Keep both
directory names unchanged: `wiithon_ng/core/paths.py`, the packaging rules and
the tests resolve these paths by name.

---

# doc/

**中文**

本目录存放应用与打包/CI 脚本读取的运行时版本元数据：

- `VERSION` 负责把修订号映射为版本字符串；
- `REVISION` 是当前修订号。

用户与开发者文档位于 `docs/`（测试指南、真机验收清单、核心库指南与译者
credit）。两个目录都不要改名：`wiithon_ng/core/paths.py`、打包规则与测试都按
固定名称解析这些路径。
