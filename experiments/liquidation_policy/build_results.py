"""Assemble results.md from the hand-written results_src.md and the generated tables.md.

A line `<<section: HEADING PREFIX>>` in results_src.md is replaced by that section of tables.md (from its heading line,
exclusive, to the next heading of the same or a higher level). python -B build_results.py
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
tables = open(f'{HERE}/tables.md').read().splitlines()


def section(prefix):
    for i, line in enumerate(tables):
        m = re.match(r'^(#+)\s+(.*)$', line)
        if m and m.group(2).startswith(prefix):
            level = len(m.group(1))
            out = []
            for line2 in tables[i + 1:]:
                m2 = re.match(r'^(#+)\s', line2)
                if m2 and len(m2.group(1)) <= level:
                    break
                out.append(line2)
            return '\n'.join(out).strip('\n')
    raise KeyError(prefix)


src = open(f'{HERE}/results_src.md').read()
out = re.sub(r'<<section:\s*(.*?)>>', lambda m: section(m.group(1).strip()), src)
open(f'{HERE}/results.md', 'w').write(out)
print('results.md', len(out.splitlines()), 'lines')
