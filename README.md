# GPT Image 2 vs Nano Banana 2/Pro

OpenAI의 **gpt-image-2**와 Google의 **Nano Banana 2 / Pro**(Gemini 3 Image 계열)를 같은 프롬프트로 실행하여 **품질·속도·비용**을 비교해 볼 수 있는 벤치마크 스크립트입니다.

저자가 유튜브 자동화 파이프라인을 개발하면서 "현재 작업에는 어떤 모델이 가장 적합한가?"를 판단하기 위해 내부적으로 사용하던 스크립트를 정리한 것입니다. 바이브 코딩 경험이 있으신 분이라면 5분 정도면 실행해 보실 수 있도록 단순하게 다듬었습니다.

---

## 왜 만들었나요?

- **세 모델의 강점이 서로 다릅니다.** gpt-image-2는 한글 타이포그래피와 지시문 반영이 뛰어나고, Nano Banana 2는 속도와 비용 면에서 유리하며, Nano Banana Pro는 멀티 레퍼런스 합성에서 강점을 보입니다.
- **공식 벤치마크로는 본인 케이스를 판단하기 어렵습니다.** 결국 본인이 자주 쓰는 프롬프트로 직접 돌려 보시는 것이 가장 확실합니다.
- 이 스크립트를 한 번 실행하시면 `outputs/` 폴더에 **PNG 이미지 + meta.json + 비용 CSV**가 정리되어 남으므로, 한눈에 비교하실 수 있습니다.

---

## 설치 (3분)

Python **3.10 이상**이 필요합니다.

```bash
# 1. 클론
git clone https://github.com/hotorch/gpt-image-vs-nano-banana.git
cd gpt-image-vs-nano-banana

# 2. 가상환경 생성 (선택이지만 권장드립니다)
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

# 3. 패키지 설치
pip install -r requirements.txt

# 4. 환경 변수 파일 복사
# Windows:   copy .env.example .env
# Mac/Linux: cp .env.example .env
```

---

## API 키 발급 (중요합니다)

이 스크립트는 **두 개의 API 키**를 사용합니다. 두 개 모두 없어도, 가지고 계신 한쪽 키로 해당 모델만 실행하실 수 있습니다.

### 1. OpenAI API 키 — `gpt-image-2` 호출용

1. https://platform.openai.com/api-keys 에 접속하여 로그인합니다.
2. **"Create new secret key"** 를 클릭하고 이름을 적당히 지정합니다 (예: `image-bench`).
3. 생성된 `sk-proj-...` 형식의 키를 복사합니다. (이 화면을 닫으면 다시 확인할 수 없으니, 꼭 메모해 두시기 바랍니다.)
4. `.env` 파일을 열어 `OPENAI_API_KEY=sk-proj-...` 에 붙여 넣습니다.

**결제 설정 안내**
- OpenAI는 **선불 크레딧** 방식입니다. https://platform.openai.com/settings/organization/billing 에서 최소 $5 이상 충전이 필요합니다.
- 처음 사용하시는 분이라면 **"Usage limits"** 에서 월 사용 한도($5~$10 수준)를 설정해 두시기를 강력히 권장드립니다. 스크립트 실수로 인한 비용 폭주를 방지할 수 있습니다.

### 2. Google AI Studio API 키 — `nano-banana-2` / `pro` 호출용

1. https://aistudio.google.com/apikey 에 접속하여 Google 계정으로 로그인합니다.
2. **"Create API key"** 를 클릭한 뒤, 사용하실 프로젝트를 선택합니다 (없으시면 새로 만드시면 됩니다).
3. 생성된 `AIza...` 형식의 키를 복사합니다.
4. `.env` 파일을 열어 `GOOGLE_API_KEY=AIza...` 에 붙여 넣습니다.

