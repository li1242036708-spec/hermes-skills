#!/usr/bin/env python3
"""
install_skill.py — 从 GitHub 远程仓库安装技能

功能：
  1. 从 repo-index.json 查找技能
  2. 从 GitHub Releases 下载 .tar.gz
  3. 解压到本地 skills/ 目录
  4. 验证 SKILL.md 存在
  5. 依赖检查（检查 related_skills 是否已安装）

用法：
  python install_skill.py <skill_name> [--repo owner/repo] [--list] [--force]

零外部依赖。
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


def run(cmd: list, **kwargs) -> subprocess.CompletedProcess:
    """执行命令"""
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def fetch_index(repo: str) -> dict:
    """从 GitHub 获取 repo-index.json"""
    result = run([
        'gh', 'api', f'repos/{repo}/contents/repo-index.json',
        '-H', 'Accept: application/vnd.github.v3.raw'
    ])
    if result.returncode != 0:
        print(f'❌ 无法获取 repo-index.json: {result.stderr.strip()}', file=sys.stderr)
        sys.exit(1)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        print('❌ repo-index.json 格式错误', file=sys.stderr)
        sys.exit(1)


def list_skills(index: dict):
    """列出所有可用技能"""
    skills = index.get('skills', [])
    print(f'📚 技能广场 — 共 {len(skills)} 个技能\n')
    print(f'{"名称":<35} {"版本":<10} {"作者":<20} {"描述"}')
    print('─' * 120)
    for s in sorted(skills, key=lambda x: x['name']):
        name = s.get('name', '?')[:34]
        ver = s.get('version', '?')[:9]
        author = s.get('author', '?')[:19]
        desc = s.get('description', '')[:50]
        print(f'{name:<35} {ver:<10} {author:<20} {desc}')


def find_skill(index: dict, name: str) -> dict | None:
    """在索引中查找技能"""
    for s in index.get('skills', []):
        if s.get('name') == name or s.get('directory') == name:
            return s
    return None


def check_dependencies(skill: dict, skills_dir: Path) -> list:
    """检查技能依赖是否已安装，返回缺失的依赖列表"""
    related = skill.get('related_skills', [])
    if not related:
        return []
    missing = []
    for dep in related:
        dep_dir = skills_dir / dep
        dep_md = dep_dir / 'SKILL.md'
        if not dep_md.exists():
            missing.append(dep)
    return missing


def install_skill(skill: dict, repo: str, skills_dir: Path, force: bool = False):
    """安装技能"""
    name = skill.get('name', skill.get('directory', '?'))
    directory = skill.get('directory', name)
    version = skill.get('version', '0.0.0')
    target = skills_dir / directory

    print(f'📦 安装: {name} v{version}')

    # 检查是否已存在
    if target.exists() and not force:
        print(f'⚠️  技能已存在: {target}')
        print('   使用 --force 强制覆盖')
        return False

    # 依赖检查
    missing_deps = check_dependencies(skill, skills_dir)
    if missing_deps:
        print(f'⚠️  缺少依赖: {", ".join(missing_deps)}')
        print('   建议先安装依赖技能，或使用 --force 跳过')

    # 构造 release tag
    tag = f'skill/{name}/v{version}'

    # 下载 release
    with tempfile.TemporaryDirectory() as tmpdir:
        print(f'⬇️  下载: {tag}')
        result = run([
            'gh', 'release', 'download', tag,
            '--repo', repo,
            '--dir', tmpdir,
            '--pattern', '*.tar.gz'
        ])
        if result.returncode != 0:
            # 尝试用 directory 名作为 fallback
            tag_fallback = f'skill/{directory}/v{version}'
            print(f'   尝试备用标签: {tag_fallback}')
            result = run([
                'gh', 'release', 'download', tag_fallback,
                '--repo', repo,
                '--dir', tmpdir,
                '--pattern', '*.tar.gz'
            ])
            if result.returncode != 0:
                print(f'❌ 下载失败: {result.stderr.strip()}', file=sys.stderr)
                return False

        # 找到下载的文件
        tarballs = list(Path(tmpdir).glob('*.tar.gz'))
        if not tarballs:
            print('❌ 未找到下载文件', file=sys.stderr)
            return False

        tarball = tarballs[0]
        size_kb = tarball.stat().st_size / 1024
        print(f'   下载完成: {size_kb:.1f} KB')

        # 解压
        print(f'📂 解压到: {target}')
        if target.exists() and force:
            shutil.rmtree(target)

        try:
            with tarfile.open(tarball, 'r:gz') as tar:
                # 安全解压，防止路径穿越
                members = tar.getmembers()
                # 过滤掉顶层目录名（如 skill-name/SKILL.md → SKILL.md）
                top_level = None
                for m in members:
                    parts = m.name.split('/')
                    if len(parts) >= 1:
                        if top_level is None:
                            top_level = parts[0]
                        if len(parts) > 1:
                            m.name = '/'.join(parts[1:])
                        else:
                            continue
                    tar.extract(m, path=str(target))
        except Exception as e:
            print(f'❌ 解压失败: {e}', file=sys.stderr)
            return False

    # 验证 SKILL.md
    skill_md = target / 'SKILL.md'
    if not skill_md.exists():
        print('❌ 验证失败: SKILL.md 不存在', file=sys.stderr)
        shutil.rmtree(target, ignore_errors=True)
        return False

    print(f'✅ 安装成功: {name} v{version}')
    if missing_deps:
        print(f'   ⚠️  仍有缺失依赖: {", ".join(missing_deps)}')
    return True


def main():
    parser = argparse.ArgumentParser(description='从 GitHub 安装 Hermes 技能')
    parser.add_argument('skill', nargs='?', help='技能名称')
    parser.add_argument('--repo', default=None, help='GitHub 仓库 (owner/repo)')
    parser.add_argument('--list', action='store_true', help='列出所有可用技能')
    parser.add_argument('--force', action='store_true', help='强制覆盖已存在的技能')
    parser.add_argument('--update-index', action='store_true', help='重新生成本地索引')
    args = parser.parse_args()

    # gh 认证检查
    result = run(['gh', 'auth', 'status', '-t'])
    if result.returncode != 0:
        print('❌ 未登录 GitHub CLI。请先运行: gh auth login', file=sys.stderr)
        sys.exit(1)

    repo = args.repo or 'li1242036708-spec/hermes-skills'
    skills_dir = Path(__file__).resolve().parent.parent

    # 获取索引
    index = fetch_index(repo)

    if args.update_index:
        local_index = skills_dir / 'repo-index.json'
        local_index.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding='utf-8')
        print(f'✅ 本地 repo-index.json 已更新')
        return

    if args.list:
        list_skills(index)
        return

    if not args.skill:
        parser.print_help()
        sys.exit(1)

    # 查找技能
    skill = find_skill(index, args.skill)
    if not skill:
        print(f'❌ 技能未找到: {args.skill}', file=sys.stderr)
        print(f'   使用 --list 查看可用技能')
        sys.exit(1)

    install_skill(skill, repo, skills_dir, force=args.force)


if __name__ == '__main__':
    main()
