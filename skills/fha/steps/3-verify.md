# 3 검증

컴파일 번들을 **새 프로세스**에서 다시 불러 NPU로 실행하고, 아래를 전부 통과해야 한다. 하나라도 비면 "미확인"으로 남기고 통과시키지 않는다.

| 게이트 | 방법 |
|---|---|
| 공식 NPU trace | 별도 실행으로 공식 profiler trace 수집(일반 요청에는 profiler 끔). NPU Task가 보이고 CPU 경로 이벤트가 없어야 함 |
| 수치 | 원본(CPU) 출력과 같은 입력으로 비교. 허용 오차는 모델 종류의 기본값을 쓰고 느슨하게 바꾸지 않음. 결과 숫자를 그대로 기록 |
| CPU 폴백 차단 | 폴백 금지 설정으로 실행해 통과. 호스트 전·후처리(토크나이저 등)는 정상 작업으로 분류해 따로 적음 |
| 전체 모델 | 일부 블록·단일 projection 통과는 합격 아님. 실제 입력·상태·모달리티 전부 |
| 반복 | 같은 입력 연속 2회 이상 완료. 첫 호출은 따로 기록, 지연 통계에서 제외 |
| 길이 한계 | 텍스트/해상도는 짧은 샘플과 선언한 최대 길이, 한도+1 거부 후 정상 요청 재성공 |

실행 규칙:
- NPU 실행·측정은 지정 장치를 독점한다: 사용자에게 한 번 묻는다 "내 NPU(`<npuN>`)를 독점해서 측정해도 될까요?" → 예면 `fha.py approve exclusive`,
  이후 `python3 $FHA run --npu --why "<사유>" -- <명령>`. 아니면 사용자가 정한 방식으로. 다른 사람의 장치는 합의 없이 쓰지 않는다.
- 컴파일 성능 수치(추정)와 실측 지연을 섞어 보고하지 않는다. 동기화 대기는 지연 시간에 넣지 않는다.
- 눈으로 보고 싶으면 FuryFast 웹(`FuryNo5 inspect-web --root <모델폴더> --tcl-root <산출물폴더>`, 서버에서 띄우고 [1-quant](1-quant.md)의 방법으로 터널·브라우저를 직접 연다)에서
  EDF 구간·실행 그래프·NPU 시간을 본다. 에이전트는 `GET /api/context`(변경분은 `?since=REV`) 요약만 읽고 원시 trace·전체 TCL은 필요할 때만.
- 수치 미통과 → 단계 2의 실패 처리(공통 규칙 수리, 3회 한도)로 돌아간다.

결과(숫자·경로·trace 해시)를 작업 폴더 `verify.md` 에 쓴다. 통과하면 `fha.py stage "검증 통과" --step 검증`.

## 1순위: 컴파일한 번들을 다시 컴파일하지 않고 NPU로 검증 (`coarse_verify`)
`build_whole`이 성공하면(`final_bundle`) 같은 모델을 다시 컴파일하지 않고, 기록된 SDK Runnable을 재생해 NPU에서 돌리고 컴파일 때 저장한 CPU 출력과 비교한다.
```
python3 $FHA run --npu --why "<사유>" -- "cd <작업폴더> && PYTHONPATH=<FuryNo5> <python> -m tplmachine.coarse_verify \
  --bundle <OUT>/build/attempt-N/bundle --captured <OUT>/captured --atol <사용자값> --rtol <사용자값> --repeats 3 --output <OUT>/verify.json"
```
`status: verified`, `compile_calls: 0`, `cpu_fallback: false` 가 나와야 한다. 허용 오차는 사용자가 정한다. **한계:** 공식 NPU trace는 수집하지 않는다(`npu_trace: not_collected`) → 게이트 1은 아직 미확인으로 적는다.
시험 결과(SmallLLM, fp32): 7초, 최대 오차 1.1e-5, 재컴파일 0회(개별 커널 경로는 452초).
이 모듈은 FuryNo5의 `tplmachine/coarse_verify.py`(로컬 브랜치 feat/coarse-verify, 아직 PR 아님)다. 없으면 PYTHONPATH의 FuryNo5 체크아웃에 복사해 쓴다.

## 최종 산출물은 통 컴파일이어야 한다 (게이트 0)
컴파일러는 통으로 된 그래프를 봐야 최적화한다. 개별 커널(TCL) 컴파일은 실패 원인 확인·수정 후 빠른 점검용이고, 그 결과를 패키징해 게시하면 실행 그래프만 이어 붙인 꼴이라 느리다.
확인: 번들 `units` 수와 `capture/edfs/` 파일 수가 1~소수, `.fxbx`라면 `edfs/` 항목 수(`fxbx validate`의 `kernel_entries`)가 소수. `hf-upload`·`entry`·`awesome add/create/push`가 코드로 거부한다(우회 옵션 없음): 개별 커널 실행 계획(2단계 이상) 또는 EDF 0개·16개 초과.
SmallLLM 시험 실측: 통 컴파일 번들 = Runnable 1개 / `build_verified_model` 의 `.fxbx` = EDF 119개(개별 커널). 후자는 게시용이 아니다.

## 2순위(통 컴파일 `.fxbx` 경로가 생기기 전의 임시, 확인용): `build_verified_model`
FuryNo5 `tclmachine.build_verified_model(model, example_inputs, './이름.fxbx', validation_inputs=[...], atol=, rtol=, repeats=3)` (소스: `tplmachine/verified_build.py`, 문서: FuryNo5 `docs/VERIFIED_BUILD.md`).
컴파일 → `.fxbx` 패키징 → CPU 기준값 → **새 프로세스에서 fxbX로 컴파일 없이 재적재**해 수치·상태·NPU trace까지 확인하고, 통과해야 최종 파일을 만든다(`status == 'verified'`).
- 모델은 eval·frozen `nn.Module`, 입력은 평탄한 연속 CPU 텐서. `atol/rtol`은 사용자가 정하며 자동으로 풀지 않는다. 출력 경로는 새 이름(덮어쓰기 없음).
- 산출물: `이름.fxbx`, `이름.fxbx.verified/{result.json,qualification.json,weights/,replay.json,qualification-trace.json}`. 실패하면 `candidate.fxb`와 오류 증거가 남는다(배포 금지).
- **주의 1 — 개별 커널 컴파일:** 이 함수는 내부에서 `export_model`을 호출하고, FuryNo5 PR #57 이후 `export_model`은 `FURYNO5_ALLOW_PER_KERNEL=1`(또는 `per_kernel=True`)이 없으면 거부한다. 이건 게이트 3(연산별 컴파일 금지)과 부딪히므로
  **사용자에게 한 번 묻는다**: "검증 빌드는 개별 커널 컴파일 경로를 씁니다. 허용할까요?" 예일 때만 환경변수를 붙인다. 아니면 `build_whole`의 `final_bundle`까지만 만들고 멈춘다.
- **주의 2 — NPU 독점:** 새 프로세스 재생이 NPU를 쓰므로 위 '실행 규칙'의 exclusive 승인이 필요하다(`run --npu --why`).
- 최신 FuryNo5에서 `build_whole` 번들용 검증 명령이 생겼는지 `gh pr list -R <FuryNo5>`로 먼저 확인한다(2026-12-09 main 8a77f89에는 없음; `run_coarse_bundle.py`는 YOLO 전용).
