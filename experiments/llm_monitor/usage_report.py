"""Token use per agent call from the run logs, a projection to a full run, and the cost under other models.

  python usage_report.py --smoke-dir <OUT>          (reads <OUT>/run_*/decisions-*.jsonl, <OUT>/reflect/reflect-*.jsonl,
                                                     <OUT>/count/counts.json; writes <OUT>/usage_report.md and
                                                     example transcripts example_monitor_<mode>.md, example_reflect.md)
Prices come from genai-prices (bundled with Pydantic AI), computed call by call so per-request tiers apply correctly.
"""
import argparse
import glob
import json
import os

import numpy as np

MODELS = [('deepseek', 'deepseek-chat'), ('openai', 'gpt-5-mini'), ('openai', 'gpt-5'),
          ('anthropic', 'claude-haiku-5-5'), ('anthropic', 'claude-sonnet-5-5'), ('anthropic', 'claude-opus-5-5')]


def read(pattern):
    rows = []
    for p in sorted(glob.glob(pattern)):
        rows += [json.loads(line) for line in open(p) if line.strip()]
    return rows


def calls(rows):
    """Agent runs that reached the model (status ok, or failed after spending tokens)."""
    return [r for r in rows if r.get('status') not in ('offline', 'screened', 'cap')]


def tokens(r):
    u = r.get('usage') or {}
    return (int(u.get('input_tokens', 0)), int(u.get('output_tokens', 0)), int(u.get('requests', 0)), int(u.get('tool_calls', 0)),
            int(u.get('cache_read_tokens', 0)))


def price(inp, out, prov, ref, cached=0):
    from genai_prices import Usage, calc_price
    try:
        u = Usage(input_tokens=inp, output_tokens=out, cache_read_tokens=cached)
        return float(calc_price(u, model_ref=ref, provider_id=prov).total_price)
    except Exception:
        return float('nan')


def stats(rows):
    t = np.array([tokens(r) for r in rows if r.get('usage')], float).reshape(-1, 5)
    if not len(t):
        return None
    tools = {}
    for r in rows:
        for m in r.get('messages') or []:
            for part in m.get('parts', []):
                if part.get('part_kind') == 'tool-call':
                    tools[part['tool_name']] = tools.get(part['tool_name'], 0) + 1
    cost = {f'{p}:{m}': float(np.mean([price(int(i), int(o), p, m) for i, o, _, _, _ in t])) for p, m in MODELS}
    cost_cached = {f'{p}:{m}': float(np.mean([price(int(i), int(o), p, m, int(c)) for i, o, _, _, c in t])) for p, m in MODELS}
    billed = [float(r['usage']['cost']) for r in rows if (r.get('usage') or {}).get('cost') not in (None, '0')]
    return dict(calls=len(rows), ok=sum(r['status'] == 'ok' for r in rows),
                failed={s: sum(r['status'] == s for r in rows) for s in {r['status'] for r in rows} if s != 'ok'},
                input_mean=t[:, 0].mean(), input_p90=np.percentile(t[:, 0], 90), output_mean=t[:, 1].mean(),
                output_p90=np.percentile(t[:, 1], 90), requests_mean=t[:, 2].mean(), tool_calls_mean=t[:, 3].mean(),
                cached_share=t[:, 4].sum() / max(t[:, 0].sum(), 1), tools=tools, cost_per_call=cost, cost_cached=cost_cached,
                billed_mean=float(np.mean(billed)) if billed else None)


