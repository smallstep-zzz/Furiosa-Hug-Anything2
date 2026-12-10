# 2 컴파일 — FuryNo5

한 가지 경로: **전체 그래프를 먼저 컴파일**하고, 거절되면 **실패한 영역만** 의미 경계(모듈 경계)에서 둘로 나눈다. 성공한 자식은 보존하고 실패한 것만 반복(1→2→3…).
연산 하나씩 컴파일하지 않는다. 경계가 없으면 `semantic_boundary_repair_required` 로 멈추고, 그 규칙/레이아웃을 FuryNo5에서 고친다.

1. 서버의 FuryNo5 위치: `python3 $FHA run --plain -- "python -c 'import tplmachine;print(tplmachine.__file__)'"`.
   없으면 사용자에게 FuryNo5 체크아웃 위치를 묻는다(https://github.com/smallstep-zzz/FuryNo5). SDK·드라이버 업그레이드나 재부팅 금지.
2. 모델을 로드해 대표 입력 2세트(`a`, `b`)를 만들고(단계 0에서 정한 입력 조건, 1에서 정한 양자화 반영) 호출:
   `tplmachine.coarse_export.build_whole(model, {"a": inputs_a, "b": inputs_b}, OUT)` — 스크립트는 작업 폴더에 둔다.
3. 무거운 작업이므로 `python3 $FHA run --detach compile -- python build.py` (FuryFriends면 줄서기, 아니면 직렬화).
   돌려놓고 사용자에게 돌려준다. 기다리거나 반복 조회하지 않는다.
4. 끝나면(사용자가 묻거나 돌아왔을 때) `fha.py status` 한 번 → `OUT/build/result.json`, `history.json`(분할 트리)만 읽는다.
5. 실패 대응(읽을 순서대로):
   - 메모리 가드·호스트 OOM·`memory explosion`·시간 초과 → 실패 영역을 반으로 분할해 재시도(RAM 상향은 그다음). SDK `UnsupportedOpError`+`memory explosion`은
     컴파일러 계획 거절이지 연산 미지원의 증거가 아니다.
   - 규칙 부족 → FuryNo5 작업 브랜치에 공통 규칙으로 추가(옵션·명령으로, 기본 동작 유지, 테스트 포함). 모델 이름별 예외 금지.
   - 가이드: FuryNo5 체크아웃의 `docs/REPAIR_GUIDE.md`, `python -m tplmachine.repair route compile --kind <family>`.
   - 문제마다 **최대 3회**. 매 시도의 이유·변경·검증·남은 실패를 `FURYNO5_ISSUES.md` 에 한 줄씩. 초과하면 관련 문제를 묶어 사용자에게 한 번에 묻는다.
6. 컴파일 번들은 "컴파일됨"일 뿐이다. NPU 수치·trace는 단계 3. `fha.py stage "컴파일 N/M 영역" --step 컴파일`.

## 컴파일 전 사전 점검
모델 소스(.py)가 있으면 컴파일 전에 `python3 $FHA lint <모델.py>` 한 번. 알려진 실패 패턴(MHA, 제자리 연산, 비연속 view, 큰 fp32 Linear, forward 안 상수 생성)을 줄 번호와 함께 알려 준다.
조언용이다: 실제로 컴파일러가 거부할 때 곧바로 우회표를 적용하려고 보는 것이며, 미리 모두 고치지 않는다(원본과 수치가 같은지는 CPU로 확인).

## 시험 포팅에서 확인한 실제 절차 (SmallLLM v1 ONNX, 4층 GPT, fp32)
- ONNX는 `build_whole`이 받지 못한다 → **torch 모델로 옮긴다**: 모델 소스의 클래스를 쓰고 ONNX 초기값을 매핑한다(익명 `onnx::MatMul_N` 가중치는 이름이 아니라 순서·shape로, 전치 주의).
  **CPU에서 onnxruntime 출력과 먼저 비교**(이 PC에서 기준 logits 생성 → 서버 CPU 모델과 최대 오차 확인, 가벼운 `--light` 실행)한 뒤 컴파일한다.
- 서버 파이썬은 SDK가 든 환경(예: conda env)을 쓴다(`python3` 기본은 SDK·torch가 없을 수 있다). FuryNo5는 `PYTHONPATH`로 지정한다. 서버의 기존 체크아웃은 옛 버전·수정 중일 수 있으니 건드리지 않고,
  **비공개 저장소면 이 PC에서 `git archive`로 묶어 작업 폴더에 scp**한다(고정 커밋 기록).
- `build_whole(model, {"a":(x,), "b":(y,)}, OUT, process_memory_limit=<메모리 상한 바이트>)`. 이미 있는 OUT에는 쓰지 않는다(시도마다 새 이름). 결과: `OUT/build/result.json`의 status.
- 실제로 만난 실패와 우회(3회 한도 안에서, 모델 쪽 우회 → FURYNO5_ISSUES.md에 기록):

| 신호 | 의미 | 우회 |
|---|---|---|
| `Mutable operation masked_fill_` (사전검사, 14초) | nn.MultiheadAttention의 bool 마스크 | float 가산 마스크(`triu(full(-inf))`) |
| `failed to decompose, Cannot view a tensor ... strides` | MHA head 합치기의 비연속 view. 분할해도 같은 오류 반복 | 어텐션을 명시적으로 풀기(qkv linear→reshape/transpose→SDPA→transpose.contiguous.reshape) |
| `no populated tactics ... EinsumByVe` (큰 fp32 mm, vocab 50257) | 컴파일러가 못 내림 | vocab 축을 4096열씩 나눠 계산 후 cat(dtype 유지). BF16으로 바꾸는 건 사용자 결정 |

**함정:** 빌드 스크립트는 `def main()` + `if __name__ == '__main__':` 로 감싼다. FuryNo5가 spawn 방식 프로세스 풀을 쓰므로 감싸지 않으면 워커가 스크립트를 다시 실행해 `A process in the process pool was terminated abruptly`로 죽는다(26초 만에 실패, 메모리·OOM 아님).
