"""Shared styling and table helpers for the dashboard and its detail pages.

Everything is static HTML with inline CSS and JS, so pages work from file://.
Text columns are left-aligned and numeric columns right-aligned. Headers take
the alignment of their column.
"""

from __future__ import annotations

from html import escape

CSS = """
:root {
  --ink: #1c2430;
  --muted: #5c6570;
  --paper: #f3efe6;
  --card: #fffdf8;
  --line: #e3d9c8;
  --green: #0f6e56;
  --clay: #9c3b2e;
  --navy: #1f4e79;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: Palatino, "Iowan Old Style", Georgia, serif;
  line-height: 1.45;
}
main { max-width: 1100px; margin: 0 auto; padding: 32px 20px 64px; }
header { border-bottom: 3px solid var(--green); padding-bottom: 16px; margin-bottom: 24px; }
.eyebrow {
  margin: 0;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  font-size: 12px;
  color: var(--green);
  font-family: "Segoe UI", sans-serif;
}
.back { display: inline-block; margin-bottom: 12px; color: var(--navy); font-family: "Segoe UI", sans-serif; font-size: 14px; text-decoration: none; }
.back:hover { text-decoration: underline; }
h1 { margin: 4px 0 8px; font-weight: 600; font-size: 40px; }
.sub { margin: 0; color: var(--muted); max-width: 70ch; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 24px 0; }
.kpi {
  display: block;
  background: var(--card);
  border: 1px solid var(--line);
  border-top: 3px solid var(--green);
  padding: 12px 14px;
  color: inherit;
  text-decoration: none;
  cursor: pointer;
  transition: transform 0.12s ease, box-shadow 0.12s ease, border-color 0.12s ease;
}
a.kpi:hover, a.kpi:focus-visible {
  transform: translateY(-2px);
  box-shadow: 0 4px 12px rgba(28, 36, 48, 0.14);
  border-color: var(--green);
  outline: none;
}
.kpi span { display: block; color: var(--muted); font-size: 13px; font-family: "Segoe UI", sans-serif; }
.kpi strong {
  display: block;
  margin-top: 4px;
  font-size: 22px;
  font-variant-numeric: tabular-nums;
  font-family: "Segoe UI", sans-serif;
}
.kpi .more { margin-top: 6px; color: var(--navy); font-size: 12px; }
.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  align-items: start;
}
.card, .banner, table { background: var(--card); border: 1px solid var(--line); }
.card {
  padding: 8px 8px 16px;
  margin-top: 16px;
  overflow: visible;
  min-width: 0;
}
.card h2, section h2 { font-size: 18px; margin: 8px 12px; }
.chart {
  width: 100%;
  min-height: 360px;
  overflow: visible;
}
.chart .plotly-graph-div,
.chart .js-plotly-plot {
  width: 100% !important;
  min-height: 360px;
}
section h2 { margin-left: 0; }
.banner { margin: 16px 0; padding: 8px 16px 12px; border-left: 4px solid var(--clay); }
.banner ul { margin: 0; padding-left: 18px; }
section.table-wrap { margin-top: 22px; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { padding: 7px 10px; text-align: left; border-bottom: 1px solid var(--line); font-size: 14px; vertical-align: top; }
th.num, td.num { text-align: right; white-space: nowrap; }
th { font-family: "Segoe UI", sans-serif; font-weight: 600; color: var(--muted); }
table.sortable th { cursor: pointer; user-select: none; }
table.sortable th:hover { color: var(--ink); }
table.sortable th.asc::after { content: " \\25B2"; font-size: 10px; }
table.sortable th.desc::after { content: " \\25BC"; font-size: 10px; }
tr.total td { font-weight: 600; border-top: 2px solid var(--line); }
tr.group td { background: #f6f0e3; font-weight: 600; }
td.neg, .neg { color: var(--clay); }
.note { color: var(--muted); font-size: 13px; margin: 4px 0 12px; }
.card > .note { margin: 0 12px 8px; }
.calc { background: var(--card); border: 1px solid var(--line); padding: 4px 16px 12px; margin-top: 16px; }
.calc code { font-family: Menlo, monospace; font-size: 13px; }
.links { font-family: "Segoe UI", sans-serif; font-size: 14px; }
footer { margin-top: 28px; color: var(--muted); font-size: 13px; }
.months { list-style: none; padding: 0; margin: 24px 0 0; }
.months li { display: flex; align-items: stretch; margin: 0; border-bottom: 1px solid var(--line); background: var(--card); }
.months li a:first-child { flex: 1; }
.months a.extra { flex: none; padding: 14px 16px; font-size: 14px; color: var(--navy); border-left: 1px solid var(--line); }
.months a {
  display: block;
  padding: 14px 16px;
  background: var(--card);
  color: var(--ink);
  text-decoration: none;
  font-family: "Segoe UI", sans-serif;
  font-size: 18px;
}
.months a:hover, .months a:focus-visible { background: #f6f0e3; color: var(--navy); outline: none; }
@media (max-width: 900px) {
  .kpis { grid-template-columns: repeat(3, 1fr); }
  h1 { font-size: 32px; }
}
@media (max-width: 700px) {
  .grid, .kpis { grid-template-columns: 1fr; }
  main { padding: 16px 12px 40px; }
  h1 { font-size: 28px; }
  .kpi { padding: 10px 12px; }
  .kpi strong { font-size: 20px; }
  .card { padding: 4px 4px 12px; margin-top: 12px; }
  .card h2, section h2 { font-size: 16px; margin: 6px 8px; }
  .chart,
  .chart .plotly-graph-div,
  .chart .js-plotly-plot { min-height: 260px; }
  th, td { padding: 6px 8px; font-size: 13px; }
  section.table-wrap { -webkit-overflow-scrolling: touch; }
  section.table-wrap table { min-width: 36rem; }
}
"""

