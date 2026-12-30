"""Administrative CLI utilities (never bundled with hardcoded credentials).

Usage:
    python -m app.cli bootstrap-admin --email admin@echoproof.local --workspace "Default Operations"
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import sys

from sqlalchemy import select

from app.auth.passwords import hash_password
from app.db.base import get_session_factory
from app.db.models import AuditEvent, Membership, User, Workspace
from app.domain.contracts import Role


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "workspace"


def cmd_bootstrap_admin(args: argparse.Namespace) -> int:
    email = args.email.strip().lower()
    workspace_name = args.workspace.strip()
    display_name = (args.display_name or "Administrator").strip()

    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not password or "CHANGE_ME" in password.upper():
        if sys.stdin.isatty():
            password = getpass.getpass("Enter strong password for initial admin (min 12 chars): ")
        else:
            print(
                "Error: BOOTSTRAP_ADMIN_PASSWORD is unset or placeholder and stdin is not a TTY.",
                file=sys.stderr,
            )
            return 1

    if len(password) < 12:
        print("Error: Admin password must be at least 12 characters.", file=sys.stderr)
        return 1

    session = get_session_factory()()
    try:
        slug = _slugify(workspace_name)
        workspace = session.execute(
            select(Workspace).where(Workspace.slug == slug)
        ).scalar_one_or_none()
        if workspace is None:
            workspace = Workspace(
                name=workspace_name,
                slug=slug,
                is_sensitive=True,
                budget_config={
                    "max_substantive_hypotheses": 5,
                    "max_proposals": 10,
                    "max_regenerations": 1,
                    "max_tests": 6,
                    "max_llm_calls": 12,
                    "max_step_seconds": 60,
                    "max_wall_clock_seconds": 600,
                    "max_cost_units": 10.0,
                },
            )
            session.add(workspace)
            session.flush()
            print(f"Created workspace: {workspace.name} ({workspace.id})")
        else:
            print(f"Using existing workspace: {workspace.name} ({workspace.id})")

        user = session.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if user is None:
            user = User(
                email=email,
                display_name=display_name,
                password_hash=hash_password(password),
                is_active=True,
            )
            session.add(user)
            session.flush()
            print(f"Created user: {user.email} ({user.id})")
        else:
            print(f"User already exists: {user.email} ({user.id}) — preserving password hash.")

        membership = session.execute(
            select(Membership).where(
                Membership.workspace_id == workspace.id,
                Membership.user_id == user.id,
            )
        ).scalar_one_or_none()
        if membership is None:
            membership = Membership(
                workspace_id=workspace.id,
                user_id=user.id,
                role=Role.ADMIN.value,
            )
            session.add(membership)
            session.add(
                AuditEvent(
                    workspace_id=workspace.id,
                    actor_user_id=user.id,
                    event_type="ADMIN_BOOTSTRAPPED",
                    resource_type="membership",
                    resource_id=str(user.id),
                    details_json={"role": Role.ADMIN.value},
                )
            )
            print(f"Granted ADMIN membership to {user.email} in {workspace.name}.")
        else:
            print(f"Membership already present with role {membership.role}.")

        session.commit()
        return 0
    except Exception as exc:
        session.rollback()
        print(f"Bootstrap failed: {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


def main() -> int:
    parser = argparse.ArgumentParser(prog="echoproof-cli")
    sub = parser.add_subparsers(dest="command", required=True)

    boot = sub.add_parser("bootstrap-admin", help="Create initial workspace and ADMIN user.")
    boot.add_argument("--email", required=True, help="Admin email address.")
    boot.add_argument("--workspace", required=True, help="Initial workspace name.")
    boot.add_argument("--display-name", default="Administrator", help="Display name.")
    boot.set_defaults(func=cmd_bootstrap_admin)

    args = parser.parse_args()
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