**결제 설정 안내**
- Google AI Studio는 **무료 티어**가 제공되므로, 초기에는 결제 설정 없이도 소량의 테스트를 해보실 수 있습니다. 다만 **Nano Banana Pro는 유료 티어에서만** 호출이 가능합니다.
- 유료 티어 활성화: https://aistudio.google.com/app/apikey 에서 "Set up Billing"을 통해 GCP 결제 계정을 연결하시면 됩니다.
- 한도 설정: GCP Console → "Billing" → "Budgets & alerts"에서 월 예산을 설정하시길 권장드립니다.

### `.env` 파일 최종 형태

```env
OPENAI_API_KEY=sk-proj-abc123...
GOOGLE_API_KEY=AIzaSyDef456...
```

> ⚠️ **`.env` 파일은 절대로 커밋하지 마시기 바랍니다.** `.gitignore`에 이미 등록되어 있지만, 실수로 공개 저장소에 올리시면 키가 유출되어 **예상치 못한 요금이 청구될 수 있습니다.** 커밋 전에 `git status`로 한 번 확인해 주세요.

---

## 실행

```bash
# 기본 — 모든 모델 × 모든 case 실행
python -m src.cli

# 특정 모델만 실행
python -m src.cli --model openai
python -m src.cli --model nb2
python -m src.cli --model nb_pro

# 특정 case만 실행 (해당 case에 포함된 모든 모델 대상)
python -m src.cli --case T-1

# 이미 생성된 결과를 덮어쓰기
python -m src.cli --force

# 커스텀 config 파일 사용
python -m src.cli --config my_config.json
```

실행하시면 아래와 같은 로그가 출력됩니다.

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
├── _cost_log.csv            ← 모든 호출이 한 줄씩 기록됩니다 (비용/토큰/지연 추적용)
├── _manifest.json           ← 누적 통계 (총 비용, 모델별 비용, 실패 목록)
├── T-1/
│   ├── gpt-image-2/
│   │   ├── output.png        ← 생성된 이미지
│   │   ├── meta.json         ← 프롬프트, 모델 ID, 토큰, 비용 breakdown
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

`_cost_log.csv`를 Excel이나 pandas로 여시면 모델별·case별 비용을 손쉽게 피벗하실 수 있습니다.

---

## 내 프롬프트로 실행하기

`config.example.json`을 복사하여 수정하시면 됩니다.

```bash
cp config.example.json config.json
```

그 다음 `cases` 배열에 원하는 항목을 추가하시면 됩니다.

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

그리고 `prompts/my_prompt.txt`에 프롬프트를 작성하신 뒤 실행하시면 됩니다.

```bash
python -m src.cli --config config.json --case my-test-1
```

---

## i2i (이미지 → 이미지) 사용법

`reference_images` 배열에 로컬 이미지 경로를 넣으시면, 스크립트가 자동으로 i2i 모드로 전환됩니다. 배열의 **길이**에 따라 동작이 달라지니 아래 세 가지 케이스를 참고해 주세요.

### 케이스 1 — t2i (텍스트만)

```json
"reference_images": []
```

빈 배열이면 순수 텍스트→이미지 생성입니다. 내부적으로는 아래 엔드포인트를 호출합니다.

- OpenAI: `client.images.generate(...)`
- Gemini: `client.models.generate_content(contents=[prompt])`

### 케이스 2 — 단일 레퍼런스 i2i (1장)

```json
"reference_images": ["examples/my_photo.jpg"]
```

한 장만 넣으시면 "해당 이미지를 기반으로 편집/변형"하는 방식이 됩니다. 주된 용도는 스타일 전이, 포즈/각도 변경, 색감 보정 등입니다.

- OpenAI: `client.images.edit(image=<단일 파일 핸들>, ...)` — SDK 스펙상 파일 핸들 1개를 직접 전달합니다.
- Gemini: `contents=[prompt, PIL.Image]` — 프롬프트 뒤에 PIL 이미지 하나를 추가합니다.

### 케이스 3 — 복수 레퍼런스 i2i (2장 이상, 멀티 레퍼런스)

