# 2 컴파일 — FuryNo5

한 가지 경로: **전체 그래프를 먼저 컴파일**하고, 거절되면 **실패한 영역만** 의미 경계(모듈 경계)에서 둘로 나눈다. 성공한 자식은 보존하고 실패한 것만 반복(1→2→3…).
연산 하나씩 컴파일하지 않는다. 경계가 없으면 `semantic_boundary_repair_required` 로 멈추고, 그 규칙/레이아웃을 FuryNo5에서 고친다.

0. 시작 전: 작업 폴더에 `choice.json`(단계 1의 선택 기록)이 있는지 본다. 없으면 단계 1로 돌아간다.
1. 서버의 FuryNo5 위치: `python3 $FHA run --plain -- "python -c 'import furyno5;print(furyno5.__file__)'"`.
   없으면 사용자에게 묻지 말고 바로 내려받는다(작업 폴더 = `setup`의 work 값):
   `python3 $FHA run --plain -- "git clone --depth 1 https://github.com/smallstep-zzz/FuryNo5 <작업 폴더>/FuryNo5"`
   서버가 GitHub에 못 닿으면 이 PC에서 clone해 scp한다. 받은 뒤 위 import 명령으로 다시 확인한다. SDK·드라이버 업그레이드나 재부팅 금지.
2. 모델을 로드해 대표 입력 2세트(`a`, `b`)를 만들고(단계 0에서 정한 입력 조건, 1에서 정한 양자화 반영) 호출:
   `furyno5.coarse_export.build_whole(model, {"a": inputs_a, "b": inputs_b}, OUT)` — 스크립트는 작업 폴더에 둔다.
3. 무거운 작업이므로 `python3 $FHA run --detach compile -- python build.py` (FuryFriends면 줄서기, 아니면 직렬화). 바로 이어서 `python3 $FHA wait compile`을 백그라운드로 건다(SKILL 규칙 8). `build.py`는 아래 \"실행할 때\"의 파이썬으로 실행한다.
   돌려놓고 사용자에게 돌려준다. 기다리거나 반복 조회하지 않는다.
4. 끝나면(사용자가 묻거나 돌아왔을 때) `fha.py status` 한 번 → `OUT/build/result.json`, `history.json`(분할 트리)만 읽는다.
5. 실패 대응. **컴파일 줄은 멈추지 않는다.** 실패는 기록만 하고 다음 영역을 계속 컴파일한다(FuryNo5 `--keep-going`).
   사용자에게 보고하느라 다음 컴파일을 미루지 않는다. 원인 파악은 아래 "진단 순서"로 따로 돌린다.

   ### 진단 순서 (싼 것부터, 메모리 많이 먹는 것은 마지막)
   - **0단계, 계산 없음**: `worker.log`·`traceback.log`·`regions.json`을 읽고 실패한 영역 이름·연산 수·에러 함수를 적는다. 바로 한다.
   - **1단계, 가벼운 점검(`--light`)**: 메모리 5GiB·5분 이내. 실패 연산 하나짜리 CPU 점검, 형태·규칙 확인 등.
     `--light`는 컴파일 줄과 따로 도는 줄이라 실행 중인 컴파일을 기다리지 않는다. 기본 점검이 여기서 끝나면 나머지는 하지 않는다.
   - **2단계, 피크 측정(`-q`)**: 실패 영역 하나를 단독으로 돌리며 피크 RSS를 잰다. `template/peak_rss.py`로 감싼다:
     `python3 peak_rss.py --out peak.json -- <컴파일 명령>`. 0.5초마다 샘플링하므로 0.5초보다 짧은 피크는 놓칠 수 있다.
     실행 중인 컴파일과 같이 돌리면 컨테이너 한도(200GiB)를 넘어 다른 사람 작업까지 끊길 수 있다. 그래서 2단계는 컴파일을 **멈춘 뒤** 돌린다(재사용으로 이어 한다).
     `fury run -q`는 대기열에서 앞으로 나서지만 **이미 돌고 있는 작업은 밀어내지 않는다**. 먼저 `fury brief`로 페널티가 30분(1800초) 미만인지 본다.
   - 메모리 피크가 확인되면 그 영역을 분할하거나 메모리 한도를 조정한다. 피크를 추정으로 확정하지 않는다. 측정 전에는 "피크 원인 미확인"으로 둔다.

   ### 실패 종류별
   - 메모리 가드·호스트 OOM·`memory explosion`·시간 초과 → 실패 영역을 반으로 분할해 재시도(RAM 상향은 그다음). SDK `UnsupportedOpError`+`memory explosion`은
     컴파일러 계획 거절이지 연산 미지원의 증거가 아니다.
   - 컴파일 오류 → 먼저 FuryNo5의 어느 함수(ATen에 대응하는 TCL 생성·규칙 함수)가 냈는지 찾는다. 함수 오류면 아래 "런타임 교체"로 고친다.
     함수 오류가 아니면(입력·환경·메모리 등) 상황에 맞게 처리한다. 모델 이름별 예외 금지: 같은 구조의 다른 모델도 통과해야 한다.
     이 스킬에는 특정 모델의 우회법을 적지 않는다.
   - 가이드: FuryNo5 체크아웃의 `docs/REPAIR_GUIDE.md`, `python -m furyno5.repair route compile --kind <family>`.
   - 문제마다 **최대 3회**. 매 시도의 이유·변경·검증·남은 실패를 `FURYNO5_ISSUES.md` 에 적는다. 초과하면 관련 문제를 묶어 사용자에게 한 번에 묻는다.
