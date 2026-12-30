-- Compaction: several memories of a context replaced by a few summaries written by the caller's
-- model. The originals become `superseded` (superseded_by = their summary); the summaries carry
-- compaction_id, which is what lets one compaction be undone.

CREATE TABLE compactions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    context_id      UUID NOT NULL REFERENCES contexts(id) ON DELETE CASCADE,
    owner_user_id   UUID,
    created_by      TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    undone_at       TIMESTAMPTZ
);

CREATE INDEX compactions_context_idx ON compactions (context_id, created_at DESC);

ALTER TABLE memories ADD COLUMN compaction_id UUID REFERENCES compactions(id) ON DELETE SET NULL;

CREATE INDEX memories_compaction_idx ON memories (compaction_id) WHERE compaction_id IS NOT NULL;
CREATE INDEX memories_superseded_by_idx ON memories (superseded_by) WHERE superseded_by IS NOT NULL;
