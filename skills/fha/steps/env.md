# 환경 — 서버·폴더 설정 (처음 한 번)

`python3 $FHA setup` 이 현재값을 보여 준다. host·tmp·work 가 이미 있으면 이 단계는 건너뛴다(바꿀 때만 다시).
하나씩 묻고, 답을 받을 때마다 `setup` 으로 저장한다.

**입력 방식(먼저 한 번 묻는다, AskUserQuestion):** "채팅으로 하나씩" 또는 "미리보기 패널(OpenUI 화면)".
- 채팅: 아래 1~6번을 하나씩 묻고 답마다 `setup` 으로 저장한다.
- 패널: 아래 "패널 절차"만 한다. 패널이 없는 환경이면 채팅으로 바꾼다.

**패널 절차:** `${CLAUDE_SKILL_DIR}/scripts/panel.py` 를 분리 실행하고 화면을 연다.
1. Bash `run_in_background`: `python3 ${CLAUDE_SKILL_DIR}/scripts/panel.py serve --port 18950`(계속 떠 있는 서버)
2. 데스크톱 앱이면 `mcp__Claude_Browser__preview_start` 에 `{"url": "http://127.0.0.1:18950/?kind=setup"}`. 없으면 그 주소를 알려 준다.
3. 화면에서 host·메모리·캐시·작업 폴더·FuryFriends를 채우고 "저장"을 누르면 `fha.py setup` 과 같은 규칙으로 저장된다.
   사용자가 "저장했어"라고 하면 `python3 $FHA setup` 으로 값을 확인하고 `python3 $FHA env` 로 접속을 점검한다(접속 실패는 채팅으로 함께 푼다).
4. 메모리·캐시·작업 폴더 제안(모르면 80, /root/.cache/FHA, /root/FHA)은 채팅 제안과 같다. 패널에서도 이 값을 기본값으로 둔다.

1. **NPU 서버 접속 방식.** 이 PC에 NPU가 있으면 `--host local`. 원격이면 사용자가 말로 설명해도 된다
   (예: "VPN 켜고 10.0.0.5에 root로"). 들은 대로 ssh 해 보고 안 되면 원인을 함께 푼다.
   `~/.ssh/config` 별칭이 필요하면 만들기 전에 사용자에게 먼저 묻는다. 되면 `setup --host <별칭>` → `python3 $FHA env`.
   env 결과: NPU 목록, fury/furyfast/hf/git 유무, 메모리, 디스크.
   env에서 `없음`으로 나온 FuryFast·fury는 사용자에게 묻지 말고 바로 설치한다(단계 1·[friends](friends.md)). env가 보고하지 않는 FuryNo5·fxbx는 단계 2·4에서 확인해 같은 방식으로 설치한다.
2. **무거운 작업 메모리 상한(GiB)** — 컴파일·양자화 공통. env의 메모리를 보고 제안값과 함께 묻는다. 모르면 80. `setup --mem N`
3. **캐시 폴더**(모델·대용량 파일): AskUserQuestion "캐시파일을 어디에 저장할까요?" 선택지는 env의 디스크 여유가 넉넉한 곳
   (예: `/root/.cache/FHA`)과 직접 입력. `setup --tmp /abs`
4. **작업 폴더**(스크립트·기록·산출물): 선택지 `/root/FHA` 와 직접 입력. `setup --work /abs`
   → 둘 다 그 밑에 모델 이름 폴더가 생긴다고 알려 준다.
5. **공유 서버인지**: 여러 명이 같이 쓰면 `setup --friends on`, 그리고 [friends](friends.md)를 읽는다.
   내 NPU 번호는 env가 제안한다(`--npu npu1`). 혼자 쓰면 `--friends off`(그래도 컴파일은 한 번에 하나씩 자동 직렬화).
6. HF 네임스페이스(업로드할 계정)는 업로드 단계에서 묻는다.

끝나면 `python3 $FHA setup` 값을 한 줄로 확인시키고 단계 0으로.

**함정(시험 포팅에서 확인):** 디스크가 가득 찬 마운트(예: `/root` 100%)는 피한다. env의 디스크 표에서 여유가 큰 마운트를 고른다. 서버에 `rsync`가 없을 수 있다(FHA2는 scp·tar만 쓴다).

**계정:** FuryAwesome·FuryLab 주소를 정한 뒤와 업로드·게시 직전에 `python3 $FHA accounts` 로 gh·HF 로그인과 저장소 소유자가 같은지 본다. 다르면 `awesome create/push`는 막히고 `hf-upload --via-pc`도 거부된다(시험에서 gh 로그인과 요청한 저장소 소유자가 달라 막혔다). 미리 알려 사용자가 계정이나 주소를 고르게 한다.