def transcript(r, title):
    lines = [f'# {title}', '', f"status {r['status']}, usage {json.dumps(r.get('usage', {}))}", '']
    for m in r.get('messages') or []:
        for part in m.get('parts', []):
            kind = part.get('part_kind')
            body = part.get('content', part.get('args', ''))
            if kind == 'tool-call':
                body = f"{part['tool_name']}({json.dumps(part.get('args'))})"
            elif not isinstance(body, str):
                body = json.dumps(body, indent=1, default=str)
            lines += [f'## {kind}', '', '```', str(body)[:6000], '```', '']
        if m.get('instructions') and '## instructions' not in lines:
            lines = lines[:4] + ['## instructions', '', '```', m['instructions'], '```', ''] + lines[4:]
    if r.get('decisions'):
        lines += ['## applied', '', '```', json.dumps(r['decisions'], indent=1), '```']
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--smoke-dir', required=True)
    a = ap.parse_args()
    d = a.smoke_dir
    out = ['# Token use of the monitoring and reflection agents (smoke run)', '']
    counts = json.load(open(f'{d}/count/counts.json')) if os.path.exists(f'{d}/count/counts.json') else None
    per_ep = {}
    if counts:
        total_eps = sum(c['episodes'] for c in counts)
        rep = [c for c in counts if c['replayed']]
        n_rep = sum(c['replayed'] for c in rep)
        for k in rep[0]:
            if k.startswith('calls_'):
                per_ep[k] = sum(c[k] for c in rep) / max(n_rep, 1)
        out += [f'Scoring quarter: {total_eps:,} episodes in {len(counts)} shards; call counts from replaying {n_rep:,} '
                f'episodes in {len(rep)} shards (deterministic monitor, no LLM).', '',
                '| Cadence | Ask when | Agent calls per episode | Agent calls, full quarter |', '|---|---|---|---|']
        for k, v in per_ep.items():
            _, c, s = k.split('_')
            when = 'every review with an open position' if s == 'sNone' else f'some p_liq_24h >= {s[1:]}'
            out.append(f'| {c[1:]} min | {when} | {v:.1f} | {v * total_eps:,.0f} |')
        out.append('')
    sections = [(f'Monitoring agent, memory = {m}', calls(read(f'{d}/run_{m}/decisions-*.jsonl')), f'example_monitor_{m}.md')
                for m in ('none', 'raw', 'reflected')]
    sections.append(('Reflection agent', calls(read(f'{d}/reflect/reflect*.jsonl')), 'example_reflect.md'))
    for title, rows, ex in sections:
        st = stats(rows)
        out += [f'## {title}', '']
        if st is None:
            out += ['No model calls logged.', '']
            continue
        out += [f"{st['calls']} calls, {st['ok']} answered; failures {st['failed'] or 'none'}.", '',
                '| Per call | Mean | p90 |', '|---|---|---|',
                f"| Input tokens | {st['input_mean']:,.0f} | {st['input_p90']:,.0f} |",
                f"| Output tokens | {st['output_mean']:,.0f} | {st['output_p90']:,.0f} |",
                f"| Model requests | {st['requests_mean']:.1f} | |", f"| Tool calls | {st['tool_calls_mean']:.1f} | |", '',
                f"Tools used: {st['tools']}", '',
                f"{st['cached_share']:.0%} of input tokens were prompt-cache hits on DeepSeek; DeepSeek's own cost field averaged "
                f"{st['billed_mean'] if st['billed_mean'] is None else round(st['billed_mean'], 5)} USD per call.", '',
                '| Model | USD per call, list price | USD per call, same cache hits |' + (' USD, full quarter: 120 min, every review | USD, full quarter: 120 min, p >= 0.01 |' if per_ep else ''),
                '|---|---|---|' + ('---|---|' if per_ep else '')]
        full, screened = per_ep.get('calls_c120_sNone'), per_ep.get('calls_c120_s0.01')
        for k, v in st['cost_per_call'].items():
            vc = st['cost_cached'][k]
            tail = (f' {vc * full * total_eps:,.0f} | {vc * screened * total_eps:,.0f} |' if (full and 'Monitoring' in title)
                    else (' | |' if per_ep else ''))
            out.append(f'| {k} | {v:.5f} | {vc:.5f} |' + tail)
        out.append('')
        good = [r for r in rows if r['status'] == 'ok'] or rows
        with open(f'{d}/{ex}', 'w') as f:
            f.write(transcript(max(good, key=lambda r: tokens(r)[3]), title))
    open(f'{d}/usage_report.md', 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
