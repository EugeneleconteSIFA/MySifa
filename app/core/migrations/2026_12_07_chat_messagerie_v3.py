"""Messagerie : sourdine, conversations épinglées, fils de discussion, canal de dossier.

- chat_members.muted_until : sourdine de la conversation pour ce membre
  jusqu'à cette date (« 9999-12-31T00:00:00 » = jusqu'à réactivation).
  Une conversation en sourdine ne compte plus dans le badge global ni ne
  sonne ; une mention personnelle passe toujours.
- chat_members.pinned_at : conversation épinglée en haut de la liste.
- chat_messages.thread_root_id : réponse rangée dans le fil d'un message,
  hors du flux principal du canal.
- chat_channels.dossier_ref : canal rattaché à une référence dossier, ouvert
  depuis la fiche du dossier. Un seul canal actif par référence.
"""

NOM = "chat_messagerie_v3"


def _cols(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def appliquer(conn):
    cols = _cols(conn, "chat_members")
    if "muted_until" not in cols:
        conn.execute("ALTER TABLE chat_members ADD COLUMN muted_until TEXT DEFAULT NULL")
    if "pinned_at" not in cols:
        conn.execute("ALTER TABLE chat_members ADD COLUMN pinned_at TEXT DEFAULT NULL")

    if "thread_root_id" not in _cols(conn, "chat_messages"):
        conn.execute("ALTER TABLE chat_messages ADD COLUMN thread_root_id INTEGER DEFAULT NULL")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_chat_msg_thread ON chat_messages(thread_root_id, created_at)"
    )

    if "dossier_ref" not in _cols(conn, "chat_channels"):
        conn.execute("ALTER TABLE chat_channels ADD COLUMN dossier_ref TEXT DEFAULT NULL")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_chat_chan_dossier ON chat_channels(dossier_ref)"
    )
    conn.commit()
