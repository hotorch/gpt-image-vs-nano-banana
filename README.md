# GPT Image 2 vs Nano Banana 2/Pro

OpenAI의 **gpt-image-2**와 Google의 **Nano Banana 2 / Pro**(=Gemini 3 Image 계열)를 같은 프롬프트로 돌려서 **품질·속도·비용**을 직접 비교하는 벤치마크 스크립트입니다.

실제로 유튜브 자동화 파이프라인 만들면서 "내 케이스에는 어떤 모델이 제일 나은가?" 고르려고 썼던 내부 스크립트를 정리한 거예요. 바이브 코딩 할 줄 아는 분이면 5분 안에 돌려볼 수 있게 정리했습니다.

---

## 이게 왜 필요한가

- **세 모델의 강점이 다름** — gpt-image-2는 한글 타이포/지시 반영이 강하고, Nano Banana는 속도/비용이 압도적, Pro는 멀티 레퍼런스 합성에서 유리해요.
- **공식 벤치마크는 내 케이스가 아님** — 결국 본인 프롬프트로 직접 돌려봐야 판단됨.
- 이 스크립트 한 번 돌리면 `outputs/` 폴더에 **PNG + meta.json + 비용 CSV**가 남아서 한눈에 비교 가능.

---

## 설치 (3분)

Python **3.10+** 필요.

```bash
# 1. 클론
git clone https://github.com/hotorch/gpt-image-vs-nano-banana.git
cd gpt-image-vs-nano-banana

# 2. 가상환경 (선택이지만 권장)
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS/Linux
source .venv/bin/activate

# 3. 패키지 설치
pip install -r requirements.txt

# 4. 환경 변수 파일 복사
# Windows:  copy .env.example .env
# Mac/Linux: cp .env.example .env
```

---

## API 키 발급 (중요!)

이 스크립트는 **2개의 API 키**가 필요합니다. 두 개 다 없어도 둘 중 하나만 있으면 해당 모델만 돌릴 수 있어요.

### 1. OpenAI API 키 — `gpt-image-2`용

1. https://platform.openai.com/api-keys 접속 → 로그인
2. **"Create new secret key"** 클릭 → 이름 적당히 (`image-bench` 등)
3. 생성된 `sk-proj-...` 키를 복사 (**이 화면 닫으면 다시 못 봄, 꼭 메모**)
4. `.env` 파일 열어서 `OPENAI_API_KEY=sk-proj-...` 에 붙여넣기

**결제 설정 필요**
- OpenAI는 **선불 크레딧** 방식이에요. https://platform.openai.com/settings/organization/billing 에서 최소 $5 충전.
- 처음이면 **"Usage limits"**에서 월 사용 한도($5~$10) 걸어두는 걸 강력 추천. 스크립트 실수로 비용 폭주 방지.

### 2. Google AI Studio API 키 — `nano-banana-2` / `pro`용

1. https://aistudio.google.com/apikey 접속 → 구글 계정 로그인
2. **"Create API key"** 클릭 → 프로젝트 선택 (없으면 새로 만들기)
3. 생성된 `AIza...` 키 복사
4. `.env` 파일 열어서 `GOOGLE_API_KEY=AIza...` 에 붙여넣기

**결제 설정**
- Google AI Studio는 **무료 티어**가 있어서 처음엔 결제 없이도 소량 테스트 가능. 단, **Nano Banana Pro는 유료 티어에서만** 호출돼요.
- 유료 활성화: https://aistudio.google.com/app/apikey → "Set up Billing" → GCP 결제 계정 연결.
- 한도 설정: GCP Console → "Billing" → "Budgets & alerts"에서 월 예산 설정 권장.

### `.env` 파일 최종 형태

```env
OPENAI_API_KEY=sk-proj-abc123...
GOOGLE_API_KEY=AIzaSyDef456...
```

> ⚠️ **`.env`는 절대 커밋하지 마세요.** `.gitignore`에 이미 등록돼 있지만, 실수로 공개 레포에 올리면 **키가 털려서 요금 폭탄** 맞을 수 있어요. `git status`로 한 번 확인.

---

## 실행

```bash
# 기본 — 모든 모델 × 모든 case 실행
python -m src.cli

# 특정 모델만
python -m src.cli --model openai
python -m src.cli --model nb2
python -m src.cli --model nb_pro

# 특정 case만 (모든 모델에 대해)
python -m src.cli --case T-1

# 이미 생성된 결과 덮어쓰기
python -m src.cli --force

# 커스텀 config
python -m src.cli --config my_config.json
```

실행하면 이런 로그가 찍혀요:

