"""Shared offline layout for the calculation reports."""
from html import escape
import os
from urllib.parse import quote


DIMENSIONS = [
    ('loa_m', '总长 LOA'), ('lbp_m', '垂线间长 LBP'), ('beam_m', '型宽 B'),
    ('depth_m', '型深 D'), ('design_draft_m', '设计吃水 T'), ('scantling_draft_m', '结构吃水 Ts'),
]
CHAPTERS = {
    1: '输入与主尺度', 2: '三维船型与空间划分', 3: '邦戎曲线', 4: '静水力',
    5: '舱容、重心与自由液面', 6: '装载重量与重心', 7: '平衡浮态',
    8: '大倾角稳性', 9: '风压、进水角与稳性限值', 10: '静水纵强度',
    11: '许用货舱载荷', 13: '设计图纸',
}
GROUPS = [
    ('船型与基础性能', range(1, 6)),
    ('装载与安全性', range(6, 12)),
    ('设计图纸', (13,)),
]


def relative_url(path, directory):
    return quote(os.path.relpath(path, directory).replace(os.sep, '/'))


def document(case_name, report_name, sections, dimensions, links=()):
    title = f'{case_name} · {report_name}'
    navigation = []
    for label, stages in GROUPS:
        entries = ''.join(
            f'<li><a href="#stage-{stage:02d}"><span>{stage:02d}</span>{CHAPTERS[stage]}</a></li>'
            for stage in stages if stage in sections
        )
        if entries:
            navigation.append(f'<div class="nav-group"><p>{label}</p><ul>{entries}</ul></div>')
    sidebar = (
        '<aside class="chapters"><details class="chapter-menu" open><summary>计算工序</summary>'
        f'<nav aria-label="计算工序">{"".join(navigation)}</nav></details></aside>'
    ) if navigation else ''
    outline = (
        '<aside class="outline"><nav aria-labelledby="outline-label">'
        '<p id="outline-label">本章目录</p><ul id="chapter-outline"></ul></nav></aside>'
    ) if navigation else ''
    content = ''.join(
        f'<section id="stage-{stage:02d}" class="chapter">'
        f'<h2><span>{stage:02d}</span>{CHAPTERS[stage]}</h2>{body}</section>'
        for stage, body in sections.items()
    ) or '<p class="empty">本次运行仅生成报告。选择计算或出图任务后，报告将显示对应结果。</p>'
    sizes = ''.join(
        f'<div><dt>{label}</dt><dd>{dimensions[key]:g}<span>m</span></dd></div>'
        for key, label in DIMENSIONS if key in dimensions
    )
    summary = f'<dl class="particulars" aria-label="主尺度">{sizes}</dl>' if sizes else ''
    actions = ''.join(f'<a href="{escape(url)}">{escape(label)}</a>' for url, label in links)
    if actions:
        actions = f'<div class="report-actions">{actions}</div>'
    layout = 'page-shell' if navigation else 'page-shell report-only'
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(title)}</title><style>{STYLE}</style></head><body>'
        '<a class="skip-link" href="#content">跳转到正文</a>'
        '<header id="report-top" class="masthead"><div class="masthead-inner">'
        '<a class="brand" href="#content">Fsgy-surf</a>'
        f'<span class="report-type">{escape(report_name)}</span>'
        '<label class="theme-control">外观<select id="report-theme">'
        '<option value="auto">自动</option><option value="light">浅色</option>'
        '<option value="dark">深色</option></select></label></div></header>'
        f'<div class="{layout}">{sidebar}<main id="content" tabindex="-1">'
        f'<header class="report-intro"><h1>{escape(case_name)}</h1>{summary}{actions}</header>'
        f'{content}</main>{outline}</div><script>{SCRIPT}</script></body></html>'
    )


