# Furiosa-Hug-Anything2 (FHA2)

허깅페이스·GitHub·ONNX 모델을 Furiosa RNGD NPU용 `.fxbx`로 포팅하는 **Claude Code 스킬 + 안전 훅**입니다.
기존 Furiosa-Hug-Anything(FHA)을 고치지 않고 새로 만들었고, 목표는 두 가지입니다: **토큰을 덜 쓰기**, **포팅 중 착오·불편 줄이기**.

```
환경 → 0 모델 선정 → 1 양자화(FuryFast) → 2 컴파일(FuryNo5) → 3 검증 → 4 패키징 → [게시 여부 질문]
     → 5 HF 업로드 → 6 내 FuryAwesome + 웹 → 7 정리(FuryLab 보관 질문·서버 청소)
```

| 역할 | 누가 | 이 저장소가 하는 일 |
|---|---|---|
| 규칙·컴파일·패키징 | FuryNo5 | 호출 순서와 실패 시 분할 규칙만 안내 |
| 양자화 결정·성능 보기 | FuryFast | 쓰는 법과 선택 기록 |
| 공유 서버 줄서기 | FuryFriends | `fha.py run` 이 규칙을 자동 적용 |
| 나머지(검사·실행·기록·카탈로그·웹) | **FHA2** | 코드가 처리 → 토큰 절약 |

## 어떻게 토큰을 아끼나
- `skills/fha/SKILL.md`(44줄)만 먼저 읽고, 단계마다 `steps/` 파일 **하나**(1.3~2.7KB)만 읽습니다. 옛 FHA는 한 건에 약 190KB를 읽었습니다.
- 결정적인 일은 `scripts/fha.py`가 합니다(서버 점검, 모델 정보 조회, 분리 실행, 상태, 카탈로그 검증). 훅은 모델을 부르지 않습니다.
- 포팅 중이 아니면 훅은 아무것도 주입하지 않습니다. 포팅 중에는 한 줄(약 60토큰)만 알립니다.

## 착오를 막는 장치 (훅)
포팅 중에만 켜집니다(비밀값 차단은 항상).
- HF 업로드·GitHub 생성/푸시·서버 삭제 → 사용자 "예"를 `fha.py approve` 로 기록하기 전에는 차단
- 공유 서버에서 무거운 컴파일을 `fury run` 없이 시도 → 차단하고 `fha.py run` 안내
- `fury run -x`(NPU 독점) → 합의 기록 없으면 차단
- 토큰(`hf_…`, `ghp_…`, `--token`)이 명령에 들어가면 차단

## 설치

```bash
claude plugin marketplace add smallstep-zzz/Furiosa-Hug-Anything2
```

```bash
claude plugin install fha2@fha2-local
```

새 채팅을 열면 스킬 `fha2:fha` 와 훅이 켜집니다. 비공개 저장소라 이 PC의 git 로그인이 필요합니다.

통 컴파일 번들 검증(`coarse_verify`)은 FuryNo5에 아직 합쳐지지 않았고, 통 컴파일 `.fxbx` 패키징 도구는 아직 없습니다. 게시하는 `.fxbx`는 가중치를 담지 않고 HF 원본을 참조해야 합니다.

### 설치 없이 시험

```bash
# 플러그인(스킬+훅) — 시험: 
claude --plugin-dir /경로/Furiosa-Hug-Anything2
```

플러그인 없이 쓰려면 스킬만 링크하고(폴더가 독립적이라 링크 한 줄이면 됩니다),

```bash
ln -s /경로/Furiosa-Hug-Anything2/skills/fha ~/.claude/skills/fha
```

훅은 `~/.claude/settings.json` 의 `hooks` 에 `hooks/hooks.json` 의 내용을 넣되 `${CLAUDE_PLUGIN_ROOT}` 를 이 저장소의 절대경로로 바꿉니다.
필요한 것: 이 PC의 `python3`(3.8+), `ssh`(원격 NPU 서버일 때), `gh`·`rsync`(게시·FuryLab 보관 때). 서버에는 Furiosa SDK, `hf`, FuryNo5, (선택) FuryFast·FuryFriends.

## 사용
Claude Code에서 `/fha` 를 부르거나 "이 모델을 퓨리오사에 포팅해줘: org/name" 이라고 말하면 환경 질문부터 하나씩 진행합니다.
상태는 `~/.fha2/state.json`(변경: `FHA2_HOME`)에 있고, 기존 상태줄(`~/.fha/fha_band.py`)이 읽는 `~/.fha/band.json` 도 같이 갱신합니다.

## 내 FuryAwesome (사람마다 자기 것)
`fha.py awesome init --repo 내이름/FuryAwesome` 이 틀을 만들어 줍니다: 모델 목록(`model-catalog/`), README 표, 웹(`site/`, GitHub Pages), 검증 CI.
웹과 README의 모델 카드마다 **받기 → sha256 확인 → 설치 → 실행 → 서빙** 명령이 복사 버튼과 함께 나옵니다. 모델 파일은 GitHub에 올리지 않고 HF 링크만 둡니다.
틀: `skills/fha/template/furyawesome/` (항목 형식은 기존 FuryAwesome과 같은 `schema_version=1`).

## 산출물 보관
포팅 과정의 스크립트·측정·기록은 이 저장소에 합치지 않고, 사용자가 정한 **자기 FuryLab 저장소**로 보냅니다(`fha.py lab export/push`, 가중치·컴파일 결과·`.fxbx`·2MB 초과는 자동 제외, 푸시는 승인 후 브랜치+PR).

## 테스트
```bash
python3 -m unittest discover -s tests -v   # NPU·네트워크·ssh 없이(host=local 로 흉내)
```
무엇을 검증했고 무엇을 못 했는지는 [docs/DESIGN.md](docs/DESIGN.md).
