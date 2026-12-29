"""One authorization predicate for both document checks and ranked retrieval."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    model TEXT NOT NULL,
    dimensions INTEGER NOT NULL CHECK (dimensions > 0)
);

CREATE TABLE IF NOT EXISTS documents (
    tenant_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    PRIMARY KEY (tenant_id, document_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS chunks (
    tenant_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    content TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (tenant_id, document_id, position),
    FOREIGN KEY (tenant_id, document_id)
        REFERENCES documents ON DELETE CASCADE
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS memberships (
    tenant_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    PRIMARY KEY (tenant_id, user_id, group_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS rules (
    tenant_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('user', 'group')),
    subject_id TEXT NOT NULL,
    effect TEXT NOT NULL CHECK (effect IN ('allow', 'deny')),
    PRIMARY KEY (tenant_id, document_id, kind, subject_id, effect),
    FOREIGN KEY (tenant_id, document_id)
        REFERENCES documents ON DELETE CASCADE
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS rules_by_subject
    ON rules (tenant_id, kind, subject_id);
"""

# No matching rule produces no row. Retain a document only when every matched
# rule is an allow, even if a group deny conflicts with a direct user grant.
READABLE = """
WITH subjects(kind, subject_id) AS (
    SELECT 'user', :user
    UNION ALL
    SELECT 'group', group_id FROM memberships
    WHERE tenant_id = :tenant AND user_id = :user
),
readable AS (
    SELECT r.tenant_id, r.document_id
    FROM rules AS r JOIN subjects AS s USING (kind, subject_id)
    WHERE r.tenant_id = :tenant
    GROUP BY r.tenant_id, r.document_id
    HAVING MIN(CASE WHEN r.effect = 'allow' THEN 1 ELSE 0 END) = 1
)
"""

# Drive the ranking from readable document keys. SQLite preserves CROSS JOIN
# order. The limited subquery carries keys and scores, never passage text.
SEARCH = (
    READABLE
    + """
, winners AS (
    SELECT c.tenant_id, c.document_id, c.position, rag_cosine(c.vector) AS score
    FROM readable CROSS JOIN chunks AS c USING (tenant_id, document_id)
    ORDER BY score DESC, c.document_id, c.position
    LIMIT :k
)
SELECT w.document_id, w.position, c.content, w.score
FROM winners AS w JOIN chunks AS c USING (tenant_id, document_id, position)
ORDER BY w.score DESC, w.document_id, w.position
"""
)
