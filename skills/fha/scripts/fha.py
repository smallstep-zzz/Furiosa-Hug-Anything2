#!/usr/bin/env python3
"""FHA2 도우미: 결정적인 일은 코드가 하고, 토큰은 판단에만 쓴다. 표준 라이브러리만 사용.

사용법은 `fha.py <명령> -h`. 상태는 ~/.fha2/state.json (FHA2_HOME으로 변경).
host가 `local`이면 이 PC에서, 아니면 ssh로 NPU 서버에서 실행한다.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HOME = Path(os.environ.get('FHA2_HOME') or Path.home() / '.fha2')
# 작업은 채팅(Claude Code 세션)마다 따로 본다. 같은 PC의 다른 채팅 작업은 여기서 보이지 않는다
SESSION = os.environ.get('CLAUDE_CODE_SESSION_ID', '')
STATE = HOME / 'state.json'
BAND = Path(os.environ.get('FHA_BAND_FILE') or Path.home() / '.fha' / 'band.json')  # 기존 상태줄(fha_band.py)과 호환
STEPS = ['모델 선정', '양자화', '컴파일', '검증', '패키징', '업로드', '게시', '정리']
APPROVALS = ('hf', 'awesome', 'lab', 'cleanup', 'exclusive')
HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / 'template' / 'furyawesome'
DEFAULT = {'host': '', 'memGiB': 80, 'tmpDir': '', 'workDir': '', 'friends': False, 'npu': '', 'furyUser': '',
           'awesome': {}, 'lab': {}, 'hfNamespace': ''}
HOST_RE = re.compile(r'^[\w.@-]+$')
PATH_RE = re.compile(r'^/[\w./-]*$')
REPO_RE = re.compile(r'^[\w.-]+/[\w.-]+$')
# 큰 파일은 FuryLab에 올리지 않는다 (가중치·컴파일 결과·패키지)
LAB_EXCLUDE = ['*.fxbx', '*.fxbex', '*.fxb', '*.edf', '*.safetensors', '*.bin', '*.pt', '*.pth', '*.onnx',
               '*.gguf', '*.npy', '*.npz', '*.ckpt', '__pycache__/', '.cache/', '.git/']


class Fail(SystemExit):
    def __init__(self, msg):
        super().__init__(f'FHA2 오류: {msg}')


# ---------- 상태 ----------
# 밴드(fha-band)가 기준이다: 서버·FuryFriends 설정은 밴드 저장소에서 읽고, 여기서 바꾸면 밴드 저장소에도 쓴다
BAND_STORE_DIR = Path(os.environ.get('FHA_BAND_STORE_DIR') or Path.home() / '.claude' / 'plugins' / 'store')
BAND_KEYS = {'host': 'host', 'memGiB': 'memGiB', 'tmpDir': 'tmpDir', 'workDir': 'workDir', 'furyfriends': 'friends', 'npuDevice': 'npu'}


def band_store_file():
    """밴드 설정 파일. 현재 플러그인(fha-local)을 우선하고, 없으면 최신 fha-band 파일."""
    for pat in ('fha-band_fha-local-*.json', 'fha-band_*.json'):
        files = sorted(BAND_STORE_DIR.glob(pat), key=lambda p: p.stat().st_mtime, reverse=True)
        if files:
            return files[0]
    return None


def load():
    try:
        s = json.loads(STATE.read_text())
    except (OSError, ValueError):
        s = {}
    s['config'] = {**DEFAULT, **s.get('config', {})}
    f = band_store_file()
    try:
        srv = json.loads(f.read_text()).get('server', {}) if f else {}
    except (OSError, ValueError, AttributeError):
        srv = {}
    for bk, fk in BAND_KEYS.items():
        if bk in srv:
            s['config'][fk] = srv[bk]
    return s


def save(s):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1))
    os.replace(tmp, STATE)
    f = band_store_file()
    if f:  # 밴드가 다시 읽을 때 같은 값이 보이도록. 밴드가 떠 있으면 다음 저장 때 밴드 쪽 값이 덮을 수 있다
        try:
            d = json.loads(f.read_text())
            d.setdefault('server', {}).update({bk: s['config'][fk] for bk, fk in BAND_KEYS.items()})
            f.write_text(json.dumps(d, ensure_ascii=False, indent=2))
        except (OSError, ValueError):
            pass
    mirror(s)


def mirror(s):
    c, j = s['config'], s.get('job')
    body = {'schema': 'fha-band.v1', 'client': 'fha2', 'steps': STEPS,
            'server': {'host': c['host'], 'memGiB': c['memGiB'], 'npuDevice': c['npu']},
            'job': j and (not j.get('session') or j.get('session') == SESSION) and {'name': j['name'], 'source': j['source'], 'phase': 'porting', 'stage': j.get('stage', ''),
                          'url': '', 'tokens': 0, 'output': 0, 'step': j.get('step', 0)},
            'updated_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    try:
        BAND.parent.mkdir(parents=True, exist_ok=True)
        BAND.write_text(json.dumps(body, ensure_ascii=False))
    except OSError:
        pass  # 상태줄은 부가 기능


def need_cfg(s):
    c = s['config']
    if not (c['host'] and c['tmpDir'] and c['workDir']):
        raise Fail('서버 설정이 없습니다: `fha.py setup --host ... --tmp /abs --work /abs` (단계 0)')
    return c


def need_job(s, claiming=False):
    if not s.get('job'):
        raise Fail('진행 중인 작업이 없습니다: `fha.py model <주소>` (단계 1)')
    owner = s['job'].get('session', '')
    if not claiming and SESSION and owner and owner != SESSION:
        raise Fail(f'{s["job"]["name"]} 작업은 다른 채팅에서 진행 중입니다. 건드리지 않습니다(이어 하려면 사용자가 요청한 뒤 `fha.py claim`)')
    return s['job']


def approved(s, kind):
    return kind in (s.get('job') or {}).get('approvals', [])


def need_approval(s, kind):
    if not approved(s, kind):
        raise Fail(f'`{kind}` 승인이 없습니다. 사용자에게 물어 "예"를 받은 뒤 `fha.py approve {kind}`')


# ---------- 검사 (순수 함수) ----------
def check_setup(host=None, mem=None, tmp=None, work=None, npu=None, friends=None, fury_user=None, hf_ns=None):
    out = {}
    if host is not None:
        if host != 'local' and not HOST_RE.match(host):
            raise Fail('host는 영문·숫자·. _ - @ 만 가능(예: furiosa-npu1, root@10.0.0.5) 또는 local')
        out['host'] = host
    if mem is not None:
        if not 1 <= mem <= 4096:
            raise Fail('메모리 상한은 1~4096(GiB)')
        out['memGiB'] = mem
    for key, v in (('tmpDir', tmp), ('workDir', work)):
        if v is not None:
            v = v.rstrip('/')
            if not PATH_RE.match(v) or '..' in v.split('/'):
                raise Fail(f'{key}는 `/`로 시작하는 절대경로(영문·숫자·/ . _ -)여야 합니다')
            out[key] = v
    if npu is not None:
        if not re.fullmatch(r'(npu\d+(,npu\d+)*)?', npu):
            raise Fail('NPU는 npu1 또는 npu1,npu3 형식')
        out['npu'] = npu
    if friends is not None:
        out['friends'] = friends == 'on'
    if fury_user is not None:
        if not re.fullmatch(r'[\w.-]*', fury_user):
            raise Fail('furyUser는 영문·숫자·_ . - 만 가능')
        out['furyUser'] = fury_user
    if hf_ns is not None:
        if not re.fullmatch(r'[\w.-]*', hf_ns):
            raise Fail('HF 네임스페이스 형식 오류')
        out['hfNamespace'] = hf_ns
    return out


def parse_source(raw):
    """허깅페이스(org/name·주소), GitHub 주소, .onnx(경로·주소) → {source, name, kind, repo}."""
    s = raw.strip()
    clean = lambda n: re.sub(r'[^\w.-]', '_', n)
    if not re.fullmatch(r'[\w./:@~+%-]+', s):
        raise Fail('주소에 쓸 수 없는 문자가 있습니다')
    if s.lower().endswith('.onnx'):
        h = re.match(r'^https://huggingface\.co/([\w.-]+/[\w.-]+)/(?:resolve|blob)/', s)  # HF 파일 주소면 원본 저장소를 기록(카탈로그 source_repo)
        return {'source': s, 'name': clean(s.rstrip('/').split('/')[-1][:-5]), 'kind': 'onnx', 'repo': h.group(1) if h else ''}
    m = re.match(r'^https?://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$', s)
    if m:
        return {'source': s, 'name': clean(m.group(2)), 'kind': 'github', 'repo': f'{m.group(1)}/{m.group(2)}'}
    m = re.match(r'^(?:https?://huggingface\.co/)?([\w.-]+/[\w.-]+?)(?:/(?:tree|blob|resolve)/.*)?/?$', s)
    if m:
        repo = m.group(1)
        return {'source': repo, 'name': clean(repo.split('/')[1]), 'kind': 'hf', 'repo': repo}
    raise Fail('허깅페이스 org/name·주소, https://github.com/... 주소, .onnx 경로만 받습니다')


def parse_npus(table):
    """`furiosa-smi status` 표의 행: | RNGD | npu1 |  0.00/47.50 GiB (0.00%) | - |"""
    out = []
    for line in table.splitlines():
        cells = [c.strip() for c in line.split('|')]
        for i, c in enumerate(cells):
            if re.fullmatch(r'npu\d+', c):
                out.append({'id': c, 'memory': re.sub(r'\s+', ' ', cells[i + 1] if i + 1 < len(cells) else '')})
                break
    return out


# ---------- 실행 (ssh 또는 local) ----------
def sh(cfg, script, timeout=60):
    if cfg['host'] == 'local':
        cmd = ['bash', '-lc', script]
    else:
        cmd = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', cfg['host'], 'bash -lc ' + shlex.quote(script)]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fail(f'{cfg["host"]} 응답 시간 초과({timeout}s)')


def sh_bytes(cfg, script):
    cmd = ['bash', '-lc', script] if cfg['host'] == 'local' else ['ssh', '-o', 'BatchMode=yes', cfg['host'], 'bash -lc ' + shlex.quote(script)]
    return subprocess.run(cmd, capture_output=True)


def dirs(c, j):
    return f'{c["tmpDir"]}/{j["name"]}', f'{c["workDir"]}/{j["name"]}'


def fury_cmd(c):
    return 'F=$(command -v fury || echo "python3 /root/.furyfriends/fury.py")'


def wrap(c, kind, raw, why):
    """kind: heavy | light | npu | plain. 공유 서버 규칙(FuryFriends)을 명령에 입힌다."""
    inner = f'bash -c {shlex.quote(raw)}'
    if kind == 'plain':
        return raw
    if c['friends']:
        flag = {'heavy': '', 'light': '--light ', 'npu': f'-x --why {shlex.quote(why or "FHA2 NPU 실행")} '}[kind]
        return f'{fury_cmd(c)}; $F run {flag}-- {inner}'
    if kind == 'light':
        return raw
    # FuryFriends가 없으면 최소한 한 번에 하나씩 (flock이 없는 환경은 그냥 실행)
    return f'L=$(command -v flock >/dev/null && echo "flock /tmp/fha2-{kind}.lock"); $L {inner}'


def env_prefix(c, j):
    cache, work = dirs(c, j)
    e = {'FHA_CACHE': cache, 'FHA_WORK': work, 'FHA_MEM_GIB': c['memGiB'], 'FHA_NPU': c['npu']}
    if c['furyUser']:
        e['FURY_USER'] = c['furyUser']
    env = ' '.join(f'export {k}={shlex.quote(str(v))};' for k, v in e.items())
    # 런타임 교체(template/overrides)가 있으면 모든 파이썬 프로세스가 읽게 앞에 둔다
    return env + f' export PYTHONPATH={shlex.quote(work + "/overrides")}${{PYTHONPATH:+:$PYTHONPATH}};'


def build_run(c, j, kind, raw, why='', tag=None):
    """원격에서 돌릴 bash 스크립트를 만든다 (순수 함수: 테스트 가능)."""
    _, work = dirs(c, j)
    body = f'{env_prefix(c, j)} {wrap(c, kind, raw, why)}'
    if not tag:
        return f'mkdir -p {work} && cd {work} && {body}'
    t = f'{work}/runs/{tag}'
    inner = f'cd {work}; echo $$ > {t}/pid; {body} > {t}/run.log 2>&1; echo $? > {t}/run.exit'  # 명령은 작업 폴더에서 실행
    return (f'mkdir -p {t} && rm -f {t}/run.exit && '
            f'(nohup $(command -v setsid) bash -c {shlex.quote(inner)} >/dev/null 2>&1 &) ; echo "시작: {t} (로그 run.log, 종료코드 run.exit)"')


# ---------- 명령 ----------
def cmd_setup(a):
    s = load()
    patch = check_setup(a.host, a.mem, a.tmp, a.work, a.npu, a.friends, a.fury_user, a.hf_ns)
    if not patch:
        print(json.dumps(s['config'], ensure_ascii=False, indent=1))
        return
    s['config'].update(patch)
    save(s)
    print('저장:', json.dumps(patch, ensure_ascii=False))


def cmd_env(a):
    s = load()
    c = s['config']
    if not c['host']:
        raise Fail('먼저 `fha.py setup --host ...`')
    d = ' '.join(x for x in (c['tmpDir'], c['workDir']) if x) or '/'
    script = ('echo "##smi"; furiosa-smi status 2>&1 | head -30; echo "##tools"; '
              'for t in fury furyfast hf python3 git; do printf "%s=" $t; command -v $t || echo -; done; '
              '[ -f /root/.furyfriends/fury.py ] && echo "fury.py=/root/.furyfriends/fury.py"; '
              'echo "##mem"; free -g | sed -n 2p; echo "cpu=$(nproc)"; echo "##disk"; '
              f'for p in {d}; do while [ ! -e "$p" ]; do p=$(dirname "$p"); done; df -h "$p" | tail -1; done; '
              'echo "##who"; whoami; ls /root/.cache 2>/dev/null | head -0')
    r = sh(c, script, 30)
    if r.returncode == 255:
        raise Fail(f'{c["host"]} 접속 실패: {r.stderr.strip().splitlines()[-1] if r.stderr.strip() else ""} → 접속 방식을 사용자와 풀어 보세요')
    out = r.stdout
    sec = {k.split('\n', 1)[0]: k.split('\n', 1)[1] if '\n' in k else '' for k in out.split('##')[1:]}
    npus = parse_npus(sec.get('smi', ''))
    tools = dict(re.findall(r'^([\w.]+)=(\S+)$', sec.get('tools', ''), re.M))
    print(f'host={c["host"]} 사용자={sec.get("who", "?").strip()} NPU={[n["id"] + " " + n["memory"] for n in npus] or "없음/읽지 못함"}')
    tools['fury'] = tools.get('fury', '-') if tools.get('fury', '-') != '-' else tools.get('fury.py', '-')
    print('도구:', ' '.join(f'{t}={"있음" if tools.get(t, "-") != "-" else "없음"}' for t in ('fury', 'furyfast', 'hf', 'python3', 'git')))
    print('메모리(GiB):', ' '.join(sec.get('mem', '?').split()))
    print('디스크:', ' | '.join(l for l in sec.get('disk', '').splitlines() if l.strip()) or '?')
    if npus and not c['npu']:
        c['npu'] = npus[0]['id']
        save(s)
        print(f'NPU 대상을 {c["npu"]}로 정했습니다(바꾸려면 setup --npu)')
    if c['friends'] and tools.get('fury', '-') == '-' and 'fury.py' not in sec.get('tools', ''):
        print('! FuryFriends 사용 중인데 서버에 fury가 없습니다 → steps/friends.md 의 설치 절차')


def hf_card(repo):
    """HF 모델 정보 한 번 조회. 실패하면 {}."""
    try:
        with urllib.request.urlopen(f'https://huggingface.co/api/models/{repo}?blobs=true', timeout=15) as r:
            d = json.load(r)
    except Exception as e:  # 네트워크·비공개·게이트: 사용자에게 알리고 계속
        return {'error': str(e)[:100]}
    size = sum(f.get('size') or 0 for f in d.get('siblings', []))
    lic = next((t[8:] for t in d.get('tags', []) if t.startswith('license:')), '')
    return {'revision': d.get('sha', ''), 'task': d.get('pipeline_tag', ''), 'library': d.get('library_name', ''),
            'license': lic, 'gated': d.get('gated', False), 'size_gib': round(size / 2**30, 2),
            'files': len(d.get('siblings', [])), 'params': (d.get('safetensors') or {}).get('total', '')}


def cmd_claim(a):
    """이 채팅으로 진행 중인 작업을 가져온다. 사용자가 그 작업을 이어 달라고 요청했을 때만 쓴다."""
    s = load()
    j = need_job(s, claiming=True)
    if not SESSION:
        raise Fail('채팅 세션 ID를 알 수 없습니다(CLAUDE_CODE_SESSION_ID)')
    j['session'] = SESSION
    save(s)
    print(f'{j["name"]} 작업을 이 채팅으로 가져왔습니다.')


def cmd_model(a):
    s = load()
    c = need_cfg(s)
    if s.get('job') and not a.force and s['job'].get('session', '') != SESSION:
        raise Fail(f'{s["job"]["name"]} 작업이 다른 채팅에서 진행 중입니다. 이 채팅에서 하려면 그 채팅에서 `fha.py end` 하거나, 여기로 가져오려면 `fha.py claim` (사용자가 요청한 경우에만)')
    if s.get('job') and not a.force and s['job'].get('session', '') == SESSION:
        raise Fail(f'{s["job"]["name"]} 작업이 진행 중입니다(한 번에 하나). 끝내려면 `fha.py end`, 바꾸려면 --force')
    p = parse_source(a.source)
    card = hf_card(p['repo']) if p['kind'] == 'hf' else {}
    job = {**p, 'session': SESSION, 'notes': (a.notes or '')[:2000], 'step': 0, 'stage': '모델 선정', 'approvals': [],
           'started': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'card': card}
    s['job'] = job
    cache, work = dirs(c, job)
    r = sh(c, f'mkdir -p {cache} {work}/runs && echo ok')
    if r.returncode:
        raise Fail(f'폴더를 만들지 못했습니다: {r.stderr.strip()[-200:]}')
    save(s)
    print(f'작업: {job["name"]} ({p["kind"]}) 캐시={cache} 작업={work}')
    if card:
        print('모델 정보:', json.dumps(card, ensure_ascii=False))
    if card.get('gated'):
        print('! 게이트 모델: 서버에서 `hf auth login`이 필요합니다(토큰은 사용자가 직접 입력)')


def cmd_stage(a):
    s = load()
    j = need_job(s)
    if a.step:
        j['step'] = STEPS.index(a.step)
    j['stage'] = a.text[:120]
    save(s)
    print(f'[{j["step"] + 1}/{len(STEPS)} {STEPS[j["step"]]}] {j["stage"]}')


def cmd_run(a):
    s = load()
    c, j = need_cfg(s), need_job(s)
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == '--' else a.cmd
    if not cmd:
        raise Fail('실행할 명령이 없습니다: `fha.py run [--light|--npu --why 사유] [--detach 이름] -- 명령`')
    kind = 'npu' if a.npu else 'light' if a.light else 'plain' if a.plain else 'heavy'
    if kind == 'npu':
        need_approval(s, 'exclusive')
        if not a.why:
            raise Fail('--npu는 --why 사유가 필요합니다')
    raw = cmd[0] if len(cmd) == 1 else shlex.join(cmd)
    script = build_run(c, j, kind, raw, a.why, a.detach)
    if a.dry:
        print(script)
        return
    r = sh(c, script, timeout=None if not a.detach else 30)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr[-2000:])
    if r.returncode:
        raise SystemExit(r.returncode)


def hf_python(local):
    """`hf` 명령이 쓰는 파이썬(그 안에 huggingface_hub가 있다). 서버의 기본 python3에는 없을 수 있다."""
    if local:
        exe = shutil.which('hf')
        return open(exe).readline().strip()[2:] if exe else sys.executable
    return '$(head -1 $(command -v hf) | sed "s/^#!//")'


def cmd_download(a):
    s = load()
    c, j = need_cfg(s), need_job(s)
    cache, _ = dirs(c, j)
    if a.via_pc:  # 비공개 저장소: 이 PC의 HF 로그인으로 받아 서버로 복사(서버의 로그인은 건드리지 않는다)
        m = re.match(r'https://huggingface\.co/([\w.-]+/[\w.-]+)/resolve/([\w.-]+)/(.+)$', j['source'])
        if not m:
            raise Fail('--via-pc는 https://huggingface.co/<org>/<name>/resolve/<rev>/<파일> 형식의 주소가 필요합니다')
        repo, rev, fn = m.groups()
        tmp = Path(tempfile.mkdtemp(prefix='fha2-dl-'))
        r = subprocess.run(['hf', 'download', repo, fn, '--revision', rev, '--local-dir', str(tmp)], capture_output=True, text=True)
        if r.returncode:
            raise Fail('PC에서 받지 못했습니다(로그인·권한 확인): ' + r.stderr.strip()[-300:])
        info = subprocess.run(['hf', 'models', 'info', repo], capture_output=True, text=True).stdout
        try:
            j['card'] = {**j.get('card', {}), 'revision': json.loads(info[info.index('{'):])['sha']}
        except (ValueError, KeyError):
            pass
        dest = f'{c["host"]}:{cache}/' if c['host'] != 'local' else f'{cache}/'
        r = subprocess.run(['scp', '-q', str(tmp / fn), dest], capture_output=True, text=True)
        if r.returncode:
            raise Fail('서버로 복사 실패: ' + r.stderr.strip()[-300:])
        shutil.rmtree(tmp, ignore_errors=True)
        save(s)
        print(f'받아서 복사: {cache}/{Path(fn).name} (리비전 {j["card"].get("revision", "?")})')
        return
    if j['kind'] == 'hf':
        raw = f'HF_HUB_ENABLE_HF_TRANSFER=1 hf download {shlex.quote(j["repo"])} --local-dir {cache} --max-workers 16'
        rev = j.get('card', {}).get('revision')
        if rev:
            raw += f' --revision {rev}'
    elif j['kind'] == 'github':
        raw = f'[ -d {cache}/src ] || git clone --depth 1 {shlex.quote(j["source"])} {cache}/src'
    else:
        raw = f'cd {cache} && (curl -fL -O {shlex.quote(j["source"])} || cp {shlex.quote(j["source"])} .)'
    a.cmd, a.npu, a.light, a.plain, a.why, a.dry = [raw], False, False, True, '', a.dry
    a.detach = 'download'
    cmd_run(a)


def cmd_status(a):
    s = load()
    c, j = s['config'], s.get('job')
    if j and SESSION and j.get('session', '') != SESSION:
        print('이 채팅에 진행 중인 작업 없음 (다른 채팅의 작업은 여기서 보이지 않습니다)')
        return
    if not j:
        print('진행 중인 작업 없음')
        return
    print(f'{j["name"]} [{j["step"] + 1}/{len(STEPS)} {STEPS[j["step"]]}] {j.get("stage", "")} 승인={j.get("approvals", [])}')
    if not c['host']:
        return
    _, work = dirs(c, j)
    r = sh(c, f'cd {work}/runs 2>/dev/null && for d in */; do d=${{d%/}}; if [ -f $d/run.exit ]; then echo "$d 종료코드=$(cat $d/run.exit)"; '
              f'elif [ -f $d/pid ] && kill -0 $(cat $d/pid) 2>/dev/null; then echo "$d 실행 중"; else echo "$d 종료 기록 없음(중단됨)"; fi; done', 20)
    print(r.stdout.strip() or '(실행 기록 없음)')


def cmd_wait(a):
    """분리 실행이 끝날 때까지 이 PC에서 기다린다. 에이전트가 Bash run_in_background로 돌리면 종료가 곧 알림이다."""
    s = load()
    c, j = need_cfg(s), need_job(s)
    t = shlex.quote(f'{dirs(c, j)[1]}/runs/{a.tag}')
    probe = (f't={t}; if [ ! -d $t ]; then echo NONE; elif [ -f $t/run.exit ]; then echo "EXIT $(cat $t/run.exit)"; '
             'elif kill -0 $(cat $t/pid 2>/dev/null) 2>/dev/null; then echo RUN; else echo GONE; fi')
    lost = gone = 0
    while True:
        try:
            state = sh(c, probe, 60).stdout.strip().split('\n')[-1]
        except subprocess.TimeoutExpired:
            state = ''
        if state == 'NONE':
            raise Fail(f'실행 기록이 없습니다: {a.tag}')
        if state.startswith('EXIT '):
            break
        lost = lost + 1 if not state else 0
        gone = gone + 1 if state == 'GONE' else 0
        if gone >= 2 or lost >= 20:  # GONE은 두 번 확인(시작·종료 순간의 틈), 접속 실패는 20번까지 버틴다
            break
        time.sleep(a.interval)
    log = sh(c, f'tail -n 15 {t}/run.log', 60).stdout.rstrip() if state else ''
    code = int(state.split()[1]) if state.startswith('EXIT ') else None
    word = ('접속 끊김(결과 모름)' if not state else '중단됨(종료 기록 없음)' if code is None
            else '완료(종료코드 0, 산출물 확인 필요)' if code == 0 else f'실패(종료코드 {code})')
    print(f'[{a.tag}] {word}\n{log}')
    if code != 0:
        raise SystemExit(1)


def cmd_approve(a):
    s = load()
    j = need_job(s)
    if a.kind not in j['approvals']:
        j['approvals'].append(a.kind)
        save(s)
    print('승인 기록:', j['approvals'])


def cmd_end(a):
    s = load()
    j = s.pop('job', None)
    if j:
        (HOME / 'jobs').mkdir(parents=True, exist_ok=True)
        (HOME / 'jobs' / f'{j["name"]}.json').write_text(json.dumps(j, ensure_ascii=False, indent=1))
    save(s)
    print('작업 종료 기록:', j['name'] if j else '없음')


# ---------- HF 업로드 ----------
HF_PY = r'''
import hashlib, json, sys
from huggingface_hub import HfApi
repo, path, dest, private = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"
h = hashlib.sha256()
with open(path, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 24), b""):
        h.update(chunk)
api = HfApi()
api.create_repo(repo, repo_type="model", exist_ok=True, private=private)
info = api.upload_file(path_or_fileobj=path, path_in_repo=dest, repo_id=repo, commit_message="Add " + dest)
print(json.dumps({"repo": repo, "commit": info.oid, "sha256": h.hexdigest(), "dest": dest,
                  "url": "https://huggingface.co/%s/resolve/%s/%s" % (repo, info.oid, dest)}))
'''


MAX_EDFS = 16  # 통 컴파일 번들은 Runnable 이 1~소수(YOLO26 통 구간 10개)
MAX_WEIGHT_BYTES = 8 << 20  # 설정에서 계산되는 작은 버퍼(rotary 등)만 허용. 가중치는 담지 않는다
INSPECT_PY = """import json,re,sys,zipfile
z=zipfile.ZipFile(sys.argv[1]); n=z.namelist(); steps=0; sources=[]
def read(m): return json.loads(z.read(m))
if "original_checkpoint.json" in n: sources.append(read("original_checkpoint.json"))
for m in ("fxbex.provenance.json","execution_plan.json"):
    if m in n:
        d=read(m); plan=d.get("execution_plan",d) or {}
        steps=max([steps]+[len(e.get("steps",[])) for e in plan.get("entries",{}).values()])
        sources.append((plan.get("source_metadata") or {}).get("checkpoint"))
