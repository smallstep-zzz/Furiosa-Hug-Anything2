# 1 양자화 — FuryFast로 어떻게 포팅할지 결정

**포팅 전에 FuryFast를 거치는 것이 기본 경로다.** 권하고 넘어가지 않는다. 사용자가 "바로 시작"을 직접 고른 경우에만 건너뛴다.

사용자에게 묻는다(AskUserQuestion, 첫 번째 선택지가 추천):
**FuryFast에서 고르기 (추천)**(양자화 표·메모리 예측을 보고 고른다) / **바로 시작 (건너뛰기)**(양자화·구조 변경 없음, 그대로 FuryNo5로).

- **큰 레이어 쪼개기**도 같은 화면에서 정한다. 양자화만 고르고 끝내지 않는다. FuryFast 패널의 쪼개기 항목이 비어 있으면 아래를 먼저 한다.
  a. 블록 호출 기록: `furyfast_core.split.record_layers(model, *inputs)`(meta 텐서로 충분) → 결과 `calls`.
  b. 올리기: `POST <url>/api/split`, 본문 `{"calls": calls, "budget_mib": <예산>, "name": "<모델>"}`. 예산은 한 조각이 쓸 크기 상한이며 제안 기본값은 1024 MiB.
  c. 패널에서 레이어별 +/- 로 청크 수를 정한다(`POST <url>/api/split/rule`, 본문 `{"op", "shapes": [좌, 우], "chunks": n}`). 사용자가 확정할 때까지 멈춘다.
  d. 확정 계획은 `GET <url>/api/split/plan`(`furyfast.split-plan.v1`)으로 받아 작업 폴더의 `split_plan.json`에 저장한다. 단계 2의 `build_whole(..., split_plan=...)`에 그대로 넘긴다.
  e. 쪼개기 계획은 손으로 만들지 않는다. FuryFast 패널을 거친 계획만 쓴다.
- 바로 시작(사용자가 직접 고른 경우만) → `choice.json` 에 `{"quant":"none","skipped_by_user":true}` 을 작업 폴더에 남기고 단계 2.
- FuryFast에서 고르기: 입력 방식을 먼저 묻는다(AskUserQuestion): **채팅** / **미리보기 패널**(OpenUI 화면).
- FuryFast · 패널:
  - FuryFast 서버 띄우기와 터널은 아래 채팅 절차 1·2번과 같다. 그 주소를 `--furyfast` 로 넘겨 패널 서버를 분리 실행한다:
    `python3 ${CLAUDE_SKILL_DIR}/scripts/panel.py serve --port 18950 --furyfast <주소>` (Bash `run_in_background`).
  - 패널은 양자화 표가 있어야 열린다. 채팅 절차 3번(표 적재·메모리 상한)을 먼저 한다.
  - 데스크톱 앱이면 `mcp__Claude_Browser__preview_start` 에 `{"url": "http://127.0.0.1:18950/?kind=quant"}`.
  - 사용자가 "선택 저장"을 누르고 "저장했어"라고 하면 서버 작업 폴더의 `choice.json` 을 읽어 단계 2에 반영한다
    (읽기: 같은 ssh/로컬 방식으로 `cat <작업 폴더>/<이름>/choice.json`). 파일이 없으면 저장이 안 된 것이므로 알리고 멈춘다.
    저장 내용: `{"quant": "furyfast", "settings": {...}, "exec": {...}, "at": "..."}`.
- FuryFast · 채팅:
  1. 서버에 FuryFast가 없으면 묻지 말고 바로 설치: `pip install "furyfast-core[mcp] @ git+https://github.com/smallstep-zzz/furyfast.git"` (SDK·torch는 건드리지 않는다). 설치가 실패하면 오류를 알리고 멈춘다.
  2. `python3 $FHA run --plain --detach furyfast -- "furyfast serve --port 0"` (계속 떠 있는 서버이므로 분리 실행)으로 띄우고
     run.log 첫 줄의 `{"url": ...}` 를 읽는다. **화면은 사용자에게 명령을 시키지 말고 직접 띄운다:**
     - 원격이면 터널을 Bash `run_in_background`로 연다: `ssh -N -o ExitOnForwardFailure=yes -L <포트>:127.0.0.1:<포트> <host>`
       (이 PC에서 포트가 이미 쓰이면 앞쪽 <포트>만 다른 번호로).
     - 데스크톱 앱이면 `mcp__Claude_Browser__preview_start`에 `{"url": "http://127.0.0.1:<포트>"}` 를 넘겨 오른쪽 브라우저에 연다.
       그 도구가 없으면 `open <url>`(macOS)·`xdg-open <url>`(Linux). 밴드 stage 도구가 있으면 같은 url도 넘긴다.
     - 터널이나 브라우저를 열지 못했을 때만 위 ssh 명령과 주소를 안내한다.
  3. 이 모델의 양자화 표를 적재하고 가용 메모리를 메모리 상한으로 맞춘다:
     `curl -sf -H 'X-FuryFast: 1' -d '{"avail_gib": <상한>}' <url>/api/quant/settings`
  4. 사용자가 화면에서 고르고 "선택 완료"를 알려 줄 때까지 포팅하지 않는다.
  5. 선택은 `GET <url>/api/quant`, `/api/ports` 로 읽어 `choice.json` 에 저장하고 그대로 단계 2에 반영한다. 비어 있으면 사용자에게 알리고 멈춘다.
- FuryFast의 하드웨어 수치·오차 모델은 임시 값이다(실측 아님). 선택 근거로 쓸 때 사용자에게 그 한계를 말한다.
- 끝나면 `fha.py stage "선택 완료" --step 양자화`.
