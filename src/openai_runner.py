"""OpenAI gpt-image-2 러너.

한 case를 받아서 API 호출 → PNG 저장 → 메타데이터/비용 로그 기록까지 처리.

문서: https://platform.openai.com/docs/guides/images
"""

from __future__ import annotations

import base64
import json
import time
import traceback
from hashlib import sha256

from openai import OpenAI

from src.common import (
    PROJECT_ROOT,
    append_cost_log,
    case_output_dir,
    read_prompt,
    resolve_reference_images,
    utc_now,
)

MODEL_DIR_NAME = "gpt-image-2"  # outputs/<case>/<여기>/ 하위에 저장
RETRY_MAX = 3
RETRY_BACKOFF_SEC = 5


def compute_cost(pricing: dict, tokens_in: int, tokens_out: int) -> dict:
    """gpt-image-2 비용 계산.

    OpenAI는 토큰 단위 과금 (text input + image output).
    pricing dict 구조:
      - text_input_per_1m: 텍스트 입력 100만 토큰당 USD
      - image_output_per_1m: 이미지 출력 100만 토큰당 USD
    """
    text_cost = (tokens_in * pricing["text_input_per_1m"]) / 1_000_000
    output_cost = (tokens_out * pricing["image_output_per_1m"]) / 1_000_000
    total = text_cost + output_cost
    return {
        "text_input": round(text_cost, 6),
        "output": round(output_cost, 6),
        "total": round(total, 6),
    }


