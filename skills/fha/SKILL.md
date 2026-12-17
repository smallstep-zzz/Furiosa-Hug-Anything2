---
name: fha
description: 허깅페이스·GitHub·ONNX 모델을 Furiosa RNGD NPU용 .fxbx로 포팅하고(FuryFast 결정 → FuryNo5 컴파일 → 검증), HF 업로드·사용자 자신의 FuryAwesome/웹 게시·FuryLab 정리까지 안내한다. 포팅·NPU 컴파일·fxbx 게시 요청에 사용.
---

# FHA2 — 모델 → Furiosa NPU 포팅

토큰을 아끼는 규칙: **지금 단계의 `steps/` 파일 하나만 읽는다.** 결정적인 일(검사·실행·기록·카탈로그)은
`FHA=${CLAUDE_SKILL_DIR}/scripts/fha.py` 가 한다(`python3 $FHA <명령> -h`). 질문은 한 번에 하나, 선택지가 분명하면 AskUserQuestion.
진행 중 작업이 있으면 훅이 한 줄로 알려 준다. 처음이면 아래 표 맨 위부터.

| 단계 | 읽을 파일 | 하는 일 | 끝나는 표시 |
|---|---|---|---|
| 환경 | [env](steps/env.md) | 서버 접속 방식·NPU·메모리 상한·캐시/작업 폴더·FuryFriends 사용 여부 | `fha.py env` 통과 (`fha.py accounts`로 계정 일치) |
| 0 모델 선정 | [0-model](steps/0-model.md) | 주소 받기·정보 확인·포팅 조건·내려받기 | `fha.py model` + download |
| 1 양자화 | [1-quant](steps/1-quant.md) | FuryFast 거치기(기본 경로). 건너뛰기는 사용자가 직접 고를 때만 | 선택 기록 (`choice.json`) |
| 2 컴파일 | [2-compile](steps/2-compile.md) | FuryNo5 전체 그래프 컴파일, 실패 영역만 2분할 | `OUT/build/result.json` |
| 3 검증 | [3-verify](steps/3-verify.md) | NPU trace·수치·폴백 차단·반복 호출 | 게이트 전부 통과 |
| 4 패키징 | [4-package](steps/4-package.md) | `.fxbx` 생성, 새 프로세스 적재, **게시 여부 질문** | 게시 결정 |
| 5 업로드 | [5-upload](steps/5-upload.md) | HF에 `.fxbx` 업로드 | `fha.py hf-upload` 결과 |
| 6 게시 | [6-publish](steps/6-publish.md) | 내 FuryAwesome 만들기·등록, 웹(GitHub Pages) | 웹 카드 확인 |
| 7 정리 | [7-wrapup](steps/7-wrapup.md) | FuryLab 보관 질문, FuryNo5 문제 정리, 서버 청소 | `fha.py end` |

입력 방식은 채팅 또는 미리보기 패널(OpenUI 화면) 중 고른다. 패널 서버는 `scripts/panel.py serve` 이고 환경·양자화 단계 파일에 절차가 있다.
공유 NPU 서버면 [friends](steps/friends.md)를 한 번 읽는다(무거운 작업은 줄서기, NPU 측정은 지정 장치 독점).
단계가 바뀔 때마다 `python3 $FHA stage "짧은 한 줄" --step <단계이름>` (단계 이름: 모델 선정·양자화·컴파일·검증·패키징·업로드·게시·정리).
다른 SKILL(예: 전문 최적화)이 필요해 보여도 이 흐름을 먼저 끝낸다.

## 불변 게이트 (어기면 그 자리에서 멈추고 사용자에게 알린다)

1. 공식 NPU trace + 원본 대비 수치 비교 없이 "NPU에서 동작한다"고 말하지 않는다. 컴파일 성공·`furiosa-smi`·장치 배치만으로는 증거가 아니다.
2. CPU 폴백을 끈 상태로만 합격 판정. 허용 오차·dtype을 느슨하게 바꿔 통과시키지 않는다.
3. 연산별(per-op) 컴파일 금지. 전체 그래프 → 거절된 영역만 의미 경계에서 2분할 → 반복. 메모리 실패는 RAM·시간을 늘리기 전에 분할.
4. HF 업로드·GitHub 생성/푸시·서버 삭제는 사용자 "예"를 받은 뒤 `fha.py approve <hf|awesome|lab|cleanup>`. 훅이 승인 없는 시도를 막는다.
5. 토큰·비밀번호는 채팅과 명령에 넣지 않는다. 로그인은 사용자가 직접(`hf auth login`, `gh auth login`).
6. NPU 독점(`fury run -x`)은 사용자가 정한 자기 장치 또는 합의된 경우만. 남의 작업을 멈추지 않는다.
7. 같은 문제는 3회 시도 후 사용자에게 한 번에 정리해 묻는다. FuryNo5 함수 오류는 런타임 교체(steps/2)로 고치고 `FURYNO5_ISSUES.md`에 쌓는다.
8. 포팅은 한 번에 하나. 긴 작업은 `--detach` 직후 `python3 $FHA wait <이름>`을 Bash `run_in_background`로 건다. 끝나거나 실패하면 알림이 오니 직접 반복 조회하지 않고, 알림을 받으면 결과 파일을 확인해 사용자에게 알린다.
9. 모델 가중치·컴파일 결과·`.fxbx`를 GitHub(FuryLab·FuryAwesome)에 올리지 않는다. 패키지는 HF에만.
10. 모르는 것은 "미확인"으로 남긴다. 추측으로 문서·카탈로그를 채우지 않는다.
11. 포팅 전에 FuryFast(단계 1)를 거친다. 권하고 넘어가지 않는다. 건너뛰는 것은 사용자가 "바로 시작"을 직접 고른 경우뿐이다. `choice.json`이 없으면 단계 2(컴파일)를 시작하지 않는다.
12. FuryFast·FuryNo5·fxbx가 서버에 없으면 사용자에게 묻지 않고 바로 설치한다(각 단계 파일의 절차). 설치 실패만 원인과 함께 알린다.

## 실패했을 때

사용자에게는 "문제를 해결하겠습니다"만 말하고 바로 푼다. 원인·우회·FuryNo5 반영 후보를 작업 폴더 `FURYNO5_ISSUES.md`에 적는다.
스크립트 자체의 버그는 오류 문장이 알려 준다(`FHA2 오류: ...` = 사용 순서·입력 문제, 그대로 따르면 된다).

**게시 대상은 통 컴파일 산출물뿐이다.** 개별 커널 컴파일은 원인 확인·수정 점검용이며 코드가 게시를 거부한다. 거부되면 우회하지 말고 사용자에게 알리고 멈춘다.
**`.fxbx`는 가볍게:** 가중치를 담지 않고 HF 원본을 참조한다. 코드가 가중치를 담았거나 원본 참조가 없는 패키지의 게시를 거부한다.
