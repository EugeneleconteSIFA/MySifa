"""Tests Mes notes : documents joints, import d'un tableur, PDF mis en page."""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# DB isolée avant tout import projet (init_db au chargement de database.py)
_test_tmp = tempfile.mkdtemp(prefix="mysifa_notes_fichiers_test_")
os.environ["DB_PATH"] = os.path.join(_test_tmp, "test.db")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import database  # noqa: E402,F401  (le shim d'abord, voir CLAUDE.md)

PDF_MINI = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj "
            b"3 0 obj<</Type/Page/MediaBox[0 0 200 200]/Parent 2 0 R>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF")


class TestNotesFichiers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from database import get_db
        from app.routers.notes_fichiers import router as r_fichiers
        from app.routers.notes_outils import router as r_outils
        from app.routers.postit import router as r_postit

        with get_db() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO users (id, email, nom, password_hash, role, actif, created_at) "
                "VALUES (1, 'test@local', 'Test', 'x', 'direction', 1, '2026-01-01')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO users (id, email, nom, password_hash, role, actif, created_at) "
                "VALUES (2, 'autre@local', 'Autre', 'x', 'direction', 1, '2026-01-01')"
            )
            cur = conn.execute("INSERT INTO postits (user_id, type, title) VALUES (1, 'someday', 'Essai')")
            cls.note = cur.lastrowid
            conn.commit()
        app = FastAPI()
        app.include_router(r_outils)
        app.include_router(r_fichiers)
        app.include_router(r_postit)
        cls.client = TestClient(app)

    def _comme(self, uid=1):
        return patch("app.routers.notes_fichiers.get_current_user", return_value={"id": uid})

    def _envoyer(self, nom, brut, uid=1):
        with self._comme(uid):
            return self.client.post(f"/api/postits/{self.note}/fichiers", files={"fichier": (nom, brut)})

    def test_pdf_joint_puis_telecharge(self):
        r = self._envoyer("devis.pdf", PDF_MINI)
        self.assertEqual(r.status_code, 200, r.text)
        fid = r.json()["id"]
        self.assertEqual(r.json()["ext"], "pdf")
        with self._comme():
            dl = self.client.get(f"/api/postits/fichiers/{fid}")
            vu = self.client.get(f"/api/postits/fichiers/{fid}?apercu=1")
        self.assertTrue(dl.headers["content-disposition"].startswith("attachment"))
        self.assertTrue(vu.headers["content-disposition"].startswith("inline"))
        self.assertEqual(dl.content, PDF_MINI)

    def test_refus_format_et_signature(self):
        self.assertEqual(self._envoyer("outil.exe", b"MZ....").status_code, 400)
        self.assertEqual(self._envoyer("page.html", b"<script>").status_code, 400)
        # Extension PDF, contenu qui n'en est pas un.
        self.assertEqual(self._envoyer("faux.pdf", b"<html>").status_code, 400)

    def test_droits(self):
        # Sans accès à la note : 404, l'existence de la note n'est pas révélée.
        self.assertEqual(self._envoyer("a.txt", b"bonjour", uid=2).status_code, 404)
        fid = self._envoyer("b.txt", b"bonjour").json()["id"]
        with self._comme(2):
            self.assertEqual(self.client.get(f"/api/postits/fichiers/{fid}").status_code, 404)

    def test_csv_en_tableau(self):
        csv = "Poste;Qté;Montant\nA;2;10,50\nB;3;1 200\n".encode("cp1252")
        fid = self._envoyer("couts.csv", csv).json()["id"]
        with self._comme():
            r = self.client.get(f"/api/postits/fichiers/{fid}/tableau")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["lignes"][0], ["Poste", "Qté", "Montant"])
        self.assertEqual(len(r.json()["lignes"]), 3)

    def test_xlsx_importe_sans_garder(self):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(["Machine", "Heures"])
        ws.append(["M1", 12.5])
        ws.append(["M2", 3])
        tampon = io.BytesIO()
        wb.save(tampon)
        with self._comme():
            r = self.client.post(f"/api/postits/{self.note}/tableau-import", files={"fichier": ("h.xlsx", tampon.getvalue())})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["lignes"], [["Machine", "Heures"], ["M1", "12,5"], ["M2", "3"]])

    def test_blocs_normalises(self):
        from app.services.notes import normaliser_blocs
        b = normaliser_blocs([
            {"type": "fichier", "nom": "Plan.PDF", "ext": "PDF", "taille": "12", "ref": "4"},
            {"type": "sommaire", "texte": "ignoré"},
            {"type": "image", "ref": 1, "aligne": "centre"},
            {"type": "image", "ref": 1, "aligne": "justifie"},
            {"type": "tableau", "lignes": [["a", "1"]], "total": 1},
        ])
        self.assertEqual((b[0]["ext"], b[0]["taille"], b[0]["ref"], b[0]["texte"]), ("pdf", 12, 4, "Plan.PDF"))
        self.assertEqual(b[1]["texte"], "")
        self.assertEqual(b[2]["aligne"], "centre")
        self.assertNotIn("aligne", b[3])
        self.assertTrue(b[4]["total"])

    def test_totaux(self):
        from app.services.notes_export import totaux_tableau
        t = totaux_tableau({"total": True, "entete": True,
                            "lignes": [["Poste", "Qté", "Prix"], ["A", "2", "10,50 €"], ["B", "x", "1 200 €"]]})
        self.assertEqual(t, ["Total", "", "1 210,50 €"])

    def test_pdf_mis_en_page(self):
        import json
        from pypdf import PdfReader
        from database import get_db
        fid = self._envoyer("annexe.pdf", PDF_MINI).json()["id"]
        blocs = [{"type": "h1", "texte": "Contexte"}, {"type": "p", "texte": "Texte"},
                 {"type": "fichier", "nom": "annexe.pdf", "ext": "pdf", "taille": 10, "ref": fid}]
        with get_db() as conn:
            conn.execute("UPDATE postits SET contenu=? WHERE id=?", (json.dumps(blocs), self.note))
            conn.commit()
        with patch("app.routers.notes_outils.get_current_user", return_value={"id": 1}):
            simple = self.client.get(f"/api/postits/{self.note}/export.pdf")
            complet = self.client.get(f"/api/postits/{self.note}/export.pdf?garde=1&sommaire=1&numeros=1"
                                      "&annexes=1&orientation=paysage&apercu=1")
        self.assertEqual(simple.status_code, 200, simple.text)
        self.assertTrue(simple.headers["content-disposition"].startswith("attachment"))
        self.assertTrue(complet.headers["content-disposition"].startswith("inline"))
        p1 = PdfReader(io.BytesIO(simple.content))
        p2 = PdfReader(io.BytesIO(complet.content))
        # Garde + corps + annexe fusionnée.
        self.assertGreaterEqual(len(p2.pages), len(p1.pages) + 2)
        self.assertGreater(p2.pages[1].mediabox.width, p2.pages[1].mediabox.height)
        self.assertIn("1. Contexte", [o.title for o in p2.outline])


if __name__ == "__main__":
    unittest.main()