SORT_JS = """
document.querySelectorAll('table.sortable').forEach(function (table) {
  var heads = table.tHead ? table.tHead.rows[0].cells : [];
  Array.prototype.forEach.call(heads, function (th, col) {
    th.addEventListener('click', function () {
      var dir = th.classList.contains('asc') ? -1 : 1;
      Array.prototype.forEach.call(heads, function (h) { h.classList.remove('asc', 'desc'); });
      th.classList.add(dir === 1 ? 'asc' : 'desc');
      var body = table.tBodies[0];
      var rows = Array.prototype.slice.call(body.rows).filter(function (r) { return r.cells.length > col; });
      var key = function (r) {
        var c = r.cells[col];
        var v = c.getAttribute('data-sort');
        if (v === null) v = c.textContent.trim();
        var n = parseFloat(v.replace(/[$,%\\s]/g, ''));
        return isNaN(n) || /[A-Za-z]/.test(v.replace(/[$,%\\s]/g, '')) ? v.toLowerCase() : n;
      };
      rows.sort(function (a, b) {
        var x = key(a), y = key(b);
        if (typeof x === typeof y) return (x < y ? -1 : x > y ? 1 : 0) * dir;
        return (typeof x === 'number' ? -1 : 1) * dir;
      });
      rows.forEach(function (r) { body.appendChild(r); });
    });
  });
});
"""



