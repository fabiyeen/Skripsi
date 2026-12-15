"""Change an admin's password (or create the admin) from the command line.

    cd backend
    python -m app.set_password admin@example.com

It asks for the new password twice (nothing is shown while typing). Use it once
after the first start, and before deploying: the server refuses to start in production
while an admin still has the old default password admin123.
"""

import getpass
import sys

from sqlalchemy import select

from .auth import hash_password
from .db import SessionLocal
from .models import AdminRole, AdminUser


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    email = sys.argv[1].strip().lower()
    pw = getpass.getpass("New password (10+ characters): ")
    if len(pw) < 10:
        print("Too short: use at least 10 characters.")
        return 1
    if getpass.getpass("Again: ") != pw:
        print("The two passwords are different.")
        return 1
    with SessionLocal() as db:
        admin = db.scalars(select(AdminUser).where(AdminUser.email == email)).one_or_none()
        if admin is None:
            admin = AdminUser(full_name="Admin", email=email, role=AdminRole.OWNER, password_hash="")
            db.add(admin)
            print(f"Created admin {email}.")
        admin.password_hash = hash_password(pw)
        db.commit()
    print(f"Password for {email} changed. Admin logins made before this stay valid until they expire "
          "(12 hours); change JWT_SECRET to log everyone out at once.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
