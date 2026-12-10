# 2 컴파일 — FuryNo5

한 가지 경로: **전체 그래프를 먼저 컴파일**하고, 거절되면 **실패한 영역만** 의미 경계(모듈 경계)에서 둘로 나눈다. 성공한 자식은 보존하고 실패한 것만 반복(1→2→3…).
연산 하나씩 컴파일하지 않는다. 경계가 없으면 `semantic_boundary_repair_required` 로 멈추고, 그 규칙/레이아웃을 FuryNo5에서 고친다.

1. 서버의 FuryNo5 위치: `python3 $FHA run --plain -- "python -c 'import tplmachine;print(tplmachine.__file__)'"`.
   없으면 사용자에게 FuryNo5 체크아웃 위치를 묻는다(https://github.com/smallstep-zzz/FuryNo5). SDK·드라이버 업그레이드나 재부팅 금지.
2. 모델을 로드해 대표 입력 2세트(`a`, `b`)를 만들고(단계 0에서 정한 입력 조건, 1에서 정한 양자화 반영) 호출:
   `tplmachine.coarse_export.build_whole(model, {"a": inputs_a, "b": inputs_b}, OUT)` — 스크립트는 작업 폴더에 둔다.
3. 무거운 작업이므로 `python3 $FHA run --detach compile -- python build.py` (FuryFriends면 줄서기, 아니면 직렬화). 바로 이어서 `python3 $FHA wait compile`을 백그라운드로 건다(SKILL 규칙 8). `build.py`는 서버 기본 python3가 아니라 torch·numpy·tplmachine이 import되는 파이썬으로 실행한다. FuryNo5를 설치하지 않고 폴더로 쓰면 `PYTHONPATH=<그 폴더 절대경로>`를 붙인다(`sys.path`만 고치면 자식 프로세스가 `tplmachine`을 못 찾는다).
   돌려놓고 사용자에게 돌려준다. 기다리거나 반복 조회하지 않는다.
4. 끝나면(사용자가 묻거나 돌아왔을 때) `fha.py status` 한 번 → `OUT/build/result.json`, `history.json`(분할 트리)만 읽는다.
5. 실패 대응(읽을 순서대로):
   - 메모리 가드·호스트 OOM·`memory explosion`·시간 초과 → 실패 영역을 반으로 분할해 재시도(RAM 상향은 그다음). SDK `UnsupportedOpError`+`memory explosion`은
     컴파일러 계획 거절이지 연산 미지원의 증거가 아니다.
   - 규칙 부족 → FuryNo5 작업 브랜치에 공통 규칙으로 추가(옵션·명령으로, 기본 동작 유지, 테스트 포함). 모델 이름별 예외 금지: 같은 구조의 다른 모델도 통과해야 한다.
     모델 코드를 고쳐 피하지 않으며, 이 스킬에는 특정 모델의 우회법을 적지 않는다.
   - 가이드: FuryNo5 체크아웃의 `docs/REPAIR_GUIDE.md`, `python -m tplmachine.repair route compile --kind <family>`.
   - 문제마다 **최대 3회**. 매 시도의 이유·변경·검증·남은 실패를 `FURYNO5_ISSUES.md` 에 한 줄씩. 초과하면 관련 문제를 묶어 사용자에게 한 번에 묻는다.
6. 컴파일 번들은 "컴파일됨"일 뿐이다. NPU 수치·trace는 단계 3. `fha.py stage "컴파일 N/M 영역" --step 컴파일`.

## 실행할 때
- `build_whole`은 torch 모델만 받는다. ONNX는 torch 모델로 옮기고, 컴파일 전에 CPU 출력을 onnxruntime과 비교한다.
- 서버 파이썬은 SDK가 든 환경을 쓴다(`python3` 기본에는 SDK·torch가 없을 수 있다). 서버의 기존 체크아웃은 건드리지 않고, 비공개 저장소면 이 PC에서 `git archive`로 묶어 작업 폴더에 scp한다(고정 커밋 기록).
- `build_whole(model, {"a":(x,), "b":(y,)}, OUT, process_memory_limit=<메모리 상한 바이트>)`. 이미 있는 OUT에는 쓰지 않는다. 결과: `OUT/build/result.json`의 status.
- 빌드 스크립트는 `def main()` + `if __name__ == '__main__':` 로 감싼다(FuryNo5의 spawn 프로세스 풀이 스크립트를 다시 실행한다).