CHART_JS = """
(function () {
  var BREAK = 700;
  function plots() {
    return Array.prototype.slice.call(document.querySelectorAll('.js-plotly-plot'));
  }
  function isNarrow() { return window.innerWidth < BREAK; }
  function kind(gd) {
    var data = gd.data || [];
    var types = data.map(function (t) { return t.type; });
    if (types.indexOf('pie') !== -1) return 'pie';
    if (types.indexOf('bar') !== -1 && data[0] && data[0].orientation === 'h') return 'hbar';
    if (types.indexOf('bar') !== -1) return 'trend';
    return 'line';
  }
  function clone(value) {
    return JSON.parse(JSON.stringify(value == null ? null : value));
  }
  function remember(gd) {
    if (gd._desktopLayout) return;
    var layout = gd.layout || {};
    var xaxis = layout.xaxis || {};
    var yaxis = layout.yaxis || {};
    var yaxis2 = layout.yaxis2 || {};
    var legend = layout.legend || {};
    var font = layout.font || {};
    gd._desktopLayout = {
      margin: clone(layout.margin || {}),
      height: layout.height,
      fontSize: font.size || 13,
      tickangle: xaxis.tickangle,
      xtickfont: clone(xaxis.tickfont || {}),
      ytickfont: clone(yaxis.tickfont || {}),
      y2tickfont: clone(yaxis2.tickfont || {}),
      xtitle: xaxis.title && (xaxis.title.text != null ? xaxis.title.text : xaxis.title),
      ytitle: yaxis.title && (yaxis.title.text != null ? yaxis.title.text : yaxis.title),
      y2title: yaxis2.title && (yaxis2.title.text != null ? yaxis2.title.text : yaxis2.title),
      legend: clone(legend),
      showlegend: layout.showlegend,
      wrapHeight: gd.closest && gd.closest('.chart') ? gd.closest('.chart').style.height : ''
    };
  }
  function shortLabel(label) {
    var text = String(label);
    var parts = text.split(':');
    var short = parts.length > 1 ? parts.slice(-2).join(':') : text;
        return short.length > 22 ? short.slice(0, 20) + '…' : short;
  }
  function thinTicks(values) {
    var step = values.length > 14 ? 3 : (values.length > 8 ? 2 : 1);
    var ticks = [];
    values.forEach(function (value, index) {
      if (index % step === 0 || index === values.length - 1) ticks.push(value);
    });
    return ticks;
  }
  function mobileLayout(gd) {
    var k = kind(gd);
    var update = { 'font.size': 11, autosize: true };
    if (k === 'trend') {
      var labels = (gd.data[0] && gd.data[0].x) ? gd.data[0].x : [];
      var ticks = thinTicks(labels);
      update.margin = { l: 44, r: 44, t: 52, b: 92 };
      update.height = 380;
      update['xaxis.tickangle'] = -90;
      update['xaxis.tickfont.size'] = 10;
      update['yaxis.tickfont.size'] = 10;
      update['yaxis2.tickfont.size'] = 10;
      update['yaxis.title'] = '';
      update['yaxis2.title'] = '';
      update['yaxis2.nticks'] = 5;
      if (ticks.length) {
        update['xaxis.tickmode'] = 'array';
        update['xaxis.tickvals'] = ticks;
        update['xaxis.ticktext'] = ticks;
      }
    } else if (k === 'hbar') {
      var labels = (gd.data[0] && gd.data[0].y) ? gd.data[0].y : [];
      update.margin = { l: 88, r: 16, t: 12, b: 48 };
      update.height = Math.max(280, (gd.layout.height || 360) - 20);
      update['yaxis.tickfont.size'] = 10;
      update['xaxis.tickfont.size'] = 10;
      update['xaxis.title.standoff'] = 8;
      if (labels.length) {
        update['yaxis.tickmode'] = 'array';
        update['yaxis.tickvals'] = labels;
        update['yaxis.ticktext'] = labels.map(shortLabel);
      }
    } else if (k === 'pie') {
      update.margin = { l: 8, r: 8, t: 8, b: 96 };
      update.height = 480;
      update.showlegend = true;
      update.legend = {
        orientation: 'h',
        y: -0.12,
        yanchor: 'top',
        x: 0.5,
        xanchor: 'center',
        font: { size: 11 },
        itemwidth: 40,
        itemsizing: 'constant',
        valign: 'top'
      };
    } else {
      update.margin = { l: 48, r: 16, t: 36, b: 48 };
      update.height = 320;
      update['xaxis.tickfont.size'] = 10;
      update['yaxis.tickfont.size'] = 10;
    }
    return update;
  }
  function desktopLayout(gd) {
    var saved = gd._desktopLayout;
    var update = {
      margin: saved.margin,
      height: saved.height,
      'font.size': saved.fontSize,
      autosize: true,
      'xaxis.tickangle': saved.tickangle,
      'xaxis.tickfont': saved.xtickfont,
      'yaxis.tickfont': saved.ytickfont,
      'xaxis.tickmode': 'auto',
      'yaxis.tickmode': 'auto',
      showlegend: saved.showlegend,
      legend: saved.legend
    };
    if (saved.xtitle != null) update['xaxis.title'] = saved.xtitle;
    if (saved.ytitle != null) update['yaxis.title'] = saved.ytitle;
    if (saved.y2title != null) {
      update['yaxis2.title'] = saved.y2title;
      update['yaxis2.tickfont'] = saved.y2tickfont;
    }
    return update;
  }
  function applySize(gd, height, wrapHeight) {
    var wrap = gd.closest && gd.closest('.chart');
    if (height) {
      gd.style.height = height + 'px';
      if (wrap) wrap.style.height = height + 'px';
    } else if (wrap && wrapHeight) {
      wrap.style.height = wrapHeight;
    }
    if (window.Plotly && Plotly.Plots && Plotly.Plots.resize) Plotly.Plots.resize(gd);
  }
  function apply() {
    if (!window.Plotly) return;
    var narrow = isNarrow();
    plots().forEach(function (gd) {
      remember(gd);
      var update = narrow ? mobileLayout(gd) : desktopLayout(gd);
      var height = update.height;
      Plotly.relayout(gd, update).then(function () {
        applySize(gd, height, gd._desktopLayout.wrapHeight);
      });
    });
  }
  var timer;
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(apply, 60);
  }
  window.addEventListener('resize', schedule);
  if (document.readyState === 'complete') schedule();
  else window.addEventListener('load', schedule);
})();
"""



