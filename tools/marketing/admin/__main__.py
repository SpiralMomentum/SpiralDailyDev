"""마케팅 모니터링 어드민. 실행: python tools/marketing/admin [--port 8787] [--open] [--demo]

127.0.0.1 에서만 열리고, 실행할 때 나온 주소(접속 키 포함)로만 쓸 수 있다. 그 주소를 남에게 주지 않는다.
--demo 는 임시 폴더의 예시 데이터로 뜨고 외부 호출을 모두 막는다.
"""
from __future__ import annotations

import argparse
import os
import signal
import sys
import tempfile
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:] = [str(HERE.parent)] + [p for p in sys.path if Path(p or ".").resolve() != HERE]


def open_private(url: str, folder: Path) -> None:
    """주소를 명령 인자로 넘기면 다른 사용자가 프로세스 목록에서 키를 볼 수 있으므로, 나만 읽는 파일을 거쳐 연다."""
    page = folder / "open.html"
    with os.fdopen(os.open(page, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(f'<!doctype html><meta charset="utf-8"><title>어드민 여는 중</title><script>location.replace("{url}")</script>')
    webbrowser.open(page.as_uri())


def serve(port: int, open_browser: bool, ctx) -> int:
    from admin.server import make_server
    try:
        httpd = make_server(ctx, port)
    except OSError as e:
        print(f"포트 {port} 를 열 수 없음: {e.strerror}. --port 로 다른 번호를 지정하세요", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{httpd.server_port}/#key={httpd.key}"
    print(f"마케팅 어드민{' (데모)' if ctx.demo else ''}: {url}  종료: Ctrl+C", flush=True)
    opener = tempfile.TemporaryDirectory(prefix="mkt-admin-open-")   # 권한 700
    if open_browser:
        open_private(url, Path(opener.name))
    if ctx.demo:
        from admin.demo import lock_subprocess
        lock_subprocess()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        opener.cleanup()
        if ctx.jobs.running():
            print("진행 중인 게시가 끝날 때까지 기다리는 중", file=sys.stderr)
            ctx.jobs.wait()
    return 0


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(prog="admin", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--open", action="store_true", help="브라우저로 열기")
    p.add_argument("--demo", action="store_true", help="임시 폴더의 예시 데이터로 실행 (외부 호출 차단)")
    a = p.parse_args(argv)
    signal.signal(signal.SIGTERM, signal.default_int_handler)  # kill 로 꺼도 임시 폴더를 지운다
    if not a.demo:
        from admin.api import Ctx
        return serve(a.port, a.open, Ctx())
    with tempfile.TemporaryDirectory(prefix="mkt-admin-demo-") as tmp:
        # hub/common 을 import 하기 전에 설정과 상태 위치를 바꿔 실제 .env 와 state 를 건드리지 않는다
        for k in [k for k in os.environ if k.startswith(("MKT_", "SLACK_"))]:
            del os.environ[k]
        os.environ.update(MKT_STATE_DIR=f"{tmp}/state", MKT_ENV_FILE=f"{tmp}/none.env")
        from admin.demo import start
        return serve(a.port, a.open, start(Path(tmp)))


if __name__ == "__main__":
    sys.exit(main())