STYLE = '''
:root {
  color-scheme: light dark;
  --paper: light-dark(#fff, #101927);
  --panel: light-dark(#f2f6fb, #172335);
  --ink: light-dark(#182a42, #ebf2fa);
  --muted: light-dark(#4c6077, #a8bbcf);
  --line: light-dark(#d7e1ec, #34445b);
  --accent: light-dark(#07598d, #8fd3ff);
  --accent-bg: light-dark(#e1effb, #173852);
  --curve0: light-dark(#096da3, #71d3ff);
  --curve1: light-dark(#a74d13, #f5aa70);
  --curve2: light-dark(#6547a7, #cbb1ff);
  --curve3: light-dark(#a73063, #ff9cc4);
  --curve4: light-dark(#20704a, #8ee0ad);
  --bar: 3.6rem;
  --jump: 4.8rem;
  font: 16px/1.65 "Segoe UI", "Microsoft YaHei", system-ui, sans-serif;
  scroll-padding-top: var(--jump);
}
:root[data-theme="light"] { color-scheme: light; }
:root[data-theme="dark"] { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink); }
a { color: var(--accent); text-underline-offset: .2em; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
main:focus { outline: none; }
.skip-link { position: fixed; z-index: 5; left: 1rem; top: 1rem; padding: .4rem .8rem; background: var(--paper); transform: translateY(-200%); }
.skip-link:focus { transform: none; }
.masthead { position: sticky; top: 0; z-index: 3; background: var(--paper); border-bottom: 1px solid var(--line); }
.masthead-inner { min-height: var(--bar); max-width: 100rem; margin: auto; display: flex; align-items: center; gap: 1rem; padding: .5rem 1.6rem; }
.brand { color: var(--ink); font-size: 1.15rem; font-weight: 700; text-decoration: none; white-space: nowrap; }
.report-type { border-left: 1px solid var(--line); padding-left: 1rem; color: var(--muted); font-size: .875rem; }
.theme-control { color: var(--muted); margin-left: auto; font-size: .875rem; white-space: nowrap; }
select { font: inherit; border: 1px solid var(--line); border-radius: .35rem; color: var(--ink); background: var(--paper); padding: .32rem .55rem; max-width: 100%; }
.theme-control select { margin-left: .45rem; }
.page-shell { display: grid; grid-template-columns: 14.5rem minmax(0, 1fr) 12rem; max-width: 100rem; min-height: calc(100vh - var(--bar)); margin: auto; align-items: start; }
.chapters, .outline { position: sticky; top: calc(var(--bar) + 1px); max-height: calc(100vh - var(--bar) - 1px); overflow: auto; }
.chapters { min-height: calc(100vh - var(--bar) - 1px); padding: 1.9rem 1rem; background: var(--panel); border-right: 1px solid var(--line); }
.chapter-menu > summary { display: none; }
.nav-group + .nav-group { margin-top: 1.5rem; }
.nav-group > p, .outline nav > p { margin: 0 0 .55rem; padding-inline: .55rem; font-size: .81rem; color: var(--muted); font-weight: 650; }
.chapters ul, .outline ul, .file-links, .legend { list-style: none; padding: 0; margin: 0; }
.chapters a, .outline a { display: block; padding: .42rem .55rem; color: var(--ink); border-radius: .3rem; text-decoration: none; font-size: .875rem; line-height: 1.45; }
.chapters a { display: grid; grid-template-columns: 1.35rem 1fr; gap: .45rem; }
.chapters a span, .chapter h2 span { font-variant-numeric: tabular-nums; color: var(--muted); }
.chapters a:hover, .outline a:hover { background: var(--panel); text-decoration: underline; }
.chapters a[aria-current], .outline a[aria-current] { background: var(--accent-bg); color: var(--accent); font-weight: 650; }
.chapters a[aria-current] span { color: inherit; }
.outline { padding: 2.1rem .85rem 1rem 0; }
.outline nav { padding-left: .75rem; border-left: 1px solid var(--line); }
.outline .topic a { padding-left: 1.05rem; font-size: .81rem; }
main { width: 100%; min-width: 0; max-width: 62rem; margin: 0 auto; padding: 2.65rem clamp(1.5rem, 4vw, 3.7rem) 4rem; }
.report-only { display: block; }
.report-intro { padding-bottom: 2rem; border-bottom: 1px solid var(--line); }
h1, h2, h3 { line-height: 1.35; }
h1 { font-size: clamp(2rem, 4vw, 3.4rem); letter-spacing: -.035em; margin: 0; overflow-wrap: anywhere; }
h2 { font-size: 1.55rem; margin: 0 0 1.1rem; }
h3 { font-size: 1.12rem; margin: 1.55rem 0 .65rem; }
p { margin: .8rem 0; }
.particulars { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 1.4rem 0 0; border-block: 1px solid var(--line); background: var(--panel); }
.particulars div { padding: .65rem .9rem; border-bottom: 1px solid var(--line); }
.particulars div:nth-last-child(-n+3) { border-bottom: 0; }
.particulars dt { color: var(--muted); font-size: .82rem; }
.particulars dd { margin: 0; font-size: 1.25rem; font-weight: 650; font-variant-numeric: tabular-nums; }
.particulars dd span { padding-left: .35em; color: var(--muted); font-weight: 400; font-size: .82rem; }
.report-actions, .file-links { display: flex; flex-wrap: wrap; gap: .5rem .75rem; }
.report-actions { margin-top: 1.2rem; }
.report-actions a { display: inline-block; border: 1px solid var(--line); border-radius: .35rem; padding: .42rem .85rem; font-weight: 600; text-decoration: none; }
.report-actions a:first-child, .report-actions a:hover { background: var(--accent-bg); border-color: transparent; }
.chapter { padding: 2.15rem 0; border-bottom: 1px solid var(--line); }
.chapter h2 span { margin-right: .65rem; font-size: .83rem; vertical-align: .15rem; }
.note { color: var(--muted); font-size: .9rem; padding-left: .8rem; border-left: 2px solid var(--line); }
.scroll { overflow: auto; margin: .75rem 0 1.1rem; border-block: 1px solid var(--line); }
table { width: 100%; border-collapse: collapse; font-size: .85rem; font-variant-numeric: tabular-nums; }
th, td { padding: .53rem .7rem; text-align: left; border-bottom: 1px solid var(--line); white-space: nowrap; }
th { background: var(--panel); }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover { background: var(--panel); }
.model { display: block; width: 100%; height: clamp(22rem, 58vh, 37rem); border: 0; border-radius: .4rem; background: #111d2b; margin-block: 1rem; }
.selector { display: flex; flex-wrap: wrap; gap: .45rem .8rem; align-items: center; margin: 1.15rem 0; color: var(--muted); }
.source-files { margin-top: 1rem; padding-top: .6rem; border-top: 1px solid var(--line); }
.source-files > summary, .chapter-menu > summary { cursor: pointer; }
.file-links { font-size: .85rem; margin-top: .55rem; }
.file-links a { overflow-wrap: anywhere; }
.plots { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; margin-block: .65rem 1rem; }
.plot { min-width: 0; margin: .9rem 0 1.2rem; padding: .65rem .8rem .35rem; border: 1px solid var(--line); border-radius: .35rem; }
.plots .plot { margin: 0; }
.plot figcaption { font-weight: 650; font-size: .92rem; }
.plot svg { display: block; width: 100%; }
.plot text { font: 16px "Segoe UI", "Microsoft YaHei", system-ui, sans-serif; fill: var(--muted); font-variant-numeric: tabular-nums; }
.plot-grid { fill: none; stroke: var(--line); }
.plot-axes { fill: none; stroke: var(--muted); }
.curve-0 { color: var(--curve0); } .curve-1 { color: var(--curve1); }
.curve-2 { color: var(--curve2); } .curve-3 { color: var(--curve3); } .curve-4 { color: var(--curve4); }
.legend { display: flex; flex-wrap: wrap; gap: .35rem .85rem; margin-top: .4rem; font-size: .78rem; }
.legend li::before { content: ""; display: inline-block; width: .85rem; margin-right: .3rem; border-top: 2px solid currentColor; vertical-align: .24em; }
[hidden] { display: none !important; }
@media (max-width: 73rem) {
  .page-shell { grid-template-columns: 13rem minmax(0, 1fr); }
  .outline { display: none; }
}
@media (max-width: 48rem) {
  :root { --bar: 3.25rem; --jump: 6.8rem; }
  .masthead-inner { padding-inline: .9rem; gap: .65rem; }
  .brand { font-size: 1rem; }
  .report-type { padding-left: .65rem; font-size: .79rem; }
  .theme-control { font-size: .78rem; }
  .theme-control select { margin-left: .25rem; }
  .page-shell { display: block; }
  .chapters { z-index: 2; min-height: 0; max-height: min(65vh, 29rem); border-right: 0; border-bottom: 1px solid var(--line); padding: 0 .9rem; }
  .chapter-menu > summary { display: list-item; padding: .55rem 0; font-size: .9rem; font-weight: 650; }
  .chapter-menu nav { padding: .3rem 0 1rem; }
  main { padding: 1.55rem .9rem 2.5rem; }
  h2 { font-size: 1.32rem; }
  .particulars div { padding: .55rem .65rem; }
  .particulars dt { font-size: .72rem; }
  .particulars dd { font-size: 1.08rem; }
  .plots { grid-template-columns: 1fr; }
  .plot text { font-size: 20px; }
}
@media print {
  :root { color-scheme: light !important; }
  .masthead, .chapters, .outline, .report-actions, .model, .selector, .source-files { display: none; }
  .page-shell { display: block; }
  main { padding: 0; max-width: none; }
  .report-intro, .chapter { border: 0; }
  .chapter { padding: 1rem 0; }
  .plot { break-inside: avoid; }
  .scroll { overflow: visible; }
  th, td { white-space: normal; }
}
'''