def table(
    headers: list[str],
    rows: list[list[str]],
    aligns: str,
    *,
    sortable: bool = False,
    empty: str = "Nothing to show.",
    row_classes: list[str] | None = None,
) -> str:
    """Render a table. ``aligns`` has one letter per column: l for text, r for numbers.

    Cells are plain text and are escaped here. A cell may be ``(text, sort_key)``.
    """
    head = "".join(
        f"<th class='{'num' if a == 'r' else 'text'}'>{escape(h)}</th>" for h, a in zip(headers, aligns, strict=True)
    )
    body = []
    for index, row in enumerate(rows):
        cls = f" class='{row_classes[index]}'" if row_classes and row_classes[index] else ""
        cells = []
        for cell, a in zip(row, aligns, strict=True):
            sort_attr = ""
            if isinstance(cell, tuple):
                cell, key = cell
                sort_attr = f" data-sort='{escape(str(key))}'"
            text = str(cell)
            negative = a == "r" and text.startswith("-")
            classes = ("num" if a == "r" else "text") + (" neg" if negative else "")
            cells.append(f"<td class='{classes}'{sort_attr}>{escape(text)}</td>")
        body.append(f"<tr{cls}>{''.join(cells)}</tr>")
    if not body:
        body.append(f"<tr><td colspan='{len(headers)}'>{escape(empty)}</td></tr>")
    klass = " class='sortable'" if sortable else ""
    return f"<table{klass}><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def section(title: str, inner: str, note: str = "", anchor: str = "") -> str:
    ident = f" id='{escape(anchor)}'" if anchor else ""
    extra = f"<p class='note'>{escape(note)}</p>" if note else ""
    return f"<section class='table-wrap'{ident}><h2>{escape(title)}</h2>{extra}{inner}</section>"


def detail_page(title: str, period_label: str, intro: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} — {escape(period_label)}</title>
<style>{CSS}</style>
</head>
<body>
<main>
<header>
  <a class="back" href="dashboard.html">&larr; Back to dashboard</a>
  <p class="eyebrow">{escape(period_label)}</p>
  <h1>{escape(title)}</h1>
  <p class="sub">{escape(intro)}</p>
</header>
{body}
<footer>Generated locally. This file is gitignored and should not be committed or published.</footer>
</main>
<script>{SORT_JS}</script>
</body>
</html>
"""
