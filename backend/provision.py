"""Run locally with python -m backend.provision administrator NAME."""
import argparse
from getpass import getpass
from fastapi import HTTPException
from pydantic import ValidationError
from .accounts import Credentials, add_user
from .storage import database


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["administrator", "officer"])
    parser.add_argument("name")
    args = parser.parse_args()
    password = getpass("New password (12–128 characters): ")
    if password != getpass("Repeat password: "):
        raise SystemExit("Passwords differ.")
    try:
        credentials = Credentials(name=args.name, password=password)
        with database() as db:
            name = add_user(db, credentials, args.role, "local provisioning")
    except ValidationError:
        raise SystemExit("Use a 3–40 character username and 12–128 character password.")
    except HTTPException as error:
        raise SystemExit(error.detail)
    print("Created", args.role, name)


if __name__ == "__main__":
    main()