def run_case(case: dict, config: dict, *, force: bool = False) -> dict:
    """gpt-image-2로 한 case 실행.

    Args:
        case: config.json의 cases[i] 엔트리
        config: config.json 전체 (모델 ID/가격 꺼낼 때 사용)
        force: True면 이미 output.png가 있어도 재생성

    Returns:
        dict (status, cost, case_id) — 호출부가 집계용으로 사용
    """
    case_id = case["id"]
    out_dir = case_output_dir(case_id, MODEL_DIR_NAME)
    output_png = out_dir / "output.png"
    meta_json = out_dir / "meta.json"
    raw_json = out_dir / "raw_response.json"

    # 이미 있고 --force 아니면 스킵
    if output_png.exists() and not force:
        print(f"  [SKIP] {case_id}: 이미 결과물 있음 ({output_png.name})")
        return {"status": "skipped", "cost": 0.0, "case_id": case_id}

    # 프롬프트/레퍼런스 로드
    prompt = read_prompt(case)
    ref_paths = resolve_reference_images(case)
    is_i2i = len(ref_paths) > 0

    # 모델 설정
    size = case["openai"]["size"]
    model_id = config["models"]["openai"]["id"]
    pricing = config["models"]["openai"]["pricing"]

    ref_desc = f" | refs=[{', '.join(p.name for p in ref_paths)}]" if ref_paths else ""
    print(
        f"  [RUN] {case_id} ({case['name']}) | "
        f"{'i2i' if is_i2i else 't2i'} | size={size}{ref_desc}"
    )

    client = OpenAI()
    last_err: Exception | None = None
    status = "failed"
    response_dict: dict = {}
    image_bytes: bytes | None = None
    tokens_in = 0
    tokens_out = 0
    revised_prompt = ""
    safety_flags: list[str] = []
    latency = 0.0

    # 재시도 루프 — 네트워크/일시적 오류 복구용
    for attempt in range(1, RETRY_MAX + 1):
        try:
            start = time.time()

            if is_i2i:
                # 이미지 편집(i2i) — images.edit 엔드포인트 사용.
                # 레퍼런스 이미지 장수에 따라 image 파라미터 자료형이 달라집니다.
                #   - 1장: 파일 핸들 단일 객체 (open_files[0])
                #   - 2장 이상: 파일 핸들 리스트 ([open_files[0], open_files[1], ...])
                # OpenAI SDK가 두 형태 모두를 지원하지만, 단일/리스트를 잘못 쓰면
                # 400 에러가 발생하므로 len() 기준으로 명시적으로 분기합니다.
                # ※ 경험적으로 5장 이상 × 1536x1024 조합은 페이로드 제한에 걸립니다.
                open_files = [p.open("rb") for p in ref_paths]
                try:
                    if len(open_files) == 1:
                        image_arg = open_files[0]  # 단일 레퍼런스
                    else:
                        image_arg = open_files  # 멀티 레퍼런스
                    response = client.images.edit(
                        model=model_id,
                        image=image_arg,
                        prompt=prompt,
                        size=size,
                        n=1,
                    )
                finally:
                    # 예외 발생 여부와 무관하게 파일 핸들은 반드시 닫습니다.
                    for fh in open_files:
                        fh.close()
            else:
                # 텍스트→이미지(t2i) — images.generate 엔드포인트.
                # reference_images가 비어있으면 이 분기를 탑니다.
                response = client.images.generate(
                    model=model_id,
                    prompt=prompt,
                    size=size,
                    n=1,
                )

            latency = round(time.time() - start, 2)

            # 응답 파싱 — SDK 객체를 dict로 변환해서 저장 (raw 로그용)
            response_dict = (
                response.model_dump()
                if hasattr(response, "model_dump")
                else dict(response)
            )
            data = response_dict.get("data", [])
            if not data:
                raise RuntimeError("응답 data[]가 비어있음")

            # 이미지는 base64로 옴 — 디코드해서 바이트로
            b64 = data[0].get("b64_json")
            if not b64:
                raise RuntimeError("data[0].b64_json이 비어있음")
            image_bytes = base64.b64decode(b64)
            revised_prompt = data[0].get("revised_prompt", "") or ""

            # 토큰 사용량 (비용 계산용)
            usage = response_dict.get("usage") or {}
            tokens_in = int(usage.get("input_tokens", 0) or 0)
            tokens_out = int(usage.get("output_tokens", 0) or 0)
            status = "ok"
            break

        except Exception as e:
            last_err = e
            err_msg = str(e)
            # 컨텐츠 정책 거부는 재시도해도 의미 없음 → 즉시 종료
            if any(
                m in err_msg.lower()
                for m in ["moderation", "safety", "content_policy", "rejected"]
            ):
                status = "rejected"
                safety_flags.append(err_msg[:500])
                print(f"    [REJECTED] {case_id}: {err_msg[:200]}")
                break
            print(f"    [RETRY {attempt}/{RETRY_MAX}] {case_id}: {err_msg[:200]}")
            if attempt < RETRY_MAX:
                # 실패할수록 대기시간 늘림 (1x, 2x, 3x)
                time.sleep(RETRY_BACKOFF_SEC * attempt)

    cost = compute_cost(pricing, tokens_in, tokens_out)

    # 결과 저장
    if status == "ok" and image_bytes:
        output_png.write_bytes(image_bytes)
        raw_json.write_text(
            json.dumps(response_dict, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        print(
            f"    [OK] {output_png.name} 저장 | "
            f"tokens in/out={tokens_in}/{tokens_out} | "
            f"cost=${cost['total']:.4f} | {latency}s"
        )
    elif status == "rejected":
        print("    [REJECTED] safety 필터에 걸림 — 이미지 저장 안 함")
    else:
        print(f"    [FAIL] {case_id}: {last_err}")
        status = "failed"

    # 메타데이터 (재현 가능하도록 프롬프트 해시까지 기록)
    meta = {
        "case_id": case_id,
        "case_name": case["name"],
        "model": model_id,
        "prompt_hash": f"sha256:{sha256(prompt.encode('utf-8')).hexdigest()}",
        "prompt_text": prompt,
        "size": size,
        "reference_images": [
            str(p.relative_to(PROJECT_ROOT)).replace("\\", "/") for p in ref_paths
        ],
        "api_endpoint": "v1/images/edits" if is_i2i else "v1/images/generations",
        "request_timestamp_utc": utc_now(),
        "latency_seconds": latency,
        "tokens_input": tokens_in,
        "tokens_output": tokens_out,
        "cost_breakdown_usd": cost,
        "safety_flags": safety_flags,
        "revised_prompt": revised_prompt,
        "status": status,
    }
    meta_json.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    append_cost_log(
        {
            "timestamp_utc": meta["request_timestamp_utc"],
            "case_id": case_id,
            "model": model_id,
            "size": size,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_s": latency,
            "cost_usd": cost["total"],
            "output_path": str(output_png.relative_to(PROJECT_ROOT)).replace("\\", "/"),
            "status": status,
        }
    )

    return {"status": status, "cost": cost["total"], "case_id": case_id}


def run_cases(
    cases: list[dict], config: dict, *, force: bool = False
) -> tuple[list[str], list[dict], float]:
    """여러 case를 순차 실행. 결과 리스트/실패 리스트/총비용 반환."""
    completed: list[str] = []
    failures: list[dict] = []
    total_cost = 0.0

    for case in cases:
        try:
            result = run_case(case, config, force=force)
            if result["status"] in ("ok", "rejected"):
                completed.append(result["case_id"])
            total_cost += result["cost"]
            if result["status"] == "failed":
                failures.append(
                    {
                        "case_id": result["case_id"],
                        "model": MODEL_DIR_NAME,
                        "reason": "runtime_error",
                    }
                )
        except Exception as e:
            traceback.print_exc()
            failures.append(
                {"case_id": case["id"], "model": MODEL_DIR_NAME, "reason": str(e)[:300]}
            )

    return completed, failures, total_cost
