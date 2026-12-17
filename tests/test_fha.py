"""FHA2 오프라인 테스트: python3 -m unittest discover -s tests -v   (NPU·네트워크·ssh 불필요, host=local로 흉내)"""
import zipfile
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'skills' / 'fha' / 'scripts'
TMP = tempfile.mkdtemp(prefix='fha2test-')
os.environ['FHA2_HOME'] = f'{TMP}/home'
os.environ['FHA_BAND_FILE'] = f'{TMP}/band.json'
os.environ['FHA_BAND_STORE_DIR'] = f'{TMP}/store'
sys.path.insert(0, str(SCRIPTS))
import fha  # noqa: E402
import hook  # noqa: E402


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        fha.main(list(argv))
    return out.getvalue()


def fails(*argv):
    with contextlib.redirect_stdout(io.StringIO()):
        with unittest.TestCase().assertRaises(SystemExit) as cm:
            fha.main(list(argv))
    return str(cm.exception)


class Pure(unittest.TestCase):
    def test_parse_source(self):
        self.assertEqual(fha.parse_source('Qwen/Qwen3-8B')['kind'], 'hf')
        self.assertEqual(fha.parse_source('https://huggingface.co/a/b/tree/main')['repo'], 'a/b')
        self.assertEqual(fha.parse_source('https://github.com/o/r.git')['name'], 'r')
        self.assertEqual(fha.parse_source('/x/y/m.onnx')['name'], 'm')
        self.assertEqual(fha.parse_source('https://huggingface.co/o/n/resolve/main/m.onnx')['repo'], 'o/n')
        for bad in ('a b', 'x;rm -rf /', '$(id)', 'justaword'):
            with self.assertRaises(SystemExit):
                fha.parse_source(bad)

    def test_only_whole_compiled_is_publishable(self):
        self.assertIsNone(fha.fragmented_reason({'edfs': 1, 'steps': 0}))
        self.assertIsNone(fha.fragmented_reason({'edfs': 10, 'steps': 0}))
        for bad in ({'edfs': 119, 'steps': 130}, {'edfs': 5, 'steps': 5}, {'edfs': 40, 'steps': 0}, {'edfs': 0, 'steps': 0}):
            self.assertIsNotNone(fha.fragmented_reason(bad), bad)
        with self.assertRaises(fha.Fail):
            fha.require_checked({}, 'a' * 64)
        fha.require_checked({'checked': ['a' * 64]}, 'a' * 64)

    def test_package_must_not_carry_weights(self):
        ok = {'weight_bytes': 1024, 'original': True}
        self.assertIsNone(fha.weights_reason(ok))
        self.assertIsNotNone(fha.weights_reason({**ok, 'weight_bytes': 100 << 20}))
        self.assertIsNotNone(fha.weights_reason({**ok, 'original': False}))
        # 검사 스크립트를 실제 zip에 돌려 본다
        ref = {'repo': 'o/n', 'revision': 'a' * 40, 'files': {'model.safetensors': 'b' * 64}}
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'x.fxbx'
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('edfs/k.edf', 'x')
                z.writestr('weights/model.safetensors', 'w' * 100)
                z.writestr('original_checkpoint.json', json.dumps(ref))
            r = subprocess.run([sys.executable, '-c', fha.INSPECT_PY, str(p)], capture_output=True, text=True)
            self.assertEqual(json.loads(r.stdout), {'edfs': 1, 'steps': 0, 'weight_bytes': 100, 'original': True}, r.stderr)

    def test_runtime_override_reaches_child_processes(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'ov').mkdir()
            shutil.copy(Path(fha.__file__).parent.parent / 'template/overrides/sitecustomize.py', t / 'ov')
            (t / 'lib.py').write_text('def f(x):\n    if x < 0: raise ValueError("bad")\n    return x\n')
            (t / 'ov/fix_f.py').write_text("from fha_override import replace\n@replace('lib', 'f')\n"
                                           "def new(original, x):\n    return original(max(x, 0))\n")
            env = {**os.environ, 'PYTHONPATH': f'{t}/ov{os.pathsep}{t}'}
            child = 'import subprocess,sys;subprocess.run([sys.executable,"-c","import lib;print(lib.f(-1))"])'
            r = subprocess.run([sys.executable, '-c', child], capture_output=True, text=True, env=env)
            self.assertEqual(r.stdout.strip(), '0', r.stderr)
            self.assertIn('FHA override 호출: lib.f', r.stderr)
            (t / 'ov/fix_f.py').write_text('import no_such_module\n')
            r = subprocess.run([sys.executable, '-c', 'print("ran")'], capture_output=True, text=True, env=env)
            self.assertEqual((r.returncode, r.stdout), (70, ''), r.stderr)

    def test_account_problems(self):
        s = {'config': {'awesome': {'repo': 'me/FA'}, 'hfNamespace': 'me'}}
        old = fha.gh_names, fha.hf_names
        try:
            fha.gh_names, fha.hf_names = lambda: {'me', 'org'}, lambda: {'me'}
            self.assertEqual(fha.account_problems(s), [])
            fha.gh_names, fha.hf_names = lambda: {'other'}, lambda: {'other'}
            self.assertEqual(len(fha.account_problems(s)), 2)
            fha.gh_names = lambda: set()
            self.assertIn('gh 로그인이 없습니다', fha.account_problems(s)[0])
        finally:
            fha.gh_names, fha.hf_names = old

    def test_setup_checks(self):
        self.assertEqual(fha.check_setup(host='local', tmp='/a/b/')['tmpDir'], '/a/b')
        for kw in ({'host': 'a b'}, {'tmp': 'rel/path'}, {'tmp': '/a/../b'}, {'mem': 0}, {'npu': 'gpu1'}, {'tmp': '/a b'}):
            with self.assertRaises(SystemExit):
                fha.check_setup(**kw)

    def test_band_is_source_of_truth(self):
        store = Path(TMP) / 'store'
        store.mkdir(exist_ok=True)
        f = store / 'fha-band_fha-local-x.json'
        f.write_text(json.dumps({'server': {'host': 'b1', 'memGiB': 100, 'tmpDir': '/t', 'workDir': '/w', 'furyfriends': False, 'npuDevice': 'npu3'}}))
        s = fha.load()
        self.assertEqual((s['config']['host'], s['config']['memGiB'], s['config']['friends'], s['config']['npu']), ('b1', 100, False, 'npu3'))
        fha.save(s)  # 밴드 파일에도 같은 값으로 남는다
        self.assertEqual(json.loads(f.read_text())['server']['furyfriends'], False)
        f.unlink()

    def test_parse_npus(self):
        t = '| RNGD | npu1 |  0.00/47.50 GiB   (0.00%) | - |\n| header |\n| RNGD | npu3 | 1/47 GiB | - |'
        self.assertEqual([n['id'] for n in fha.parse_npus(t)], ['npu1', 'npu3'])

    def test_build_run(self):
        c = {**fha.DEFAULT, 'host': 'h', 'tmpDir': '/c', 'workDir': '/w', 'friends': True, 'furyUser': 'kim'}
        j = {'name': 'M'}
        heavy = fha.build_run(c, j, 'heavy', 'python build.py "a b"', '', None)
        self.assertIn('$F run -- bash -c', heavy)
        self.assertIn('FURY_USER=kim', heavy)
        self.assertIn('--light -- bash', fha.build_run(c, j, 'light', 'x', '', None))
        self.assertIn('-x --why', fha.build_run(c, j, 'npu', 'x', 'bench', None))
        det = fha.build_run(c, j, 'heavy', 'x', '', 'compile')
        self.assertIn('run.exit', det)
        self.assertIn('setsid', det)
        off = fha.build_run({**c, 'friends': False}, j, 'heavy', 'x', '', None)
        self.assertIn('flock /tmp/fha2-heavy.lock', off)
        self.assertNotIn('fury', off.replace('FURY_USER', ''))


