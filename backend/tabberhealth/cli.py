"""`tabberhealth` command: serve, worker, migrate, demo, restore, bench, setup-code."""

from __future__ import annotations

import argparse
import os
import pwd
import sys
from pathlib import Path

KEEP_ALIVE_S = 120  # seconds an idle connection is kept; see serve


def _drop_root() -> None:
    """`docker exec` runs commands as root. A folder made then is root's, and the app, running as its own user, can't
    write in it: after the documented demo command, every upload failed. So a command run as root becomes that user."""
    if os.geteuid() != 0:
        return
    try:
        who = pwd.getpwnam("tabberhealth")
    except KeyError:
        return  # not in the container
    os.initgroups(who.pw_name, who.pw_gid)
    os.setgid(who.pw_gid)
    os.setuid(who.pw_uid)
    os.environ["HOME"] = who.pw_dir
    os.umask(0o077)  # as the app itself runs


def _migrate() -> None:
    from .upgrade import migrate

    print(migrate())


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="tabberhealth")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    s = sub.add_parser("serve")
    s.add_argument("--reload", action="store_true")
    sub.add_parser("worker")
    d = sub.add_parser("demo", help="add the made-up demo family")
    d.add_argument("--account-email", default=None)
    r = sub.add_parser("restore")
    r.add_argument("file")
    r.add_argument("--passphrase-env", default="TABBERHEALTH_RESTORE_PASSPHRASE")
    sub.add_parser("setup-code", help="show the code the setup wizard asks for")
    rd = sub.add_parser("restore-db", help="put back a copy kept before an update (data/pre-update)")
    rd.add_argument("file")
    b = sub.add_parser("bench", help="extraction accuracy on generated reports")
    b.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    _drop_root()

    if args.cmd == "migrate":
        _migrate()
    elif args.cmd == "serve":
        import uvicorn

        from .config import get_settings

        s = get_settings()
        # Idle connections are kept longer than browsers keep them (uvicorn's own 5 s is shorter), so it's always the
        # browser that lets go. Otherwise one can reuse a connection just as the server closes it, and Safari says
        # "The network connection was lost" for a request that never arrived (seen in the iPhone browser tests).
        uvicorn.run("tabberhealth.main:app", host=s.host, port=s.port, reload=args.reload, proxy_headers=True,
                    forwarded_allow_ips="*", log_level="info", timeout_keep_alive=KEEP_ALIVE_S)
    elif args.cmd == "worker":
        from .worker import main as worker_main

        worker_main()
    elif args.cmd == "demo":
        from .db import session_factory
        from .demo.seed import seed_demo

        with session_factory()() as db:
            print(seed_demo(db, args.account_email))
    elif args.cmd == "restore":
        import os

        from .backup import restore

        restore(Path(args.file), passphrase=os.environ.get(args.passphrase_env))
        print("restored")
    elif args.cmd == "restore-db":
        from .upgrade import restore_db

        restore_db(Path(args.file))
        print("restored the database from", args.file)
    elif args.cmd == "setup-code":
        from sqlalchemy import func, select

        from . import setupcode
        from .db import session_factory
        from .models import Account

        with session_factory()() as db:
            if db.scalar(select(func.count(Account.id))):
                print("TabberHealth is already set up; there is no setup code.")
            else:
                print(setupcode.current())
    elif args.cmd == "bench":
        from .demo.bench import main as bench_main

        bench_main(args.out)
    else:
        sys.exit(2)
