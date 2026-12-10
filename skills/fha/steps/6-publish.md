# 6 게시 — 내 FuryAwesome + 웹

FuryAwesome은 **사용자 각자의 저장소**다(예: `내이름/FuryAwesome`). 다른 사람의 것에 쓰지 않는다. 구성: 모델 목록(`model-catalog/`), README 표, 웹(GitHub Pages).
웹과 README에는 모델마다 **다운로드 링크·sha256·설치·실행·서빙 명령**이 복사 버튼과 함께 나온다.

## A. 아직 없으면 만든다
1. `python3 $FHA awesome` 설정 확인(config.awesome). 없으면 묻는다: "FuryAwesome을 둘 GitHub 저장소 주소(소유자/이름)?" — 이미 있으면 clone해 `--dir` 로, 없으면 새로.
2. GitHub 로그인: `gh auth status`. 안 되어 있으면 사용자가 터미널에서 `gh auth login` (토큰은 채팅에 넣지 않음).
3. `python3 $FHA awesome init --repo 소유자/이름 [--title 이름]` → 로컬에 틀(README·카탈로그 스크립트·웹·CI)이 만들어진다(아직 GitHub에는 없음).
4. 만들어도 되는지 묻고(공개/비공개 포함) "예" → `python3 $FHA approve awesome` → `python3 $FHA awesome create [--private]`
   (저장소 생성·푸시·Pages 켜기. Pages가 안 켜지면 저장소 Settings → Pages → Source = GitHub Actions 를 사용자에게 안내).
   웹 주소: `https://<소유자>.github.io/<이름>/`.

## B. 모델 등록
1. 항목 만들기: `python3 $FHA entry --set short_description="<1줄: 무엇을 하는 모델, 입력 제한, 정밀도>" --set category=<image|vision|3d|decision|embedding|audio|upscale|other> --set sdk_version=<검증 SDK> --set runtime_version=<fxbx 버전> --set precision=<BF16 등> --set package_license=<...> --set source_license=<...> --set readme="<원본 능력과 이 배포본의 능력·제한을 구분해서 서술>"`
   (원본 리비전·URL·sha256은 자동). 값이 비어 있거나 추측이면 사용자에게 묻는다.
2. `python3 $FHA awesome add --entry <출력된 경로>` → 검증 후 README 표·`site/catalog.json` 갱신. 거부되면 문장대로 고친다.
3. 푸시(승인된 상태): `python3 $FHA awesome push --message "Add <모델>"`.

## C. 확인
- `gh run list --repo <소유자/이름> --workflow "Deploy GitHub Pages" --limit 1` 가 성공일 때까지(몇 분) → 웹 주소에서 카드·다운로드·복사 명령 확인(브라우저 도구 사용 가능).
- 서버에서 카드의 **사용법 명령을 그대로** 실행해 본다(다운로드→sha256→`fxbx run`). 안 되면 게시 완료라고 하지 않는다.
- 다른 사람과 공유: 웹 주소와 저장소 주소를 알려 준다. 다른 사람은 PR로 `model-catalog/*.json`만 바꿔 제안한다.
`fha.py stage "게시 완료" --step 게시`

**시작 전:** `python3 $FHA accounts`. 소유자와 gh 로그인이 다르면 A-1에서 주소를 다시 묻는다(다른 사람 계정에 쓰지 않는다).
