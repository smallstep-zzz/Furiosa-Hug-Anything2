# FuryFriends — 같이 쓰는 NPU 서버 규칙

여러 명이 한 서버를 쓸 때 서로 막히지 않게 줄 세우는 도구(https://github.com/smallstep-zzz/furyfriends). `setup --friends on` 이면 `fha.py run` 이 알아서 적용한다.

| `fha.py run` | 실제 실행 | 언제 |
|---|---|---|
| (기본) heavy | `fury run -- 명령` | 컴파일·양자화. 사용자당 한 번에 하나, 여러 개 시켜도 순서대로 |
| `--light` | `fury run --light -- 명령` | 메모리 5GiB·5분 이내 작은 점검. 컴파일 줄과 따로 |
| `--npu --why 사유` | `fury run -x --why 사유 -- 명령` | NPU 실행·측정(지정 장치 독점). `approve exclusive` 필요 |
| `--plain` | 그대로 | 파일 확인·다운로드처럼 아주 짧은 일 |

- 무거운 작업은 병렬로 띄우지 않는다. 프로세스 메모리는 설정한 상한(기본 80GiB) 이하. 넘으면 컨테이너 한도로 모두의 작업이 종료될 수 있다.
- `fury: 대기 중 ...` 는 정상이다. 사람에게 묻지 말고 기다린다(분리 실행 + 완료 확인).
- 현황: `fury brief`(한 줄) → `fury usage --user <이름>` → `fury report --json`. 점수는 직접 계산하지 않는다.
- `/root/.furyfriends/` 를 만지거나 `fury` 를 우회하지 않는다. 서버 재시작으로 `fury` 링크가 사라지면 `python3 /root/.furyfriends/fury.py <같은 인자>`(run이 자동으로 대체).
- 설치(서버에 `fury` 도, `/root/.furyfriends/fury.py` 도 없을 때, 묻지 말고 바로): 이 PC에서 저장소를 clone해 `python3 fury_setup.py` (인자 없이, 안 되면 `fury_setup.py <별칭> --user <폴더이름>`). 여러 번 실행해도 안전.
- 사용자 이름은 `/root/<이름>/` 에서 자동 인식된다. 작업 폴더가 다른 곳이면 `setup --fury-user <이름>`.
- FuryFriends가 없는 혼자 쓰는 서버: `--friends off`. 그래도 heavy/NPU는 `flock` 으로 한 번에 하나씩만 돈다.
