"""Password accounts, private invitations, expiring guests and encrypted per-user keys."""

from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    op.execute("""
CREATE TABLE password_accounts (
	user_id VARCHAR NOT NULL,
	email VARCHAR(254) NOT NULL,
	password_hash TEXT NOT NULL,
	is_admin BOOLEAN DEFAULT 'false' NOT NULL,
	status VARCHAR DEFAULT 'active' NOT NULL,
	PRIMARY KEY (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	UNIQUE (email)
);
CREATE TABLE access_invitations (
	id VARCHAR NOT NULL,
	email VARCHAR(254) NOT NULL,
	token_hash VARCHAR(64) NOT NULL,
	issued_by VARCHAR,
	target_user_id VARCHAR,
	is_bootstrap BOOLEAN DEFAULT 'false' NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	consumed_at TIMESTAMP WITH TIME ZONE,
	revoked_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (id),
	UNIQUE (token_hash),
	FOREIGN KEY(issued_by) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(target_user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE user_provider_keys (
	user_id VARCHAR NOT NULL,
	provider VARCHAR NOT NULL,
	encrypted_key TEXT NOT NULL,
	revision_id VARCHAR NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (user_id, provider),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE guest_access (
	user_id VARCHAR NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	cleanup_requested_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
GRANT SELECT, INSERT, UPDATE, DELETE ON password_accounts, access_invitations,
user_provider_keys, guest_access TO fieldnotes;
""")


def downgrade() -> None:
    raise RuntimeError("Forward migration required to preserve identity and revocation records.")
