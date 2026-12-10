# 7 정리

새 작업은 시작하지 않는다. 아래를 **하나씩** 묻고, 답 전에는 삭제·push·PR을 하지 않는다.

1. **남은 작업**: `fha.py status` 로 돌고 있는 것과 남은 단계를 보여 주고 어떻게 할지 묻는다(지금 멈추고 정리 / 끝까지 두고 기록만 / 나중에 이어서).
2. **FuryLab 보관**: 작업 폴더의 산출물(스크립트·측정·기록·문서, 큰 파일 제외)을 코드·설계·실험 기록 저장소에 모아 둘지 묻는다.
   사용자마다 자기 저장소가 있다(예: https://github.com/smallstep-zzz/FuryLab). 주소를 받아 `fha.py lab set --repo 소유자/이름 [--dir 로컬폴더]`.
   `fha.py lab export` → 올라갈 파일 목록을 보여 준다(가중치·컴파일 결과·`.fxbx`·2MB 초과는 자동 제외). "예"면 `fha.py approve lab` → `fha.py lab push`(브랜치+PR, 권한 없으면 포크 안내).
   예전 FHA처럼 **이 스킬 저장소로 합치지 않는다.** 저장소 README 표에 넣을 줄은 export가 출력한다.
3. **FuryNo5 반영**: `overrides/fix_*.py`, `FURYNO5_ISSUES.md`, FuryNo5 작업 브랜치 커밋을 문제·해결·반영할 곳으로 정리해 보여 준다.
   반영할 때는 몽키패치가 아니라 해당 함수 코드를 고치고 재현 테스트를 붙인다. 반영하지 않으면 두 파일을 FuryLab 보관에 포함해, 권한 있는 사람이 나중에 반영할 수 있게 남긴다(보관 전에는 지우지 않는다).
   `gh api repos/smallstep-zzz/FuryNo5 --jq .permissions.push` 가 true일 때만 반영할지 묻는다(아니면 정리만).
4. **서버 정리**: `python3 $FHA clean list` 표(크기·수정일·경로)에서 남길 것(게시본·재빌드에 필요한 것)을 구분해 보여 주고 지울지 묻는다.
   "예" → `fha.py approve cleanup` → `fha.py clean rm <경로...>` (이 작업의 캐시·작업 폴더 밑만, 사용 중이면 건너뜀). 디스크 전·후를 알려 준다.
5. `python3 $FHA end` (이후 stage를 부르지 않는다).
