"""전국폐기물통계조사(5년 주기) KOSIS 표 수집. 재처리 잔재물 계수를 단계 분해에 쓴다(보고서 범위 2021년 이후)."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
from src.kosis import BASE, KosisError, load_api_key, parse_value, request_api
from src.model import ROOT

# 표 ID, 조사연도, 분류 차원 수. 모두 기후에너지환경부(기관 106) 「전국폐기물통계조사」 결과표다.
SURVEY_TABLES = {
    "DT_106N_09_0600056": dict(year="2021", dims=1, use="폐기물 종류·처리방법별 잔재물 배출계수: 재처리 손실"),
}


def _paths(metadata, dimension):
    index = {m["ITM_ID"]: m for m in metadata if str(m.get("OBJ_ID_SN")) == str(dimension)}

    def path(code):
        names, seen = [], set()
        while code and code in index and code not in seen:
            seen.add(code)
            names.append(index[code]["ITM_NM"])
            code = index[code].get("UP_ITM_ID")
        return " > ".join(reversed(names))
    return {code: path(code) for code in index}


def normalize_survey(records, metadata, table_id, year, retrieved_at):
    paths = {d: _paths(metadata, d) for d in (1, 2)}
    rows = []
    for record in records:
        if str(record.get("ORG_ID")) != "106" or record.get("TBL_ID") != table_id or str(record.get("PRD_DE")) != year:
            raise KosisError("조사표 응답의 기관·통계표·시점이 요청과 다릅니다.")
        value, status = parse_value(record.get("DT"))
        rows.append(dict(table_id=table_id, reference_year=int(year), class_1_id=record.get("C1"),
                         class_1_path=paths[1].get(record.get("C1"), record.get("C1_NM")),
                         class_2_id=record.get("C2"), class_2_path=paths[2].get(record.get("C2"), record.get("C2_NM")),
                         item_name=record.get("ITM_NM"), value=value, data_status=status, unit=record.get("UNIT_NM"),
                         source_url=f"https://kosis.kr/statHtml/statHtml.do?orgId=106&tblId={table_id}",
                         retrieved_at=retrieved_at, evidence_grade="A"))
    return pd.DataFrame(rows)


def collect_survey_table(table_id, api_key=None, root=ROOT):
    if table_id not in SURVEY_TABLES:
        raise KosisError("등록하지 않은 조사표입니다.")
    spec, api_key = SURVEY_TABLES[table_id], api_key or load_api_key(root)
    metadata, meta_raw = request_api("statisticsData.do", dict(method="getMeta", type="ITM", orgId="106", tblId=table_id), api_key)
    parameters = dict(method="getList", orgId="106", tblId=table_id, itmId="ALL", prdSe="F",
                      startPrdDe=spec["year"], endPrdDe=spec["year"], **{f"objL{i}": "ALL" for i in range(1, spec["dims"] + 1)})
    records, raw = request_api("Param/statisticsParameterData.do", parameters, api_key)
    stamp = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    frame = normalize_survey(records, metadata, table_id, spec["year"], stamp)
    raw_dir, out_dir = Path(root) / "data/raw/kosis", Path(root) / "data/processed/kosis_survey"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{table_id}_{spec['year']}"
    (raw_dir / f"{name}.json").write_bytes(raw)
    (raw_dir / f"{table_id}_metadata.json").write_bytes(meta_raw)
    manifest = dict(source="KOSIS OpenAPI", endpoint=BASE + "Param/statisticsParameterData.do", parameters=parameters,
                    use=spec["use"], retrieved_at=stamp, rows=len(records), sha256=hashlib.sha256(raw).hexdigest(),
                    metadata_sha256=hashlib.sha256(meta_raw).hexdigest(), evidence_grade="A")
    (raw_dir / f"{name}_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    frame.to_csv(out_dir / f"{name}.csv", index=False, encoding="utf-8-sig")
    return frame


def collect_all(api_key=None, root=ROOT):
    api_key = api_key or load_api_key(root)
    return {table_id: collect_survey_table(table_id, api_key, root) for table_id in SURVEY_TABLES}
