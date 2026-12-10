# 5 업로드 — `.fxbx` 를 Hugging Face에

전제: 단계 4에서 게시를 택했다. 파일은 서버에 있으므로 서버에서 올린다(PC로 내려받지 않는다).

1. 라이선스 확인(사용자와): 원본 라이선스, 패키지 라이선스(`.fxbx`는 가중치를 담지 않는다. 받는 사람에게 원본 저장소 접근 권한이 있어야 하므로 비공개·게이트 원본이면 알린다). 모델 카드에 실제로 검증하지 않은 NPU 성능을 쓰지 않는다.
2. HF 계정: 사용자가 서버에서 `hf auth login` 했는지 `python3 $FHA run --plain -- "hf auth whoami"` 로 확인. 안 했으면 사용자가 직접 로그인하게 안내
   (토큰을 채팅에 붙이게 하지 않는다). 네임스페이스는 `setup --hf-ns <계정>`.
3. 공개 범위를 묻는다(카탈로그 다운로드는 공개 저장소여야 함). 사용자 "예" → `python3 $FHA approve hf`
4. `python3 $FHA hf-upload --file <서버의 .fxbx 절대경로> --version <릴리스 이름> [--repo ns/name] [--public]`
   → 고정 커밋 URL과 sha256이 JSON으로 나온다(작업 기록에 저장됨). 이름 규칙: `<ns>/<모델>-rngd-fxbx` 기본.
5. 실패하면 `huggingface_hub` 설치·로그인·네임스페이스 권한부터 본다. 업로드 재시도는 같은 명령.
`fha.py stage "HF 업로드 완료" --step 업로드`

**계정 주의:** 서버의 HF 로그인이 내 계정이 아니면(`hf auth whoami`) `hf-upload --via-pc`로 올린다(파일을 PC로 가져와 PC 로그인으로 업로드). 서버의 `python3`에 `huggingface_hub`가 없을 수 있어 도구는 `hf` 명령의 파이썬을 쓴다.
