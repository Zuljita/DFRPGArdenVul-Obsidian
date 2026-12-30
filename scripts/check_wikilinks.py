#!/usr/bin/env python3
import re
import sys
from pathlib import Path

VAULT = Path('vault')
SKIP_DIRS = {'.obsidian', 'attachments', 'templates'}


def all_md_files(root: Path):
    return [
        p for p in root.rglob('*.md')
        if not any(part in SKIP_DIRS for part in p.relative_to(root).parts)
    ]


def build_index(root: Path):
    # index by basename (case-sensitive) and lowercase stem for existence checks
    idx = {}
    for p in all_md_files(root):
        idx[p.name] = idx.get(p.name, []) + [p]
    return idx


LINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")


def check_file(path: Path, idx, vault_root: Path = VAULT):
    unbalanced = []
    missing = []
    with path.open('r', encoding='utf-8', errors='ignore') as f:
        for i, line in enumerate(f, 1):
            opens = line.count('[[')
            closes = line.count(']]')
            if opens != closes:
                unbalanced.append((i, line.rstrip('\n')))
            for m in LINK_RE.finditer(line):
                raw_target = m.group(1).strip()
                # Ignore external links and same-page headers
                if raw_target.startswith(('http://', 'https://', '#')):
                    continue
                target = raw_target.split('#', 1)[0].strip()
                if not target:
                    continue
                # Explicit path with file extension (e.g. .md, .png, .jpg, .pdf)
                if Path(target).suffix:
                    abs_path = vault_root / target
                    if not abs_path.exists():
                        missing.append((i, target))
                elif '/' in target:
                    abs_path = vault_root / (target + '.md')
                    if not abs_path.exists():
                        missing.append((i, target))
                else:
                    name = target + '.md'
                    if name not in idx:
                        missing.append((i, target))
    return unbalanced, missing


def expand_paths(raw_paths):
    expanded = []
    for raw in raw_paths:
        if raw == '--all':
            expanded.extend(sorted(all_md_files(VAULT)))
            continue
        p = Path(raw)
        if not p.exists():
            print(f"[skip] {raw} (not found)")
            continue
        if p.is_dir():
            expanded.extend(sorted(all_md_files(p)))
        else:
            expanded.append(p)
    return expanded


def main(paths):
    idx = build_index(VAULT)
    for path in expand_paths(paths):
        unbalanced, missing = check_file(path, idx, VAULT)
        if unbalanced or missing:
            print(f"\n== {path} ==")
        if unbalanced:
            print("-- Unbalanced lines --")
            for i, line in unbalanced:
                print(f"{i:5}: {line}")
        if missing:
            print("-- Missing targets --")
            # unique by (line, target)
            seen = set()
            for i, t in missing:
                if (i, t) in seen:
                    continue
                seen.add((i, t))
                print(f"{i:5}: {t}")


if __name__ == '__main__':
    if len(sys.argv) == 1:
        # default: check all sessions
        paths = sorted(str(p) for p in (VAULT / 'sessions').glob('Session *.md'))
    else:
        paths = sys.argv[1:]
    main(paths)
