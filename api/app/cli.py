"""Operational CLI: ``compliance-center <command>`` (or ``python -m app.cli``)."""

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from app.config import get_settings
from app.db import get_sessionmaker

API_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SAMPLE_DIR = Path(os.environ.get("CC_SAMPLE_DIR", API_DIR.parent / "sample_data"))


def _migrate() -> None:
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "alembic"))
    command.upgrade(cfg, "head")


def cmd_migrate(_: argparse.Namespace) -> None:
    _migrate()
    from app.services.seed import sync_frameworks

    with get_sessionmaker()() as db:
        n = sync_frameworks(db)
        db.commit()
    print(f"Database migrated; {n} framework requirements synced.")


def cmd_create_tenant(args: argparse.Namespace) -> None:
    from app.security import validate_password_strength
    from app.services.seed import create_tenant, install_control_library, sync_frameworks

    password = os.environ.get("CC_OWNER_PASSWORD") or getpass.getpass("Owner password: ")
    validate_password_strength(password)
    with get_sessionmaker()() as db:
        sync_frameworks(db)
        tenant, _ = create_tenant(
            db,
            name=args.name,
            slug=args.slug,
            owner_email=args.owner_email,
            owner_name=args.owner_name,
            owner_password=password,
        )
        created = 0 if args.empty else install_control_library(db, tenant.id)
        db.commit()
    print(f"Tenant '{args.slug}' created with {created} starter controls.")


def cmd_load_sample(args: argparse.Namespace) -> None:
    from app.services.seed import load_sample
    from app.services.storage import get_storage

    if get_settings().environment == "production" and not args.force:
        sys.exit("Refusing to load fictional sample data in production (use --force to override).")
    with get_sessionmaker()() as db:
        tenant = load_sample(db, Path(args.path), get_storage(), args.password)
        db.commit()
    print(f"Loaded sample tenant '{tenant.slug}' ({tenant.name}).")
    print("Sign in with any sample user and the password given with --password.")


def cmd_openapi(args: argparse.Namespace) -> None:
    from app.main import create_app

    spec = json.dumps(create_app().openapi(), indent=1, sort_keys=False) + "\n"
    if args.output == "-":
        sys.stdout.write(spec)
    else:
        Path(args.output).write_text(spec, encoding="utf-8")
        print(f"Wrote {args.output}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="compliance-center", description=__doc__)
    sub = parser.add_subparsers(required=True)

    sub.add_parser("migrate", help="Apply Alembic migrations and sync the framework catalog").set_defaults(
        func=cmd_migrate
    )

    t = sub.add_parser(
        "create-tenant",
        help="Provision a tenant and its first owner (password via CC_OWNER_PASSWORD or prompt)",
    )
    t.add_argument("--name", required=True)
    t.add_argument("--slug", required=True)
    t.add_argument("--owner-email", required=True)
    t.add_argument("--owner-name", required=True)
    t.add_argument("--empty", action="store_true", help="Skip the starter control library")
    t.set_defaults(func=cmd_create_tenant)

    s = sub.add_parser("load-sample", help="Load the fictional Brightpath Cloud (sample) tenant")
    s.add_argument("--path", default=str(DEFAULT_SAMPLE_DIR))
    s.add_argument(
        "--password", default="Sample-Passw0rd!", help="Password for every sample user (local only)"
    )
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_load_sample)

    o = sub.add_parser("openapi", help="Export the OpenAPI document")
    o.add_argument("--output", default="-")
    o.set_defaults(func=cmd_openapi)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
