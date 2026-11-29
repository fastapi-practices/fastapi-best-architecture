# slim 分支同步主干变更

`slim` 是本仓库的 Copier **模板分支**，派生自 `master`（上游主干）。模板分支的所有源文件都带 `.jinja` 后缀，并被 `copier.yml` 的功能开关包裹，因此主干提交**无法直接合并/拣选**，必须按语义逐个移植到对应的 `.jinja` 文件。

| 分支 | 作用 |
| --- | --- |
| `master` | 上游主干，完整应用（Python 源码 + 部署配置） |
| `slim` | 模板分支（`.jinja` + 功能开关裁剪），供 `copier copy` 生成项目 |

## 一、查看待同步的提交

```bash
bash scripts/sync-master.sh list
```

等价命令：

```bash
git fetch origin master slim
git log --oneline --no-merges origin/master ^origin/slim
```

> `origin/master ^origin/slim` 列出主干上尚未出现在 slim 历史中的提交。由于 slim 是模板改造分支，这个列表是「需要移植的提交」而不是「可以直接 cherry-pick 的提交」。

## 二、逐个查看差异

```bash
bash scripts/sync-master.sh files 87c18e9   # 改动文件 + 对应的 .jinja 模板是否存在
bash scripts/sync-master.sh show 87c18e9    # 完整差异
```

## 三、移植到模板

移植规则：

1. master 的 `backend/cli.py` 对应 slim 的 `backend/cli.py.jinja`；若 slim 中没有该模板，说明该能力已被功能开关裁剪，先判断该能力是否仍需保留，再决定是否补模板
2. 只移植语义变更，不要覆盖 slim 已有的模板化改造（`.jinja` 后缀、`{% if enable_* %}` 开关包裹、路径与注释调整）
3. 同步维护 `copier.yml`（`_exclude` 规则与开关定义）、`COPIER.md`（开关表格）
4. 依赖变更同步更新 `pyproject.toml.jinja`；插件 SQL / 菜单 / 权限同步更新 `backend/sql/postgresql/*.sql.jinja` 与 `backend/plugin/*/sql/`
5. 不要执行 `git add` / `git commit` / `git push`，改动交由人工确认

### AI 同步提示词

把下面提示词连同提交 SHA 一起交给编码 Agent：

```text
你在 fastapi-best-architecture 仓库的 slim 分支（Copier 模板分支）上工作。

任务：把 master 分支上的下列提交同步到 slim 分支。
提交列表：<在此填入 SHA 列表>

规则：
1. master 的每个文件在 slim 中对应同名 + .jinja 后缀的文件（backend/cli.py → backend/cli.py.jinja）。
   若 slim 中没有该模板，说明该能力被功能开关裁剪：先判断是否仍需保留，再决定补模板还是跳过。
2. 只移植语义变更，不要移植 slim 已有的模板化改造（.jinja 后缀、{% if enable_* %} 开关包裹、路径与注释调整）。
3. 同步维护：
   - copier.yml 的 _exclude 规则与开关定义
   - COPIER.md 的功能开关表格
   - pyproject.toml.jinja 的依赖
   - backend/sql/postgresql/*.sql.jinja 的菜单与权限
4. 完成后运行校验：
   bash scripts/sync-master.sh verify
   校验失败必须修复到通过，不要跳过。
5. 不要执行 git add / git commit / git push。

输出：每个提交一行摘要，说明移植到哪些模板文件、跳过了什么及原因。
```

## 四、校验

```bash
bash scripts/sync-master.sh verify
```

该命令会：

1. 把工作区复制到临时目录（copier 对本地 git 仓库默认读取**已提交**内容，会漏掉未提交的模板改动）
2. 分别用「默认开关组合」和「最小开关组合」渲染模板到 `/tmp/fba-tpl-check`
3. 对生成项目执行 `python -m compileall`、`ruff check`、`ruff format --check`
4. 用仓库 `.venv` 导入生成项目的 `backend.main`，验证开关关闭后没有残留的失效导入（`IMPORT_PY` 为空时跳过）
5. 运行 `scripts/check_excludes.py`，校验 `copier.yml` 的 `_exclude` 规则与实际生成结果一致，并校验生成的 YAML 语法

> `_exclude` 规则匹配的是**渲染后**的路径（`.jinja` 后缀已被去掉），且遵循 gitignore 语义（无斜杠的模式匹配任意层级，如 `scripts` 会误伤 `backend/scripts`）。新增排除规则时请写渲染后的路径，并用锚定的 `/scripts` 限定根目录。

逐个关闭单个开关，并对核心开关做两两组合校验：

```bash
bash scripts/sync-master.sh matrix
```

按需校验其他开关组合：

```bash
bash scripts/sync-master.sh copy --data enable_task=false --data enable_metrics=false
```

## 五、发布模板

模板改动确认无误后，提交到 `slim` 分支并推送；已生成的项目通过 Copier 持续跟进：

```bash
uvx --from copier copier update --vcs-ref slim
```
