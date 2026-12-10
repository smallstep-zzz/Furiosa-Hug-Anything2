# FuryNo5 요청 초안: build_whole 번들의 검증·패키징

상태: **초안(게시 안 함)**. FuryNo5 저장소에 이슈로 올리려면 사용자 승인이 필요하다.

## 문제
`tplmachine.coarse_export.build_whole`이 만든 `final_bundle`(`coarse-stage-bundle.v1`)을 NPU로 검증하고 `.fxbx`로 패키징하는 **일반 명령이 없다**(FuryNo5 main 8a77f89 기준).
- `tests/hardware/run_coarse_bundle.py`는 YOLO 4번들(stem/backbone/neck/decode) 전용.
- `build_verified_model`은 내부에서 `export_model`(개별 커널)을 호출한다. PR #57 이후 `FURYNO5_ALLOW_PER_KERNEL=1` 없이는 거부된다.
→ 전체 그래프로 컴파일한 모델도 검증·배포하려면 개별 커널 경로로 처음부터 다시 컴파일해야 한다.

## 재현 (SmallLLM v1, 4층 GPT, fp32, 13M)
1. `build_whole(model, {...}, OUT)` → `compiled_not_executed`, 1구간(`OUT/build/attempt-1/bundle`).
2. 이 번들을 검증·패키징하는 명령을 찾을 수 없음.
3. `build_verified_model` + `FURYNO5_ALLOW_PER_KERNEL=1` → 개별 커널 119개로 `verified`(452초).

## 요청
- `build_verified_model(..., route='whole')` 또는 번들 입력 `verify_bundle(final_bundle, example_inputs, validation_inputs, atol, rtol)`: 새 프로세스 fxbX 재생·NPU trace·CPU 경로 0건 확인 후 `.fxbx` 생성.

## 같이 보고할 규칙 공백 (모두 모델 쪽 우회로 통과함)
| 증상 | 우회 |
|---|---|
| `Mutable operation masked_fill_` (nn.MultiheadAttention bool 마스크) | float 가산 마스크 |
| `failed to decompose, Cannot view ... strides` (MHA head 합치기) | 명시적 어텐션 + `.contiguous().reshape` |
| `no populated tactics ... EinsumByVe` (fp32 mm [128,128]x[128,50257]) | vocab 축 4096열씩 분할 후 cat |
| `aten.full.default: no public EDF region rule` (검증 빌드, forward 안 마스크 생성) | 마스크를 non-persistent 버퍼로 |

## 패키징 필수 조건
통 컴파일 `.fxbx`는 가중치를 담지 않고 `checkpoint_binding.bind_original_checkpoint`처럼 HF 원본(repo·커밋·파일 sha256)을 참조해야 한다. `build_verified_model`에도 `original_checkpoint` 인자가 필요하다. 번들의 `prepared.pt2`에 담긴 가중치는 패키지에 넣지 않는다.
