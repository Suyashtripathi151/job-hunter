"""Seed the database with an admin user and a default plan.

Usage (from server/):
    python -m app.seed --email admin@example.com --password <password>
    python -m app.seed --email user@example.com --password <pw> --role user --plan Standard
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.base import Base
from app.db.models import ClientConfig, Subscription, SubscriptionPlan, User
from app.db.session import SessionLocal, engine


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a user (default: admin) and ensure a default plan exists.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--full-name", default="")
    parser.add_argument("--role", default="admin", choices=["admin", "user"])
    parser.add_argument("--plan", default="Standard", help="plan name to attach (created if missing)")
    args = parser.parse_args()

    import app.db.models  # noqa: F401

    Base.metadata.create_all(engine)

    with SessionLocal() as db:
        plan = db.execute(select(SubscriptionPlan).where(SubscriptionPlan.name == args.plan)).scalar_one_or_none()
        if plan is None:
            plan = SubscriptionPlan(name=args.plan)
            db.add(plan)
            db.flush()
            print(f"Created plan '{plan.name}' "
                  f"(apps/day={plan.max_applications_per_day}, ai/day={plan.max_ai_requests_per_day})")

        if db.get(ClientConfig, 1) is None:
            db.add(ClientConfig(id=1))

        email = args.email.strip().lower()
        user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if user is not None:
            print(f"User {email} already exists (id={user.id}); not modified.", file=sys.stderr)
            db.commit()
            return 1
        user = User(email=email, password_hash=hash_password(args.password), full_name=args.full_name, role=args.role)
        db.add(user)
        db.flush()
        db.add(Subscription(user_id=user.id, plan_id=plan.id))
        db.commit()
        print(f"Created {args.role} user {email} (id={user.id}) on plan '{plan.name}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
