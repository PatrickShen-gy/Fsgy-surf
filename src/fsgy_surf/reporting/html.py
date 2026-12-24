"""Offline result tables and SVG curves; no reference data or comparison layer."""
import html
import math


def table(rows):
    if not rows:
        return '<p>暂无数据。</p>'
    keys = list(dict.fromkeys(k for row in rows for k in row))
    def cell(value):
        if isinstance(value, float):
            return f'{value:.6g}'
        return '' if value is None else str(value)
    return '<div class="scroll"><table><thead><tr>' + ''.join(
        f'<th scope="col">{html.escape(k)}</th>' for k in keys) + '</tr></thead><tbody>' + ''.join(
        '<tr>' + ''.join(f'<td>{html.escape(cell(row.get(k)))}</td>' for k in keys) + '</tr>'
        for row in rows) + '</tbody></table></div>'


def deadweight_balance_note(particulars):
    balance = particulars.get('deadweight_balance')
    if balance is None:
        return ''
    if balance['draft_m'] is None:
        return (f'<p class="note">目标载重量 {balance["target_deadweight_t"]:.2f} t。'
                f'上限吃水 {balance["upper_draft_m"]:.3f} m 对应载重量 '
                f'{balance["upper_deadweight_t"]:.2f} t，当前船型在该吃水范围内无法达到目标。</p>')
    return (f'<p class="note">以现有船体平浮反算，目标载重量 '
            f'{balance["target_deadweight_t"]:.2f} t 对应吃水 {balance["draft_m"]:.3f} m，'
            f'迭代 {balance["iterations"]} 次，排水量残差 {balance["residual_t"]:.3g} t。</p>')


def chart(title, series, xlabel, ylabel):
    points = [(float(x), float(y)) for _, xs, ys in series for x, y in zip(xs, ys)
              if y is not None and math.isfinite(float(y))]
    if not points:
        return ''
    xmin, xmax = min(x for x, _ in points), max(x for x, _ in points)
    ymin, ymax = min(y for _, y in points), max(y for _, y in points)
    dx, dy = max(xmax-xmin, 1e-9), max(ymax-ymin, 1e-9)
    paths, legend, grid, labels = [], [], [], []
    for i, (name, xs, ys) in enumerate(series):
        coords = ' '.join(f'{92+623*(x-xmin)/dx:.2f},{270-225*(y-ymin)/dy:.2f}'
                          for x, y in zip(xs, ys) if y is not None and math.isfinite(float(y)))
        color = f'curve-{i % 5}'
        paths.append(f'<polyline class="{color}" points="{coords}" fill="none" stroke="currentColor" stroke-width="2.4"/>')
        legend.append(f'<li class="{color}">{html.escape(name)}</li>')
    for t in [0, .25, .5, .75, 1]:
        x, y = 92+623*t, 270-225*t
        grid.append(f'<path d="M92 {y}H715 M{x} 45V270"/>')
        labels.append(f'<text x="{x}" y="295" text-anchor="middle">{xmin+dx*t:.4g}</text>')
        labels.append(f'<text x="83" y="{y+5}" text-anchor="end">{ymin+dy*t:.4g}</text>')
    caption = html.escape(title)
    key = '<ul class="legend">' + ''.join(legend) + '</ul>' if len(legend) > 1 else ''
    return (
        f'<figure class="plot"><figcaption>{caption}</figcaption>{key}'
        f'<svg viewBox="0 0 760 330" role="img" aria-label="{caption}">'
        f'<g class="plot-grid">{"".join(grid)}</g><path class="plot-axes" d="M92 45V270H715"/>'
        f'{"".join(paths+labels)}<text x="404" y="324" text-anchor="middle">{html.escape(xlabel)}</text>'
        f'<text x="92" y="26">{html.escape(ylabel)}</text></svg></figure>'
    )