def ok(c):
    return (isinstance(c,dict) and re.fullmatch(r"[\\w.-]+/[\\w.-]+",str(c.get("repo",""))) and re.fullmatch("[0-9a-f]{40}",str(c.get("revision","")))
            and isinstance(c.get("files"),dict) and c["files"] and all(re.fullmatch("[0-9a-f]{64}",str(h)) for h in c["files"].values()))
W=(".safetensors",".pt",".pt2",".pth",".bin",".ckpt",".onnx")
print(json.dumps({"edfs":sum(x.endswith((".edf",".runnable")) for x in n),"steps":steps,
    "weight_bytes":sum(i.file_size for i in z.infolist() if i.filename.startswith("weights/") or i.filename.endswith(W)),
    "original":any(map(ok,sources))}))
"""


def fragmented_reason(info):
    """게시하면 안 되는 이유(개별 커널 컴파일 산출물이거나 확인 불가). 통 컴파일이면 None. 우회 옵션은 두지 않는다."""
    if info['steps'] > 1:
        return f'개별 커널을 {info["steps"]}단계 실행 계획으로 이어 붙인 패키지(export_model/build_verified_model)'
    if not 1 <= info['edfs'] <= MAX_EDFS:
        return f'EDF/Runnable {info["edfs"]}개(통 컴파일은 1~{MAX_EDFS}개)'
    return None


def weights_reason(info):
    """.fxbx 는 가볍게: 가중치를 담지 않고 HF 원본(repo·커밋·파일 sha256)을 참조해야 한다."""
    if info['weight_bytes'] > MAX_WEIGHT_BYTES:
        return f'패키지에 가중치 파일 {info["weight_bytes"] >> 20}MiB가 들어 있습니다(원본 참조형이어야 함)'
    if not info['original']:
        return 'HF 원본 체크포인트 참조(repo·40자리 커밋·파일 sha256)가 없습니다. 받는 쪽이 가중치를 가져올 수 없습니다'
    return None


def check_package(c, path):
    """게시 전 필수. 읽을 수 없으면 거부한다."""
    if c['host'] == 'local':
        r = subprocess.run([sys.executable, '-c', INSPECT_PY, path], capture_output=True, text=True)
    else:
        r = sh(c, f'python3 -c {shlex.quote(INSPECT_PY)} {shlex.quote(path)}')
    if r.returncode:
        raise Fail('패키지를 검사할 수 없어 게시하지 않습니다: ' + r.stderr.strip()[-200:])
    info = json.loads(r.stdout.strip().splitlines()[-1])
    reasons = [x for x in (fragmented_reason(info), weights_reason(info)) if x]
    if reasons:
        raise Fail('게시 거부: ' + ' / '.join(reasons))


def require_checked(s, sha):
    if sha not in s.get('checked', []):
        raise Fail('게시 거부: 이 파일은 패키지 검사(통 컴파일·원본 가중치 참조)를 통과해 hf-upload 한 기록이 없습니다')


def cmd_hf_upload(a):
    s = load()
    c, j = need_cfg(s), need_job(s)
    need_approval(s, 'hf')
    ns = c['hfNamespace']
    repo = a.repo or (f'{ns}/{j["name"].lower()}-rngd-fxbx' if ns else '')
    if not REPO_RE.match(repo):
        raise Fail('HF 저장소가 없습니다: --repo ns/name 또는 setup --hf-ns')
    if not re.fullmatch(r'[\w.-]+', a.version):
        raise Fail('--version은 영문·숫자·_ . - 만')
    if a.via_pc and owner_of(repo) not in hf_names():
        raise Fail(f'PC의 HF 로그인으로는 {owner_of(repo)}에 올릴 수 없습니다(`fha.py accounts`로 확인)')
    check_package(c, a.file)
    dest = f'releases/{a.version}/{Path(a.file).name}'
    args = f'{shlex.quote(repo)} __FILE__ {shlex.quote(dest)} {0 if a.public else 1}'
    if a.via_pc:  # 서버의 HF 계정이 내 것이 아닐 때: 파일을 PC로 가져와 PC 로그인으로 올린다
        tmp = Path(tempfile.mkdtemp(prefix='fha2-up-'))
        src = a.file if c['host'] == 'local' else f'{c["host"]}:{a.file}'
        r = subprocess.run(['scp', '-q', src, f'{tmp}/'], capture_output=True, text=True)
        if r.returncode:
            raise Fail('파일을 PC로 가져오지 못했습니다: ' + r.stderr.strip()[-300:])
        r = subprocess.run([hf_python(True), '-c', HF_PY, repo, str(tmp / Path(a.file).name), dest, '0' if a.public else '1'],
                           capture_output=True, text=True)
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        r = sh(c, f'{hf_python(False)} -c {shlex.quote(HF_PY)} ' + args.replace('__FILE__', shlex.quote(a.file)), timeout=None)
    if r.returncode:
        raise Fail('업로드 실패(`hf auth whoami`가 내 계정인지, 아니면 --via-pc): ' + r.stderr.strip()[-300:])
    res = json.loads(r.stdout.strip().splitlines()[-1])
    j['upload'] = res
    s.setdefault('checked', []).append(res['sha256'])
    save(s)
    print(json.dumps(res, ensure_ascii=False, indent=1))


# ---------- 카탈로그 항목 ----------
def cmd_entry(a):
    """작업 정보 + 업로드 결과 + --set 으로 FuryAwesome 항목 JSON을 만든다."""
    s = load()
    j = need_job(s)
    up, card = j.get('upload'), j.get('card', {})
    if not up:
        raise Fail('업로드 결과가 없습니다: 먼저 hf-upload (단계 7)')
    require_checked(s, up['sha256'])
    model = {'name': j['name'], 'short_description': '', 'readme': '', 'category': 'Other', 'cover_url': '',
             'source_repo': j.get('repo', ''), 'source_revision': card.get('revision', ''),
             'source_license': card.get('license', ''), 'package_license': card.get('license', '')}
    release = {'version': up['dest'].split('/')[1], 'target': 'Furiosa RNGD', 'precision': 'BF16', 'sdk_version': '',
               'runtime_version': '', 'adapter': 'execution_plan', 'weights_mode': 'original_checkpoint',
               'artifact_url': up['url'], 'author_sha256': up['sha256']}
    for kv in a.set or []:
        k, _, v = kv.partition('=')
        if k in ('artifact_url', 'author_sha256'):
            raise Fail(f'{k}는 업로드 결과에서만 채웁니다')
        tgt = model if k in model else release if k in release else None
        if tgt is None:
            raise Fail(f'알 수 없는 필드 {k}: {sorted([*model, *release])}')
        tgt[k] = v
    out = HOME / 'jobs' / f'{j["name"]}.entry.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'schema_version': 1, 'model': model, 'release': release}, ensure_ascii=False, indent=1))
    print(out)


# ---------- FuryAwesome ----------
def catalog_shas(texts):
    return set(re.findall(r'"author_sha256"\s*:\s*"([0-9a-f]{64})"', ''.join(texts)))


def check_catalog(s, d):
    """아직 원격에 없는 카탈로그 항목은 모두 검사를 통과한 파일이어야 한다."""
    local = catalog_shas(f.read_text() for f in (d / 'model-catalog').glob('*.json'))
    names = git(d, 'ls-tree', '--name-only', 'origin/main', 'model-catalog/', check=False).stdout.split()
    remote = catalog_shas(git(d, 'show', f'origin/main:{n}', check=False).stdout for n in names)
    for sha in local - remote:
        require_checked(s, sha)


def awesome_dir(s, a=None):
    d = (a and getattr(a, 'dir', None)) or s['config']['awesome'].get('dir')
    if not d or not Path(d, 'scripts', 'catalog.py').exists():
        raise Fail('FuryAwesome 폴더가 없습니다: `fha.py awesome init --repo 소유자/이름` (단계 6)')
    return Path(d)


def git(d, *args, check=True):
    r = subprocess.run(['git', '-C', str(d), *args], capture_output=True, text=True)
    if check and r.returncode:
        raise Fail(f'git {" ".join(args)}: {r.stderr.strip()[-300:]}')
    return r


def cmd_awesome(a):
    s = load()
    if a.op == 'init':
        if not REPO_RE.match(a.repo or ''):
            raise Fail('--repo 소유자/이름 형식(예: myname/FuryAwesome)')
        owner, name = a.repo.split('/')
        d = Path(a.dir or Path.home() / 'FuryAwesome' / name).expanduser()
        if d.exists() and any(d.iterdir()):
            raise Fail(f'{d}가 비어 있지 않습니다(이미 만들었으면 --dir 로 다른 곳)')
        shutil.copytree(TEMPLATE, d, dirs_exist_ok=True)
        for f in d.rglob('*'):
            if f.is_file() and f.suffix in ('.md', '.html', '.json', '.yml', '.py'):
                f.write_text(f.read_text().replace('{{OWNER}}', owner).replace('{{REPO}}', name).replace('{{TITLE}}', a.title or name))
        git(d, 'init', '-q', '-b', 'main')
        subprocess.run([sys.executable, str(d / 'scripts' / 'catalog.py'), 'render'], check=True, capture_output=True)
        git(d, 'add', '-A')
        git(d, '-c', 'user.name=fha2', '-c', 'user.email=fha2@localhost', 'commit', '-qm', 'Initial FuryAwesome')
        s['config']['awesome'] = {'repo': a.repo, 'dir': str(d)}
        save(s)
        print(f'만들었습니다: {d}\n웹: https://{owner}.github.io/{name}/ (GitHub 생성·Pages 설정 후)')
        for x in account_problems(s):
            print('! ' + x)
        return
    d = awesome_dir(s, a)
    repo = s['config']['awesome'].get('repo', '')
    if a.op == 'add':
        require_checked(s, json.loads(Path(a.entry).read_text())['release']['author_sha256'])
        cmd = [sys.executable, str(d / 'scripts' / 'catalog.py'), 'add', a.entry]
        if a.usage:
            cmd += ['--usage', a.usage]
        r = subprocess.run(cmd, capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode:
            raise Fail(r.stderr.strip()[-600:])
    elif a.op == 'create':  # GitHub 저장소 만들기 + 푸시 + Pages 설정
        need_approval(s, 'awesome')
        block_accounts(s)
        check_catalog(s, d)
        vis = '--private' if a.private else '--public'
        subprocess.run(['gh', 'repo', 'create', repo, vis, '--source', str(d), '--remote', 'origin', '--push'], check=True)
        r = subprocess.run(['gh', 'api', '-X', 'POST', f'repos/{repo}/pages', '-f', 'build_type=workflow'], capture_output=True, text=True)
        print('Pages:', 'OK' if r.returncode == 0 else '이미 켜져 있거나 계정 플랜 제한: ' + r.stderr.strip()[-200:])
    elif a.op == 'push':
        need_approval(s, 'awesome')
        block_accounts(s)
        check_catalog(s, d)
        git(d, 'add', '-A')
        if git(d, 'status', '--porcelain').stdout.strip():
            git(d, '-c', 'user.name=fha2', '-c', 'user.email=fha2@localhost', 'commit', '-qm', a.message or 'Update catalog')
        git(d, 'push', 'origin', 'main')
        print('푸시 완료. 배포 확인: gh run list --repo', repo, '--workflow "Deploy GitHub Pages" --limit 1')


# ---------- FuryLab ----------
def cmd_lab(a):
    s = load()
    c, j = need_cfg(s), need_job(s)
    lab = s['config']['lab']
    if a.op == 'set':
        if not REPO_RE.match(a.repo or ''):
            raise Fail('--repo 소유자/이름')
        s['config']['lab'] = {'repo': a.repo, 'dir': str(Path(a.dir or Path.home() / 'FuryLab').expanduser())}
        save(s)
        print('FuryLab:', s['config']['lab'])
        return
    if not lab.get('dir'):
        raise Fail('FuryLab 설정이 없습니다: `fha.py lab set --repo 소유자/이름 [--dir 로컬폴더]`')
    ld = Path(lab['dir'])
    if a.op == 'export':
        _, work = dirs(c, j)
        dest = ld / j['name']
        dest.mkdir(parents=True, exist_ok=True)
        names = ' '.join(f'! -name {shlex.quote(p)}' for p in LAB_EXCLUDE if not p.endswith('/'))
        dirs_ = ' '.join(f'! -path {shlex.quote("*/" + p)}*' for p in LAB_EXCLUDE if p.endswith('/'))
        pack = f'cd {work} && find . -type f -size -2049k {names} {dirs_} -print0 | tar --null -T - -cf -'
        r = sh_bytes(c, pack)
        if r.returncode:
            raise Fail('내보내기 실패: ' + r.stderr.decode(errors='replace').strip()[-300:])
        t = subprocess.run(['tar', '-xf', '-', '-C', str(dest)], input=r.stdout, capture_output=True)
        if t.returncode:
            raise Fail('풀기 실패: ' + t.stderr.decode(errors='replace')[-300:])
        readme = dest / 'README.md'
        if not readme.exists():
            up = j.get('upload', {})
            readme.write_text(f'# {j["name"]}\n\n- 원본: {j["source"]} @ {j.get("card", {}).get("revision", "?")}\n'
                              f'- 패키지: {up.get("url", "(미게시)")}\n- 시작: {j["started"]}\n\n'
                              '## 무엇이 여기 있나\n포팅 스크립트·측정·기록. 가중치·컴파일 결과·`.fxbx`는 없습니다(HF에서 받습니다).\n\n'
                              '## 막혔던 곳과 해결\n(LESSONS.md 또는 아래에 기록)\n')
        n = sum(1 for p in dest.rglob('*') if p.is_file())
        print(f'{dest}: 파일 {n}개 (2MB 초과·가중치·패키지 제외). 푸시는 하지 않았습니다.')
        print(f'FuryLab README 표에 넣을 줄: | [`{j["name"]}/`]({j["name"]}/) | {j["source"]} | 포팅 | {j.get("upload", {}).get("url", "")} |')
    elif a.op == 'push':
        need_approval(s, 'lab')
        perm = subprocess.run(['gh', 'api', f'repos/{lab["repo"]}', '--jq', '.permissions.push'], capture_output=True, text=True).stdout.strip()
        if perm != 'true':
            raise Fail('FuryLab에 push 권한이 없습니다: 포크(`gh repo fork`) 후 그 포크로 lab set 하세요')
        br = f'fha2/{j["name"]}'
        git(ld, 'checkout', '-B', br)
        git(ld, 'add', '-A')
        git(ld, '-c', 'user.name=fha2', '-c', 'user.email=fha2@localhost', 'commit', '-qm', f'Add {j["name"]}')
        git(ld, 'push', '-u', 'origin', br)
        subprocess.run(['gh', 'pr', 'create', '--repo', lab['repo'], '--head', br, '--title', f'Add {j["name"]}', '--body', 'FHA2 정리 단계에서 올린 포팅 기록'], cwd=ld)


# ---------- 정리 ----------
def cmd_clean(a):
    s = load()
    c, j = need_cfg(s), need_job(s)
    cache, work = dirs(c, j)
    if a.op == 'list':
        r = sh(c, f'for p in {cache}/* {cache}/.[!.]* {work}/* {work}/.[!.]*; do [ -e "$p" ] && printf "%s\\t%s\\t%s\\n" "$(du -sh "$p" | cut -f1)" "$(date -r "$p" +%F)" "$p"; done; df -h {work} | tail -1', 60)
        print('크기\t수정일\t경로\n' + r.stdout.strip())
        return
    need_approval(s, 'cleanup')
    for p in a.paths:
        if not (p.startswith(cache + '/') or p.startswith(work + '/')) or '..' in p.split('/'):
            raise Fail(f'{p}: 이번 작업의 캐시·작업 폴더 밑만 지울 수 있습니다')
    q = ' '.join(shlex.quote(p) for p in a.paths)
    r = sh(c, f'df -h {work} | tail -1; for p in {q}; do if command -v lsof >/dev/null && lsof +D "$p" >/dev/null 2>&1; then echo "사용 중, 건너뜀: $p"; else rm -rf -- "$p" && echo "삭제: $p"; fi; done; df -h {work} | tail -1', 600)
    print(r.stdout.strip(), r.stderr.strip()[-300:])


# ---------- 계정 점검 ----------
def gh_names():
    """gh 로그인 이름과 소속 조직(없으면 빈 집합)."""
    r = subprocess.run(['gh', 'api', 'user', '--jq', '.login'], capture_output=True, text=True)
    if r.returncode:
        return set()
    names = {r.stdout.strip()}
    o = subprocess.run(['gh', 'api', 'user/orgs', '--jq', '.[].login'], capture_output=True, text=True)
    return names | set(o.stdout.split()) if o.returncode == 0 else names


def hf_names():
    """이 PC의 HF 로그인 이름과 조직."""
    code = 'from huggingface_hub import HfApi;w=HfApi().whoami();print(w["name"]);[print(o["name"]) for o in w.get("orgs",[])]'
    r = subprocess.run([hf_python(True), '-c', code], capture_output=True, text=True)
    return set(r.stdout.split()) if r.returncode == 0 else set()


def owner_of(repo):
    return repo.split('/')[0] if repo and '/' in repo else ''


def account_problems(s):
    """설정된 주소의 소유자와 현재 로그인이 다른 곳을 문장으로 돌려준다(빈 목록이면 이상 없음)."""
    c, out = s.get('config', {}), []
    gh = None
    for key, label in (('awesome', 'FuryAwesome'), ('lab', 'FuryLab')):
        o = owner_of(c.get(key, {}).get('repo', ''))
        if o:
            gh = gh_names() if gh is None else gh
            if not gh:
                out.append('gh 로그인이 없습니다(`gh auth login`)')
                break
            if o not in gh:
                out.append(f'{label} 저장소 소유자 {o}는 gh 로그인({", ".join(sorted(gh))})과 다릅니다: 그 계정으로 로그인하거나 저장소 주소를 바꾸세요')
    ns = c.get('hfNamespace', '')
    if ns:
        hf = hf_names()
        if not hf:
            out.append('이 PC의 HF 로그인이 없습니다(`hf auth login`)')
        elif ns not in hf:
            out.append(f'HF 네임스페이스 {ns}는 PC의 HF 로그인({", ".join(sorted(hf))})과 다릅니다')
    return out


def block_accounts(s):
    probs = account_problems(s)
    if probs:
        raise Fail('계정 불일치: ' + '; '.join(probs))


def cmd_accounts(a):
    s = load()
    probs = account_problems(s)
    print('\n'.join('! ' + x for x in probs) if probs else '계정·소유자 일치(FuryAwesome·FuryLab·HF 네임스페이스)')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='c', required=True)

    def add(name, fn, h):
        sp = sub.add_parser(name, help=h)
        sp.set_defaults(fn=fn)
        return sp
    sp = add('setup', cmd_setup, '서버·폴더 설정 저장(인자 없으면 현재값)')
    sp.add_argument('--host'); sp.add_argument('--mem', type=int); sp.add_argument('--tmp'); sp.add_argument('--work')
    sp.add_argument('--npu'); sp.add_argument('--friends', choices=['on', 'off']); sp.add_argument('--fury-user'); sp.add_argument('--hf-ns')
    add('env', cmd_env, '서버 접속·NPU·도구·디스크 점검')
    sp = add('model', cmd_model, '포팅 대상 지정(HF 정보 조회·폴더 생성)')
    sp.add_argument('source'); sp.add_argument('--notes'); sp.add_argument('--force', action='store_true')
    sp = add('stage', cmd_stage, '진행 단계 표시')
    sp.add_argument('text'); sp.add_argument('--step', choices=STEPS)
    sp = add('run', cmd_run, '서버에서 실행(FuryFriends 규칙 적용). 기본 heavy')
    sp.add_argument('--light', action='store_true'); sp.add_argument('--npu', action='store_true'); sp.add_argument('--plain', action='store_true')
    sp.add_argument('--why', default=''); sp.add_argument('--detach', metavar='TAG'); sp.add_argument('--dry', action='store_true')
    sp.add_argument('cmd', nargs=argparse.REMAINDER)
    sp = add('download', cmd_download, '모델 내려받기(분리 실행)')
    sp.add_argument('--dry', action='store_true'); sp.add_argument('--via-pc', action='store_true')
    add('status', cmd_status, '작업·실행 기록 한 줄 요약')
    sp = add('wait', cmd_wait, '분리 실행이 끝날 때까지 대기(백그라운드로 돌려 알림 받기)')
    sp.add_argument('tag'); sp.add_argument('--interval', type=float, default=30)
    sp = add('approve', cmd_approve, '사용자의 "예"를 기록')
    sp.add_argument('kind', choices=APPROVALS)
    add('end', cmd_end, '작업 종료 기록')
    add('claim', cmd_claim, '진행 중인 작업을 이 채팅으로 가져오기(사용자 요청 때만)')
    sp = add('hf-upload', cmd_hf_upload, 'HF에 .fxbx 업로드(hf 승인 필요)')
    sp.add_argument('--file', required=True); sp.add_argument('--version', required=True)
    sp.add_argument('--repo'); sp.add_argument('--public', action='store_true'); sp.add_argument('--via-pc', action='store_true')
    sp = add('entry', cmd_entry, '카탈로그 항목 JSON 생성')
    sp.add_argument('--set', action='append', metavar='키=값')
    sp = add('awesome', cmd_awesome, 'FuryAwesome 만들기·등록·푸시')
    sp.add_argument('op', choices=['init', 'add', 'create', 'push'])
    sp.add_argument('--repo'); sp.add_argument('--dir'); sp.add_argument('--title'); sp.add_argument('--entry'); sp.add_argument('--usage')
    sp.add_argument('--private', action='store_true'); sp.add_argument('--message')
    sp = add('lab', cmd_lab, 'FuryLab 설정·산출물 내보내기·푸시')
    sp.add_argument('op', choices=['set', 'export', 'push']); sp.add_argument('--repo'); sp.add_argument('--dir')
    sp = add('clean', cmd_clean, '서버 정리: list 후 사용자 승인 → rm')
    sp.add_argument('op', choices=['list', 'rm']); sp.add_argument('paths', nargs='*')
    add('accounts', cmd_accounts, 'gh·HF 로그인과 설정된 저장소 소유자 비교')
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == '__main__':
    main()
