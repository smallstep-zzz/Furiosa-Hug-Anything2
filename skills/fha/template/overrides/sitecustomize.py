"""FHA 런타임 교체: 이 폴더의 fix_*.py 를 모든 파이썬 프로세스(FuryNo5 자식 포함)에 적용한다.

fix_<이름>.py 예:
    # 증상: <오류 한 줄>
    # 원인: <확인한 것 / 추정>
    # 반영: <FuryNo5 파일:함수>, 테스트 <재현 입력>
    # 검증: <원본과의 수치 비교 결과>
    from fha_override import replace

    @replace('tplmachine.<모듈>', '<함수>')
    def new(original, *args, **kwargs):
        if <문제 상황이 아니면>:
            return original(*args, **kwargs)
        ...  # 예외 처리한 TCL

`python -m` 으로 직접 실행되는 모듈의 함수는 교체되지 않는다(그 모듈은 다시 실행된다).
"""
import functools
import importlib
import os
import sys
import traceback
from pathlib import Path


def replace(module, name):
    def deco(new):
        mod = importlib.import_module(module)
        original = getattr(mod, name)
        called = []

        @functools.wraps(original)
        def patched(*args, **kwargs):
            if not called:
                called.append(1)
                print(f'FHA override 호출: {module}.{name}', file=sys.stderr, flush=True)
            return new(original, *args, **kwargs)

        setattr(mod, name, patched)
        print(f'FHA override 적용: {module}.{name} <- {new.__module__}', file=sys.stderr, flush=True)
        return new
    return deco


api = type(sys)('fha_override')
api.replace = replace
sys.modules['fha_override'] = api
for _f in sorted(Path(__file__).parent.glob('fix_*.py')):
    try:
        importlib.import_module(_f.stem)
    except BaseException:  # site 는 오류를 삼키고 계속하므로, 고쳐지지 않은 채 돌지 않게 여기서 끝낸다
        traceback.print_exc()
        print(f'FHA override 적용 실패: {_f.name}', file=sys.stderr, flush=True)
        os._exit(70)
