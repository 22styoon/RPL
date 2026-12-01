"""Shared colors and redundant black-and-white encodings."""

SERIES_COLORS = ("#1B6B9A", "#BF5B16", "#367346", "#805C99", "#525B63", "#A17B00")
SERIES_LINESTYLES = ("-", "--", "-.", ":", (0, (6, 2, 1, 2)), (0, (1, 2, 3, 2)))
SERIES_MARKERS = ("o", "s", "^", "D", "v", "P")
SERIES_HATCHES = ("///", "\\\\\\", "...", "xx", "++", "oo")
EDGE_COLOR = "#333333"
MISSING_COLOR = "#EEEEEE"

_MATERIALS = {
    "paper": (0, ("종이", "종이류", "폐지", "폐지류", "종이류/우유팩")),
    "plastic": (1, ("플라스틱", "플라스틱류", "폐합성수지류")),
    "glass": (2, ("유리", "유리류", "유리병", "폐유리류", "병류")),
    "metal": (3, ("금속", "금속류", "고철", "캔류", "폐금속류", "캔/고철", "금속캔")),
    "other": (4, ("기타", "기타류", "비닐류")),
    "pet": (5, ("PET", "투명 페트병", "투명페트병")),
}
MATERIAL_COLORS = {
    alias: SERIES_COLORS[index] for name, (index, labels) in _MATERIALS.items() for alias in (name, *labels)
}
MATERIAL_HATCHES = {
    alias: SERIES_HATCHES[index] for name, (index, labels) in _MATERIALS.items() for alias in (name, *labels)
}
