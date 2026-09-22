"""Deterministic illustrations of already-calculated drawdown trajectories.

This module does not replay accounts, choose a controller, or calculate prevalence.
The dependency-free helpers may be imported by the analysis runtime. Rendering uses
ReportLab in the bundled desktop Python runtime and produces SVG, PDF and PNG.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

D = Decimal
DAY_MS = 86_400_000
KINDS = ('returned_within', 'deeper_decline', 'active_within')
TITLES = {
    'returned_within': 'Crossed 10%, then returned within the allowance',
    'deeper_decline': 'Crossed 10%, then fell substantially further',
    'active_within': 'Actively exposed, with no observed strict 10% breach',
}


def utc(ms, fmt='%Y-%m-%d %H:%M:%S UTC'):
    return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).strftime(fmt)


def serial(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: serial(v) for key, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serial(v) for v in value]
    return value



def _truth(value):
    return value is True or str(value).lower() in ('true', '1')


def select_examples(metrics):
    """Choose three hindsight illustrations; these selections estimate no rates.

    Only 10% rows from complete, exposed windows are eligible. A_10000 is tried
    first. Other scenarios follow capital then regime. A same-scenario trio is
    preferred. Within categories the tie-breakers are fully deterministic.
    """
    rows = [r for r in metrics if D(str(r['allowance'])) == D('.10')
            and not _truth(r['censored']) and not _truth(r['no_exposure'])]
    if not rows:
        return {}, dict(missing=list(KINDS), rule='No eligible exposed uncensored run')
    scenarios = sorted({r['scenario_id'] for r in rows},
                       key=lambda sid: (sid != 'A_10000',
                           D(str(next(r['capital'] for r in rows if r['scenario_id'] == sid))), sid))

    def candidates(source):
        recovered = sorted([r for r in source if _truth(r['strict_breach'])
                            and _truth(r['returned_within_allowance'])],
                           key=lambda r: (D(str(r['max_drawdown_fraction'])) >= D('.30'),
                                          r['window_id']))
        deeper = sorted([r for r in source if D(str(r['max_drawdown_fraction'])) >= D('.30')
                         and D(str(r['max_drawdown_fraction']))-(D(1)-D(str(r['first_breach_equity']))/D(str(r['first_breach_peak']))) >= D('.10')
                         and int(r['max_drawdown_observation_index']) > int(r['first_breach_observation_index'])],
                        key=lambda r: (_truth(r['returned_within_allowance']),
                                       -D(str(r['max_drawdown_fraction'])), r['window_id']))
        within = sorted([r for r in source if not _truth(r['strict_breach'])],
                        key=lambda r: (-int(r.get('active_minutes') or 0), r['window_id']))
        # Search a distinct recovered/deeper pair; a recovered path may itself
        # also meet the deeper criterion and must not fill two illustration slots.
        for rec in recovered:
            dep = next((r for r in deeper if r['window_id'] != rec['window_id']), None)
            if dep is not None and within:
                return dict(returned_within=rec, deeper_decline=dep, active_within=within[0])
        result = {}
        used = set()
        for kind, options in zip(KINDS, (recovered, deeper, within)):
            pick = next((r for r in options if (r['window_id'],r['scenario_id']) not in used), None)
            if pick:
                result[kind] = pick
                used.add((pick['window_id'],pick['scenario_id']))
        return result

    chosen = None
    for scenario in scenarios:
        attempt = candidates([r for r in rows if r['scenario_id'] == scenario])
        if len(attempt) == 3:
            chosen = attempt
            break
    if chosen is None:
        chosen = candidates(rows)
    return chosen, dict(
        preferred_scenario='A_10000', scenario_search_order=scenarios,
        same_scenario=len({r['scenario_id'] for r in chosen.values()}) <= 1,
        missing=[kind for kind in KINDS if kind not in chosen],
        rule=('Hindsight illustrations among exposed uncensored windows, using 10% rows. '
              'Try A_10000, then capital/regime order for a common-scenario trio. '
              'Returning: strict breach then returned within; prefer maxDD below 30%, '
              'then lexical window ID. Deeper: maximum drawdown >= 30%, at least 10 percentage points '
              'deeper than the first observed breach, and a later native observation; '
              'prefer never returned within, then largest maxDD, then lexical ID. '
              'Active noncrossing: no strict breach; most active minutes then lexical ID. '
              'Use distinct histories for returning/deeper examples. If no common '
              'scenario offers all three, apply those same category rankings across '
              'eligible scenarios and report the difference. Categories are illustrations, '
              'not prevalence or decision-input labels.'))

def validate_path(rows):
    """Check the plotting contract without changing native tie order."""
    if not rows:
        raise ValueError('A trajectory needs saved observations')
    last_time = None
    last_peak = None
    for row in rows:
        now = int(row['time_ms'])
        peak = D(str(row['running_peak']))
        equity = D(str(row['equity']))
        drawdown = D(str(row['drawdown']))
        if last_time is not None and now < last_time:
            raise ValueError('Figure path is not in chronological native order')
        if peak <= 0 or (last_peak is not None and peak < last_peak):
            raise ValueError('Figure running peak must stay positive and persist')
        if equity > peak:
            raise ValueError('Equity exceeds the supplied running peak')
        if abs(drawdown - (peak-equity)/peak) > D('1e-12'):
            raise ValueError('Figure drawdown disagrees with supplied equity and peak')
        last_time, last_peak = now, peak


def thin_path(rows, bins=1200):
    """Keep endpoints and per-bin equity/DD extrema in original native order.

    This is only a display reduction. Calculated metrics use every saved state.
    Tied states that are extrema keep their incoming sequence rather than being
    arbitrarily sorted by a string identifier.
    """
    validate_path(rows)
    if len(rows) <= bins * 4:
        return rows
    start, stop = int(rows[0]['time_ms']), int(rows[-1]['time_ms'])
    width = max(1, stop-start)
    groups = {}
    for i, row in enumerate(rows):
        bucket = min(bins-1, (int(row['time_ms'])-start)*bins//width)
        groups.setdefault(bucket, []).append(i)
    keep = {0, len(rows)-1}
    for indices in groups.values():
        keep.update((indices[0], indices[-1]))
        for key in ('equity', 'drawdown', 'running_peak'):
            keep.add(min(indices, key=lambda i: D(str(rows[i][key]))))
            keep.add(max(indices, key=lambda i: D(str(rows[i][key]))))
    # Preserve displayed threshold crossings and returns, including tied changes.
    for i in range(1, len(rows)):
        prev, now = D(str(rows[i-1]['drawdown'])), D(str(rows[i]['drawdown']))
        if any((prev > a) != (now > a) for a in (D('.1'), D('.15'), D('.2'))):
            keep.update((i-1, i))
    return [rows[i] for i in sorted(keep)]


def _nice_ticks(low, high, count=5):
    from math import floor, ceil, log10
    span = max(high-low, 1e-9)
    raw = span / count
    base = 10 ** floor(log10(raw))
    step = next((x*base for x in (1, 2, 2.5, 5, 10) if x*base >= raw), 10*base)
    return [i*step for i in range(ceil(low/step), floor(high/step)+1)]


def _plot(drawing, x, y, width, height, data, colors, dash, ymin, ymax,
          xticks, xlabels, yticks, unit_label, show_x=True):
    from reportlab.graphics.charts.lineplots import LinePlot
    from reportlab.graphics.shapes import String
    from reportlab.lib.colors import HexColor
    plot = LinePlot()
    plot.x, plot.y, plot.width, plot.height = x, y, width, height
    plot.data = data
    plot.joinedLines = 1
    plot.lineLabelFormat = None
    plot.xValueAxis.valueMin, plot.xValueAxis.valueMax = xticks[0], xticks[-1]
    plot.xValueAxis.valueSteps = xticks
    plot.xValueAxis.labelTextFormat = lambda value: xlabels[min(range(len(xticks)), key=lambda i: abs(xticks[i]-value))] if show_x else ''
    plot.xValueAxis.labels.fontName = 'Helvetica'
    plot.xValueAxis.labels.fontSize = 10
    plot.xValueAxis.labels.dy = -7
    plot.xValueAxis.strokeColor = HexColor('#abb5bf')
    plot.xValueAxis.tickDown = 3
    plot.yValueAxis.valueMin, plot.yValueAxis.valueMax = ymin, ymax
    plot.yValueAxis.valueSteps = yticks
    plot.yValueAxis.labelTextFormat = lambda v: f'{v:,.2f}'.rstrip('0').rstrip('.')
    plot.yValueAxis.labels.fontName = 'Helvetica'
    plot.yValueAxis.labels.fontSize = 10
    plot.yValueAxis.labels.dx = -7
    plot.yValueAxis.strokeColor = HexColor('#abb5bf')
    plot.yValueAxis.visibleGrid = True
    plot.yValueAxis.gridStrokeColor = HexColor('#e7edf0')
    plot.yValueAxis.gridStrokeWidth = .6
    plot.yValueAxis.tickLeft = 0
    for i, color in enumerate(colors):
        plot.lines[i].strokeColor = HexColor(color)
        plot.lines[i].strokeWidth = 1.3 if i == 0 else 1
        if dash[i]:
            plot.lines[i].strokeDashArray = dash[i]
        plot.lines[i].symbol = None
    drawing.add(plot)
    drawing.add(String(x, y+height+12, unit_label, fontName='Helvetica-Bold', fontSize=11, fillColor=HexColor('#344654')))
    return plot


def render_example(example, output):
    """Render a complete selected path. Input values are retained as exact text."""
    from reportlab.graphics import renderPDF, renderSVG
    from reportlab.graphics.shapes import Drawing, Line, String, Circle, Polygon
    from reportlab.lib.colors import HexColor
    rows = example['path']
    shown = thin_path(rows)
    start, stop = int(rows[0]['time_ms']), int(rows[-1]['time_ms'])
    span_days = max((stop-start)/DAY_MS, 1/1440)
    x_values = [(int(row['time_ms'])-start)/DAY_MS for row in shown]
    max_abs = max(abs(float(row['equity'])) for row in rows)
    scale = 1000 if max_abs >= 2000 else 1
    series = [list(zip(x_values, [float(row[key])/scale for row in shown])) for key in ('equity', 'running_peak')]
    series.append(list(zip(x_values, [.9*float(row['running_peak'])/scale for row in shown])))
    dd = list(zip(x_values, [100*float(row['drawdown']) for row in shown]))
    vals = [v for s in series for _, v in s]
    ymin, ymax = min(vals), max(vals)
    pad = max((ymax-ymin)*.09, max_abs/scale*.015, 1e-9)
    ymin, ymax = ymin-pad, ymax+pad
    ddmax = max(23, max(y for _, y in dd)*1.10)
    xticks = [span_days*i/5 for i in range(6)]
    xlabels = [utc(start+int(t*DAY_MS), '%d %b\n%H:%M') for t in xticks]
    # Single-line dates avoid ambiguous multiline-axis font rendering in SVG.
    xlabels = [utc(start+int(t*DAY_MS), '%d %b %H:%M') for t in xticks]
    drawing = Drawing(1080, 770)
    ink, muted = HexColor('#172b3a'), HexColor('#536774')
    drawing.add(String(72, 736, TITLES[example['kind']], fontName='Helvetica-Bold', fontSize=20, fillColor=ink))
    drawing.add(String(72, 710, f"{example['scenario_id']}  |  {example['window_id']}  |  independently reset window", fontName='Helvetica', fontSize=11, fillColor=muted))
    drawing.add(String(72, 692, f"Source account {example['account']}  |  {utc(start, '%Y-%m-%d')} to {utc(stop, '%Y-%m-%d')} UTC", fontName='Helvetica', fontSize=9, fillColor=muted))
    x, w = 86, 920
    _plot(drawing, x, 374, w, 264, series,
          ['#087f8c', '#254364', '#cf8928'], [None, [2, 3], [7, 3]],
          ymin, ymax, xticks, xlabels, _nice_ticks(ymin, ymax),
          'Account equity (thousand USDT)' if scale == 1000 else 'Account equity (USDT)', False)
    ddseries = [dd] + [[(0, level), (span_days, level)] for level in (10, 15, 20)]
    _plot(drawing, x, 151, w, 143, ddseries,
          ['#087f8c', '#cf8928', '#a06eac', '#9a3c4b'], [None, [7, 3], [4, 3], [2, 3]],
          0, ddmax, xticks, xlabels, _nice_ticks(0, ddmax), 'Fall from running peak (%)')
    legend = [('Equity', '#087f8c', None), ('Running peak', '#254364', [2, 3]), ('10% boundary', '#cf8928', [7, 3])]
    for i, (label, color, dash) in enumerate(legend):
        lx = 86+i*190
        drawing.add(Line(lx, 665, lx+24, 665, strokeColor=HexColor(color), strokeWidth=1.7, strokeDashArray=dash))
        drawing.add(String(lx+31, 661, label, fontName='Helvetica', fontSize=11, fillColor=ink))
    # Event markers occupy a small rug; they do not imply drawdown-control actions.
    instructions = [m for m in example.get('markers', []) if m.get('event_type') == 'instruction']
    maintenance = [m for m in example.get('markers', []) if m.get('event_type') == 'margin_breach']
    for marker in instructions:
        mx = x+(int(marker['time_ms'])-start)/DAY_MS/span_days*w
        if x <= mx <= x+w:
            drawing.add(Line(mx, 367, mx, 372, strokeColor=HexColor('#91a6b2'), strokeWidth=.45))
    for marker in maintenance:
        mx = x+(int(marker['time_ms'])-start)/DAY_MS/span_days*w
        if x <= mx <= x+w:
            drawing.add(Line(mx, 374, mx, 638, strokeColor=HexColor('#bd3244'), strokeWidth=.8, strokeDashArray=[2, 3]))
            drawing.add(Polygon([mx-4, 646, mx+4, 646, mx, 639], fillColor=HexColor('#bd3244'), strokeColor=None))
    drawdowns = [D(str(row['drawdown'])) for row in rows]
    first_index = next((i for i, value in enumerate(drawdowns) if value > D('.1')), None)
    if first_index is not None:
        mx = x+(int(rows[first_index]['time_ms'])-start)/DAY_MS/span_days*w
        my = 151+float(drawdowns[first_index])*100/ddmax*143
        drawing.add(Circle(mx, my, 3.6, fillColor=HexColor('#cf8928'), strokeColor=HexColor('#ffffff'), strokeWidth=.8))
    drawing.add(String(86, 342, f"Instruction arrivals: {len(instructions):,} gray ticks. Existing maintenance events: {len(maintenance):,} red markers.", fontName='Helvetica', fontSize=10, fillColor=muted))
    drawing.add(String(86, 328, 'No new close, commission or admission change occurs when a drawdown boundary is crossed.', fontName='Helvetica', fontSize=10, fillColor=muted))
    ddlegend = [('10%', '#cf8928'), ('15%', '#a06eac'), ('20%', '#9a3c4b')]
    for i, (label, color) in enumerate(ddlegend):
        lx = 736+i*86
        drawing.add(Line(lx, 309, lx+21, 309, strokeColor=HexColor(color), strokeWidth=1.2, strokeDashArray=[4, 3]))
        drawing.add(String(lx+26, 305, label, fontName='Helvetica', fontSize=10, fillColor=ink))
    drawing.add(String(86, 113, 'UTC. Lines join saved observations; tied native event states retain their order.', fontName='Helvetica', fontSize=10, fillColor=muted))
    drawing.add(String(86, 96, f"{len(rows):,} observations; {len(shown):,} displayed points preserve local extrema and threshold crossings.", fontName='Helvetica', fontSize=10, fillColor=muted))
    drawing.add(String(86, 79, 'Minute observations cannot establish exact intraminute extremes or the instant of first crossing.', fontName='Helvetica', fontSize=10, fillColor=muted))
    drawing.add(String(86, 54, 'Selected with hindsight for illustration. Recovery or a later loss does not validate an intervention decision.', fontName='Helvetica-Oblique', fontSize=10, fillColor=muted))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    base = output / example['kind']
    renderSVG.drawToFile(drawing, str(base.with_suffix('.svg')))
    renderPDF.drawToFile(drawing, str(base.with_suffix('.pdf')))
    converter = shutil.which('pdftoppm')
    if converter:
        subprocess.run([converter, '-png', '-singlefile', '-r', '135', str(base.with_suffix('.pdf')), str(base)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return dict(kind=example['kind'], window_id=example['window_id'], scenario_id=example['scenario_id'],
                observations=len(rows), displayed_points=len(shown), instruction_markers=len(instructions),
                maintenance_markers=len(maintenance), files=[p.name for p in output.glob(example['kind']+'.*')])



def build_figure_inputs(run_root, review_root):
    """Read only three chosen saved paths after the population metrics exist."""
    import csv
    from .drawdown_review import build_jobs, load_saved_path, annotate_path
    run_root, review_root = Path(run_root), Path(review_root)
    manifest_path = run_root/'run-manifest.json'
    manifest = json.loads(manifest_path.read_text())
    with (review_root/'per-run-metrics.csv').open(newline='') as f:
        metrics = list(csv.DictReader(f))
    jobs = build_jobs(run_root, manifest, authenticate=False)
    by_key = {(j['summary']['window_id'],j['summary']['scenario_id']):j for j in jobs}
    for row in metrics:
        row['active_minutes'] = by_key[(row['window_id'],row['scenario_id'])]['summary']['active_minutes']
    chosen, rule = select_examples(metrics)
    examples, outcomes = [], []
    for kind in KINDS:
        if kind not in chosen:
            continue
        metric = chosen[kind]
        job = by_key[(metric['window_id'],metric['scenario_id'])]
        path = list(annotate_path(load_saved_path(run_root,job,authenticate=True),metric['capital']))
        for point in path:
            point['drawdown'] = point['drawdown_fraction']
        markers = [dict(time_ms=p['time_ms'], event_type=p['event_type'],
                        event_sequence=p['event_sequence'], source_id=p['source_id'],
                        observation_index=p['observation_index']) for p in path
                   if p['observation_kind']=='journal_post' and p['event_type'] in ('instruction','margin_breach')]
        example = dict(kind=kind, window_id=metric['window_id'], scenario_id=metric['scenario_id'],
                       account=metric['account'], capital=metric['capital'],
                       metrics=metric, saved_summary=job['summary'], path=path, markers=markers,
                       producer_job_number=job['job_number'], source_parts=job['parts'])
        examples.append(example)
        outcomes.append({k:v for k,v in example.items() if k not in ('path','markers','source_parts')})
    directory = review_root/'figures'
    directory.mkdir(parents=True,exist_ok=True)
    payload = dict(selection_rule=rule, input_manifest=str(manifest_path.resolve()),
                   input_manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                   examples=examples, use='Hindsight illustrations and outcomes; never monitor decision inputs')
    (directory/'trajectory-inputs.json').write_text(json.dumps(serial(payload),separators=(',',':'))+'\n')
    (directory/'selection-outcomes.json').write_text(json.dumps(serial(dict(selection_rule=rule,examples=outcomes)),indent=2,sort_keys=True)+'\n')
    descriptions = [
        '# Three selected trajectories',
        '',
        'These examples were selected with hindsight for illustration. Their categories and later outcomes are not monitor inputs or estimates of population frequency.',
        '',
        rule['rule'],
        '',
        'The curves use the main saved-state convention: positive initial equity, saved journal pre/post states in native event sequence, and post-clock snapshots. Intermediate postings in atomic funding batches remain identified in the path file. Gray ticks are source-instruction arrivals in the existing replay, at its next-minute processing time; red marks are the replay’s existing maintenance events. No drawdown threshold changes the replay.',
        '',
    ]
    for example in examples:
        metric, summary = example['metrics'],example['saved_summary']
        kind = example['kind']
        descriptions += [f"## {TITLES[kind]}", '',
            f"**{example['window_id']} / {example['scenario_id']}**; source address `{example['account']}`. "
            f"Observed {utc(summary['start_ms'])} through {utc(example['path'][-1]['time_ms'])}. "
            f"Starting equity {float(example['capital']):,.2f} USDT; final equity {float(metric['final_equity']):,.2f} USDT "
            f"({100*float(metric['final_net_return']):+.2f}% from the independently reset starting capital).", '',
            f"![{TITLES[kind]}]({kind}.png)", '',
            f"[Vector SVG]({kind}.svg) · [PDF]({kind}.pdf)", '',
            f"Maximum observed drawdown was **{100*float(metric['max_drawdown_fraction']):.2f}%** "
            f"at {utc(metric['max_drawdown_time_ms'])}: equity {float(metric['max_drawdown_equity']):,.2f} USDT "
            f"against its preceding running peak {float(metric['max_drawdown_preceding_peak']):,.2f} USDT. "
            f"The maximum-drawdown 10% headroom was {float(metric['max_drawdown_signed_headroom']):+,.2f} USDT.", '',
            f"The existing replay accepted {summary['admissions']:,} increases and rejected {summary['rejections']:,}; "
            f"it executed {summary['executed_reductions']:,} source reductions. There were {summary['forced_exits']:,} "
            f"maintenance events. Exhausted at the endpoint: {'yes' if summary['exhausted'] else 'no'}. "
            f"Open exposure at the boundary: {'yes; its lifecycle is incomplete' if D(summary['gross'])>0 else 'no'}.", '',
        ]
        if _truth(metric['strict_breach']):
            first_dd = 100*(1-D(metric['first_breach_equity'])/D(metric['first_breach_peak']))
            descriptions += [
                f"The first observed strict 10% breach was {utc(metric['first_breach_time_ms'])}, "
                f"native observation {metric['first_breach_observation_index']} ({metric['first_breach_observation_kind']}), "
                f"at {first_dd:.4f}% drawdown and {float(metric['first_breach_signed_headroom']):+,.2f} USDT headroom. "
                f"Observed time beyond 10% was {float(metric['observed_beyond_hours']):.2f} hours using the left-held-state approximation. "
                f"The endpoint {'remained beyond 10%; this breach period is ongoing' if _truth(metric['ended_beyond']) else 'was within 10%'}. ", '',
            ]
            if _truth(metric['returned_within_allowance']):
                descriptions += [f"The first return within 10% was {utc(metric['first_return_time_ms'])}. "
                    + (f"It separately recovered the earlier first-breach equity peak at {utc(metric['first_peak_recovery_time_ms'])}." if _truth(metric['recovered_first_breach_peak']) else 'It did not recover the first-breach equity peak within the saved follow-up; this is a separate test from returning within the allowance.'), '']
            else:
                descriptions += ['No return within 10% is observed before this window ends. That finite endpoint does not establish what would have happened afterward.', '']
        else:
            descriptions += ['Exposure was active, but no saved state strictly exceeded 10% drawdown. This is a statement about the observed path, not a guarantee about unseen intraminute prices or later trading.', '']
        if kind=='returned_within':
            descriptions += ['This shows that an allowance can be crossed and later regained under the original replay. It does not show that an earlier reduce or close decision would have been wrong, or that the temporary loss identified a bad trade.', '']
        elif kind=='deeper_decline':
            descriptions += ['After crossing, this path subsequently lost materially more relative to its running peak. The existing margin rules continued to govern exposure. This observation does not establish that an intervention could have prevented the decline or improved the final result.', '']
        else:
            descriptions += ['This supplies an active noncrossing comparison under the same accounting assumptions. It does not identify an economically optimal allowance or a safe trading strategy.', '']
    if rule['missing']:
        descriptions += [f"Missing illustration types: {', '.join(rule['missing'])}.", '']
    (directory/'README.md').write_text('\n'.join(descriptions)+'\n')
    return dict(inputs=str(directory/'trajectory-inputs.json'),selection=str(directory/'selection-outcomes.json'),
                descriptions=str(directory/'README.md'),selected=[dict(kind=e['kind'],window_id=e['window_id'],scenario_id=e['scenario_id']) for e in examples])

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    inputs = json.loads(args.inputs.read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    records = [render_example(example, args.output) for example in inputs['examples']]
    manifest = dict(input=str(args.inputs.resolve()), input_sha256=hashlib.sha256(args.inputs.read_bytes()).hexdigest(),
                    selection_rule=inputs['selection_rule'], figures=records, plotting='ReportLab; display only; no accounting replay')
    for record in records:
        record['sha256'] = {name: hashlib.sha256((args.output/name).read_bytes()).hexdigest() for name in record['files']}
    (args.output/'figure-manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True)+'\n')


if __name__ == '__main__':
    main()
