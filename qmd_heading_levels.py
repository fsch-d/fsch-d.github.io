#!/usr/bin/env python3
"""Interactively increase Markdown heading levels in Quarto .qmd files.

Usage:
    python3 qmd_heading_levels.py .
    python3 qmd_heading_levels.py mod8/
    python3 qmd_heading_levels.py chapter.qmd --no-backup

For each ATX heading outside code fences, offer to add one '#' (up to level 6).
For a heading inside a Quarto callout, also offer to use it as the callout
 title, removing that heading line. Changes are saved with .bak backups.
"""
import argparse
import re
import shutil
from pathlib import Path

HEADING = re.compile(r'^( {0,3})(#{1,6})([ \t]+)(.*?)(\r?\n?)$')
FENCE_START = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
DIV_START = re.compile(r'^ {0,3}(:{3,})[ \t]*\{(.*)\}[ \t]*\r?\n?$')
DIV_END = re.compile(r'^ {0,3}(:{3,})[ \t]*\r?\n?$')
CALLOUT = re.compile(r'(?<!\S)\.callout-[\w-]+(?=\s|$)')
TITLE = re.compile(r'(?<![\w-])title\s*=')
HEADING_ATTRS = re.compile(r'\s*\{[^{}]*\}\s*$')


def ask(prompt, choices):
    while True:
        try:
            reply = input(prompt).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print('\nStopping.')
            return 'q'
        if reply in choices:
            return reply
        print('Please choose ' + ', '.join(choices) + '.')


def title_text(raw):
    """Strip common Markdown formatting and trailing heading attributes."""
    value = HEADING_ATTRS.sub('', raw).strip()
    value = re.sub(r'\[([^]]+)\]\([^)]*\)', r'\1', value)
    value = re.sub(r'(?<!\\)[`*_]', '', value)
    return value.strip()


def quote_title(value):
    # Quarto div attribute titles are double-quoted; escape backslashes/quotes.
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def scan(path, backup):
    original = path.read_bytes()
    try:
        source = original.decode('utf-8')
    except UnicodeDecodeError:
        print(f'Skipping non-UTF-8 file: {path}')
        return False, False
    lines = source.splitlines(keepends=True)
    output = list(lines)
    removed = set()
    fence = None  # (character, opening length)
    div_stack = []  # (opening line index, colon count, is_callout)
    changed = False
    quit_requested = False

    for index, line in enumerate(lines):
        if fence:
            # A closing fence may be longer than the opening one.
            match = re.match(r'^ {0,3}' + re.escape(fence[0]) + r'{' + str(fence[1]) + r',}[ \t]*\r?\n?$', line)
            if match:
                fence = None
            continue
        fm = FENCE_START.match(line)
        if fm:
            fence = (fm.group(1)[0], len(fm.group(1)))
            continue

        dm = DIV_START.match(line)
        if dm:
            div_stack.append((index, len(dm.group(1)), bool(CALLOUT.search(dm.group(2)))))
            continue
        close = DIV_END.match(line)
        if close:
            # Match the most recent div with a compatible fence length.
            if div_stack and len(close.group(1)) >= div_stack[-1][1]:
                div_stack.pop()
            continue

        hm = HEADING.match(line)
        if not hm or not hm.group(4).strip():
            continue
        indent, hashes, whitespace, body, newline = hm.groups()
        # A heading inside a generic fenced div may still be a heading;
        # offer title conversion only if the innermost containing div is a callout.
        callout = next((entry for entry in reversed(div_stack) if entry[2]), None)
        options = ['s', 'q']
        if len(hashes) < 6:
            options.insert(0, 'a')
        can_title = False
        if callout:
            opening_index = callout[0]
            opening = output[opening_index]
            opening_match = DIV_START.match(opening)
            can_title = bool(opening_match and not TITLE.search(opening_match.group(2)) and title_text(body))
            if can_title:
                options.insert(1 if 'a' in options else 0, 't')

        print(f'\n{path}:{index + 1}\n  {line.rstrip()}')
        if callout:
            print(f'  (inside callout starting at line {callout[0] + 1})')
        menu = []
        if 'a' in options:
            menu.append('[a]dd #')
        if 't' in options:
            menu.append('[t]urn into callout title')
        menu += ['[s]kip', '[q]uit']
        choice = ask(', '.join(menu) + ': ', options)
        if choice == 'q':
            quit_requested = True
            break
        if choice == 'a':
            output[index] = indent + '#' + hashes + whitespace + body + newline
            changed = True
        elif choice == 't':
            opening_match = DIV_START.match(output[opening_index])
            if opening_match is None:
                continue
            old = output[opening_index]
            endline = '\r\n' if old.endswith('\r\n') else ('\n' if old.endswith('\n') else '')
            # Insert before the closing brace; preserve other attributes.
            insertion = ' title=' + quote_title(title_text(body))
            close_brace = old.rfind('}')
            output[opening_index] = old[:close_brace].rstrip() + insertion + old[close_brace:]
            removed.add(index)
            changed = True

    if changed:
        updated = ''.join(value for i, value in enumerate(output) if i not in removed)
        if updated != source:
            if backup:
                backup_path = path.with_name(path.name + '.bak')
                if not backup_path.exists():
                    shutil.copy2(path, backup_path)
                else:
                    print(f'  Existing backup retained: {backup_path}')
            path.write_bytes(updated.encode('utf-8'))
            print(f'  Saved: {path}')
    return changed, quit_requested


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('path', nargs='?', default='.', type=Path, help='QMD file or directory (default: .)')
    parser.add_argument('--no-backup', action='store_true', help='Do not create .qmd.bak files')
    args = parser.parse_args()
    if args.path.is_file():
        paths = [args.path] if args.path.suffix.lower() == '.qmd' else []
    elif args.path.is_dir():
        paths = sorted(p for p in args.path.rglob('*.qmd') if p.is_file())
    else:
        parser.error(f'Path not found: {args.path}')
    if not paths:
        print('No .qmd files found.')
        return
    print(f'Found {len(paths)} .qmd file(s).')
    modified = 0
    for path in paths:
        changed, quit_requested = scan(path, not args.no_backup)
        modified += int(changed)
        if quit_requested:
            break
    print(f'Finished. Modified {modified} file(s).')


if __name__ == '__main__':
    main()