6. 컴파일 번들은 "컴파일됨"일 뿐이다. NPU 수치·trace는 단계 3. `fha.py stage "컴파일 N/M 영역" --step 컴파일`.

## 런타임 교체
FuryNo5 체크아웃은 고치지 않는다. 고친 함수 `newA`로 `A`를 실행 중에만 바꾼다.
1. 처음 한 번: 스킬의 `template/overrides/sitecustomize.py` 를 `$FHA_WORK/overrides/` 에 복사한다(`fha.py run`이 그 폴더를 PYTHONPATH 앞에 둔다).
2. 같은 폴더에 `fix_<이름>.py` 를 만든다(형식은 sitecustomize.py 설명). 문제 상황만 처리하고 나머지는 `original`로 넘긴다.
3. 로그에 `FHA override 적용`과 `FHA override 호출`이 둘 다 나오는지 확인한다. 호출이 없으면 고친 곳이 틀렸거나 그 함수가 미리 참조된 것이다.
4. 교체한 함수의 결과는 CPU 원본과 수치를 비교한다(단계 3).
함수를 바꿔서 안 되고 다른 명령·옵션·그래프 변환으로 피해야 하면, 그것도 `FURYNO5_ISSUES.md` 에 반영할 수 있는 형태로 남긴다:
`증상(오류 원문) · 원인(확인/추정) · 한 일(명령·코드 diff) · FuryNo5 반영 위치(파일:함수) · 재현 방법 · 검증 결과`.

## 실행할 때
- `build_whole`은 torch 모델만 받는다. ONNX는 torch 모델로 옮기고, 컴파일 전에 CPU 출력을 onnxruntime과 비교한다.
- FuryNo5를 PYTHONPATH로 지정할 때는 `PYTHONPATH=<FuryNo5>:$PYTHONPATH` 로 뒤에 기존 값을 남긴다(빼면 교체가 적용되지 않는다).
- 서버 파이썬은 SDK가 든 환경을 쓴다(`python3` 기본에는 SDK·torch가 없을 수 있다). 서버의 기존 체크아웃은 건드리지 않고, 비공개 저장소면 이 PC에서 `git archive`로 묶어 작업 폴더에 scp한다(고정 커밋 기록).
- `build_whole(model, {"a":(x,), "b":(y,)}, OUT, process_memory_limit=<setup의 memGiB × 2**30>, split_plan=<단계 1의 split_plan.json>)`.
  메모리 상한은 `fha.py setup`의 `memGiB` 값을 쓴다(스킬 기본 80, 사용자 설정이 우선). 스크립트에 임의 상한을 넣지 않는다.
  `split_plan`은 FuryFast 패널에서 확정한 계획만 쓴다. 계획이 없으면 단계 1을 건너뛴 것이므로 사용자에게 알린다.
  이미 있는 OUT에는 쓰지 않는다. 결과: `OUT/build/result.json`의 status.
- 빌드 스크립트는 `def main()` + `if __name__ == '__main__':` 로 감싼다(FuryNo5의 spawn 프로세스 풀이 스크립트를 다시 실행한다).

## 실패한 출력 정리
- 같은 OUT 폴더에서 실패한 영역만 이어서 다시 돌리는 것은 정상이다. 이 경우 폴더를 남긴다.
- 폴더 이름을 바꿔 처음부터 다시 컴파일하면, 이전 폴더는 더 쓰지 않는다는 뜻이다. 그 폴더는 지운다.
  지우기 전 확인: 그 폴더를 쓰는 빌드 프로세스가 없을 것, `build/result.json`이 성공(`compiled_not_executed` 등)이 아닐 것.
  성공한 결과(컴파일된 번들, 단독 연산 근거)는 지우지 않는다.
- 지우기는 `fha.py approve cleanup` 승인 뒤에만 한다. 지운 목록과 용량을 사용자에게 알린다.
