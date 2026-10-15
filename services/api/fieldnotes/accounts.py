"""Operator-only CLI; never an HTTP account creation or identity rebind route."""

import argparse
import json

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.identity import provision, set_access


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage provisioned OIDC workspace owners")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("provision")
    add.add_argument(
        "--subject", required=True, help="Verified immutable OIDC subject, not an email"
    )
    add.add_argument("--display-name", required=True)
    add.add_argument("--workspace-name", required=True)
    for command in ["revoke", "restore"]:
        sub = commands.add_parser(command)
        sub.add_argument("--user-id", required=True)
    args = parser.parse_args()
    settings = Settings()
    if not settings.oidc_issuer:
        parser.error("Configure the OIDC issuer and client before managing accounts")
    engine = create_engine(settings.database_url, hide_parameters=True)
    try:
        with engine.begin() as conn:
            if args.command == "provision":
                result = provision(
                    conn, settings.oidc_issuer, args.subject, args.display_name, args.workspace_name
                )
            else:
                set_access(conn, settings.oidc_issuer, args.user_id, args.command == "restore")
                result = {"user_id": args.user_id, "status": args.command}
        print(json.dumps(result))
    except DomainError as exc:
        raise SystemExit(f"Account operation refused: {exc.code}") from None
    except SQLAlchemyError:
        raise SystemExit("Account operation failed; transaction rolled back.") from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
