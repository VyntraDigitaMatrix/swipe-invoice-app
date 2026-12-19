from django import template

from ..utils import amount_in_words, format_inr

register = template.Library()


@register.filter
def inr(value):
    return f"₹{format_inr(value)}"


@register.filter
def inr0(value):
    return f"₹{format_inr(value, 0)}"


@register.filter
def num(value):
    return format_inr(value)


@register.filter
def qty(value):
    """Drop trailing .00 from quantities."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return value
    return f"{v:g}"


@register.filter
def words(value):
    return amount_in_words(value)


@register.filter
def pct(value):
    try:
        return f"{float(value):g}%"
    except (TypeError, ValueError):
        return value


@register.simple_tag(takes_context=True)
def nav_active(context, *names):
    match = getattr(context.get("request"), "resolver_match", None)
    if match and match.url_name in names:
        return "active"
    return ""


@register.simple_tag(takes_context=True)
def querystring_with(context, **kwargs):
    q = context["request"].GET.copy()
    for k, v in kwargs.items():
        if v in (None, ""):
            q.pop(k, None)
        else:
            q[k] = v
    return "?" + q.urlencode() if q else "?"
