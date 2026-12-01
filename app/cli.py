"""python -m app.cli make-admin --email ... — выдать роль администратора уже зарегистрированному пользователю."""
import argparse

from app.db import SessionLocal
from app.services import users


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    make_admin = commands.add_parser("make-admin")
    make_admin.add_argument("--email", required=True)
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        user = users.get_by_email(db, args.email)
        if user is None:
            raise SystemExit(f"Нет пользователя {args.email} — сначала зарегистрируйтесь на сайте")
        users.make_admin(db, user)
    print(f"Администратор: {user.full_name} <{user.email}>")


if __name__ == "__main__":
    main()
