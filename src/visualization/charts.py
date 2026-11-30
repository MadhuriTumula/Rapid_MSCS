"""Self-contained HTML charts.

The pages use inline SVG so the hourly demand and coverage figures can be
opened without an extra plotting package. The values are the project's own
tables, not a decorative sample.
"""

from pathlib import Path


def write_grouped_bar_html(
    destination: Path,
    *,
    title: str,
    categories: list[str],
    series: list[tuple[str, list[float], str]],
    y_label: str,
    note: str,
) -> None:
    """Write one grouped bar chart. ``series`` items are name, values, and color."""
    if not categories or not series:
        raise ValueError("a chart needs categories and at least one series")
    if any(len(values) != len(categories) for _name, values, _color in series):
        raise ValueError("each series must have one value per category")
    width, height = 920, 480
    left, right, top, bottom = 64, 24, 78, 70
    plot_width = width - left - right
    plot_height = height - top - bottom
    maximum = max([max(values) for _name, values, _color in series] + [1.0])
    group_width = plot_width / len(categories)
    bar_width = group_width / (len(series) + 1)
    bars: list[str] = []
    for series_index, (_name, values, color) in enumerate(series):
        for category_index, value in enumerate(values):
            bar_height = 0 if maximum <= 0 else (value / maximum) * plot_height
            x_pos = left + category_index * group_width + (series_index + 0.5) * bar_width
            y_pos = top + plot_height - bar_height
            bars.append(
                f"<rect x='{x_pos:.1f}' y='{y_pos:.1f}' width='{bar_width:.1f}' "
                f"height='{bar_height:.1f}' fill='{color}'><title>{_escape(_name)}: {value:g}</title></rect>"
            )
    labels = []
    for index, category in enumerate(categories):
        x_pos = left + (index + 0.5) * group_width
        y_pos = top + plot_height + 16
        labels.append(
            f"<text x='{x_pos:.1f}' y='{y_pos:.1f}' text-anchor='middle' font-size='11'>{_escape(category)}</text>"
        )
    legend = []
    for index, (name, _values, color) in enumerate(series):
        x_pos = left + (index % 4) * 210
        y_pos = 28 + (index // 4) * 18
        legend.append(
            f"<rect x='{x_pos}' y='{y_pos - 10}' width='12' height='12' fill='{color}'></rect>"
            f"<text x='{x_pos + 18}' y='{y_pos}' font-size='12'>{_escape(name)}</text>"
        )
    axis = (
        f"<line x1='{left}' y1='{top + plot_height}' x2='{left + plot_width}' y2='{top + plot_height}' stroke='#333'/>"
        f"<line x1='{left}' y1='{top}' x2='{left}' y2='{top + plot_height}' stroke='#333'/>"
        f"<text x='16' y='{(top + plot_height / 2):.1f}' font-size='12' transform='rotate(-90 16 {(top + plot_height / 2):.1f})'>{_escape(y_label)}</text>"
        f"<text x='{left}' y='{top - 8}' font-size='11'>{maximum:g}</text>"
    )
    document = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>{_escape(title)}</title></head>
<body>
<h1 style="font:16px sans-serif">{_escape(title)}</h1>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" role="img">
{''.join(legend)}
{axis}
{''.join(bars)}
{''.join(labels)}
</svg>
<p style="font:13px sans-serif;max-width:880px">{_escape(note)}</p>
</body>
</html>
"""
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(document, encoding="utf-8")


def _escape(value: object) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
