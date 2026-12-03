"""Eurostat env_waspac: 재질별 포장 폐기물 발생량·재활용량(JSON-stat 2.0).

연구의 4재질 바스켓(종이·플라스틱·금속·유리)과 같은 구성으로 국가 간 R/S를 계산하기 위한 입력이다.
범위는 '포장 폐기물'이고 재활용량은 EU 2019/665의 계산지점(선별 후 재활용 공정 투입)에서 잰다.
한국 생활폐기물 수거 단계 통계(KOSIS)와 범위·측정점이 달라 직접 비교하지 않는다.
"""
from itertools import product
import json
import math
from urllib.parse import urlencode
from .common import ExternalDataError, fetch, metadata, save_records

PAGE = "https://ec.europa.eu/eurostat/databrowser/view/env_waspac/default/table"
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/env_waspac"
MATERIALS = {"W150101": "폐지류", "W150102": "폐합성수지류", "W150104": "폐금속류", "W150107": "폐유리류"}
OPERATIONS = {"GEN": "generated_t", "RCY": "recycled_t"}


def normalize(payload, meta):
    if payload.get("class") != "dataset":
        raise ExternalDataError("Eurostat JSON-stat dataset가 아닙니다.")
    ids, sizes = payload["id"], payload["size"]
    if len(ids) != len(sizes) or not {"geo", "time", "unit", "wst_oper", "waste"} <= set(ids) or math.prod(sizes) > 300000:
        raise ExternalDataError("검증되지 않은 차원 또는 과대한 통계 큐브입니다.")
    axes = []
    for name, size in zip(ids, sizes):
        index = payload["dimension"][name]["category"]["index"]
        order = list(index) if isinstance(index, list) else sorted(index, key=index.get)
        if len(order) != size:
            raise ExternalDataError("차원 크기가 맞지 않습니다.")
        axes.append(order)
    values, statuses = payload.get("value", {}), payload.get("status", {})

    def cell(obj, index):
        if isinstance(obj, list):
            return obj[index] if index < len(obj) else None
        return obj.get(str(index))

    rows = []
    for offset, coords in enumerate(product(*axes)):
        codes = dict(zip(ids, coords))
        if codes["waste"] not in MATERIALS or codes["wst_oper"] not in OPERATIONS:
            continue
        if codes["unit"] != "T":
            raise ExternalDataError("톤 단위 자료만 정규화합니다.")
        raw = cell(values, offset)
        if raw is not None and (isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw) or raw < 0):
            raise ExternalDataError("잘못된 Eurostat 수치입니다.")
        flag = cell(statuses, offset)
        label = lambda dim: payload["dimension"][dim]["category"].get("label", {}).get(codes[dim], codes[dim])
        rows.append(metadata(meta, country=codes["geo"], geography=label("geo"), year=int(codes["time"]),
            waste_scope="Eurostat packaging waste (env_waspac); EU 2019/665 calculation point for recycling",
            material=MATERIALS[codes["waste"]], process_stage=label("wst_oper"),
            numerator_definition="recycling at calculation point" if codes["wst_oper"] == "RCY" else "packaging waste generated",
            denominator_definition="packaging waste generated", metric=OPERATIONS[codes["wst_oper"]],
            metric_label=label("wst_oper"), value=raw, unit="t/year", mass_unit="t", raw_value=raw, raw_unit="T",
            status_flag=flag, source_locator=f"env_waspac JSON-stat {offset}",
            measurement_type="official_estimate" if flag and "e" in flag else "official_statistic",
            comparability_flag="packaging_scope_not_household_waste", missing=raw is None))
    if not rows:
        raise ExternalDataError("4재질 발생·재활용 행이 없습니다.")
    return rows


def collect(*, root, year=2024, since=2020):
    url = API + "?" + urlencode(dict(format="JSON", lang="EN", unit="T", sinceTimePeriod=since))
    raw, meta = fetch("eurostat_packaging", url, f"env_waspac_T_{since}plus.json", root=root,
                      license="Eurostat reuse with attribution; dataset notes apply", redistribution="attribution_required")
    return save_records(normalize(json.loads(raw), meta), meta, root=root)
