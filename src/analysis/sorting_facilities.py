"""자원순환정보시스템 「전국 폐기물 발생 및 처리현황」 결과표의 공공 선별시설 → 시도별 선별 회수율(I/C).

입력은 연도별 결과표의 「전국 폐기물 처리업체현황 Ⅰ」 엑셀, 시트 "1-나. 공공기타"다(로컬 전용, Git 제외).
시설 단위 보고에는 단위 오입력, 적환장 혼입, 잔재물 0 또는 전량 보고가 섞여 있어 아래 규칙으로 거른다.
공공시설만 포함하므로 민간 선별분은 빠진다. 재질별 구분은 없다.
"""
from pathlib import Path
import pandas as pd
from src.model import ROOT

RAW_DIR = "data/raw/ris_waste_results"
SHEET_KEY = "공공기타"
HEADER_ROWS = 7  # 제목·머리 7행 다음부터 전국 합계와 시도 소계, 시설 행이 나온다.
COLUMNS = {1: "sido", 2: "sigungu", 3: "facility", 5: "facility_type", 6: "target_household",
           10: "capacity_t_day", 12: "throughput_t", 13: "residue_t", 14: "residue_recycled_t"}
SORTING_NAME = "선별|재활용|자원회수|리싸이클|리사이클|자원순환|재생"
NOT_SORTING_NAME = "적환|음식물|대형|파쇄"
MAX_UTILIZATION = 1.5          # 연간 처리량 / (일 용량 x 365)
RESIDUE_SHARE_OPEN = (0.0, 0.95)  # 잔재물 비율이 이 열린 구간 밖이면 미보고 또는 전량 보고로 본다.
MIN_FACILITY_YEARS = 3


def find_workbooks(root=ROOT):
    files = {}
    for path in sorted(Path(root, RAW_DIR).glob("*/**/02_06_*처리업체현황_Ⅰ*.xlsx")):
        year = int(path.relative_to(Path(root, RAW_DIR)).parts[0])
        files[year] = path
    return files


def read_public_other(path, year):
    import openpyxl
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    names = [name for name in workbook.sheetnames if SHEET_KEY in name]
    if len(names) != 1:
        raise ValueError(f"{path.name}: '{SHEET_KEY}' 시트가 하나여야 합니다.")
    rows = list(workbook[names[0]].iter_rows(values_only=True))
    header = rows[3]
    if header[5] != "시설구분" or not str(header[12]).startswith(f"{year}년 처리량") or rows[6][13] != "계":
        raise ValueError(f"{path.name}: 예상한 표 머리(시설구분, {year}년 처리량, 잔재물 계)가 아닙니다.")
    records, sido = [], None
    for row in rows[HEADER_ROWS:]:
        if row[1]:
            sido = str(row[1]).strip()
        if row[2] in ("소계", "합계") or not row[5]:
            continue
        record = {name: row[index] for index, name in COLUMNS.items()}
        record.update(year=year, sido=sido, source_file=path.name)
        records.append(record)
    frame = pd.DataFrame(records)
    for name in ["capacity_t_day", "throughput_t", "residue_t", "residue_recycled_t"]:
        frame[name] = pd.to_numeric(frame[name], errors="coerce")
    for name in ["facility", "facility_type", "target_household"]:
        frame[name] = frame[name].fillna("").astype(str).str.replace("\n", " ", regex=False).str.strip()
    return frame


def clean_sorting(frame):
    """선별시설 행에 제외 사유를 붙인다. 빈 문자열이면 사용한다."""
    data = frame.loc[frame.facility_type.str.startswith("선별")].copy()
    share = data.residue_t / data.throughput_t
    utilization = data.throughput_t / (data.capacity_t_day * 365)
    reasons = pd.Series("", index=data.index)

    def mark(mask, reason):
        reasons.loc[mask & reasons.eq("")] = reason
    mark(data.target_household.str.contains("대형"), "대형폐기물 대상")
    mark(~(data.throughput_t > 0), "처리량 없음")
    mark(~data.facility.str.contains(SORTING_NAME) | data.facility.str.contains(NOT_SORTING_NAME), "선별 외 시설명(적환·음식물·대형·파쇄 또는 불명)")
    mark(utilization > MAX_UTILIZATION, "처리량이 용량의 1.5배 초과(단위 오입력 의심)")
    mark(~((share > RESIDUE_SHARE_OPEN[0]) & (share < RESIDUE_SHARE_OPEN[1])), "잔재물 0 또는 전량 보고")
    data["residue_share"] = share
    data["utilization"] = utilization
    data["excluded_reason"] = reasons
    return data


def sido_sorting_rates(cleaned, years, min_facility_years=MIN_FACILITY_YEARS):
    """시도별로 여러 해를 합친 처리량 가중 선별률. 엄격: 잔재물 전체 손실, 완화: 재활용된 잔재물은 손실에서 제외."""
    used = cleaned.loc[cleaned.excluded_reason.eq("") & cleaned.year.isin(years)]
    total = cleaned.loc[cleaned.year.isin(years) & ~cleaned.excluded_reason.eq("대형폐기물 대상")]

    def rates(part):
        t, r, rr = part.throughput_t.sum(), part.residue_t.sum(), part.residue_recycled_t.fillna(0).sum()
        return pd.Series(dict(facility_years=len(part), throughput_t=t, sorting_strict=1 - r / t, sorting_lenient=1 - (r - rr) / t))
    national = rates(used)
    out = used.groupby("sido").apply(rates, include_groups=False)
    out = out.reindex(sorted(set(total.sido)))
    coverage = used.groupby("sido").throughput_t.sum() / total.groupby("sido").throughput_t.sum()
    out["used_throughput_share"] = coverage.reindex(out.index)
    out["facility_years"] = out.facility_years.fillna(0).astype(int)
    out["source"] = "시도 시설"
    fallback = out.facility_years < min_facility_years
    out.loc[fallback, ["sorting_strict", "sorting_lenient"]] = [national.sorting_strict, national.sorting_lenient]
    out.loc[fallback, "source"] = "전국 값 대체(시설-연도 부족)"
    out.loc["전국"] = [int(national.facility_years), national.throughput_t, national.sorting_strict, national.sorting_lenient,
                       used.throughput_t.sum() / total.throughput_t.sum(), "전국 시설"]
    out.index.name = "geography"
    out["years"] = "~".join(str(y) for y in (min(years), max(years)))
    return out.reset_index()


def run(root=ROOT, years=(2023, 2024)):
    files = find_workbooks(root)
    if not files:
        return None, None
    frame = pd.concat([read_public_other(path, year) for year, path in files.items()], ignore_index=True)
    cleaned = clean_sorting(frame)
    return cleaned, sido_sorting_rates(cleaned, list(years))
