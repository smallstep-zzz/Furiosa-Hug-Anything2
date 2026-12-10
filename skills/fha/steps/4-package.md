# 4 패키징 → 게시 여부 질문

1. FuryNo5가 패키지를 만든다(FHA2는 만들지 않는다). **`.fxbx`에는 가중치를 담지 않는다. `--standalone`을 쓰지 않는다.**
   공식 `.fxb`처럼 HF 원본(repo·40자리 커밋·파일 sha256)을 적고, 실행할 때 fxbX가 받아 sha256을 확인한다.
   - FuryNo5 기능: `tplmachine/checkpoint_binding.py` 의 `bind_original_checkpoint`. `export_model(..., original_checkpoint={'repo','revision','root': <로컬 스냅샷>,'files': [...]})` 로 켠다.
     원본 키 이름이 달라도 값이 같으면 찾아 묶고, 설정에서 계산되는 버퍼만 패키지에 담는다. 값이 다른(변환한) 파라미터는 보고만 하고 추측하지 않는다.
   - 원본은 safetensors 또는 PyTorch 단일 파일이어야 한다. **ONNX만 있거나 전치·dtype 외 변환이 필요한 모델은 이 방식이 안 된다** → 가중치를 몰래 담지 말고 멈춰서 사용자에게 묻는다
     (예: 변환한 safetensors를 사용자 HF 저장소에 따로 올리고 그것을 원본으로 참조).
   - 통 컴파일 번들용 패키징에는 아직 이 연결이 없다(`build_verified_model`에도 인자가 없다). 게시는 `hf-upload`가 거부한다.
   원본 주소·리비전은 단계 0의 고정 값을 그대로 쓴다.
2. `fxbx inspect <파일>`, `fxbx validate <파일>`. 파일명: 모델·dtype·컨텍스트/해상도·SDK가 드러나게.
3. **새 환경 적재 확인**(서버, 상속 없는 venv): `python -m venv fury && source fury/bin/activate && python -m pip install --upgrade fxbx` 후
   `fxbx run <파일> --sample` 을 두 번 연속 실행. 어댑터 의존성은 패키지가 선언한 버전으로 받아진다(설치 줄에 따로 붙이지 않는다).
   producer의 PYTHONPATH·작업 폴더 없이 되어야 한다. 환경 실패를 모델 계산 오류로 고치지 않는다.
4. 사용한 SDK·fxbx 버전을 기록한다(카탈로그에 들어감): `furiosa-smi --version` 계열, `python -m pip show fxbx`.
5. **게시를 도와드릴까요?** AskUserQuestion: 게시(HF 업로드 + 내 FuryAwesome/웹) / 로컬 보관만.
   - 게시 → 단계 5(업로드), 이어서 6. 라이선스(원본·패키지)를 이때 사용자와 확인한다.
   - 로컬만 → 단계 7(정리)로. 패키지 경로를 알려 준다.
`fha.py stage "패키징 완료" --step 패키징`

**먼저:** 패키징 대상이 통 컴파일 결과인지 확인한다(단계 3의 게이트 0). `build_verified_model`이 만든 개별 커널 `.fxbx`는 확인용이며 게시하지 않는다.

**경로 정리(기존 FHA 기준):**
- 모델 객체가 있으면 단계 3의 `build_verified_model`이 패키징까지 한다(권장: 검증 포함).
- 이미 풀어 둔 패키지 디렉터리는 `tplmachine.fxb_export.package.build(src, out, standalone=False, source_url=, source_revision=)` 로 묶고 원본 참조를 담는다.
- `build_whole` 번들(`final_bundle`)을 `.fxbx`로 만드는 일반 명령은 아직 없다. `python -m tplmachine.fxb_export`는 이미 준비된 컴파일 디렉터리용이다.
- 서버의 fxbx(0.x)에는 `build_model`이 없고 CLI는 `inspect|validate|describe|run|predict|doctor` 이다.

**실측 메모(SmallLLM, 2026-12-09):** `build_verified_model`로 `.fxbx`(6MB, 가중치 미포함=weightless, 커널 119개) + `.fxbx.verified/`(가중치·검증 증거)가 만들어졌다. 배포 시 둘을 함께 다룬다.
이 파일은 native FXB라 `fxbx validate`가 `NATIVE_FXB_REQUIRES_EXPLICIT_LOADER`로 거부한다 → `fxbx inspect` 또는 `fxbx.ExecutionFXB(path, weights=SafeTensorWeights(<.verified/weights>))`로 쓴다.
`fragmentation_review: review_required`(개별 커널 119개)가 결과에 남는다: 게시 전 사용자에게 알린다.
