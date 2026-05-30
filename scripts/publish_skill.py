#!/usr/bin/env python3
"""
publish_skill.py — 发布技能到 GitHub 远程仓库

功能：
  1. 读取指定技能目录的 SKILL.md frontmatter
  2. 打包技能为 .tar.gz
  3. 创建 GitHub Release 并上传 artifact
  4. 更新远程 repo-index.json

用法：
  python publish_skill.py <skill_directory> [--repo owner/repo]

零外部依赖，使用 gh CLI 完成 GitHub 操作。
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path


def parse_frontmatter(text: str) -> dict:
    """简易 YAML frontmatter 解析器"""
    match = re.match(r'^---\s*\n(.*?)\n---', text, re.DOTALL)
    if not match:
        return {}
    fm = {}
    current_key = None
    for line in match.group(1).splitlines():
        line = line.rstrip()
        if not line or line.startswith('#'):
            continue
        if re.match(r'^\s+-\s+', line):
            if current_key and isinstance(fm.get(current_key), list):
                val = re.sub(r'^\s+-\s+', '', line).strip().strip('"').strip("'")
                fm[current_key].append(val)
            continue
        kv = re.match(r'^(\w[\w_]*):\s*(.*)', line)
        if kv:
            key, val = kv.group(1), kv.group(2).strip()
            current_key = key
            if val.startswith('[') and val.endswith(']'):
                items = val[1:-1].split(',')
                fm[key] = [i.strip().strip('"').strip("'") for i in items if i.strip()]
            elif val.startswith('"') and val.endswith('"'):
                fm[key] = val[1:-1]
            elif val.startswith("'") and val.endswith("'"):
                fm[key] = val[1:-1]
            elif val == '':
                fm[key] = []
            else:
                fm[key] = val
    return fm


def run(cmd: list, **kwargs) -> subprocess.CompletedProcess:
    """执行命令并检查返回值"""
    result = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    if result.returncode != 0:
        print(f'❌ 命令失败: {" ".join(cmd)}', file=sys.stderr)
        print(f'   stderr: {result.stderr.strip()}', file=sys.stderr)
    return result


def check_gh_auth() -> str | None:
    """检查 gh 登录状态，返回用户名"""
    result = run(['gh', 'auth', 'status', '-t'])
    if result.returncode != 0:
        return None
    for line in result.stderr.splitlines():
        if 'Logged in to github.com account' in line:
            match = re.search(r'account (\S+)', line)
            if match:
                return match.group(1)
    return None


def create_tarball(skill_dir: Path, tmpdir: Path) -> Path:
    """将技能目录打包为 .tar.gz"""
    name = skill_dir.name
    tarball = tmpdir / f'{name}.tar.gz'
    with tarfile.open(tarball, 'w:gz') as tar:
        for item in skill_dir.rglob('*'):
            if item.is_file():
                arcname = f'{name}/{item.relative_to(skill_dir)}'
                tar.add(item, arcname=arcname)
    return tarball


def publish_skill(skill_dir: Path, repo: str, dry_run: bool = False):
    """发布技能到 GitHub"""
    skill_md = skill_dir / 'SKILL.md'
    if not skill_md.exists():
        print(f'❌ {skill_dir} 中没有 SKILL.md', file=sys.stderr)
        sys.exit(1)

    text = skill_md.read_text(encoding='utf-8')
    fm = parse_frontmatter(text)
    skill_name = fm.get('name', skill_dir.name)
    version = fm.get('version', '0.0.1')
    description = fm.get('description', '')
    tag = f'skill/{skill_name}/v{version}'

    print(f'📦 准备发布: {skill_name} v{version}')
    print(f'   描述: {description}')
    print(f'   标签: {tag}')
    print(f'   仓库: {repo}')

    if dry_run:
        print('🔍 [dry-run] 跳过实际发布')
        return

    # 打包
    with tempfile.TemporaryDirectory() as tmpdir:
        tarball = create_tarball(skill_dir, Path(tmpdir))
        size_kb = tarball.stat().st_size / 1024
        print(f'   打包完成: {size_kb:.1f} KB')

        # 创建 GitHub Release
        print(f'🚀 创建 Release: {tag}')
        release_title = f'{skill_name} v{version}'
        cmd = [
            'gh', 'release', 'create', tag,
            str(tarball),
            '--repo', repo,
            '--title', release_title,
            '--notes', f'{description}\n\n技能名称: {skill_name}\n版本: {version}',
        ]
        result = run(cmd)
        if result.returncode == 0:
            print(f'✅ 发布成功: {result.stdout.strip()}')
        else:
            print(f'❌ 发布失败')
            sys.exit(1)

    # 更新远程 repo-index.json
    print('📋 更新 repo-index.json...')
    update_remote_index(repo)


def update_remote_index(repo: str):
    """重新生成并推送 repo-index.json"""
    # 先拉取最新索引
    result = run([
        'gh', 'api', f'repos/{repo}/contents/repo-index.json',
        '-H', 'Accept: application/vnd.github.v3.raw'
    ])

    existing = []
    if result.returncode == 0:
        try:
            old_index = json.loads(result.stdout)
            existing = old_index.get('skills', [])
        except json.JSONDecodeError:
            pass

    # 重新扫描本地技能
    script_dir = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(script_dir / 'scripts'))
    from generate_index import scan_skills
    skills = scan_skills(script_dir)

    index = {
        'name': 'hermes-skills-crab',
        'description': 'Hermes Agent 技能广场 — crab profile 技能仓库',
        'version': '1.0.0',
        'author': 'li1242036708-spec',
        'license': 'MIT',
        'homepage': f'https://github.com/{repo}',
        'skills_count': len(skills),
        'generated_at': datetime.utcnow().isoformat() + 'Z',
        'skills': skills,
    }

    # 写入本地
    index_path = script_dir / 'repo-index.json'
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'✅ 本地 repo-index.json 已更新 ({len(skills)} 个技能)')


def main():
    parser = argparse.ArgumentParser(description='发布 Hermes 技能到 GitHub')
    parser.add_argument('skill', help='技能目录路径或名称')
    parser.add_argument('--repo', default=None, help='GitHub 仓库 (owner/repo)')
    parser.add_argument('--dry-run', action='store_true', help='仅预览，不实际发布')
    args = parser.parse_args()

    # 检查 gh 认证
    username = check_gh_auth()
    if not username:
        print('❌ 未登录 GitHub CLI。请先运行: gh auth login', file=sys.stderr)
        sys.exit(1)
    print(f'👤 GitHub 用户: {username}')

    # 确定技能目录
    skill_path = Path(args.skill)
    if not skill_path.is_absolute():
        # 相对于 skills/ 目录
        skills_dir = Path(__file__).resolve().parent.parent
        skill_path = skills_dir / skill_path

    if not skill_path.is_dir():
        print(f'❌ 技能目录不存在: {skill_path}', file=sys.stderr)
        sys.exit(1)

    # 确定仓库
    repo = args.repo or f'{username}/hermes-skills'

    publish_skill(skill_path, repo, dry_run=args.dry_run)


if __name__ == '__main__':
    main()
