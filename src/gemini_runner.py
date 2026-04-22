"""Google Nano Banana 2 / Pro 러너.

한 case + 모델키(nb2 or nb_pro)를 받아서 API 호출 → PNG 저장 → 로그 기록.

문서: https://ai.google.dev/gemini-api/docs/image-generation
"""

from __future__ import annotations

import json
import os
import time
import traceback
from hashlib import sha256

from google import genai
from google.genai import types
from PIL import Image

from src.common import (
    PROJECT_ROOT,
    append_cost_log,
    case_output_dir,
    read_prompt,
    resolve_reference_images,
    utc_now,
)

# 모델키 → outputs/<case>/<여기>/ 하위 폴더명 매핑
MODEL_DIR_NAME = {"nb2": "nano-banana-2", "nb_pro": "nano-banana-pro"}
RETRY_MAX = 3
RETRY_BACKOFF_SEC = 5


def compute_cost(
    pricing: dict,
    image_size_tier: str,
    tokens_in: int,
    model_key: str,
    num_image_refs: int,
) -> dict:
    """Nano Banana 비용 계산.

    Gemini는 이미지 출력이 "해상도 tier별 고정 가격" — 토큰 단위 아님.
    Pro는 입력 이미지도 장당 과금.

    pricing dict 구조:
      - text_input_per_1m: 텍스트 입력 100만 토큰당 USD
      - per_image_by_size: {"0.5K": 0.045, "1K": 0.067, ...} 이미지 장당 USD
      - image_input_per_image: (Pro만) 입력 이미지 장당 USD
    """
    per_image_table = pricing.get("per_image_by_size", {})
    per_image = per_image_table.get(image_size_tier)
    if per_image is None:
        # tier가 없는 경우 fallback — 가장 작은 tier부터 있는 걸로
        for t in ["0.5K", "1K", "2K", "4K"]:
            if t in per_image_table:
                per_image = per_image_table[t]
                break
        if per_image is None:
            per_image = 0.0

    text_cost = (tokens_in * pricing["text_input_per_1m"]) / 1_000_000

    image_input_cost = 0.0
    if model_key == "nb_pro" and num_image_refs > 0:
        image_input_cost = pricing.get("image_input_per_image", 0.0) * num_image_refs

    total = text_cost + image_input_cost + per_image
    return {
        "text_input": round(text_cost, 6),
        "image_input": round(image_input_cost, 6),
        "output_per_image": round(per_image, 6),
        "total": round(total, 6),
    }