```json
"reference_images": [
  "examples/subject.png",
  "examples/style_ref_1.jpg",
  "examples/style_ref_2.jpg"
]
```

여러 장을 넣으시면 멀티 레퍼런스 합성이 됩니다. 보통 "인물 사진 1장 + 스타일 샘플 여러 장" 같은 조합으로 활용하시게 됩니다.

- OpenAI: `client.images.edit(image=[핸들, 핸들, ...], ...)` — SDK가 파일 핸들 **리스트**를 받아 줍니다. 단일 이미지와 자료형이 달라지는 점에 유의해 주세요 (스크립트 내부에서 자동 분기 처리합니다).
- Gemini: `contents=[prompt, PIL.Image, PIL.Image, ...]` — `contents` 배열에 순서대로 여러 이미지를 추가합니다.

**경험적 제한 사항**

- **OpenAI `gpt-image-2`**: 최대 4장까지 안정적으로 동작합니다. 5장 이상을 1536x1024 사이즈와 함께 보내면 페이로드 크기 제한에 걸려 실패하는 경우가 관찰되었습니다.
- **Gemini Nano Banana 2 / Pro**: 더 많은 레퍼런스를 받지만, **Pro는 입력 이미지도 장당 $0.0011씩 과금**되므로 비용을 함께 고려해 주세요.
- **레퍼런스 순서는 결과에 영향을 줍니다.** 가장 중요한 주체(예: 인물 사진)를 배열의 **첫 번째**에 두시는 것을 권장드립니다.

---

## 비용 안내 (2026-04 기준)

기본 3 case × 2~3 모델을 실행하시면 대략 **$0.5~$1** 수준의 비용이 발생합니다.

| 모델 | 이미지 1장 대략 비용 | 특징 |
|---|---|---|
| gpt-image-2 | $0.10 ~ $0.15 | 텍스트·한글 반영 우수, 속도 느림 (20~40초) |
| nano-banana-2 | $0.05 ~ $0.10 | 빠른 속도 (5~10초), 저렴 |
| nano-banana-pro | $0.13 ~ $0.24 | 멀티 레퍼런스 합성 우수, 중간 속도 |

정확한 현재 요금은 공식 페이지에서 확인하실 수 있습니다.

- OpenAI: https://platform.openai.com/docs/pricing
- Google AI: https://ai.google.dev/pricing

> 요금이 변경되면 `config.example.json`의 `pricing` 블록만 수정하시면 정확한 비용이 계산되어 기록됩니다.

---

## 자주 받는 질문

**Q. 토큰 수가 이상하게 찍힙니다 (0으로 나옵니다).**
A. API가 간혹 usage 필드를 반환하지 않는 경우가 있습니다. 비용은 추정치로 기록되며, 실제 응답은 `raw_response.json`에서 확인하실 수 있습니다.

**Q. 한 case가 실패하면 전체가 중단되나요?**
A. 아니요, 개별 case의 실패는 별도로 처리되며 다음 case로 넘어갑니다. 실패 목록은 `_manifest.json`에 기록됩니다.

**Q. 같은 case를 다시 실행하면 어떻게 되나요?**
A. 이미 `output.png`가 존재하는 경우 기본 동작은 **스킵**입니다. 덮어쓰시려면 `--force` 옵션을 사용해 주세요.

**Q. GPU가 필요한가요?**
A. 아니요, 전부 API 호출 기반이므로 CPU만 있으면 충분합니다.

---

## 라이선스

MIT — 자유롭게 복사하여 사용하셔도 됩니다. 개선 사항이 있으시면 PR은 언제든 환영합니다.

---

## 만든 사람

`@hotorch` — 유튜브 자동화 파이프라인을 개발하는 과정에서 이미지 모델 선정을 위해 만든 벤치마크입니다. 개선 아이디어나 버그 제보는 Issues 탭에 남겨 주시면 감사하겠습니다.
