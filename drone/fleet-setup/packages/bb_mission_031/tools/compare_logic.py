#!/usr/bin/env python3
"""Proof that the translation changed only texts (18.11): for every file that differs between
the untranslated and the translated overlay, the CODE must be the same once string literals
and comments are taken out. Interpolated parts ({x} in C# $"...", \\(x) in Swift, ${x} in JS
template strings, {x} in Python f-strings) are code and stay in the comparison.
HTML: the markup outside <script> is compared with its text and title/placeholder values out.

    python -B compare_logic.py <before overlay> <after overlay>
"""
import io
import os
import re
import sys
import tokenize


def py_code(text):
    out = []
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
            out.append(tokenize.tok_name[tok.type])
        elif tok.type == tokenize.STRING:
            out.append('STR')
        elif tok.type == getattr(tokenize, 'FSTRING_MIDDLE', -1):
            out.append('FSTR')
        else:
            out.append(tok.string)
    return [t for t in out if t != 'COMMENT']


def c_like_code(text, lang):
    """Code of C#, Swift or JS with literals as STR and comments out; interpolations kept."""
    out, i, n = [], 0, len(text)
    while i < n:
        c, two = text[i], text[i:i + 2]
        if two == '//':
            while i < n and text[i] != '\n':
                i += 1
        elif two == '/*':
            j = text.find('*/', i + 2)
            i = n if j < 0 else j + 2
        elif text.startswith('"""', i):                      # C# raw / Swift multi-line
            j = text.find('"""', i + 3)
            out.append('STR')
            i = n if j < 0 else j + 3
        elif lang == 'swift' and text.startswith('#"', i):
            j = text.find('"#', i + 2)
            out.append('STR')
            i = n if j < 0 else j + 2
        elif c in '"\'`' and not (c == "'" and lang == 'swift'):
            interp = (lang == 'cs' and i > 0 and text[i - 1] == '$') or lang == 'swift' or c == '`'
            q, j, parts = c, i + 1, []
            while j < n and text[j] != q:
                if text[j] == '\\' and lang == 'swift' and text[j + 1:j + 2] == '(' and interp:
                    depth, k = 1, j + 2
                    while k < n and depth:
                        depth += {'(': 1, ')': -1}.get(text[k], 0)
                        k += 1
                    parts.append('(' + text[j + 2:k - 1] + ')')
                    j = k
                    continue
                if text[j] == '\\':
                    j += 2
                    continue
                if interp and lang == 'cs' and text[j] == '{':
                    if text[j + 1:j + 2] == '{':
                        j += 2
                        continue
                    k = text.find('}', j)
                    parts.append('{' + text[j + 1:k] + '}')
                    j = k + 1
                    continue
                if c == '`' and text.startswith('${', j):
                    depth, k = 1, j + 2
                    while k < n and depth:
                        depth += {'{': 1, '}': -1}.get(text[k], 0)
                        k += 1
                    parts.append('${' + text[j + 2:k - 1] + '}')
                    j = k
                    continue
                j += 1
            out.append('STR' + ''.join(parts))
            i = j + 1
        else:
            out.append(c)
            i += 1
    return re.sub(r'\s+', ' ', ''.join(out)).strip()


def html_code(text):
    m = re.search(r'<script>(.*?)</script>', text, re.S)
    script = c_like_code(m.group(1), 'js') if m else ''
    markup = re.sub(r'<script>.*?</script>', '<script/>', text, flags=re.S)
    markup = re.sub(r'(title|placeholder|lang)="[^"]*"', r'\1=""', markup)
    tags = re.findall(r'<[^>]+>', markup)
    return script, tags


def code_of(path):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    if path.endswith('.py'):
        return py_code(text)
    if path.endswith('.html'):
        return html_code(text)
    if path.endswith('.cs'):
        return c_like_code(text, 'cs')
    if path.endswith('.swift'):
        return c_like_code(text, 'swift')
    if path.endswith(('.js', '.mjs')):
        return c_like_code(text, 'js')
    return None


def main(before, after):
    bad, checked = [], 0
    for dirpath, _, files in os.walk(after):
        for name in files:
            new = os.path.join(dirpath, name)
            old = os.path.join(before, os.path.relpath(new, after))
            if not os.path.exists(old):
                continue
            with open(old, 'rb') as f1, open(new, 'rb') as f2:
                if f1.read() == f2.read():
                    continue
            a, b = code_of(old), code_of(new)
            if a is None:
                bad.append('%s: changed and not a code file this tool knows' % os.path.relpath(new, after))
                continue
            checked += 1
            if a != b:
                bad.append('%s: the CODE differs, not only texts' % os.path.relpath(new, after))
            else:
                print('same code, texts only: %s' % os.path.relpath(new, after))
    for line in bad:
        print('DIFFERENT', line)
    print('compare_logic: %d changed files, %d with different code' % (checked, len(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2]))
