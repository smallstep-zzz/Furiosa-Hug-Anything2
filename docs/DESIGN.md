# FHA2 설계 메모

## 감사 보고서(AUDIT_REPORT.md)를 어떻게 반영했나

| 감사 지적 | FHA2에서 |
|---|---|
| SKILL.md 18KB에 필수 절차·게시 규칙·모델별 임계값·URL·버전이 섞임 (§3, §4) | 라우터 44줄 + 단계별 파일. 모델·버전·임계값(예: RF-DETR 120FPS)·옛 사이트 URL 제거 |
| 한 번에 읽는 분량 약 190KB (§4) | 단계당 SKILL(4.3KB) + 파일 1개(1.3~2.7KB) ≈ 6~7KB (바이트 기준, 한글 포함) |
| 문서에 7단계(산출물 보관)가 없음, FuryLab 언급 0 (§1) | 단계 7에 FuryLab 보관 질문과 `lab export/push`. 기존 FHA에 합치지 않음 |
| 산출물이 스킬 저장소로 유입 (§D) | 산출물은 서버 작업 폴더 → 사용자 FuryLab. 큰 파일 자동 제외 |
| 끊긴 참조 다수 (§A) | 저장소 밖 문서는 FuryNo5/FuryFast 저장소의 문서 이름만 가리킴. 상대경로 `../../docs` 없음(스킬 폴더 독립) |
| 이름 혼재(TCLMachine/TPLMachine/FuryNo5, FXBEX/fxbX) | FuryNo5·fxbX만 사용. 코드 import 이름(`tplmachine`)만 그대로 |
| 최적화·캠페인이 평범한 포팅에도 로드됨 (§4 추천) | 아예 포함하지 않음(아래 "가져오지 않은 것") |
| 하드코딩된 개인 저장소(smallstep-zzz) | FuryAwesome·FuryLab·HF 네임스페이스 모두 사용자 입력. FuryNo5·FuryFast·FuryFriends 주소만 도구 출처로 남음 |

## 기존 FHA에서 가져온 것 (출처)
- 흐름 8단계 이름·순서, 질문 방식(하나씩, AskUserQuestion), 서버 폴더 규칙, 정리 단계의 표 형식: `fha-band` 플러그인(`register.tsx`)
- FuryFriends 규칙(heavy/light/-x, 대기는 정상, 병렬 금지): `~/.claude/skills/furyfriends`, furyfriends README
- 컴파일 규칙(전체 그래프→실패 영역 2분할, 3회 한도, 연산별 금지), 검증 게이트, 패키징 명령, 게시 게이트의 핵심: 기존 `AGENTS.md`, `SKILL.md`, `docs/PUBLISHING.md`, `references/fxbex.md`
- 카탈로그 항목 형식·검증 규칙: 기존 FuryAwesome `scripts/catalog_store.py`

## 가져오지 않은 것 (필요하면 기존 FHA를 병용)
최적화 워크플로(`optimization-workflow`, `performance-recipes`, 27+35KB), hf-librarian 캠페인, FuryAwesome 요청 수집(`requests`), LoRA 인계, 다중 NPU,
`runtime_checks`/`clean_install`/`web_usage`의 자동 영수증(단계 4의 수동 게이트로 대체: 새 venv에서 표시 명령 그대로 두 번 실행), Claude 데스크톱 전용 밴드 UI(TSX).
데스크톱 밴드를 쓰는 환경에서는 `~/.fha/band.json` 미러로 상태줄이 계속 동작하지만, 밴드의 버튼 UI는 FHA2가 제공하지 않는다.

## 검증 상태 (정직하게)
- **검증함**(`tests/`, 10건): 입력 검사, 명령 조립(FuryFriends 켬/끔·분리 실행), 훅 판정과 JSON 출력, host=local 로 작업→실행→상태→승인→카탈로그 등록→웹 카탈로그 생성→FuryLab 제외 규칙→정리 경로 제한, 생성된 웹을 브라우저에서 렌더링 확인, `claude plugin validate` 통과(아이콘 경고만).
- **검증하지 못함**: 실제 ssh/NPU 서버에서의 실행, `furiosa-smi` 출력 형식(옛 밴드 코드의 형식을 그대로 사용), HF 업로드(`hf-upload`), `gh repo create`·Pages 설정 API, `gh pr create`, FuryFast의 `/api/quant*` 엔드포인트와 FuryNo5 명령 형태(옛 문서·프롬프트에서 옮김, 현행 버전과 다를 수 있음).
- **가정**: 카탈로그 사용법의 `fxbx run <파일> --sample`, `fxbx serve <파일>` 은 파일 경로 실행 형태가 현행 fxbx에서 동작한다고 가정했다. 옛 FuryAwesome은 모델 이름으로 해석한다(중앙 카탈로그 의존). 단계 6이 게시 전에 서버에서 이 명령을 그대로 실행해 확인하도록 되어 있다.
- 훅의 무거운 작업 판별은 명령 문자열의 키워드(`coarse_export`, `build_whole`, `fxb_export`, `furiosa-llm build`, `furyfast quant`)이며 읽기 전용 명령(grep, cat 등)은 제외한다. 다른 이름의 컴파일 스크립트는 잡지 못한다(`shortcut`).
- 승인 기록(`approve`)은 에이전트가 호출하므로 착오 방지 장치이지 보안 경계가 아니다.
