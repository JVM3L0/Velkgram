"""offers: full-text search (replaces the SQLite FTS5 table and its triggers)

`vg_simple` is the `simple` configuration (no stemming, no stop words) with `unaccent` in front of
it, so accents are ignored as FTS5's `remove_diacritics 2` did. The text is cut into letters and
digits before indexing (the same cut the query side makes in Python), so a URL or `2.5` splits
into the same tokens FTS5 produced. Rows whose text was purged have no search value, as the FTS5
trigger left them out of the index.

Revision ID: 0008
Revises: 0007
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    # The cut below uses \w, which needs a locale that knows non-ASCII letters (not plain "C").
    op.execute(
        r"""
        DO $$
        BEGIN
            IF NOT ('ão' ~ '^\w+$') THEN
                RAISE EXCEPTION 'database locale cannot classify non-ASCII letters; '
                    'use a UTF-8 locale such as en_US.UTF-8 or C.UTF-8';
            END IF;
        END $$
        """
    )
    op.execute("CREATE TEXT SEARCH CONFIGURATION vg_simple (COPY = simple)")
    op.execute(
        """
        ALTER TEXT SEARCH CONFIGURATION vg_simple
            ALTER MAPPING FOR asciiword, word, numword, asciihword, hword, numhword,
                hword_asciipart, hword_part, hword_numpart
            WITH unaccent, simple
        """
    )
    op.execute(
        r"""
        ALTER TABLE offers ADD COLUMN search tsvector GENERATED ALWAYS AS (
            CASE WHEN text IS NULL THEN NULL
                 ELSE to_tsvector(
                     'vg_simple', regexp_replace(title || ' ' || text, '(\W|_)+', ' ', 'g')
                 )
            END
        ) STORED
        """
    )
    op.execute("CREATE INDEX idx_offers_search ON offers USING gin (search)")
