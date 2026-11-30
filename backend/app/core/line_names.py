"""Canonical physical line-name normalization for directional/ring suffixes."""

import re

DIRECTION_SUFFIX_RE = re.compile(
    r"(?:[\s\-·]*[\(（]?(?:内圈|外圈|内环|外环|顺时针|逆时针|上行|下行)[\)）]?)+$"
)


def canonical_line_name(line_name: str) -> str:
    """Strip trailing ring/directional suffixes while keeping distinct service variants."""
    raw = line_name.strip()
    if not raw:
        return ""
    stripped = DIRECTION_SUFFIX_RE.sub("", raw).strip()
    return stripped or raw


def line_group_key(city_code: str | None, line_name: str) -> str:
    """Build stable grouping key `(city_code, canonical_line_name)`."""
    return f"{(city_code or '').strip()}::{canonical_line_name(line_name)}"
