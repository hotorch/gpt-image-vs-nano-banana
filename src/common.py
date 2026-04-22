"""공통 유틸리티 — 비용 로그, manifest, 파일 경로 해석.

두 러너(openai_runner, gemini_runner)가 중복으로 쓰던 코드를 여기 모아놨습니다.
파이썬 처음 만져도 읽힐 수 있도록 함수 단위로 잘게 쪼개고 주석을 붙였어요.
"""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

# 프로젝트 루트 (이 파일에서 두 칸 위 — src/common.py → 루트)
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 비용 로그, manifest 저장 위치 (outputs/ 하위)
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
COST_LOG = OUTPUTS_DIR / "_cost_log.csv"
MANIFEST_FILE = OUTPUTS_DIR / "_manifest.json"


def utc_now() -> str:
    """현재 시각을 ISO 8601 UTC 문자열로 반환. 로그 타임스탬프용."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_config(config_path: Path) -> dict:
    """config.json 파일을 읽어서 dict로 반환."""
    with config_path.open(encoding="utf-8") as f:
        return json.load(f)


def ensure_outputs_dir() -> None:
    """outputs/ 폴더가 없으면 만든다. 이미 있으면 무시."""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def case_output_dir(case_id: str, model_dir_name: str) -> Path:
    """케이스/모델별 결과 저장 폴더 경로 반환.

    예: outputs/T-1/gpt-image-2/
    """
    out = OUTPUTS_DIR / case_id / model_dir_name
    out.mkdir(parents=True, exist_ok=True)
    return out


def resolve_reference_images(case: dict) -> list[Path]:
    """i2i용 레퍼런스 이미지 경로들을 절대경로로 해석합니다.

    반환 리스트의 길이가 각 러너의 동작 모드를 결정합니다:
      - 길이 0: t2i (텍스트→이미지). 레퍼런스 없음.
      - 길이 1: 단일 레퍼런스 i2i. 스타일 전이/편집 용도.
      - 길이 2+: 멀티 레퍼런스 i2i. "주체 1장 + 스타일 샘플 N장" 조합 등.

    config에 적힌 경로가 상대경로면 PROJECT_ROOT 기준으로 변환하고,
    절대경로면 그대로 사용합니다. 파일이 없으면 FileNotFoundError를 냅니다.
    """
    refs = case.get("reference_images") or []
    resolved: list[Path] = []
    for ref in refs:
        p = Path(ref)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        if not p.exists():
            raise FileNotFoundError(
                f"레퍼런스 이미지를 찾을 수 없습니다: {p}\n"
                f"(case={case['id']}) config.json의 reference_images 경로를 확인해주세요."
            )
        resolved.append(p)
    return resolved


def read_prompt(case: dict) -> str:
    """prompt_file에서 프롬프트 텍스트를 읽어 반환 (앞뒤 공백 제거)."""
    prompt_path = PROJECT_ROOT / case["prompt_file"]
    if not prompt_path.exists():
        raise FileNotFoundError(
            f"프롬프트 파일을 찾을 수 없습니다: {prompt_path}\n"
            f"(case={case['id']})"
        )
    return prompt_path.read_text(encoding="utf-8").strip()


# 비용 로그 CSV의 컬럼 순서 — 바꾸면 기존 csv와 호환 안 되니 주의
COST_LOG_FIELDS = [
    "timestamp_utc",
    "case_id",
    "model",
    "size",
    "tokens_in",
    "tokens_out",
    "latency_s",
    "cost_usd",
    "output_path",
    "status",
]


def append_cost_log(row: dict) -> None:
    """비용 로그 CSV에 한 줄 추가. 파일 없으면 헤더부터 쓴다."""
    ensure_outputs_dir()
    write_header = not COST_LOG.exists()
    with COST_LOG.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COST_LOG_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in COST_LOG_FIELDS})


def update_manifest(update: dict) -> None:
    """manifest.json 병합 업데이트.

    누적 합산이 필요한 필드는 기존 값에 더하고, 나머지는 덮어쓴다.
    덕분에 실행을 여러 번 나눠서 해도 전체 통계가 유지됩니다.
    """
    ensure_outputs_dir()
    manifest: dict = {}
    if MANIFEST_FILE.exists():
        try:
            with MANIFEST_FILE.open(encoding="utf-8") as f:
                manifest = json.load(f)
        except json.JSONDecodeError:
            manifest = {}

    for key, value in update.items():
        if key == "cases_completed" and isinstance(value, list):
            # 완료 case id를 합집합으로 누적
            existing = set(manifest.get("cases_completed", []))
            existing.update(value)
            manifest["cases_completed"] = sorted(existing)
        elif key == "per_model_cost" and isinstance(value, dict):
            # 모델별 비용 누적
            pmc = manifest.get("per_model_cost", {})
            for model_name, cost in value.items():
                pmc[model_name] = round(pmc.get(model_name, 0.0) + cost, 6)
            manifest["per_model_cost"] = pmc
        elif key == "total_cost_usd":
            manifest[key] = round(manifest.get(key, 0.0) + value, 6)
        elif key == "total_calls":
            manifest[key] = manifest.get(key, 0) + value
        elif key == "failures" and isinstance(value, list):
            manifest.setdefault("failures", []).extend(value)
        else:
            manifest[key] = value

    with MANIFEST_FILE.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
