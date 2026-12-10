#!/usr/bin/env python3
"""{{TITLE}} 카탈로그 관리: add | render | check (표준 라이브러리만).

  python scripts/catalog.py add entry.json [--usage usage.json]   모델 등록(검증 후 README·웹 갱신)
  python scripts/catalog.py render                                README 표와 site/catalog.json 재생성
  python scripts/catalog.py check                                 형식 검증 + 생성물이 최신인지(CI용)

entry.json = {"schema_version":1, "model":{...9개}, "release":{...9개}}  (FuryAwesome 공통 형식)
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = '{{OWNER}}/{{REPO}}'
START, END = '<!-- furyawesome:models:start -->', '<!-- furyawesome:models:end -->'
CATEGORIES = {'image': '이미지 생성', 'vision': '컴퓨터 비전', '3d': '3D 생성', 'decision': '언어모델',
              'embedding': '임베딩', 'audio': '오디오', 'upscale': '초해상화', 'other': '기타'}
ALIASES = {'llm': 'decision', 'language': 'decision', 'text': 'decision', 'detection': 'vision', 'ocr': 'vision'}
MODEL_FIELDS = {'name', 'short_description', 'readme', 'category', 'source_repo', 'source_revision',
                'source_license', 'package_license', 'cover_url'}
RELEASE_FIELDS = {'version', 'target', 'precision', 'sdk_version', 'runtime_version', 'adapter', 'weights_mode',
                  'artifact_url', 'author_sha256'}
SECRET = re.compile(r'(hf_[A-Za-z0-9]{20,}|github_pat_\w{20,}|gh[pousr]_[A-Za-z0-9]{20,})')


def category_key(value):
    k = value.strip().lower()
    k = ALIASES.get(k, k)
    return k if k in CATEGORIES else 'other'


def validate(payload):
    """오류 문장 목록. 비어 있으면 통과."""
    if not isinstance(payload, dict) or set(payload) != {'schema_version', 'model', 'release'} or payload['schema_version'] != 1:
        return ['schema_version=1 과 model, release 만 있어야 합니다']
    m, r = payload['model'], payload['release']
    if not isinstance(m, dict) or not isinstance(r, dict) or set(m) != MODEL_FIELDS or set(r) != RELEASE_FIELDS:
        return [f'필드 불일치. model={sorted(MODEL_FIELDS)} release={sorted(RELEASE_FIELDS)}']
    errs = []
    if not all(isinstance(v, str) for v in [*m.values(), *r.values()]):
        errs.append('모든 값은 문자열')
    else:
        if not re.fullmatch(r'[A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*', m['source_repo']):
            errs.append('source_repo는 소유자/이름')
        if not re.fullmatch(r'[0-9a-f]{40}', m['source_revision']):
            errs.append('source_revision은 40자리 커밋(원본을 고정)')
        if not re.fullmatch(r'[0-9a-f]{64}', r['author_sha256']):
            errs.append('author_sha256은 64자리 해시')
        if not m['source_license'].strip() or not m['package_license'].strip():
            errs.append('원본·패키지 라이선스가 모두 필요')
        if not re.fullmatch(r'https://huggingface\.co/[\w.-]+/[\w.-]+/resolve/[0-9a-f]{40}/[\w./-]+\.fxb(?:x|ex)', r['artifact_url']) \
                or '..' in r['artifact_url']:
            errs.append('artifact_url은 HF의 고정 커밋 resolve 주소(.fxbx)')
        if not m['name'].strip() or not r['version'].strip():
            errs.append('name, version 필요')
        if SECRET.search(json.dumps(payload)):
            errs.append('토큰처럼 보이는 문자열이 있습니다')
    return errs


def usage_for(e):
    """실제 FXBX 사용법(복사해 실행). 게시 전에 서버에서 이 명령 그대로 실행해 확인한다."""
    r = e['release']
    fn = r['artifact_url'].rsplit('/', 1)[-1]
    return {
        'download': f'curl -L -o {fn} "{r["artifact_url"]}"\necho "{r["author_sha256"]}  {fn}" | sha256sum -c -',
        'setup': 'python -m venv fury\nsource fury/bin/activate\npython -m pip install --upgrade fxbx',
        'run': f'fxbx inspect {fn}\nfxbx run {fn} --sample',
        'serve': f'fxbx serve {fn} --port 8000',
    }


def read_all():
    items = []
    for f in sorted((ROOT / 'model-catalog').glob('*.json')):
        items += json.loads(f.read_text())
    items.sort(key=lambda x: (x['published_on'], x['entry']['model']['name']), reverse=True)
    return items


def flat(item):
    m, r = item['entry']['model'], item['entry']['release']
    return {'name': m['name'], 'category': category_key(m['category']), 'category_label': CATEGORIES[category_key(m['category'])],
            'short_description': m['short_description'], 'readme': m['readme'], 'source_repo': m['source_repo'],
            'source_revision': m['source_revision'], 'source_license': m['source_license'],
            'package_license': m['package_license'], 'version': r['version'], 'precision': r['precision'],
            'sdk_version': r['sdk_version'], 'runtime_version': r['runtime_version'], 'artifact_url': r['artifact_url'],
            'sha256': r['author_sha256'], 'published_on': item['published_on'], 'usage': item['usage']}


def esc(t):
    return t.replace('|', '\\|').replace('\n', ' ')


def render_readme(text, models):
    rows = ['| 모델 | 용도 | 버전 | 게시일 | 정밀도 / SDK | 라이선스 | 다운로드 |', '| --- | --- | --- | --- | --- | --- | --- |']
    for x in models:
        rows.append(f'| [{esc(x["name"])}](https://huggingface.co/{x["source_repo"]}) | {x["category_label"]} | {esc(x["version"])} | '
                    f'{x["published_on"]} | {esc(x["precision"])} / {esc(x["sdk_version"])} | {esc(x["package_license"])} | '
                    f'[모델 파일]({x["artifact_url"]}) |')
    body = '\n'.join(rows) if models else '아직 등록된 모델이 없습니다.'
    details = '\n\n'.join(
        f'<details><summary>{esc(x["name"])} 사용법</summary>\n\n```bash\n{x["usage"]["download"]}\n{x["usage"]["setup"]}\n{x["usage"]["run"]}\n```\n\n</details>'
        for x in models)
    block = f'{START}\n\n{body}\n\n{details}\n\n{END}'
    pat = re.compile(re.escape(START) + r'.*?' + re.escape(END), re.S)
    return pat.sub(lambda _: block, text) if pat.search(text) else text + '\n' + block + '\n'


def outputs():
    models = [flat(i) for i in read_all()]
    readme = render_readme((ROOT / 'README.md').read_text(), models)
    cat = json.dumps({'schema_version': 1, 'source': REPO, 'models': models}, ensure_ascii=False, indent=1) + '\n'
    return {ROOT / 'README.md': readme, ROOT / 'site' / 'catalog.json': cat}


def cmd_render():
    for p, t in outputs().items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t)


def cmd_check():
    bad = []
    for f in sorted((ROOT / 'model-catalog').glob('*.json')):
        for i in json.loads(f.read_text()):
            bad += [f'{f.name}: {e}' for e in validate(i['entry'])]
    for p, t in outputs().items():
        if not p.exists() or p.read_text() != t:
            bad.append(f'{p.relative_to(ROOT)}가 최신이 아닙니다: python scripts/catalog.py render')
    if bad:
        sys.exit('\n'.join(bad))
    print('OK')


def cmd_add(entry, usage):
    payload = json.loads(Path(entry).read_text())
    errs = validate(payload)
    if errs:
        sys.exit('등록 거부:\n- ' + '\n- '.join(errs))
    key = category_key(payload['model']['category'])
    f = ROOT / 'model-catalog' / f'{key}.json'
    items = json.loads(f.read_text()) if f.exists() else []
    ident = (payload['model']['source_repo'], payload['release']['version'])
    old = [i for i in items if (i['entry']['model']['source_repo'], i['entry']['release']['version']) == ident]
    if old and old[0]['entry']['release']['author_sha256'] != payload['release']['author_sha256']:
        sys.exit('같은 버전에 다른 파일입니다. 내용이 바뀌면 version을 올리세요(기존 릴리스는 불변).')
    kst = timezone(timedelta(hours=9))
    item = {'entry': payload, 'published_on': old[0]['published_on'] if old else datetime.now(kst).strftime('%Y-%m-%d'),
            'usage': json.loads(Path(usage).read_text()) if usage else usage_for(payload)}
    items = [i for i in items if i not in old] + [item]
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(items, ensure_ascii=False, indent=1) + '\n')
    cmd_render()
    print(f'등록: {payload["model"]["name"]} {payload["release"]["version"]} → model-catalog/{key}.json')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('op', choices=['add', 'render', 'check'])
    p.add_argument('entry', nargs='?')
    p.add_argument('--usage')
    a = p.parse_args()
    if a.op == 'add':
        if not a.entry:
            sys.exit('entry.json 경로가 필요합니다')
        cmd_add(a.entry, a.usage)
    elif a.op == 'render':
        cmd_render()
    else:
        cmd_check()


if __name__ == '__main__':
    main()
