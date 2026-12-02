"""
Mes notes : documents joints (PDF, Word, Excel, PowerPoint, CSV, texte, ZIP).

Un bloc « fichier » d'une note pointe une ligne de `note_fichiers` ; le fichier
vit sous UPLOAD_DIR/notes/AAAA/MM, comme les images (`note_images`). Les deux
tables restent séparées : une image s'affiche en ligne, un document se
télécharge (Content-Disposition: attachment), seul le PDF a un aperçu.
"""

NOM = "notes_fichiers"


def appliquer(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS note_fichiers (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          note_id INTEGER NOT NULL,
          user_id INTEGER NOT NULL,
          chemin TEXT NOT NULL,
          nom TEXT NOT NULL,
          ext TEXT NOT NULL,
          mime TEXT NOT NULL,
          taille INTEGER NOT NULL DEFAULT 0,
          cree_le TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_note_fichiers_note ON note_fichiers(note_id);
        """
    )
