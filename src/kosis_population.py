"""KOSIS 주민등록인구(시도, 12월 말) 수집. 1인당 발생량으로 집계 범위 이상치를 찾는 데 쓴다."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import pandas as pd
from src.kosis import BASE, KosisError, load_api_key, request_api
from src.model import ROOT

ORG_ID, TABLE_ID, ITEM_ID = "101", "DT_1B040A3", "T20"
SOURCE_TITLE = "행정구역(시군구)별 성별 인구수"
# 폐기물 원표의 시도 표기와 주민등록인구 표의 정식 명칭을 잇는다. 개칭 전후 명칭을 모두 둔다.
SIDO_SHORT = {
    "전국": "전국", "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기",
    "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북", "충청남도": "충남",
    "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남", "경상북도": "경북", "경상남도": "경남",
    "제주특별자치도": "제주",
}


def normalize_population(records, year, retrieved_at):
    rows = []
    for record in records:
        if str(record.get("ORG_ID")) != ORG_ID or record.get("TBL_ID") != TABLE_ID or str(record.get("PRD_DE")) != f"{year}12":
            raise KosisError("인구 응답의 기관·통계표·시점이 요청과 다릅니다.")
        code, name = str(record.get("C1", "")), record.get("C1_NM", "")
        if len(code) != 2:  # 시도·전국만 사용한다.
            continue
        if name not in SIDO_SHORT:
            raise KosisError(f"대응표에 없는 시도 명칭입니다: {name}")
        rows.append(dict(geography=SIDO_SHORT[name], sido_name=name, sido_code=code, reference_year=int(year),
                         reference_month=f"{year}-12", population=float(record["DT"]), unit=record.get("UNIT_NM", "명"),
                         source_title=SOURCE_TITLE, evidence_grade="A", retrieved_at=retrieved_at,
                         source_url="https://kosis.kr/statHtml/statHtml.do?" + urlencode({"orgId": ORG_ID, "tblId": TABLE_ID})))
    frame = pd.DataFrame(rows)
    if frame.empty or frame.geography.nunique() != 18 or frame.geography.duplicated().any():
        raise KosisError("전국과 17개 시도의 인구가 하나씩 있어야 합니다.")
    return frame


def collect_sido_population(years, api_key=None, root=ROOT):
    api_key = api_key or load_api_key(root)
    raw_dir, frames = Path(root) / "data/raw/kosis", []
    raw_dir.mkdir(parents=True, exist_ok=True)
    for year in years:
        parameters = dict(method="getList", orgId=ORG_ID, tblId=TABLE_ID, itmId=ITEM_ID, objL1="ALL",
                          prdSe="M", startPrdDe=f"{year}12", endPrdDe=f"{year}12")
        records, raw = request_api("Param/statisticsParameterData.do", parameters, api_key)
        stamp = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
        frames.append(normalize_population(records, year, stamp))
        name = f"{TABLE_ID}_{year}12"
        (raw_dir / f"{name}.json").write_bytes(raw)
        manifest = dict(source="KOSIS OpenAPI", endpoint=BASE + "Param/statisticsParameterData.do", parameters=parameters,
                        retrieved_at=stamp, rows=len(records), sha256=hashlib.sha256(raw).hexdigest(), evidence_grade="A")
        (raw_dir / f"{name}_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    frame = pd.concat(frames, ignore_index=True)
    frame.to_csv(Path(root) / "data/processed/kosis_population_sido.csv", index=False, encoding="utf-8-sig")
    return frame
