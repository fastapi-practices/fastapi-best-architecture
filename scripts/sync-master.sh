#!/usr/bin/env bash
# slim 模板分支同步 master 主干变更的辅助脚本
#
# 用法:
#   bash scripts/sync-master.sh list                 # 列出 master 上尚未同步到 slim 的提交
#   bash scripts/sync-master.sh show <sha>           # 查看某个提交的完整差异
#   bash scripts/sync-master.sh files <sha>          # 查看提交改动的文件及其 .jinja 模板对应关系
#   bash scripts/sync-master.sh copy [--data k=v]    # 按开关组合渲染模板到 /tmp/fba-tpl-check
#   bash scripts/sync-master.sh verify               # 渲染默认组合 + 最小组合并做语法/格式校验
#   bash scripts/sync-master.sh matrix               # 单个开关 + 核心开关两两组合校验

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

TMP_SRC="/tmp/fba-tpl-src"
TMP_OUT="/tmp/fba-tpl-check"
RUFF_VERSION="${RUFF_VERSION:-0.17.4}"

# 应用导入校验用的解释器: 复用仓库 .venv (已装齐依赖), 设为空则跳过该校验
IMPORT_PY="${IMPORT_PY-}"
if [ -z "$IMPORT_PY" ] && [ -x "$ROOT/.venv/bin/python" ]; then
    IMPORT_PY="$ROOT/.venv/bin/python"
fi

usage() {
    sed -n '2,12p' "$0"
}

fetch() {
    git fetch origin master slim --quiet
}

cmd_list() {
    fetch
    echo '# master 上尚未同步到 slim 的提交:'
    git log --oneline --no-merges origin/master ^origin/slim
}

cmd_show() {
    local sha="${1:?请提供提交 SHA}"
    fetch
    git show "$sha"
}

cmd_files() {
    local sha="${1:?请提供提交 SHA}"
    fetch
    echo '# 提交改动文件与 slim 模板对应关系:'
    git show --name-status --format='' "$sha" | while IFS=$'\t' read -r status file; do
        [ -z "${file:-}" ] && continue
        local template="${file}.jinja"
        local exists='否'
        [ -f "$ROOT/$template" ] && exists='是'
        printf '%-8s %-60s 模板 %s: %s\n' "$status" "$file" "$template" "$exists"
    done
}

# 复制工作区到临时目录: copier 对本地 git 仓库默认读取已提交内容, 会丢失未提交的模板改动
stage_src() {
    rm -rf "$TMP_SRC"
    mkdir -p "$TMP_SRC"
    rsync -a \
        --exclude='.git' \
        --exclude='.venv' \
        --exclude='.codegraph' \
        --exclude='__pycache__' \
        --exclude='*.pyc' \
        --exclude='.pytest_cache' \
        --exclude='.ruff_cache' \
        "$ROOT/" "$TMP_SRC/"
}

cmd_copy() {
    stage_src
    rm -rf "$TMP_OUT"
    if ! uvx --from copier copier copy --defaults "$@" "$TMP_SRC" "$TMP_OUT" >"$TMP_OUT.log" 2>&1; then
        cat "$TMP_OUT.log"
        return 1
    fi
    echo "已生成: $TMP_OUT"
}

check_out() {
    python3 -m compileall -q "$TMP_OUT/backend"
    uvx "ruff@$RUFF_VERSION" check --no-fix --quiet "$TMP_OUT/backend"
    uvx "ruff@$RUFF_VERSION" format --check --quiet "$TMP_OUT/backend"
    uv run --quiet --with pyyaml --with jinja2 python "$ROOT/scripts/check_excludes.py" "$TMP_OUT"
    if [ -n "$IMPORT_PY" ]; then
        (cd "$TMP_OUT" && PYTHONPATH="$TMP_OUT" "$IMPORT_PY" -c 'import backend.main' >/dev/null 2>&1) || {
            echo '  应用导入失败，详见下方输出'
            (cd "$TMP_OUT" && PYTHONPATH="$TMP_OUT" "$IMPORT_PY" -c 'import backend.main' 2>&1 | tail -20)
            return 1
        }
    fi
}

cmd_verify() {
    echo '== 默认开关组合 =='
    cmd_copy
    check_out

    echo '== 最小开关组合 =='
    cmd_copy \
        --data enable_task=false \
        --data enable_flower=false \
        --data enable_snowflake=false \
        --data enable_monitor_online=false \
        --data enable_monitor=false \
        --data enable_metrics=false \
        --data enable_traces=false \
        --data enable_logs=false \
        --data enable_docker=false \
        --data enable_socketio=false \
        --data enable_login_log=false \
        --data enable_opera_log=false \
        --data enable_password_history=false \
        --data enable_login_captcha=false \
        --data enable_plugin_dict=false \
        --data enable_plugin_email=false \
        --data enable_plugin_notice=false \
        --data enable_plugin_oauth2=false
    check_out

    echo '校验通过'
}

cmd_matrix() {
    local flags=(
        enable_task enable_flower enable_snowflake
        enable_monitor_online enable_monitor
        enable_metrics enable_traces enable_logs
        enable_docker enable_socketio enable_login_log enable_opera_log
        enable_password_history enable_login_captcha enable_plugin_dict
        enable_plugin_email enable_plugin_notice enable_plugin_oauth2
    )
    for flag in "${flags[@]}"; do
        cmd_copy --data "$flag=false" >/dev/null
        check_out
        echo "  $flag=false 通过"
    done

    # 核心开关两两组合: import 块的空行与依赖裁剪问题只有在组合下才会暴露
    local core=(
        enable_task enable_socketio enable_metrics enable_traces enable_logs
        enable_snowflake enable_flower enable_opera_log
    )
    local i j
    for i in "${!core[@]}"; do
        for j in "${!core[@]}"; do
            [ "$i" -lt "$j" ] || continue
            cmd_copy --data "${core[$i]}=false" --data "${core[$j]}=false" >/dev/null
            check_out
            echo "  ${core[$i]}=false + ${core[$j]}=false 通过"
        done
    done
    echo '全部开关组合校验通过'
}

case "${1:-}" in
    list) cmd_list ;;
    show) shift; cmd_show "$@" ;;
    files) shift; cmd_files "$@" ;;
    copy) shift; cmd_copy "$@" ;;
    verify) cmd_verify ;;
    matrix) cmd_matrix ;;
    *) usage; exit 1 ;;
esac