```
=== GPT Image 2 실행 (3개 case) ===
  [RUN] T-1 (한글 타이포그래피) | t2i | size=1024x1536
    [OK] output.png 저장 | tokens in/out=45/4160 | cost=$0.1250 | 32.4s
  [RUN] T-2 (시네마틱 디테일) | t2i | size=1536x1024
    [OK] output.png 저장 | tokens in/out=52/4200 | cost=$0.1262 | 28.1s
  ...

=== 요약 ===
  성공/스킵: 8
  실패: 0
  gpt-image-2: $0.3752
  nano-banana-2: $0.2010
  nano-banana-pro: $0.1340
  이번 실행 총 비용: $0.7102
  결과: outputs/ 폴더 및 outputs/_cost_log.csv 참고
```

---

## 결과 폴더 구조

```
outputs/
├── _cost_log.csv            ← 모든 호출 1줄씩 (비용/토큰/지연 추적용)
├── _manifest.json           ← 누적 통계 (총 비용, 모델별 비용, 실패 목록)
├── T-1/
│   ├── gpt-image-2/
│   │   ├── output.png       ← 생성된 이미지
│   │   ├── meta.json        ← 프롬프트, 모델 ID, 토큰, 비용 breakdown
│   │   └── raw_response.json ← API 원본 응답 (디버깅용)
│   ├── nano-banana-2/
│   │   └── ...
│   └── nano-banana-pro/
│       └── ...
├── T-2/
│   └── ...
└── T-3/
    └── ...
```

`_cost_log.csv`를 Excel이나 pandas로 열면 모델별/case별 비용을 쉽게 피벗할 수 있어요.

---

## 내 프롬프트로 돌려보기

`config.example.json`을 복사해서 수정하면 됩니다.

```bash
cp config.example.json config.json
```

그 다음 `cases` 배열에 원하는 항목 추가:

```json
{
  "id": "my-test-1",
  "name": "내 프롬프트 테스트",
  "prompt_file": "prompts/my_prompt.txt",
  "reference_images": [],
  "openai": { "size": "1024x1024" },
  "gemini": { "aspect_ratio": "1:1", "image_size": "1K" },
  "models": ["openai", "nb2"]
}
```

그리고 `prompts/my_prompt.txt`에 프롬프트 작성 → 실행:

```bash
python -m src.cli --config config.json --case my-test-1
```

### i2i (이미지 → 이미지) 테스트

`reference_images` 배열에 로컬 이미지 경로를 넣으면 자동으로 i2i 모드로 전환돼요.

```json
"reference_images": ["examples/my_photo.jpg"]
```

- OpenAI는 최대 **4장**까지 (5장 이상이면 1536x1024에서 터집니다 — 경험적으로)
- Gemini는 더 많이 받지만 비용이 장당 늘어나요 (특히 Pro)

---

## 비용 감각 (2026-04 기준)

기본 3 case × 2~3 모델 돌리면 **$0.5~$1** 내외.

| 모델 | 이미지 1장 대략 비용 | 특징 |
|---|---|---|
| gpt-image-2 | $0.10 ~ $0.15 | 텍스트·한글 강함, 느림 (20~40s) |
| nano-banana-2 | $0.05 ~ $0.10 | 빠름 (5~10s), 저렴 |
| nano-banana-pro | $0.13 ~ $0.24 | 멀티 레퍼런스 합성 강함, 중간 속도 |

정확한 현재 요금은 공식 페이지에서 확인:
- OpenAI: https://platform.openai.com/docs/pricing
- Google AI: https://ai.google.dev/pricing

> 요금 바뀌면 `config.example.json`의 `pricing` 블록만 수정하면 정확한 비용이 찍혀요.

---

## 자주 묻는 것

**Q. 왜 토큰 수가 이상하게 찍혀요? (0으로 나옴)**
A. API가 가끔 usage를 안 돌려줘요. 비용은 추정치로 찍히고, raw_response.json 보면 실제 응답 확인 가능.

**Q. 한 case가 실패하면 전체가 중단되나요?**
A. 아뇨, 개별 case 실패는 잡고 다음 case로 넘어갑니다. 실패 목록은 `_manifest.json`에 기록돼요.

**Q. 같은 case를 다시 돌리면?**
A. 기본값은 **스킵** (이미 `output.png`가 있으면). 덮어쓰려면 `--force`.

**Q. GPU 필요한가요?**
A. 아뇨, 전부 API 호출이라 CPU만 있으면 됩니다.

---

## 라이선스

MIT — 복붙해서 쓰세요. 개선한 거 있으면 PR 환영.

---

## 만든 사람

`@hotorch` — 유튜브 자동화 파이프라인 만들다가 이미지 모델 고르려고 쓴 벤치입니다. 개선 아이디어/버그 제보는 Issues 탭으로.
