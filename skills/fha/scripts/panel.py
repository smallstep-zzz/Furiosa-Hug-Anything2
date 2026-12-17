#!/usr/bin/env python3
"""FHA2 패널: 설정·FuryFast 선택을 OpenUI 화면으로 받는다(미리보기 패널에서 연다). 표준 라이브러리만 사용.

사용법: `panel.py serve [--port 18950] [--furyfast http://127.0.0.1:<포트>]` (계속 떠 있으므로 분리 실행)
  화면: http://127.0.0.1:<포트>/?kind=setup   (서버 설정: host·메모리·캐시·작업 폴더·FuryFriends)
        http://127.0.0.1:<포트>/?kind=quant   (FuryFast 양자화 선택, --furyfast 필요)
저장은 fha.py 와 같은 규칙을 쓴다: 설정은 `fha.py setup`, 양자화 선택은 FuryFast 설정 + 작업 폴더의 choice.json.
"""
import argparse
import json
import shlex
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fha  # noqa: E402  (상태·설정 검사·작업 폴더 규칙을 그대로 쓴다)

UI = HERE.parent / 'ui'
FURYFAST = {'url': ''}


def lit(s):
    """OpenUI Lang 문자열 리터럴(JSON 문자열과 같은 이스케이프)."""
    return json.dumps(str(s), ensure_ascii=False)


def state(name, value):
    """화면 상태(`$이름`)의 기본값. 입력칸은 이 상태에 묶여야 저장할 때 formState에 값이 실린다."""
    return f'${name} = {lit(value)}'


def field(name, label, placeholder, typ, rules, value):
    return f'f_{name} = FormControl({lit(label)}, Input({lit(name)}, {lit(placeholder)}, {lit(typ)}, {rules}, ${name}))', state(name, value)


def select(name, label, value, on='사용함', off='사용 안 함'):
    opts = f'[SelectItem("on", {lit(on)}), SelectItem("off", {lit(off)})]'
    v = 'on' if value else 'off'
    return f'f_{name} = FormControl({lit(label)}, Select({lit(name)}, {opts}, "", null, ${name}))', state(name, v)


def assemble(root, parts, save_label):
    """parts: [(본문 줄, 상태 줄), ...]. 화면 상태 줄을 먼저 두고 본문을 잇는다."""
    body = [p[0] for p in parts]
    states = [p[1] for p in parts]
    return '\n'.join([*states, *root, *body, f'save = Button({lit(save_label)}, @ToAssistant({lit(save_label)}))'])


def setup_program():
    c = fha.load()['config']
    fields = [
        field('host', 'ssh 호스트', '별칭 또는 user@host (local 이면 이 PC)', 'text', '{required: true}', c['host']),
        field('memGiB', '무거운 작업 메모리 상한(GiB)', '80', 'number', '{required: true, min: 1}', c['memGiB']),
        field('tmpDir', '캐시 폴더(모델·대용량 파일)', '/root/.cache/FHA', 'text', '{required: true}', c['tmpDir']),
        field('workDir', '작업 폴더(모델 이름 폴더가 그 밑에 생김)', '/root/FHA', 'text', '{required: true}', c['workDir']),
        select('friends', '공유 NPU 서버(FuryFriends) 사용', c['friends']),
    ]
    names = ['f_host', 'f_memGiB', 'f_tmpDir', 'f_workDir', 'f_friends']
    root = [f'root = Form("setup", Buttons([save]), [{", ".join(names)}])']
    return assemble(root, fields, '저장')


def quant_program():
    if not FURYFAST['url']:
        return 'root = TextContent("FuryFast 주소가 없습니다. panel.py serve --furyfast <주소> 로 다시 여세요.")'
    with urllib.request.urlopen(FURYFAST['url'] + '/api/quant', timeout=10) as r:
        v = json.loads(r.read())
    if v.get('empty'):
        return 'root = TextContent("FuryFast에 모델 양자화 표가 아직 없습니다. 모델을 먼저 올린 뒤 다시 여세요.")'
    st = v['settings']
    info = f'{v["exec"]["reason"]} · 카드 기준 목표 {v["card_target_gib"]:.0f}GiB'
    fields = [
        field('target_gib', '목표 NPU 메모리(GiB)', '42', 'number', '{required: true, min: 1}', st['target_gib']),
        field('avail_gib', '가용 메모리(GiB)', '100', 'number', '{required: true, min: 1}', st['avail_gib']),
        select('allow_4bit', '4bit(MXFP4) 양자화 허용', st['allow_4bit']),
        select('allow_host', '호스트 메모리로 내리기 허용', st['allow_host']),
        select('drop_mtp', 'MTP 가중치 버리기', st['drop_mtp']),
        select('drop_vision', '비전 가중치 버리기', st['drop_vision']),
        select('shipped_only', '출시된 양자화 방식만 사용', st['shipped_only']),
    ]
    names = ['f_target_gib', 'f_avail_gib', 'f_allow_4bit', 'f_allow_host', 'f_drop_mtp', 'f_drop_vision', 'f_shipped_only']
    root = ['root = Card([info, form])', f'info = TextContent({lit(info)})',
            f'form = Form("quant", Buttons([save]), [{", ".join(names)}])']
    return assemble(root, fields, '선택 저장')