class Hooks(unittest.TestCase):
    job = {'job': {'name': 'M', 'approvals': [], 'session': 'S1'}, 'config': {'friends': True}}

    def test_idle_does_nothing(self):
        self.assertIsNone(hook.decide('git push origin main', {}, 'S1'))
        self.assertIsNotNone(hook.decide('hf auth login --token hf_' + 'a' * 30, {}, 'S1'))  # 비밀값은 항상 차단

    def test_publish_needs_approval(self):
        self.assertIn('HF', hook.decide('hf upload ns/x notes.txt', self.job, 'S1'))
        ok = {**self.job, 'job': {'name': 'M', 'approvals': ['hf'], 'session': 'S1'}}
        self.assertIsNotNone(hook.decide('hf upload ns/x file.fxbx', ok, 'S1'))
        self.assertIsNotNone(hook.decide('hf upload ns/x file.fxbx', {}, 'S1'))
        self.assertIsNone(hook.decide('hf upload ns/x notes.txt', ok, 'S1'))
        self.assertIsNone(hook.decide('python3 fha.py hf-upload --file f', self.job, 'S1'))
        self.assertIsNotNone(hook.decide('git push origin main', self.job, 'S1'))
        self.assertIsNone(hook.decide('git push origin main', {**self.job, 'job': {'name': 'M', 'approvals': ['lab']}}, 'S1'))

    def test_heavy_and_exclusive(self):
        self.assertIsNotNone(hook.decide('ssh h "python -c \'import x; x.build_whole()\'"', self.job, 'S1'))
        self.assertIsNone(hook.decide('ssh h "fury run -- python build_whole.py"', self.job, 'S1'))
        self.assertIsNone(hook.decide('grep build_whole notes.md', self.job, 'S1'))
        self.assertIsNone(hook.decide('python3 fha.py run -- python build_whole.py', self.job, 'S1'))
        self.assertIsNotNone(hook.decide('fury run -x --why bench -- python a.py', self.job, 'S1'))
        self.assertIsNone(hook.decide('fury run -x --why bench -- python a.py', {**self.job, 'job': {'name': 'M', 'approvals': ['exclusive']}}, 'S1'))

    def test_cli_json(self):
        p = subprocess.run([sys.executable, str(SCRIPTS / 'hook.py'), 'bash'], input=json.dumps({'tool_input': {'command': 'hf upload a b'}}),
                           capture_output=True, text=True, env={**os.environ, 'FHA2_HOME': TMP + '/hook'})
        self.assertEqual(p.stdout, '')  # 상태 없으면 통과
        Path(TMP, 'hook').mkdir(exist_ok=True)
        Path(TMP, 'hook', 'state.json').write_text(json.dumps(self.job))
        mine = {**os.environ, 'FHA2_HOME': TMP + '/hook', 'CLAUDE_CODE_SESSION_ID': 'S1'}
        other = {**os.environ, 'FHA2_HOME': TMP + '/hook', 'CLAUDE_CODE_SESSION_ID': 'S2'}
        p = subprocess.run([sys.executable, str(SCRIPTS / 'hook.py'), 'bash'], input=json.dumps({'tool_input': {'command': 'hf upload a b'}}),
                           capture_output=True, text=True, env=mine)
        self.assertEqual(json.loads(p.stdout)['hookSpecificOutput']['permissionDecision'], 'deny')
        # 다른 채팅(S2)에는 이 작업의 규칙도 안내도 보이지 않는다
        p = subprocess.run([sys.executable, str(SCRIPTS / 'hook.py'), 'bash'], input=json.dumps({'tool_input': {'command': 'hf upload a b'}}),
                           capture_output=True, text=True, env=other)
        self.assertEqual(p.stdout, '')
        p = subprocess.run([sys.executable, str(SCRIPTS / 'hook.py'), 'session'], input='{}', capture_output=True, text=True, env=mine)
        self.assertIn('FHA2', p.stdout)
        p = subprocess.run([sys.executable, str(SCRIPTS / 'hook.py'), 'session'], input='{}', capture_output=True, text=True, env=other)
        self.assertEqual(p.stdout, '')


