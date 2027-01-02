"""명령 모듈을 먼저 모두 불러온다. 레지스트리를 mock 한 테스트 안에서 처음 import 되면 가짜가 모듈에 남는다."""
from hub.__main__ import load_commands

load_commands()