def run_case(case: dict, config: dict, model_key: str, *, force: bool = False) -> dict:
    """Nano Banana로 한 case 실행.

    Args:
        case: config.json의 cases[i] 엔트리
        config: config.json 전체
        model_key: "nb2" 또는 "nb_pro"
        force: True면 기존 결과 덮어쓰기
    """
    if model_key not in MODEL_DIR_NAME:
        raise ValueError(f"Unknown model_key: {model_key}")

    case_id = case["id"]
    out_dir = case_output_dir(case_id, MODEL_DIR_NAME[model_key])
    output_png = out_dir / "output.png"
    meta_json = out_dir / "meta.json"
    raw_json = out_dir / "raw_response.json"

    if output_png.exists() and not force:
        print(f"  [SKIP] {case_id} [{model_key}]: 이미 결과물 있음")
        return {"status": "skipped", "cost": 0.0, "case_id": case_id}

    prompt = read_prompt(case)
    ref_paths = resolve_reference_images(case)
    is_i2i = len(ref_paths) > 0

    aspect_ratio = case["gemini"]["aspect_ratio"]
    image_size = case["gemini"]["image_size"]
    model_id = config["models"][model_key]["id"]
    pricing = config["models"][model_key]["pricing"]

    ref_desc = f" | refs=[{', '.join(p.name for p in ref_paths)}]" if ref_paths else ""
    print(
        f"  [RUN] {case_id} [{model_key}] | "
        f"{'i2i' if is_i2i else 't2i'} | "
        f"aspect={aspect_ratio} | size={image_size}{ref_desc}"
    )

    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    last_err: Exception | None = None
    status = "failed"
    response_dump: dict = {}
    image_bytes: bytes | None = None
    tokens_in = 0
    tokens_out = 0
    text_response = ""
    safety_flags: list[str] = []
    latency = 0.0

    # Gemini SDK는 contents 배열에 텍스트와 이미지(PIL)를 순서대로 섞어 전달합니다.
    # OpenAI와 달리 "단일/멀티"를 구분하는 별도 자료형 분기가 필요 없습니다.
    # 아래 한 루프로 3가지 케이스(t2i / 단일 i2i / 멀티 i2i) 모두 처리됩니다.
    #   - t2i:         contents = [prompt]
    #   - 단일 i2i:    contents = [prompt, PIL.Image]
    #   - 멀티 i2i:    contents = [prompt, PIL.Image, PIL.Image, ...]
    # 주의: 레퍼런스 순서가 결과 품질에 영향을 줍니다. config의 reference_images
    #       배열 첫 번째에 가장 중요한 주체(인물 등)를 두는 것을 권장합니다.
    contents: list = [prompt]
    for p in ref_paths:
        contents.append(Image.open(str(p)))

    gen_config = types.GenerateContentConfig(
        response_modalities=["IMAGE", "TEXT"],
        image_config=types.ImageConfig(
            aspect_ratio=aspect_ratio,
            image_size=image_size,
        ),
    )

    for attempt in range(1, RETRY_MAX + 1):
        try:
            start = time.time()
            response = client.models.generate_content(
                model=model_id,
                contents=contents,
                config=gen_config,
            )
            latency = round(time.time() - start, 2)

            # raw 응답 dump (디버깅/재현용)
            try:
                response_dump = response.model_dump(mode="json")
            except Exception:
                response_dump = {"_repr": repr(response)[:5000]}

            # 토큰 사용량
            usage = response_dump.get("usage_metadata") or {}
            tokens_in = int(usage.get("prompt_token_count", 0) or 0)
            tokens_out = int(usage.get("candidates_token_count", 0) or 0)

            # 응답 파싱 — image는 inline_data, 설명은 text 파트로 분리돼 옴
            candidates = response.candidates or []
            if not candidates:
                raise RuntimeError("응답에 candidates가 없음")
            parts = candidates[0].content.parts if candidates[0].content else []
            for part in parts:
                if getattr(part, "inline_data", None):
                    image_bytes = part.inline_data.data
                elif getattr(part, "text", None):
                    text_response += part.text

            # 안전 필터 체크
            finish_reason = getattr(candidates[0], "finish_reason", None)
            prompt_feedback = getattr(response, "prompt_feedback", None)
            if prompt_feedback and getattr(prompt_feedback, "block_reason", None):
                safety_flags.append(f"block_reason={prompt_feedback.block_reason}")
            if finish_reason and str(finish_reason) not in ("FinishReason.STOP", "STOP", "1"):
                safety_flags.append(f"finish_reason={finish_reason}")

            if image_bytes:
                status = "ok"
            else:
                status = "rejected" if (safety_flags or text_response) else "failed"
            break

        except Exception as e:
            last_err = e
            err_msg = str(e)
            if any(
                m in err_msg.lower() for m in ["safety", "blocked", "policy", "prohibited"]
            ):
                status = "rejected"
                safety_flags.append(err_msg[:500])
                print(f"    [REJECTED] {case_id}: {err_msg[:200]}")
                break
            print(f"    [RETRY {attempt}/{RETRY_MAX}] {case_id}: {err_msg[:200]}")
            if attempt < RETRY_MAX:
                time.sleep(RETRY_BACKOFF_SEC * attempt)

    cost = compute_cost(
        pricing,
        image_size,
        tokens_in,
        model_key,
        num_image_refs=len(ref_paths),
    )

    if status == "ok" and image_bytes:
        output_png.write_bytes(image_bytes)
        raw_json.write_text(
            json.dumps(response_dump, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        print(
            f"    [OK] {output_png.name} 저장 | "
            f"tokens in/out={tokens_in}/{tokens_out} | "
            f"cost=${cost['total']:.4f} | {latency}s"
        )
    elif status == "rejected":
        raw_json.write_text(
            json.dumps(
                {"_dump": response_dump, "_text": text_response, "_flags": safety_flags},
                indent=2,
                ensure_ascii=False,
                default=str,
            ),
            encoding="utf-8",
        )
        print(f"    [REJECTED] {case_id}: {safety_flags or text_response[:200]}")
    else:
        print(f"    [FAIL] {case_id}: {last_err}")
        status = "failed"

    meta = {
        "case_id": case_id,
        "case_name": case["name"],
        "model": model_id,
        "model_key": model_key,
        "prompt_hash": f"sha256:{sha256(prompt.encode('utf-8')).hexdigest()}",
        "prompt_text": prompt,
        "aspect_ratio": aspect_ratio,
        "image_size": image_size,
        "reference_images": [
            str(p.relative_to(PROJECT_ROOT)).replace("\\", "/") for p in ref_paths
        ],
        "request_timestamp_utc": utc_now(),
        "latency_seconds": latency,
        "tokens_input": tokens_in,
        "tokens_output": tokens_out,
        "cost_breakdown_usd": cost,
        "safety_flags": safety_flags,
        "text_response": text_response[:2000],
        "status": status,
    }
    meta_json.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    append_cost_log(
        {
            "timestamp_utc": meta["request_timestamp_utc"],
            "case_id": case_id,
            "model": model_id,
            "size": image_size,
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
    tasks: list[tuple[dict, str]], config: dict, *, force: bool = False
) -> tuple[list[str], list[dict], dict[str, float]]:
    """여러 (case, model_key) 태스크 순차 실행.

    Returns:
        (completed, failures, per_model_cost) — 집계용
    """
    completed: list[str] = []
    failures: list[dict] = []
    per_model_cost: dict[str, float] = {}

    for case, model_key in tasks:
        try:
            result = run_case(case, config, model_key, force=force)
            if result["status"] in ("ok", "rejected"):
                completed.append(f"{result['case_id']}:{model_key}")
            model_dir = MODEL_DIR_NAME[model_key]
            per_model_cost[model_dir] = per_model_cost.get(model_dir, 0.0) + result["cost"]
            if result["status"] == "failed":
                failures.append(
                    {
                        "case_id": result["case_id"],
                        "model": model_dir,
                        "reason": "runtime_error",
                    }
                )
        except Exception as e:
            traceback.print_exc()
            failures.append(
                {
                    "case_id": case["id"],
                    "model": MODEL_DIR_NAME[model_key],
                    "reason": str(e)[:300],
                }
            )

    return completed, failures, per_model_cost
