"""CLI 진입점 — `python -m src.cli`로 실행.

사용 예시:
    python -m src.cli                       # 모든 모델, 모든 케이스
    python -m src.cli --model openai        # gpt-image-2만
    python -m src.cli --model nb2           # Nano Banana 2만
    python -m src.cli --model nb_pro        # Nano Banana Pro만
    python -m src.cli --case T-1            # T-1 케이스만 (모든 모델)
    python -m src.cli --force               # 기존 결과 덮어쓰기
    python -m src.cli --config custom.json  # 커스텀 config 사용
"""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

from src.common import PROJECT_ROOT, load_config, update_manifest, utc_now

# .env 파일 로드 (OPENAI_API_KEY, GOOGLE_API_KEY)
load_dotenv(PROJECT_ROOT / ".env")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="GPT Image 2 vs Nano Banana 2/Pro 이미지 생성 벤치마크",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--model",
        choices=["openai", "nb2", "nb_pro", "all"],
        default="all",
        help="실행할 모델 (기본: all)",
    )
    parser.add_argument(
        "--case",
        type=str,
        default=None,
        help="특정 case만 실행 (예: T-1). 생략하면 전체 case.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="이미 생성된 output이 있어도 덮어쓴다",
    )
    parser.add_argument(
        "--config",
        type=str,
        default="config.example.json",
        help="config 파일 경로 (기본: config.example.json)",
    )
    return parser.parse_args()


def check_api_keys(models_to_run: list[str]) -> int:
    """실행할 모델에 필요한 API 키가 env에 있는지 체크. 문제 있으면 1 반환."""
    if "openai" in models_to_run and "OPENAI_API_KEY" not in os.environ:
        print(
            "[ERROR] OPENAI_API_KEY가 설정되지 않았습니다.\n"
            "  .env 파일을 만들고 `OPENAI_API_KEY=sk-...` 추가 후 다시 실행하세요.\n"
            "  키 발급: https://platform.openai.com/api-keys"
        )
        return 1
    if ("nb2" in models_to_run or "nb_pro" in models_to_run) and "GOOGLE_API_KEY" not in os.environ:
        print(
            "[ERROR] GOOGLE_API_KEY가 설정되지 않았습니다.\n"
            "  .env 파일을 만들고 `GOOGLE_API_KEY=AIza...` 추가 후 다시 실행하세요.\n"
            "  키 발급: https://aistudio.google.com/apikey"
        )
        return 1
    return 0


def main() -> int:
    args = parse_args()

    # 어떤 모델 돌릴지 결정
    if args.model == "all":
        models_to_run = ["openai", "nb2", "nb_pro"]
    else:
        models_to_run = [args.model]

    # API 키 사전 체크 — 실행 중간에 죽는 것보다 앞단에서 막는 게 친절
    if (rc := check_api_keys(models_to_run)) != 0:
        return rc

    # config 로드
    config_path = PROJECT_ROOT / args.config
    if not config_path.exists():
        print(f"[ERROR] config 파일이 없습니다: {config_path}")
        return 1
    config = load_config(config_path)

    # case 필터링
    all_cases = config["cases"]
    if args.case:
        all_cases = [c for c in all_cases if c["id"] == args.case]
        if not all_cases:
            print(f"[ERROR] case id '{args.case}'가 config에 없습니다.")
            return 1

    update_manifest({"run_id": utc_now(), "started_utc": utc_now()})

    total_cost = 0.0
    all_completed: list[str] = []
    all_failures: list[dict] = []
    per_model_cost_agg: dict[str, float] = {}

    # OpenAI 실행
    if "openai" in models_to_run:
        openai_cases = [c for c in all_cases if "openai" in c["models"]]
        if openai_cases:
            from src.openai_runner import MODEL_DIR_NAME as OPENAI_DIR
            from src.openai_runner import run_cases as run_openai

            print(f"\n=== GPT Image 2 실행 ({len(openai_cases)}개 case) ===")
            completed, failures, cost = run_openai(openai_cases, config, force=args.force)
            all_completed.extend(completed)
            all_failures.extend(failures)
            total_cost += cost
            per_model_cost_agg[OPENAI_DIR] = per_model_cost_agg.get(OPENAI_DIR, 0.0) + cost

    # Gemini (nb2, nb_pro) 실행
    gemini_models = [m for m in models_to_run if m in ("nb2", "nb_pro")]
    if gemini_models:
        from src.gemini_runner import run_cases as run_gemini

        tasks: list[tuple[dict, str]] = []
        for case in all_cases:
            for mk in gemini_models:
                if mk in case["models"]:
                    tasks.append((case, mk))

        if tasks:
            print(f"\n=== Nano Banana 실행 ({len(tasks)}개 태스크) ===")
            completed, failures, pmc = run_gemini(tasks, config, force=args.force)
            all_completed.extend(completed)
            all_failures.extend(failures)
            for model_dir, cost in pmc.items():
                per_model_cost_agg[model_dir] = per_model_cost_agg.get(model_dir, 0.0) + cost
                total_cost += cost

    # manifest에 최종 상태 반영
    update_manifest(
        {
            "completed_utc": utc_now(),
            "cases_completed": [c.split(":")[0] for c in all_completed],
            "total_cost_usd": total_cost,
            "total_calls": len(all_completed) + len(all_failures),
            "per_model_cost": per_model_cost_agg,
            "failures": all_failures,
        }
    )

    print("\n=== 요약 ===")
    print(f"  성공/스킵: {len(all_completed)}")
    print(f"  실패: {len(all_failures)}")
    for model_dir, cost in per_model_cost_agg.items():
        print(f"  {model_dir}: ${cost:.4f}")
    print(f"  이번 실행 총 비용: ${total_cost:.4f}")
    print("  결과: outputs/ 폴더 및 outputs/_cost_log.csv 참고")

    if all_failures:
        print(f"\n  실패 목록: {all_failures}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
