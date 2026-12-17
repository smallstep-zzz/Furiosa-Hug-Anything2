#!/usr/bin/env python3
"""FHA2 Claude Code 훅. 모델을 부르지 않으므로 토큰이 들지 않는다.

  hook.py session   SessionStart: 진행 중인 포팅이 있을 때만 한 줄(약 60토큰) 주입
  hook.py bash      PreToolUse(Bash): 포팅 중에만 실수 방지 규칙 적용 (아니면 아무 일도 안 함)

차단은 JSON deny로 이유를 돌려주어 에이전트가 스스로 고치게 한다.
"""
import json
import os
import re
import sys
from pathlib import Path

STATE = Path(os.environ.get('FHA2_HOME') or Path.home() / '.fha2') / 'state.json'
STEPS = ['모델 선정', '양자화', '컴파일', '검증', '패키징', '업로드', '게시', '정리']
READONLY = {'grep', 'rg', 'cat', 'ls', 'head', 'tail', 'sed', 'find', 'echo', 'wc', 'diff', 'less', 'man', 'which'}
HEAVY = re.compile(r'(coarse_export|build_whole|fxb_export|furiosa-llm\s+build|furyfast\s+(quant|compile))')
SECRET = re.compile(r'(hf_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|--token[ =]\S+)')
RAW_UPLOAD = re.compile(r'(\b(hf|huggingface-cli)\s+upload\b|upload_file|upload_folder)[^\n]*\.fxbx?\b')
PUBLISH = [  # (패턴, 필요한 승인 중 하나, 안내)
    (re.compile(r'\b(hf|huggingface-cli)\s+upload\b|upload_file|upload_folder'), ('hf',), 'HF 업로드'),
    (re.compile(r'\bgh\s+repo\s+create\b|\bgit\s+push\b|\bgh\s+pr\s+create\b|\bgh\s+release\b'), ('awesome', 'lab'), 'GitHub 게시'),
    (re.compile(r'\brm\s+-\w*[rf]\w*\s+\S*(/root|/\.cache|FHA)'), ('cleanup',), '서버 정리 삭제'),
]


def load():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def mine(state, sid):
    """이 채팅(세션)의 작업만. 주인이 없는 옛 작업과 다른 채팅의 작업은 안내·규칙에서 빠진다(`fha.py claim` 후 보임)."""
    j = state.get('job')
    if not j or not sid or j.get('session') != sid:
        return None
    return j


def first_word(cmd):
    return (cmd.strip().split() or [''])[0].rsplit('/', 1)[-1]


def decide(cmd, state, sid=''):
    """(deny 이유 | None). 순수 함수."""
    job = mine(state, sid)
    if SECRET.search(cmd):
        return '토큰·비밀값을 명령에 넣지 마세요. 사용자가 터미널에서 직접 `hf auth login` / `gh auth login` 하게 안내하세요.'
    if RAW_UPLOAD.search(cmd) and first_word(cmd) not in READONLY:
        return '.fxbx 게시는 통 컴파일 검사를 거치는 `fha.py hf-upload` 로만 합니다(직접 업로드 금지).'
    if not job:
        return None  # 포팅 중이 아니면 간섭하지 않는다
    first = first_word(cmd)
    approvals = job.get('approvals', [])
    cfg = state.get('config', {})
    if re.search(r'\bfury\s+run\b.*\s(-x|--exclusive)\b', cmd) and 'exclusive' not in approvals:
        return 'NPU 독점(fury run -x)은 상대와 합의 후에만 씁니다. 사용자 동의를 받고 `fha.py approve exclusive` 한 뒤 `fha.py run --npu --why 사유 -- ...` 로 실행하세요.'
    for pat, kinds, label in PUBLISH:
        if pat.search(cmd) and not any(k in approvals for k in kinds) and 'fha.py' not in cmd:
            return f'{label}은 사용자 승인이 필요합니다. 물어서 "예"를 받으면 `fha.py approve {kinds[0]}` 후 진행하세요.'
    if cfg.get('friends') and HEAVY.search(cmd) and first not in READONLY and not re.search(r'fury(\.py)?\s+run|fha\.py\s+run|flock', cmd):
        return '무거운 작업은 공유 서버 규칙을 거칩니다: `fha.py run -- <명령>` (FuryFriends 줄서기·메모리 안내 적용).'
    return None


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    state = load()
    sid = os.environ.get('CLAUDE_CODE_SESSION_ID') or data.get('session_id') or ''
    if mode == 'session':
        j = mine(state, sid)
        if j:
            print(f'[FHA2] 진행 중: {j["name"]} · {STEPS[j.get("step", 0)]} · {j.get("stage", "")}. '
                  f'이어서 하려면 fha 스킬의 steps/{j.get("step", 0)}-*.md 만 읽으세요.')
    elif mode == 'bash':
        reason = decide((data.get('tool_input') or {}).get('command', ''), state, sid)
        if reason:
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                                      'permissionDecisionReason': reason}}, ensure_ascii=False))


if __name__ == '__main__':
    main()
