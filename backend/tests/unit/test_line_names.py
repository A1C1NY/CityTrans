"""Unit tests for canonical physical line-name normalization."""

from app.core.line_names import canonical_line_name, line_group_key


def test_canonical_line_name_merges_ring_and_directional_suffixes() -> None:
    assert canonical_line_name("地铁4号线内圈") == "地铁4号线"
    assert canonical_line_name("地铁4号线外圈") == "地铁4号线"
    assert canonical_line_name("146路内圈") == "146路"
    assert canonical_line_name("146路外圈") == "146路"
    assert canonical_line_name("渡口巴士内环") == "渡口巴士"
    assert canonical_line_name("渡口巴士外环") == "渡口巴士"
    assert canonical_line_name("10路(顺时针)") == "10路"
    assert canonical_line_name("10路（逆时针）") == "10路"
    assert canonical_line_name("20路 - 上行") == "20路"
    assert canonical_line_name("内环") == "内环"
    assert canonical_line_name("") == ""


def test_canonical_line_name_preserves_distinct_service_variants() -> None:
    assert canonical_line_name("112路区间") == "112路区间"
    assert canonical_line_name("51路大站车") == "51路大站车"
    assert canonical_line_name("地铁12号线西延线") == "地铁12号线西延线"
    assert canonical_line_name("地铁13号线东延伸") == "地铁13号线东延伸"
    assert canonical_line_name("上海地铁4号线接驳线") == "上海地铁4号线接驳线"


def test_line_group_key_combines_city_and_canonical_name() -> None:
    assert line_group_key("021", "地铁4号线内圈") == "021::地铁4号线"
    assert line_group_key("021", "地铁4号线外圈") == "021::地铁4号线"
    assert line_group_key(None, " 146路外圈 ") == "::146路"
