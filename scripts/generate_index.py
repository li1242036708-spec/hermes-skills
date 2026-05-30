#!/usr/bin/env python3
"""
扫描 skills/ 目录下所有 SKILL.md，解析 YAML frontmatter，
生成 repo-index.json 技能索引文件。
零外部依赖，仅用标准库。
"""

import os
import re
import json
import sys
from pathlib import Path


def parse_frontmatter(text: str) -> dict:
    """解析 YAML frontmatter（简易解析器，零依赖）"""
    match = re.match(r'^---\s*\n(.*?)\n---', text, re.DOTALL)
    if not match:
        return {}
    fm = {}
    current_key = None
    for line in match.group(1).splitlines():
        line = line.rstrip()
        if not line or line.startswith('#'):
            continue
        # 处理带子项的 key（如 triggers:）
        if re.match(r'^\s+-\s+', line):
            if current_key and isinstance(fm.get(current_key), list):
                val = re.sub(r'^\s+-\s+', '', line).strip().strip('"').strip("'")
                fm[current_key].append(val)
            continue
        kv = re.match(r'^(\w[\w_]*):\s*(.*)', line)
        if kv:
            key = kv.group(1)
            val = kv.group(2).strip()
            current_key = key
            # 解析值
            if val.startswith('[') and val.endswith(']'):
                # 内联列表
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


def scan_skills(skills_dir: Path) -> list:
    """扫描所有技能目录"""
    skills = []
    for entry in sorted(skills_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith('.'):
            continue
        skill_md = entry / 'SKILL.md'
        if not skill_md.exists():
            continue
        try:
            text = skill_md.read_text(encoding='utf-8')
        except Exception:
            continue
        fm = parse_frontmatter(text)
        if not fm.get('name'):
            fm['name'] = entry.name
        # 确保必要字段
        skill = {
            'name': fm.get('name', entry.name),
            'description': fm.get('description', ''),
            'version': fm.get('version', '0.0.1'),
            'author': fm.get('author', 'unknown'),
            'tags': fm.get('tags', []),
            'directory': entry.name,
        }
        if fm.get('related_skills'):
            skill['related_skills'] = fm['related_skills']
        if fm.get('category'):
            skill['category'] = fm['category']
        if fm.get('triggers'):
            skill['triggers'] = fm['triggers']
        if fm.get('license'):
            skill['license'] = fm['license']
        skills.append(skill)
    return skills


def main():
    script_dir = Path(__file__).resolve().parent
    skills_dir = script_dir.parent
    output = skills_dir / 'repo-index.json'

    skills = scan_skills(skills_dir)
    index = {
        'name': 'hermes-skills-crab',
        'description': 'Hermes Agent 技能广场 — crab profile 技能仓库',
        'version': '1.0.0',
        'author': 'li1242036708-spec',
        'license': 'MIT',
        'homepage': 'https://github.com/li1242036708-spec/hermes-skills',
        'skills_count': len(skills),
        'generated_at': __import__('datetime').datetime.utcnow().isoformat() + 'Z',
        'skills': skills,
    }

    output.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'✅ 已生成 repo-index.json，包含 {len(skills)} 个技能')
    for s in skills:
        print(f"   • {s['name']} v{s['version']}")


if __name__ == '__main__':
    main()
