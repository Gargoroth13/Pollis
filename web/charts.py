"""
Gráficos do jogo em SVG, montados no servidor (sem script): UMA série por gráfico, uma escala, cor de destaque da página. Cada marca tem o valor em `<title>` (aparece ao passar o mouse)
e a página traz a mesma série em tabela. Dia sem dado fica vazio (None ≠ 0).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from django.utils.html import escape, format_html
from django.utils.safestring import SafeString, mark_safe

W, H, LEFT, BOTTOM, TOP = 640, 200, 96, 24, 12
Point = Tuple[str, Optional[float]]


def _nice(top: float) -> float:
    """Primeiro número redondo (1, 2, 5 × 10ⁿ) que cobre o valor."""
    if top <= 0:
        return 1.0
    step = 1.0
    while step * 10 <= top:
        step *= 10
    while step > top:
        step /= 10
    return next(step * m for m in (1, 2, 5, 10) if step * m >= top)


def _axis(text: str) -> str:
    """No eixo, valor redondo sem centavos: o valor exato está na marca e na tabela."""
    return text[:-3] if text.endswith(",00") else text


def _frame(title: str, body: List[str], top: float, labels: Sequence[str], xs: Sequence[float], show: Callable[[float], str]) -> SafeString:
    grid = []
    for part in (0, 0.5, 1):
        y = TOP + (H - TOP - BOTTOM) * (1 - part)
        grid.append(f'<line x1="{LEFT}" x2="{W}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/><text x="{LEFT - 8}" y="{y + 4:.1f}" text-anchor="end">{escape(_axis(show(top * part)))}</text>')
    marks = sorted({0, len(labels) // 2, len(labels) - 1}) if labels else []
    ticks = [f'<text x="{xs[i]:.1f}" y="{H - 6}" text-anchor="{"start" if i == 0 else "end" if i == len(labels) - 1 else "middle"}">{escape(labels[i])}</text>' for i in marks]
    return mark_safe(f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="{escape(title)}">{"".join(grid)}{"".join(body)}{"".join(ticks)}</svg>')


def bars(title: str, points: Sequence[Point], show: Callable[[float], str]) -> SafeString:
    top = _nice(max((v for _, v in points if v is not None), default=0))
    slot = (W - LEFT) / max(1, len(points))
    width, plot = min(24.0, max(2.0, slot - 2)), H - TOP - BOTTOM
    xs, body = [LEFT + slot * (i + 0.5) for i in range(len(points))], []
    for x, (label, v) in zip(xs, points):
        if v is None:
            continue
        h = plot * v / top
        r = min(4.0, width / 2, h)
        x0, x1, y0, y1 = x - width / 2, x + width / 2, H - BOTTOM, H - BOTTOM - h
        shape = f"M{x0:.1f} {y0:.1f}V{y1 + r:.1f}Q{x0:.1f} {y1:.1f} {x0 + r:.1f} {y1:.1f}H{x1 - r:.1f}Q{x1:.1f} {y1:.1f} {x1:.1f} {y1 + r:.1f}V{y0:.1f}Z"
        body.append(f'<g class="hit"><rect x="{x - slot / 2:.1f}" y="{TOP}" width="{slot:.1f}" height="{plot}"/><path d="{shape}" class="mark"/><title>{escape(label)}: {escape(show(v))}</title></g>')
    return _frame(title, body, top, [p[0] for p in points], xs, show)


def line(title: str, points: Sequence[Point], show: Callable[[float], str]) -> SafeString:
    top = _nice(max((v for _, v in points if v is not None), default=0))
    slot, plot = (W - LEFT - 8) / max(1, len(points) - 1), H - TOP - BOTTOM
    xs = [LEFT + slot * i for i in range(len(points))]
    y = lambda v: H - BOTTOM - plot * v / top
    paths, run = [], []
    for x, (_, v) in [*zip(xs, points), (0, ("", None))]:
        if v is None:
            if len(run) > 1:
                paths.append('<path class="line" d="M' + "L".join(run) + '"/>')
            run = []
        else:
            run.append(f"{x:.1f} {y(v):.1f}")
    dots = [f'<g class="hit"><rect x="{x - slot / 2:.1f}" y="{TOP}" width="{slot:.1f}" height="{plot}"/><circle cx="{x:.1f}" cy="{y(v):.1f}" r="4" class="mark"/><title>{escape(label)}: {escape(show(v))}</title></g>'
            for x, (label, v) in zip(xs, points) if v is not None]
    return _frame(title, paths + dots, top, [p[0] for p in points], xs, show)


def chart(title: str, kind: Callable, points: Sequence[Point], show: Callable[[float], str], note: str = "") -> Dict[str, Any]:
    """O que o modelo desenha: gráfico, tabela e nota. Sem nenhum dado não há gráfico, só o aviso."""
    has = any(v is not None for _, v in points)
    if has and not any(v for _, v in points):
        return {"title": title, "svg": format_html('<p class="hint">{}</p>', "Nada no período."), "note": "", "rows": []}
    return {"title": title, "svg": kind(title, points, show) if has else format_html('<p class="hint">{}</p>', "Ainda não há dados."), "note": note,
            "rows": [(label, "—" if v is None else show(v)) for label, v in points] if has else []}