def num(v):
    return float(v) if '.' in str(v) else int(v)


def submit(body):
    """화면의 formState를 받아 저장한다. 실패하면 {'error': ...} (화면에 그대로 보인다)."""
    kind = body.get('kind')
    v = {k.lstrip('$'): x for k, x in (body.get('formState') or {}).items()}   # 화면 상태 이름은 $가 붙어 온다
    if kind == 'setup':
        friends = 'on' if v.get('friends') == 'on' else 'off'
        patch = fha.check_setup(v.get('host'), int(v['memGiB']), v.get('tmpDir'), v.get('workDir'), None, friends)
        s = fha.load()
        s['config'].update(patch)
        fha.save(s)
        return {'saved': patch}
    if kind == 'quant':
        settings = dict(target_gib=num(v['target_gib']), avail_gib=num(v['avail_gib']),
                        allow_4bit=v.get('allow_4bit') == 'on', allow_host=v.get('allow_host') == 'on',
                        drop_mtp=v.get('drop_mtp') == 'on', drop_vision=v.get('drop_vision') == 'on',
                        shipped_only=v.get('shipped_only') == 'on')
        req = urllib.request.Request(FURYFAST['url'] + '/api/quant/settings', data=json.dumps(settings).encode(),
                                     headers={'X-FuryFast': '1', 'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=60) as r:
            plan = json.loads(r.read())
        s = fha.load()
        c, j = s['config'], fha.need_job(s)
        work = fha.dirs(c, j)[1]
        choice = {'quant': 'furyfast', 'settings': settings, 'exec': plan.get('exec'), 'at': time.strftime('%Y-%m-%dT%H:%M:%S')}
        # choice.json 은 서버의 작업 폴더에 둔다(단계 2가 읽는다). 로컬·ssh 모두 fha.py 와 같은 경로로 쓴다
        script = f'mkdir -p {work} && printf %s {shlex.quote(json.dumps(choice, ensure_ascii=False))} > {work}/choice.json'
        r = fha.sh_bytes(c, script)
        if r.returncode:
            raise ValueError('choice.json 저장 실패: ' + r.stderr.decode(errors='replace')[-300:])
        return {'saved': settings, 'choice': f'{work}/choice.json'}
    raise ValueError(f'알 수 없는 화면: {kind}')


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, ctype, data):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, 'application/json; charset=utf-8', json.dumps(obj, ensure_ascii=False).encode())

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ('/', '/index.html'):
            return self._send(200, 'text/html; charset=utf-8', (UI / 'index.html').read_bytes())
        if u.path.startswith('/vendor/'):
            f = (UI / u.path.lstrip('/')).resolve()
            if UI in f.parents and f.is_file():
                ctype = 'text/css' if f.suffix == '.css' else 'application/javascript'
                return self._send(200, ctype, f.read_bytes())
            return self._send(404, 'text/plain', b'not found')
        if u.path == '/api/program':
            kind = parse_qs(u.query).get('kind', ['setup'])[0]
            try:
                prog = setup_program() if kind == 'setup' else quant_program()
            except (OSError, ValueError, fha.Fail) as e:
                prog = f'root = TextContent({lit(str(e))})'
            return self._json({'program': prog})
        self._send(404, 'text/plain', b'not found')

    def do_POST(self):
        if urlparse(self.path).path != '/api/submit':
            return self._send(404, 'text/plain', b'not found')
        try:
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            self._json(submit(body))
        except (SystemExit, KeyError, ValueError, OSError) as e:
            self._json({'error': str(e)}, 400)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('cmd', choices=['serve'])
    p.add_argument('--port', type=int, default=18950)
    p.add_argument('--furyfast', default='', help='FuryFast 서버 주소(ssh 터널 뒤의 http://127.0.0.1:<포트>)')
    a = p.parse_args()
    FURYFAST['url'] = a.furyfast.rstrip('/')
    srv = ThreadingHTTPServer(('127.0.0.1', a.port), Handler)
    print(f'패널: http://127.0.0.1:{a.port}/?kind=setup', flush=True)
    if FURYFAST['url']:
        print(f'양자화 선택: http://127.0.0.1:{a.port}/?kind=quant', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
