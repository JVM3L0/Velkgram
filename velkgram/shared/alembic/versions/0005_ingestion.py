"""ingestion: messages, versions, cursors, heartbeat

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE messages (
            channel_id bigint NOT NULL,
            message_id bigint NOT NULL,
            date timestamptz NOT NULL,
            received_at timestamptz NOT NULL,
            text text NOT NULL,
            links text NOT NULL,
            fwd_from_channel_id bigint,
            fwd_from_message_id bigint,
            grouped_id bigint,
            has_photo boolean NOT NULL,
            source text NOT NULL,
            deleted_at timestamptz,
            processed_at timestamptz,
            PRIMARY KEY (channel_id, message_id),
            CONSTRAINT messages_source_check CHECK (source IN ('live', 'backfill'))
        )
        """
    )
    op.execute("CREATE INDEX idx_messages_received_at ON messages (received_at)")
    op.execute("CREATE INDEX idx_messages_date ON messages (date)")
    op.execute(
        """
        CREATE TABLE message_versions (
            channel_id bigint NOT NULL,
            message_id bigint NOT NULL,
            version integer NOT NULL,
            edited_at timestamptz NOT NULL,
            text text NOT NULL,
            links text NOT NULL,
            sold_out_hint boolean NOT NULL,
            PRIMARY KEY (channel_id, message_id, version)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE ingestion_cursors (
            channel_id bigint PRIMARY KEY,
            last_message_id bigint NOT NULL,
            updated_at timestamptz NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE collector_heartbeat (
            id integer PRIMARY KEY,
            last_seen timestamptz NOT NULL,
            connection_state text NOT NULL,
            fatal_reason text,
            messages_seen bigint NOT NULL,
            alerts_sent bigint NOT NULL,
            CONSTRAINT collector_heartbeat_id_check CHECK (id = 1),
            CONSTRAINT collector_heartbeat_state_check
                CHECK (connection_state IN ('connected', 'reconnecting', 'fatal'))
        )
        """
    )