class Flow(unittest.TestCase):
    """host=local 로 전체 흐름(설정→작업→실행→승인→FuryAwesome→FuryLab→정리)을 흉내낸다."""
    @classmethod
    def setUpClass(cls):
        cls.base = Path(TMP) / 'srv'
        run('setup', '--host', 'local', '--tmp', f'{cls.base}/cache', '--work', f'{cls.base}/work', '--friends', 'off', '--hf-ns', 'me')

    def test_flow(self):
        run('model', '/x/tiny.onnx', '--notes', 'test')
        self.assertIn('tiny', run('status'))
        self.assertIn('한 번에 하나', fails('model', '/x/other.onnx'))
        # 실행: plain / heavy(flock) / detach
        out = run('run', '--plain', '--', 'echo hi && pwd')
        self.assertIn('hi', out)
        self.assertIn('tiny', out)
        run('run', '--detach', 't1', '--', 'pwd > cwd.txt; echo done')
        for _ in range(50):
            if '종료코드=0' in run('status'):
                break
            time.sleep(0.1)
        self.assertIn('t1 종료코드=0', run('status'))
        self.assertTrue((self.base / 'work' / 'tiny' / 'cwd.txt').read_text().strip().endswith('work/tiny'))  # 작업 폴더에서 실행
        self.assertIn('exclusive', fails('run', '--npu', '--why', 'x', '--', 'true'))
        # 승인 없이 업로드·FuryAwesome 생성 불가
        self.assertIn('hf', fails('hf-upload', '--file', '/x.fxbx', '--version', 'v1'))
        self.assertIn('awesome', fails('awesome', 'push'))
        # 지울 수 없는 경로
        run('approve', 'cleanup')
        self.assertIn('이번 작업', fails('clean', 'rm', '/etc/passwd'))
        self.assertIn('이번 작업', fails('clean', 'rm', f'{self.base}/work/tiny/../x'))
        # 업로드 결과가 있다고 보고 항목 생성 → 내 FuryAwesome 등록
        s = fha.load()
        sha = 'a' * 64
        s['job']['upload'] = {'dest': 'releases/v1/tiny.fxbx', 'sha256': sha,
                              'url': f'https://huggingface.co/me/tiny-rngd-fxbx/resolve/{"b" * 40}/releases/v1/tiny.fxbx'}
        s['job']['repo'] = 'org/tiny'
        s['job']['card'] = {'revision': 'c' * 40, 'license': 'apache-2.0'}
        fha.save(s)
        self.assertIn('게시 거부', fails('entry'))  # 통 컴파일 검사를 거치지 않은 업로드는 항목을 못 만든다
        s['checked'] = [sha]
        fha.save(s)
        entry = Path(run('entry', '--set', 'category=vision', '--set', 'sdk_version=2026.4.0', '--set', 'runtime_version=0.10',
                         '--set', 'short_description=tiny model').strip())
        d = Path(TMP) / 'FA'
        run('awesome', 'init', '--repo', 'me/FuryAwesome', '--dir', str(d), '--title', 'My Awesome')
        self.assertIn('me.github.io/X', run('awesome', 'init', '--repo', 'me/X', '--dir', str(Path(TMP) / 'FA2')))
        self.assertIn('등록', run('awesome', 'add', '--entry', str(entry), '--dir', str(d)))
        readme = (d / 'README.md').read_text()
        self.assertIn('tiny', readme)
        self.assertIn('sha256sum -c', readme)
        cat = json.loads((d / 'site' / 'catalog.json').read_text())
        self.assertEqual(cat['source'], 'me/FuryAwesome')
        self.assertEqual(cat['models'][0]['category_label'], '컴퓨터 비전')
        self.assertEqual(subprocess.run([sys.executable, str(d / 'scripts' / 'catalog.py'), 'check'], capture_output=True).returncode, 0)
        # 같은 버전에 다른 해시 → 거부
        s = fha.load(); s['checked'] = [sha, 'd' * 64]; fha.save(s)
        bad = json.loads(entry.read_text())
        bad['release']['author_sha256'] = 'd' * 64
        (Path(TMP) / 'bad.json').write_text(json.dumps(bad))
        r = subprocess.run([sys.executable, str(d / 'scripts' / 'catalog.py'), 'add', str(Path(TMP) / 'bad.json')], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        # FuryLab: 큰 파일·가중치 제외
        work = self.base / 'work' / 'tiny'
        (work / 'port.py').write_text('print(1)')
        (work / 'model.fxbx').write_bytes(b'x' * 10)
        (work / 'w.safetensors').write_bytes(b'x')
        (work / 'big.log').write_bytes(b'x' * (3 * 1024 * 1024))
        run('lab', 'set', '--repo', 'me/FuryLab', '--dir', str(Path(TMP) / 'lab'))
        if shutil.which('rsync'):
            self.assertIn('FuryLab README', run('lab', 'export'))
            names = {p.name for p in (Path(TMP) / 'lab' / 'tiny').rglob('*') if p.is_file()}
            self.assertIn('port.py', names)
            self.assertNotIn('model.fxbx', names)
            self.assertNotIn('w.safetensors', names)
            self.assertNotIn('big.log', names)
        # 정리: 이 작업 폴더 밑만 삭제
        run('clean', 'rm', f'{work}/port.py')
        self.assertFalse((work / 'port.py').exists())
        run('end')
        self.assertIn('없음', run('status'))


class Template(unittest.TestCase):
    def test_validate(self):
        sys.path.insert(0, str(ROOT / 'skills' / 'fha' / 'template' / 'furyawesome' / 'scripts'))
        import catalog
        self.assertIn('schema_version=1', catalog.validate({})[0])
        self.assertEqual(catalog.category_key('LLM'), 'decision')
        self.assertEqual(catalog.category_key('whatever'), 'other')


if __name__ == '__main__':
    unittest.main()
