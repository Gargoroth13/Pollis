"""Mostra uma estrutura (dict/lista) como tabelas HTML aninhadas. Todo valor passa por escape."""
from django import template
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString, mark_safe

register = template.Library()


@register.filter
def tree(value):
    if isinstance(value, dict):
        if not value:
            return "—"
        return format_html("<table>{}</table>", format_html_join("", '<tr><th scope="row">{}</th><td>{}</td></tr>', ((k, tree(v)) for k, v in value.items())))
    if isinstance(value, (list, tuple)):
        if not value:
            return "—"
        if all(isinstance(v, dict) for v in value):
            keys = list(dict.fromkeys(k for v in value for k in v))
            head = format_html_join("", '<th scope="col">{}</th>', ((k,) for k in keys))
            rows = [format_html("<tr>{}</tr>", format_html_join("", "<td>{}</td>", ((tree(v.get(k)),) for k in keys))) for v in value]
            return format_html("<table><tr>{}</tr>{}</table>", head, mark_safe("".join(rows)))       # `rows` já saiu escapado de format_html
        return format_html_join(", ", "{}", ((tree(v),) for v in value))
    if isinstance(value, SafeString):
        return value                                            # já escapado por quem montou (contas de `web.explain`)
    return "—" if value is None or value == "" else str(value).replace("R$ ", "R$\u00a0")           # o valor nunca se separa do R$ na quebra de linha
