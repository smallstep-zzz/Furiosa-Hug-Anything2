# {{TITLE}}

Furiosa RNGD NPU에서 쓸 수 있는 fxbX 모델 모음입니다. 웹: https://{{OWNER}}.github.io/{{REPO}}/

모델 파일(`.fxbx`)은 Hugging Face에 있고, 이 저장소에는 **목록과 사용법만** 있습니다. 파일을 GitHub에 올리지 않습니다.

## 모델 쓰는 법 (RNGD 서버에서)

표의 **모델 파일**로 받고, 아래 3단계로 실행합니다. 모델별 정확한 명령은 표 아래 "사용법"과 웹에 있습니다.

```bash
curl -L -o model.fxbx "<모델 파일 주소>"          # 1. 받기
echo "<sha256>  model.fxbx" | sha256sum -c -      # 2. 무결성 확인(해시는 웹·사용법에 있음)
python -m venv fury && source fury/bin/activate
python -m pip install --upgrade fxbx              # 3. 실행 도구 설치
fxbx run model.fxbx --sample                      #    샘플 실행 / 서빙은 fxbx serve model.fxbx --port 8000
```

Furiosa 드라이버·SDK는 서버에 미리 설치되어 있어야 합니다(`fxbx`가 대신 설치하지 않습니다). 모델마다 원본 라이선스가 다릅니다.

## 모델 추가 (관리자)

```bash
python scripts/catalog.py add entry.json    # 검증 → model-catalog/ 기록 → README·웹 갱신
python scripts/catalog.py check             # CI와 같은 검사
```

`entry.json`은 Furiosa-Hug-Anything2의 `fha.py entry`가 만듭니다. 다른 사람의 제안은 PR로 `model-catalog/*.json`을 바꿉니다(자동 병합하지 않습니다).

<!-- furyawesome:models:start -->

아직 등록된 모델이 없습니다.

<!-- furyawesome:models:end -->
