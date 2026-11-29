#!/usr/bin/env python3
"""校验 copier.yml 的 _exclude 规则与实际生成结果是否一致

用法:
    python scripts/check_excludes.py <生成项目目录>

校验内容:
    1. 按 _exclude 规则应被排除的文件，是否真的没有出现在生成项目中
    2. 未被规则排除的源文件，是否都出现在生成项目中

注意: copier 的排除规则匹配的是**渲染后**的路径（.jinja 后缀已被去掉）
"""

import sys

from pathlib import Path

import yaml
from jinja2 import Environment

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {'.git', '.venv', '.codegraph', '__pycache__', '.pytest_cache', '.ruff_cache', '.pi'}


def render_rules(flags: dict) -> list[str]:
    """渲染 _exclude 规则，返回生效的排除路径列表"""
    conf = yaml.safe_load((ROOT / 'copier.yml').read_text())
    env = Environment()
    patterns: list[str] = []
    for rule in conf.get('_exclude', []):
        rendered = env.from_string(str(rule)).render(**flags).strip()
        if rendered:
            patterns.extend(line.strip() for line in rendered.splitlines() if line.strip())
    return patterns


def is_excluded(rel_path: str, patterns: list[str]) -> bool:
    """判断相对路径是否命中排除规则（遵循 gitignore 语义）"""
    for pattern in patterns:
        pat = pattern.lstrip('/')
        if pat.endswith('/**'):
            base = pat[:-3].rstrip('/')
            if rel_path == base or rel_path.startswith(f'{base}/'):
                return True
        elif pat.endswith('/'):
            if rel_path.startswith(pat):
                return True
        elif pat.startswith('**/'):
            suffix = pat[3:]
            if rel_path == suffix or rel_path.endswith(f'/{suffix}'):
                return True
        elif rel_path == pat:
            return True
    return False


def collect_sources() -> set[str]:
    """收集模板源文件对应的渲染后相对路径"""
    paths: set[str] = set()
    for path in ROOT.rglob('*'):
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if not path.is_file():
            continue
        rel = str(path.relative_to(ROOT))
        paths.add(rel[:-len('.jinja')] if rel.endswith('.jinja') else rel)
    return paths


def collect_output(out_dir: Path) -> set[str]:
    """收集生成项目中的文件相对路径"""
    paths: set[str] = set()
    for path in out_dir.rglob('*'):
        if not path.is_file():
            continue
        rel = path.relative_to(out_dir)
        if any(part in SKIP_DIRS for part in rel.parts) or rel.suffix == '.pyc':
            continue
        paths.add(str(rel))
    return paths


def main() -> int:
    if len(sys.argv) != 2:
        print('用法: python scripts/check_excludes.py <生成项目目录>', file=sys.stderr)
        return 2

    out_dir = Path(sys.argv[1]).resolve()
    answers_file = out_dir / '.copier-answers.yml'
    if not answers_file.exists():
        print(f'未找到 {answers_file}', file=sys.stderr)
        return 2

    answers = yaml.safe_load(answers_file.read_text()) or {}
    flags = {key: value for key, value in answers.items() if key.startswith('enable_')}
    patterns = render_rules(flags)

    sources = collect_sources()
    outputs = collect_output(out_dir)

    errors = []
    for rel in sorted(sources):
        should_exclude = is_excluded(rel, patterns)
        present = rel in outputs
        if should_exclude and present:
            errors.append(f'应被排除但仍存在: {rel}')
        elif not should_exclude and not present:
            errors.append(f'应被保留但缺失: {rel}')

    for rel in sorted(outputs - sources):
        errors.append(f'生成项目存在多余文件: {rel}')

    # YAML 语法校验（条件渲染最容易在这里出问题）
    for rel in sorted(outputs):
        if not rel.endswith(('.yml', '.yaml')):
            continue
        try:
            yaml.safe_load((out_dir / rel).read_text())
        except yaml.YAMLError as e:
            errors.append(f'YAML 语法错误 {rel}: {e}')

    if errors:
        print('排除规则校验失败:')
        for error in errors:
            print(f'  - {error}')
        return 1

    print(f'排除规则校验通过（{len(sources)} 个源文件，{len(patterns)} 条规则）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