SCRIPT = '''
const theme = document.getElementById("report-theme");
const theme_key = "fsgy_surf_report_theme";
try { theme.value = localStorage.getItem(theme_key) || "auto"; } catch {}
if (!theme.value) theme.value = "auto";
function apply_theme() {
  document.documentElement.dataset.theme = theme.value;
}
apply_theme();
theme.addEventListener("change", () => {
  apply_theme();
  try { localStorage.setItem(theme_key, theme.value); } catch {}
});

document.querySelectorAll("[data-switch]").forEach(select => {
  const group = select.dataset.switch;
  const panels = document.querySelectorAll(`[data-panel^="${group}-"]`);
  select.addEventListener("change", () => {
    for (const panel of panels) panel.hidden = panel.dataset.panel !== group + "-" + select.value;
  });
});

const menu = document.querySelector(".chapter-menu");
if (menu) {
  const narrow = matchMedia("(max-width: 48rem)");
  const sync_menu = () => { menu.open = !narrow.matches; };
  sync_menu();
  narrow.addEventListener("change", sync_menu);
  const links = [...menu.querySelectorAll("a")];
  const chapters = links.map(link => document.getElementById(link.hash.slice(1)));
  const outline = document.getElementById("chapter-outline");
  const topics = chapters.map(chapter => {
    const heading = chapter.querySelector("h2");
    return [[heading, chapter.id, heading.lastChild.textContent], ...[...chapter.querySelectorAll("h3")].map((topic, i) => {
      topic.id = chapter.id + "-topic-" + (i + 1);
      return [topic, topic.id, topic.textContent];
    })];
  });
  let active_chapter = -1;
  let pending = false;

  function update_navigation() {
    pending = false;
    const offset = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop);
    let index = 0;
    for (let i = 1; i < chapters.length; i++) {
      if (chapters[i].getBoundingClientRect().top > offset + 4) break;
      index = i;
    }
    if (index !== active_chapter) {
      if (active_chapter >= 0) links[active_chapter].removeAttribute("aria-current");
      active_chapter = index;
      links[index].setAttribute("aria-current", "location");
      const entries = topics[index].map(([, id, label], i) => {
        const item = document.createElement("li");
        const link = document.createElement("a");
        if (i) item.className = "topic";
        link.href = "#" + id;
        link.textContent = label;
        item.append(link);
        return item;
      });
      outline.replaceChildren(...entries);
    }
    let selected = 0;
    for (let i = 1; i < topics[index].length; i++) {
      if (topics[index][i][0].getBoundingClientRect().top > offset + 4) break;
      selected = i;
    }
    [...outline.querySelectorAll("a")].forEach((link, i) => {
      if (i === selected) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }

  function queue_update() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(update_navigation);
  }
  for (const link of links) {
    link.addEventListener("click", () => {
      if (narrow.matches) menu.open = false;
      queue_update();
    });
  }
  addEventListener("scroll", queue_update, { passive: true });
  addEventListener("resize", queue_update);
  addEventListener("load", queue_update);
  update_navigation();
}
'''
