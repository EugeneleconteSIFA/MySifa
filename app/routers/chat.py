"""MySifa — Chat interne (DMs + canaux d'équipe).

Routes : /api/chat/*
Accès  : tout utilisateur authentifié.
"""
from __future__ import annotations

import hashlib
import re
import time
import unicodedata
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import List, Optional
from zoneinfo import ZoneInfo

import asyncio
import json

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse

from config import BASE_DIR, ROLE_SUPERADMIN, UPLOADS_ROOT, chat_liens_references
from database import get_db
from services.auth_service import get_current_user

router = APIRouter(prefix="/api/chat", tags=["chat"])

_PARIS = ZoneInfo("Europe/Paris")
_MAX_BODY = 4000
_PAGE_SIZE = 50
_MAX_ATTACHMENT = 10 * 1024 * 1024
_REACTION_MAX_BYTES = 32  # un emoji peut faire plusieurs bytes (ex. flag, ZWJ sequence)
_MSG_SELECT = """m.id, m.user_id, m.user_nom, m.body, m.created_at, m.edited_at,
                   m.pinned_at, m.pinned_by, m.deleted_at,
                   m.reply_to_id, m.is_forwarded, m.forwarded_from_nom,
                   m.attachment_url, m.attachment_name, m.attachment_mime, m.attachment_size,
                   m.thread_root_id, u.avatar_url"""
_ALLOWED_ATTACHMENT_EXT = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".pdf",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".txt", ".csv", ".zip",
}
_ALLOWED_ATTACHMENT_MIMES = {
    "image/jpeg", "image/png", "image/webp", "image/gif",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/msword",
    "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint",
    "text/plain", "text/csv",
    "application/zip", "application/x-zip-compressed",
}

_POLL_MAX_OPTIONS = 10
_POLL_MIN_OPTIONS = 2
_POLL_MAX_QUESTION_LEN = 200
_POLL_MAX_OPTION_LEN = 80
_POLL_CLOSE_PRESETS = {"never", "1h", "24h", "3d", "7d"}
_POLL_ADMIN_ROLES = {"superadmin", "direction"}

_typing_lock = Lock()
_typing_state: dict[int, dict[int, dict]] = {}
_TYPING_TTL = 6.0


def _mention_slug(nom: str) -> str:
    """Identifiant de mention sans espaces ni accents (ex. Jean Dupont → Jean_Dupont)."""
    s = unicodedata.normalize("NFD", str(nom or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    parts = re.findall(r"[A-Za-z0-9]+", s)
    return "_".join(parts)


def _record_mentions_from_body(
    conn, msg_id: int, channel_id: int, body: str, author_id: int, now_m: str
) -> set[int]:
    """Enregistre les mentions @tous et @SlugNom dans chat_mentions.

    Retourne l'ensemble des user_id mentionnés (utilisé pour déclencher des push).
    """
    members = conn.execute(
        """SELECT u.id, u.nom FROM chat_members cm
           JOIN users u ON u.id = cm.user_id
           WHERE cm.channel_id = ? AND u.id != ?""",
        (channel_id, author_id),
    ).fetchall()
    mentioned_ids: set[int] = set()
    if re.search(r"@(tous|all)\b", body, re.IGNORECASE):
        for m in members:
            conn.execute(
                """INSERT INTO chat_mentions
                   (message_id, channel_id, mentioned_user_id, is_all, created_at)
                   VALUES (?,?,?,1,?)""",
                (msg_id, channel_id, m["id"], now_m),
            )
            mentioned_ids.add(int(m["id"]))
        return mentioned_ids

    tokens = {t.lower() for t in re.findall(r"@([A-Za-z0-9_]+)", body)}
    tokens.discard("tous")
    tokens.discard("all")
    for token in tokens:
        for m in members:
            mid = int(m["id"])
            if mid in mentioned_ids:
                continue
            slug = _mention_slug(m["nom"] or "")
            if slug and slug.lower() == token:
                conn.execute(
                    """INSERT INTO chat_mentions
                       (message_id, channel_id, mentioned_user_id, is_all, created_at)
                       VALUES (?,?,?,0,?)""",
                    (msg_id, channel_id, mid, now_m),
                )
                mentioned_ids.add(mid)
                break
            nom = (m["nom"] or "").strip()
            for word in nom.split():
                if word.lower().startswith(token) and len(token) >= 2:
                    conn.execute(
                        """INSERT INTO chat_mentions
                           (message_id, channel_id, mentioned_user_id, is_all, created_at)
                           VALUES (?,?,?,0,?)""",
                        (msg_id, channel_id, mid, now_m),
                    )
                    mentioned_ids.add(mid)
                    break
            if mid in mentioned_ids:
                break
    return mentioned_ids


def _push_notify_chat_message(
    *,
    channel_id: int,
    author_id: int,
    author_nom: str,
    body: str,
    mentioned_ids: Optional[set[int]] = None,
    is_attachment: bool = False,
) -> None:
    """Envoie une notification push pour un nouveau message.

    Règles :
      - DM (type='direct')         : notif à l'autre membre du canal
      - Canal type='channel'       : notif à chaque utilisateur mentionné (@nom ou @tous)

    Jamais bloquant : toute erreur est avalée.
    """
    try:
        from app.routers.push import send_push_safe
    except Exception:
        return
    try:
        with get_db() as conn:
            ch = conn.execute(
                "SELECT type, name FROM chat_channels WHERE id=? LIMIT 1",
                (channel_id,),
            ).fetchone()
            if not ch:
                return
            ch_type = (ch["type"] or "").lower()
            preview = (body or "").strip()
            if not preview and is_attachment:
                preview = "Pièce jointe"
            if len(preview) > 140:
                preview = preview[:137] + "…"
            recipients: set[int] = set()
            if ch_type == "direct":
                rows = conn.execute(
                    "SELECT user_id FROM chat_members WHERE channel_id=? AND user_id<>?",
                    (channel_id, int(author_id)),
                ).fetchall()
                recipients = {int(r["user_id"]) for r in rows}
                title = author_nom or "Message direct"
                # Cible le portail d'accueil avec le canal pré-sélectionné dans la
                # messagerie. Le service worker ouvre/focus l'onglet sur cette URL ;
                # chat_widget.js lit ?chat=<id> au boot pour ouvrir le panneau.
                url = f"/?chat={channel_id}"
            else:
                recipients = {int(x) for x in (mentioned_ids or set()) if int(x) != int(author_id)}
                if not recipients:
                    return
                channel_label = (ch["name"] or "").strip() or "Canal"
                title = f"{author_nom or 'Quelqu’un'} t’a mentionné dans #{channel_label}"
                url = f"/?chat={channel_id}"
    except Exception:
        return

    for uid in recipients:
        try:
            send_push_safe(
                uid,
                title=title,
                body=preview,
                url=url,
                tag=f"chat-{channel_id}",
            )
        except Exception:
            pass


def _typing_cleanup(channel_id: int) -> None:
    """Supprime les entrées expirées pour un canal."""
    now = time.time()
    with _typing_lock:
        if channel_id not in _typing_state:
            return
        expired = [
            uid for uid, v in _typing_state[channel_id].items() if v["expires"] < now
        ]
        for uid in expired:
            del _typing_state[channel_id][uid]


_DEFAULT_CHANNELS = [
    ("général", "Canal général — toute l'équipe", None),
    (
        "fabrication",
        "Équipe fabrication",
        ["fabrication", "direction", "administration", "administration_ventes", "administration_technique", "superadmin"],
    ),
    (
        "logistique",
        "Équipe logistique",
        ["logistique", "direction", "administration", "administration_ventes", "administration_technique", "superadmin"],
    ),
]


def _now_iso() -> str:
    return datetime.now(_PARIS).replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%S")


def _require(request: Request) -> dict:
    return get_current_user(request)


# Un message compte comme non lu pour un membre s'il est dans le flux du canal,
# ou dans un fil auquel ce membre a participé (auteur du message d'origine ou
# d'une réponse). Deux paramètres : l'id du membre, deux fois.
_SQL_COMPTE_POUR_MOI = """(m.thread_root_id IS NULL
       OR EXISTS (SELECT 1 FROM chat_messages fr WHERE fr.id = m.thread_root_id AND fr.user_id = ?)
       OR EXISTS (SELECT 1 FROM chat_messages fp WHERE fp.thread_root_id = m.thread_root_id AND fp.user_id = ?))"""

# Sourdine : « jusqu'à réactivation » est une date lointaine, pas une colonne de plus.
_SOURDINE_TOUJOURS = "9999-12-31T00:00:00"

# Réveil des flux temps réel servis par ce processus. Les autres processus
# (s'il y en a plusieurs) voient le changement à leur prochain relevé en base.
_rev_lock = Lock()
_rev = 0


def _signaler_changement() -> None:
    global _rev
    with _rev_lock:
        _rev += 1


def _fils_resume(conn, root_ids: List[int]) -> dict[int, dict]:
    """Nombre de réponses et date de la dernière, par message d'origine."""
    if not root_ids:
        return {}
    ph = ",".join("?" * len(root_ids))
    rows = conn.execute(
        f"""SELECT thread_root_id AS rid, COUNT(*) AS n, MAX(created_at) AS last_at
            FROM chat_messages
            WHERE thread_root_id IN ({ph}) AND deleted_at IS NULL
            GROUP BY thread_root_id""",
        root_ids,
    ).fetchall()
    return {r["rid"]: {"count": r["n"], "last_at": r["last_at"]} for r in rows}


def _message_dict(
    row,
    uid: int,
    reactions: Optional[list] = None,
    reply_to: Optional[dict] = None,
    poll: Optional[dict] = None,
) -> dict:
    is_deleted = bool(row["deleted_at"])
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "user_nom": row["user_nom"],
        "body": "" if is_deleted else (row["body"] or ""),
        "is_soft_deleted": is_deleted,
        "created_at": row["created_at"],
        "edited_at": "" if is_deleted else (row["edited_at"] or ""),
        "pinned_at": row["pinned_at"] or "",
        "pinned_by": row["pinned_by"] or None,
        "avatar_url": row["avatar_url"] or "",
        "attachment_url": "" if is_deleted else (row["attachment_url"] or ""),
        "attachment_name": "" if is_deleted else (row["attachment_name"] or ""),
        "attachment_mime": "" if is_deleted else (row["attachment_mime"] or ""),
        "attachment_size": row["attachment_size"] or 0,
        "reply_to_id": row["reply_to_id"] if row["reply_to_id"] else None,
        "reply_to": reply_to,
        "is_forwarded": bool(row["is_forwarded"]),
        "forwarded_from_nom": row["forwarded_from_nom"] or "",
        "is_mine": row["user_id"] == uid,
        "reactions": [] if is_deleted else (reactions if reactions is not None else []),
        "poll": None if is_deleted else poll,
        "thread_root_id": row["thread_root_id"] if "thread_root_id" in row.keys() else None,
    }


def _fetch_reactions_map(conn, msg_ids: List[int], uid: int) -> dict[int, list]:
    reactions_map: dict[int, list] = {mid: [] for mid in msg_ids}
    if not msg_ids:
        return reactions_map
    placeholders = ",".join("?" * len(msg_ids))
    rx_rows = conn.execute(
        f"""SELECT r.message_id, r.emoji, COUNT(*) as count,
                   MAX(CASE WHEN r.user_id=? THEN 1 ELSE 0 END) as reacted_by_me
            FROM chat_reactions r
            WHERE r.message_id IN ({placeholders})
            GROUP BY r.message_id, r.emoji
            ORDER BY r.message_id, MIN(r.created_at) ASC""",
        [uid] + msg_ids,
    ).fetchall()
    user_rows = conn.execute(
        f"""SELECT message_id, emoji, user_nom
            FROM chat_reactions
            WHERE message_id IN ({placeholders})
            ORDER BY message_id, emoji, created_at ASC""",
        msg_ids,
    ).fetchall()
    users_by_key: dict[tuple[int, str], list] = {}
    for ur in user_rows:
        key = (ur["message_id"], ur["emoji"])
        name = (ur["user_nom"] or "").strip() or "Utilisateur"
        users_by_key.setdefault(key, []).append(name)
    for rx in rx_rows:
        key = (rx["message_id"], rx["emoji"])
        reactions_map[rx["message_id"]].append({
            "emoji": rx["emoji"],
            "count": rx["count"],
            "reacted_by_me": bool(rx["reacted_by_me"]),
            "users": users_by_key.get(key, []),
        })
    return reactions_map


def _safe_attachment_name(name: str) -> str:
    base = Path(name or "fichier").name
    base = re.sub(r"[^\w.\- ]", "_", base, flags=re.UNICODE).strip("._ ") or "fichier"
    return base[:120]


async def _save_chat_attachment(channel_id: int, upload: UploadFile) -> tuple[str, str, str, int]:
    raw_name = upload.filename or "fichier"
    safe = _safe_attachment_name(raw_name)
    ext = Path(safe).suffix.lower()
    if ext not in _ALLOWED_ATTACHMENT_EXT:
        raise HTTPException(
            status_code=400,
            detail="Type de fichier non accepté (images, PDF, Office, texte, zip).",
        )
    mime = (upload.content_type or "").split(";")[0].strip().lower()
    if mime and mime not in _ALLOWED_ATTACHMENT_MIMES:
        raise HTTPException(status_code=400, detail="Type de fichier non accepté.")
    content = await upload.read()
    if not content:
        raise HTTPException(status_code=400, detail="Fichier vide.")
    if len(content) > _MAX_ATTACHMENT:
        raise HTTPException(status_code=400, detail="Fichier trop volumineux (max 10 Mo).")
    dest_dir = Path(UPLOADS_ROOT) / "chat" / str(channel_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex[:12]}{ext}"
    dest = dest_dir / stored
    with open(dest, "wb") as f:
        f.write(content)
    url = f"/uploads/chat/{channel_id}/{stored}"
    return url, safe, mime or "application/octet-stream", len(content)


def _seed_default_channels(conn, created_by: Optional[int]) -> List[str]:
    """Crée les canaux par défaut si absents. Retourne les noms créés."""
    now = _now_iso()
    created: List[str] = []
    for name, desc, roles in _DEFAULT_CHANNELS:
        existing = conn.execute(
            """SELECT id FROM chat_channels
               WHERE type='channel' AND lower(name)=lower(?) AND archived_at IS NULL LIMIT 1""",
            (name,),
        ).fetchone()
        if existing:
            continue
        cur = conn.execute(
            """INSERT INTO chat_channels (type, name, description, created_by, created_at)
               VALUES ('channel', ?, ?, ?, ?)""",
            (name, desc, created_by, now),
        )
        ch_id = cur.lastrowid
        if roles:
            members = conn.execute(
                f"SELECT id FROM users WHERE actif=1 AND role IN ({','.join('?' * len(roles))})",
                roles,
            ).fetchall()
        else:
            members = conn.execute("SELECT id FROM users WHERE actif=1").fetchall()
        for m in members:
            conn.execute(
                "INSERT OR IGNORE INTO chat_members (channel_id, user_id, joined_at) VALUES (?,?,?)",
                (ch_id, m["id"], now),
            )
        created.append(name)
    return created


def seed_default_channels_on_startup() -> None:
    """Idempotent — appelé au démarrage de l'application."""
    with get_db() as conn:
        admin = conn.execute(
            "SELECT id FROM users WHERE role=? AND actif=1 LIMIT 1",
            (ROLE_SUPERADMIN,),
        ).fetchone()
        created_by = admin["id"] if admin else None
        created = _seed_default_channels(conn, created_by)
        conn.commit()
    if created:
        print(f"[MySifa] chat : canaux créés — {', '.join(created)}")


# ─── Canaux ──────────────────────────────────────────────────────────────────

@router.get("/channels")
def list_channels(request: Request):
    """Liste les canaux dont l'utilisateur est membre, avec compte de non-lus."""
    user = _require(request)
    uid = user["id"]
    with get_db() as conn:
        rows = conn.execute(
            f"""SELECT c.id, c.type, c.name, c.description, c.emoji, c.created_at, c.created_by,
                      c.dossier_ref, cm.last_read_at, cm.muted_until, cm.pinned_at,
                      (SELECT COUNT(*) FROM chat_mentions mn
                       WHERE mn.channel_id = c.id
                         AND mn.mentioned_user_id = ?
                         AND mn.read_at IS NULL
                      ) as mention_count,
                      (SELECT COUNT(*) FROM chat_messages m
                       WHERE m.channel_id = c.id AND m.deleted_at IS NULL
                         AND m.user_id != ?
                         AND (cm.last_read_at IS NULL OR m.created_at > cm.last_read_at)
                         AND {_SQL_COMPTE_POUR_MOI}
                      ) as unread_count,
                      (SELECT MAX(m2.created_at) FROM chat_messages m2
                       WHERE m2.channel_id = c.id AND m2.deleted_at IS NULL
                      ) as last_message_at,
                      (SELECT m3.body FROM chat_messages m3
                       WHERE m3.channel_id = c.id AND m3.deleted_at IS NULL
                       ORDER BY m3.created_at DESC LIMIT 1
                      ) as last_message_body,
                      (SELECT m4.user_nom FROM chat_messages m4
                       WHERE m4.channel_id = c.id AND m4.deleted_at IS NULL
                       ORDER BY m4.created_at DESC LIMIT 1
                      ) as last_message_from
               FROM chat_channels c
               JOIN chat_members cm ON cm.channel_id = c.id AND cm.user_id = ?
               WHERE c.archived_at IS NULL
               ORDER BY last_message_at DESC NULLS LAST""",
            (uid, uid, uid, uid, uid),
        ).fetchall()

        result = []
        now = _now_iso()
        for r in rows:
            d = dict(r)
            d["muted"] = bool(d.get("muted_until") and d["muted_until"] > now)
            if not d["muted"]:
                d["muted_until"] = None
            if d["type"] == "direct":
                other = conn.execute(
                    """SELECT u.nom, u.id, u.avatar_url, u.humeur_active, u.humeur_valeur, u.humeur_date FROM chat_members cm2
                       JOIN users u ON u.id = cm2.user_id
                       WHERE cm2.channel_id = ? AND cm2.user_id != ?
                       LIMIT 1""",
                    (d["id"], uid),
                ).fetchone()
                d["display_name"] = other["nom"] if other else "Utilisateur inconnu"
                d["other_user_id"] = other["id"] if other else None
                d["other_user_avatar_url"] = (other["avatar_url"] or "") if other else ""
                today = datetime.now().strftime("%Y-%m-%d")
                if other and other["humeur_active"] and other["humeur_valeur"] and other["humeur_date"] == today:
                    d["other_user_humeur"] = other["humeur_valeur"]
                else:
                    d["other_user_humeur"] = ""
            else:
                d["display_name"] = d["name"] or "Canal sans nom"
                d["other_user_id"] = None
            result.append(d)

    return result


@router.post("/channels")
async def create_channel(request: Request):
    """
    Créer un canal ou démarrer un DM.
    DM : { type: 'direct', user_id: 42 }
    Canal : { type: 'channel', name: 'fabrication', description: '...', member_ids: [1,2,3] }
    """
    user = _require(request)
    uid = user["id"]
    data = await request.json()
    ch_type = (data.get("type") or "channel").strip()
    if ch_type not in ("channel", "direct"):
        raise HTTPException(status_code=400, detail="type doit être 'channel' ou 'direct'")

    now = _now_iso()

    with get_db() as conn:
        if ch_type == "direct":
            other_id = data.get("user_id")
            if not other_id:
                raise HTTPException(status_code=400, detail="user_id requis pour un DM")
            other_id = int(other_id)
            if other_id == uid:
                raise HTTPException(status_code=400, detail="Impossible de créer un DM avec soi-même")
            other = conn.execute(
                "SELECT id FROM users WHERE id=? AND actif=1 LIMIT 1",
                (other_id,),
            ).fetchone()
            if not other:
                raise HTTPException(status_code=404, detail="Utilisateur introuvable")

            existing = conn.execute(
                """SELECT c.id FROM chat_channels c
                   JOIN chat_members cm1 ON cm1.channel_id = c.id AND cm1.user_id = ?
                   JOIN chat_members cm2 ON cm2.channel_id = c.id AND cm2.user_id = ?
                   WHERE c.type = 'direct' AND c.archived_at IS NULL
                   LIMIT 1""",
                (uid, other_id),
            ).fetchone()
            if existing:
                return {"id": existing["id"], "existing": True}

            cur = conn.execute(
                "INSERT INTO chat_channels (type, created_by, created_at) VALUES ('direct',?,?)",
                (uid, now),
            )
            ch_id = cur.lastrowid
            for member_id in (uid, other_id):
                conn.execute(
                    "INSERT OR IGNORE INTO chat_members (channel_id, user_id, joined_at) VALUES (?,?,?)",
                    (ch_id, member_id, now),
                )

        else:
            name = (data.get("name") or "").strip()
            if not name:
                raise HTTPException(status_code=400, detail="name requis pour un canal")
            if len(name) > 60:
                raise HTTPException(status_code=400, detail="Nom de canal trop long (max 60 caractères)")
            dupe = conn.execute(
                """SELECT id FROM chat_channels
                   WHERE type='channel' AND lower(name)=lower(?) AND archived_at IS NULL LIMIT 1""",
                (name,),
            ).fetchone()
            if dupe:
                raise HTTPException(status_code=409, detail=f"Un canal '{name}' existe déjà")

            description = (data.get("description") or "").strip() or None
            cur = conn.execute(
                """INSERT INTO chat_channels (type, name, description, created_by, created_at)
                   VALUES ('channel', ?, ?, ?, ?)""",
                (name, description, uid, now),
            )
            ch_id = cur.lastrowid

            member_ids = list({uid} | {int(m) for m in (data.get("member_ids") or [])})
            for mid in member_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO chat_members (channel_id, user_id, joined_at) VALUES (?,?,?)",
                    (ch_id, mid, now),
                )

        conn.commit()

    return {"id": ch_id, "existing": False}


@router.patch("/channels/{channel_id}")
async def update_channel(channel_id: int, request: Request):
    """Mettre à jour nom, description et emoji d'un canal. Réservé admins ou créateur."""
    user = _require(request)
    data = await request.json()
    with get_db() as conn:
        ch = conn.execute(
            "SELECT id, type, created_by FROM chat_channels WHERE id=? AND archived_at IS NULL LIMIT 1",
            (channel_id,),
        ).fetchone()
        if not ch:
            raise HTTPException(status_code=404, detail="Canal introuvable")
        if ch["type"] == "direct":
            raise HTTPException(status_code=400, detail="Impossible de modifier un DM")
        if not _can_manage_channel(user, ch):
            raise HTTPException(status_code=403, detail="Action réservée aux administrateurs ou au créateur")
        name = (data.get("name") or "").strip()
        description = (data.get("description") or "").strip() or None
        emoji = (data.get("emoji") or "").strip() or None
        if not name:
            raise HTTPException(status_code=400, detail="Nom requis")
        if len(name) > 60:
            raise HTTPException(status_code=400, detail="Nom trop long (max 60 caractères)")
        if emoji and len(emoji) > 4:
            raise HTTPException(status_code=400, detail="Emoji invalide")
        conn.execute(
            "UPDATE chat_channels SET name=?, description=?, emoji=? WHERE id=?",
            (name, description, emoji, channel_id),
        )
        conn.commit()
    return {"updated": True}


@router.post("/channels/{channel_id}/join")
def join_channel(channel_id: int, request: Request):
    """Rejoindre un canal existant (canaux publics uniquement — pas les DMs)."""
    user = _require(request)
    with get_db() as conn:
        ch = conn.execute(
            "SELECT id, type FROM chat_channels WHERE id=? AND archived_at IS NULL LIMIT 1",
            (channel_id,),
        ).fetchone()
        if not ch:
            raise HTTPException(status_code=404, detail="Canal introuvable")
        if ch["type"] == "direct":
            raise HTTPException(status_code=403, detail="Impossible de rejoindre un DM")
        conn.execute(
            "INSERT OR IGNORE INTO chat_members (channel_id, user_id, joined_at) VALUES (?,?,?)",
            (channel_id, user["id"], _now_iso()),
        )
        conn.commit()
    return {"joined": True}


def _can_manage_channel(user: dict, ch) -> bool:
    is_admin = user.get("role") in {"superadmin", "direction", "administration", "administration_ventes", "administration_technique"}
    return is_admin or ch["created_by"] == user["id"]


@router.post("/channels/{channel_id}/members")
async def add_member(channel_id: int, request: Request):
    """Ajouter un membre à un canal (admin, direction, administration ou créateur)."""
    user = _require(request)
    data = await request.json()
    target_id = data.get("user_id")
    if target_id is None:
        raise HTTPException(status_code=400, detail="user_id requis")
    target_id = int(target_id)

    with get_db() as conn:
        ch = conn.execute(
            "SELECT id, type, created_by FROM chat_channels WHERE id=? AND archived_at IS NULL LIMIT 1",
            (channel_id,),
        ).fetchone()
        if not ch:
            raise HTTPException(status_code=404, detail="Canal introuvable")
        if ch["type"] == "direct":
            raise HTTPException(status_code=403, detail="Impossible d'ajouter un membre à un DM")
        if not _can_manage_channel(user, ch):
            raise HTTPException(
                status_code=403,
                detail="Action réservée aux administrateurs ou au créateur du canal",
            )
        _assert_member(conn, channel_id, user["id"])
        target = conn.execute(
            "SELECT id FROM users WHERE id=? AND actif=1 LIMIT 1",
            (target_id,),
        ).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Utilisateur introuvable")
        existing = conn.execute(
            "SELECT 1 FROM chat_members WHERE channel_id=? AND user_id=? LIMIT 1",
            (channel_id, target_id),
        ).fetchone()
        if existing:
            return {"added": False, "already_member": True}
        conn.execute(
            "INSERT INTO chat_members (channel_id, user_id, joined_at) VALUES (?,?,?)",
            (channel_id, target_id, _now_iso()),
        )
        conn.commit()
    return {"added": True}


@router.get("/channels/{channel_id}/members")
def channel_members(channel_id: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        _assert_member(conn, channel_id, user["id"])
        rows = conn.execute(
            """SELECT u.id, u.nom, u.role, u.avatar_url, u.humeur_active, u.humeur_valeur, u.humeur_date, cm.joined_at, cm.last_read_at
               FROM chat_members cm JOIN users u ON u.id = cm.user_id
               WHERE cm.channel_id = ?
               ORDER BY u.nom""",
            (channel_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@router.delete("/channels/{channel_id}/members/{target_user_id}")
def remove_member(channel_id: int, target_user_id: int, request: Request):
    """Retire un membre d'un canal (admin, direction, administration ou créateur du canal)."""
    user = _require(request)

    with get_db() as conn:
        ch = conn.execute(
            "SELECT id, type, created_by FROM chat_channels WHERE id=? AND archived_at IS NULL LIMIT 1",
            (channel_id,),
        ).fetchone()
        if not ch:
            raise HTTPException(status_code=404, detail="Canal introuvable")
        if ch["type"] == "direct":
            raise HTTPException(status_code=403, detail="Impossible de retirer un membre d'un DM")

        if not _can_manage_channel(user, ch):
            raise HTTPException(
                status_code=403,
                detail="Action réservée aux administrateurs ou au créateur du canal",
            )

        if target_user_id == user["id"]:
            raise HTTPException(
                status_code=400,
                detail="Utilisez 'Quitter le canal' pour vous retirer vous-même",
            )

        member = conn.execute(
            "SELECT 1 FROM chat_members WHERE channel_id=? AND user_id=? LIMIT 1",
            (channel_id, target_user_id),
        ).fetchone()
        if not member:
            raise HTTPException(status_code=404, detail="Utilisateur non membre de ce canal")

        count = conn.execute(
            "SELECT COUNT(*) as c FROM chat_members WHERE channel_id=?",
            (channel_id,),
        ).fetchone()["c"]
        if count <= 1:
            raise HTTPException(status_code=400, detail="Impossible de retirer le dernier membre")

        conn.execute(
            "DELETE FROM chat_members WHERE channel_id=? AND user_id=?",
            (channel_id, target_user_id),
        )
        conn.commit()

    return {"removed": True}


@router.post("/channels/{channel_id}/typing")
def set_typing(channel_id: int, request: Request):
    """Signale que l'utilisateur est en train d'écrire (expire après _TYPING_TTL s)."""
    user = _require(request)
    with get_db() as conn:
        _assert_member(conn, channel_id, user["id"])
    now = time.time()
    with _typing_lock:
        if channel_id not in _typing_state:
            _typing_state[channel_id] = {}
        _typing_state[channel_id][user["id"]] = {
            "nom": user.get("nom") or user.get("email", ""),
            "expires": now + _TYPING_TTL,
        }
    return {"ok": True}


@router.get("/channels/{channel_id}/typing")
def get_typing(channel_id: int, request: Request):
    """Utilisateurs en train d'écrire dans le canal (hors soi-même)."""
    user = _require(request)
    with get_db() as conn:
        _assert_member(conn, channel_id, user["id"])
    _typing_cleanup(channel_id)
    now = time.time()
    with _typing_lock:
        entries = dict(_typing_state.get(channel_id, {}))
    typists = [
        v["nom"]
        for uid, v in entries.items()
        if uid != user["id"] and v["expires"] > now
    ]
    return {"typists": typists}


# ─── Messages ────────────────────────────────────────────────────────────────

@router.get("/channels/{channel_id}/messages")
def get_messages(
    channel_id: int,
    request: Request,
    before: Optional[str] = None,
    after: Optional[int] = None,
    thread: Optional[int] = None,
    around: Optional[int] = None,
):
    """Messages d'un canal.

    - sans paramètre : les plus récents du flux principal ;
    - `before` (date) : page précédente, pour remonter l'historique ;
    - `after` (id) : nouveautés depuis ce message, plus l'état des fils touchés ;
    - `thread` (id) : un message d'origine et toutes les réponses de son fil ;
    - `around` (id) : de ce message jusqu'au plus récent (saut depuis la recherche).
    Les réponses rangées dans un fil restent hors du flux principal.
    """
    user = _require(request)
    uid = user["id"]
    fils_touches: list[dict] = []
    has_more = False
    with get_db() as conn:
        _assert_member(conn, channel_id, uid)
        base = f"""SELECT {_MSG_SELECT}
                   FROM chat_messages m
                   LEFT JOIN users u ON u.id = m.user_id
                   WHERE m.channel_id=?"""

        if thread is not None:
            rows = conn.execute(
                base + " AND (m.id = ? OR m.thread_root_id = ?) ORDER BY m.created_at ASC, m.id ASC",
                (channel_id, int(thread), int(thread)),
            ).fetchall()
            ordered = list(rows)
        elif after is not None:
            after_id = int(after)
            ordered = list(conn.execute(
                base + " AND m.id > ? AND m.thread_root_id IS NULL ORDER BY m.created_at ASC",
                (channel_id, after_id),
            ).fetchall())
            touches = [r["rid"] for r in conn.execute(
                """SELECT DISTINCT thread_root_id AS rid FROM chat_messages
                   WHERE channel_id=? AND id > ? AND thread_root_id IS NOT NULL""",
                (channel_id, after_id),
            ).fetchall()]
            res = _fils_resume(conn, touches)
            fils_touches = [{"root_id": k, **v} for k, v in res.items()]
        elif around is not None:
            cible = conn.execute(
                "SELECT created_at, thread_root_id FROM chat_messages WHERE id=? AND channel_id=?",
                (int(around), channel_id),
            ).fetchone()
            if not cible:
                raise HTTPException(status_code=404, detail="Message introuvable")
            # Une réponse de fil : on se place sur son message d'origine.
            if cible["thread_root_id"]:
                cible = conn.execute(
                    "SELECT created_at FROM chat_messages WHERE id=?", (cible["thread_root_id"],)
                ).fetchone() or cible
            avant = conn.execute(
                base + " AND m.thread_root_id IS NULL AND m.created_at < ? ORDER BY m.created_at DESC LIMIT 10",
                (channel_id, cible["created_at"]),
            ).fetchall()
            apres = conn.execute(
                base + " AND m.thread_root_id IS NULL AND m.created_at >= ? ORDER BY m.created_at ASC LIMIT 400",
                (channel_id, cible["created_at"]),
            ).fetchall()
            ordered = list(reversed(avant)) + list(apres)
            has_more = len(avant) == 10
        elif before:
            rows = conn.execute(
                base + " AND m.thread_root_id IS NULL AND m.created_at < ? ORDER BY m.created_at DESC LIMIT ?",
                (channel_id, before, _PAGE_SIZE),
            ).fetchall()
            ordered = list(reversed(rows))
            has_more = len(rows) == _PAGE_SIZE
        else:
            rows = conn.execute(
                base + " AND m.thread_root_id IS NULL ORDER BY m.created_at DESC LIMIT ?",
                (channel_id, _PAGE_SIZE),
            ).fetchall()
            ordered = list(reversed(rows))
            has_more = len(rows) == _PAGE_SIZE

        msg_ids = [r["id"] for r in ordered]
        reactions_map = _fetch_reactions_map(conn, msg_ids, uid)
        fils = _fils_resume(conn, [r["id"] for r in ordered if not r["thread_root_id"]])

        # Fetch reply_to messages (non-deleted only, lightweight)
        reply_ids = list({r["reply_to_id"] for r in ordered if r["reply_to_id"]})
        reply_map: dict[int, dict] = {}
        if reply_ids:
            ph = ",".join("?" * len(reply_ids))
            rrows = conn.execute(
                f"""SELECT m.id, m.user_nom, m.body, m.deleted_at
                    FROM chat_messages m WHERE m.id IN ({ph})""",
                reply_ids,
            ).fetchall()
            for rr in rrows:
                reply_map[rr["id"]] = {
                    "id": rr["id"],
                    "user_nom": rr["user_nom"] or "",
                    "body": "" if rr["deleted_at"] else (rr["body"] or ""),
                    "is_soft_deleted": bool(rr["deleted_at"]),
                }

        polls_map = _fetch_polls_map(conn, msg_ids, uid)

        conn.execute(
            "UPDATE chat_members SET last_read_at=? WHERE channel_id=? AND user_id=?",
            (_now_iso(), channel_id, uid),
        )
        conn.commit()

    messages = []
    for r in ordered:
        d = _message_dict(
            r, uid, reactions_map.get(r["id"], []),
            reply_map.get(r["reply_to_id"]) if r["reply_to_id"] else None,
            polls_map.get(r["id"]),
        )
        f = fils.get(r["id"])
        d["thread_count"] = f["count"] if f else 0
        d["thread_last_at"] = f["last_at"] if f else ""
        messages.append(d)
    return {"messages": messages, "has_more": has_more, "threads": fils_touches}


@router.post("/channels/{channel_id}/messages")
async def send_message(
    channel_id: int,
    request: Request,
    file: Optional[UploadFile] = File(None),
):
    """Envoyer un message (JSON ou multipart avec pièce jointe)."""
    user = _require(request)
    body = ""
    upload = file
    gif_url = ""
    reply_to_id_raw = None
    thread_raw = None
    att_url, att_name, att_mime, att_size = "", "", "", 0
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        raw_body = form.get("body")
        body = (raw_body if isinstance(raw_body, str) else "").strip()
        thread_raw = form.get("thread_root_id")
        if upload is None:
            f = form.get("file")
            if isinstance(f, UploadFile):
                upload = f
    else:
        data = await request.json()
        body = (data.get("body") or "").strip()
        gif_url = (data.get("gif_url") or "").strip()
        reply_to_id_raw = data.get("reply_to_id")
        thread_raw = data.get("thread_root_id")
        if gif_url:
            allowed_prefixes = (
                "https://media.giphy.com/",
                "https://media0.giphy.com/",
                "https://media1.giphy.com/",
                "https://media2.giphy.com/",
                "https://media3.giphy.com/",
                "https://media4.giphy.com/",
            )
            if not any(gif_url.startswith(p) for p in allowed_prefixes):
                raise HTTPException(status_code=400, detail="URL GIF non autorisée")
            att_url = gif_url
            att_name = "GIF"
            att_mime = "image/gif"
            att_size = 0

    if not body and not upload and not gif_url:
        raise HTTPException(status_code=400, detail="Message vide")
    if body and len(body) > _MAX_BODY:
        raise HTTPException(status_code=400, detail=f"Message trop long (max {_MAX_BODY} caractères)")

    if upload is not None and (upload.filename or ""):
        with get_db() as conn:
            _assert_member(conn, channel_id, user["id"])
        att_url, att_name, att_mime, att_size = await _save_chat_attachment(channel_id, upload)

    now = _now_iso()
    reply_to_id: Optional[int] = None
    if reply_to_id_raw is not None:
        try:
            reply_to_id = int(reply_to_id_raw)
        except (TypeError, ValueError):
            reply_to_id = None

    thread_root_id: Optional[int] = None
    try:
        thread_root_id = int(thread_raw) if thread_raw not in (None, "", "null") else None
    except (TypeError, ValueError):
        thread_root_id = None

    with get_db() as conn:
        _assert_member(conn, channel_id, user["id"])
        # Un fil part d'un message du flux principal de ce canal, jamais d'une réponse.
        if thread_root_id is not None:
            racine = conn.execute(
                "SELECT thread_root_id, deleted_at FROM chat_messages WHERE id=? AND channel_id=? LIMIT 1",
                (thread_root_id, channel_id),
            ).fetchone()
            if not racine or racine["deleted_at"]:
                raise HTTPException(status_code=404, detail="Message d'origine du fil introuvable")
            if racine["thread_root_id"]:
                thread_root_id = int(racine["thread_root_id"])
        # Validate reply_to_id belongs to this channel
        if reply_to_id is not None:
            rcheck = conn.execute(
                "SELECT id FROM chat_messages WHERE id=? AND channel_id=? LIMIT 1",
                (reply_to_id, channel_id),
            ).fetchone()
            if not rcheck:
                reply_to_id = None
        cur = conn.execute(
            """INSERT INTO chat_messages
               (channel_id, user_id, user_nom, body, created_at,
                attachment_url, attachment_name, attachment_mime, attachment_size,
                reply_to_id, thread_root_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                channel_id,
                user["id"],
                user.get("nom") or user.get("email", ""),
                body,
                now,
                att_url or None,
                att_name or None,
                att_mime or None,
                att_size or None,
                reply_to_id,
                thread_root_id,
            ),
        )
        conn.execute(
            "UPDATE chat_members SET last_read_at=? WHERE channel_id=? AND user_id=?",
            (now, channel_id, user["id"]),
        )
        conn.commit()
        mentioned_ids: set[int] = set()
        try:
            if body:
                now_m = _now_iso()
                msg_id = cur.lastrowid
                mentioned_ids = _record_mentions_from_body(
                    conn, msg_id, channel_id, body, user["id"], now_m
                ) or set()
                conn.commit()
        except Exception:
            mentioned_ids = set()
    _signaler_changement()
    # Notifications push (DM ou mentions). Hors transaction, jamais bloquant.
    try:
        _push_notify_chat_message(
            channel_id=channel_id,
            author_id=int(user["id"]),
            author_nom=(user.get("nom") or user.get("email") or "MySifa"),
            body=body,
            mentioned_ids=mentioned_ids,
            is_attachment=bool(att_url),
        )
    except Exception:
        pass
    return {
        "id": cur.lastrowid,
        "created_at": now,
        "body": body,
        "attachment_url": att_url,
        "attachment_name": att_name,
        "attachment_mime": att_mime,
        "attachment_size": att_size,
        "thread_root_id": thread_root_id,
    }


@router.patch("/channels/{channel_id}/messages/{msg_id}")
async def edit_message(channel_id: int, msg_id: int, request: Request):
    """Modifier un message (auteur uniquement, 15 min max après envoi)."""
    user = _require(request)
    data = await request.json()
    new_body = (data.get("body") or "").strip()
    if not new_body:
        raise HTTPException(status_code=400, detail="Message vide")
    if len(new_body) > _MAX_BODY:
        raise HTTPException(status_code=400, detail=f"Message trop long (max {_MAX_BODY} caractères)")
    with get_db() as conn:
        row = conn.execute(
            "SELECT user_id, created_at, deleted_at FROM chat_messages WHERE id=? AND channel_id=? LIMIT 1",
            (msg_id, channel_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Message introuvable")
        if row["deleted_at"]:
            raise HTTPException(status_code=410, detail="Message supprimé")
        if row["user_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Vous ne pouvez modifier que vos propres messages")
        try:
            sent = datetime.fromisoformat(row["created_at"])
            age = (datetime.now(_PARIS).replace(tzinfo=None) - sent).total_seconds()
            if age > 900:
                raise HTTPException(status_code=403, detail="Modification impossible après 15 minutes")
        except HTTPException:
            raise
        except Exception:
            pass
        conn.execute(
            "UPDATE chat_messages SET body=?, edited_at=? WHERE id=?",
            (new_body, _now_iso(), msg_id),
        )
        conn.commit()
    _signaler_changement()
    return {"edited": True, "body": new_body}


@router.get("/channels/{channel_id}/pinned")
def pinned_messages(channel_id: int, request: Request):
    """Messages épinglés du canal (max 10)."""
    user = _require(request)
    uid = user["id"]
    with get_db() as conn:
        _assert_member(conn, channel_id, uid)
        rows = conn.execute(
            f"""SELECT {_MSG_SELECT}
               FROM chat_messages m
               LEFT JOIN users u ON u.id = m.user_id
               WHERE m.channel_id=? AND m.pinned_at IS NOT NULL AND m.deleted_at IS NULL
               ORDER BY m.pinned_at DESC LIMIT 10""",
            (channel_id,),
        ).fetchall()
        reactions_map = _fetch_reactions_map(conn, [r["id"] for r in rows], uid)
    return [_message_dict(r, uid, reactions_map.get(r["id"], [])) for r in rows]


@router.post("/channels/{channel_id}/messages/{msg_id}/pin")
def pin_message(channel_id: int, msg_id: int, request: Request):
    """Épingler un message. Réservé admins ou créateur du canal."""
    user = _require(request)
    is_admin = user.get("role") in {"superadmin", "direction", "administration", "administration_ventes", "administration_technique"}
    with get_db() as conn:
        ch = conn.execute(
            "SELECT created_by FROM chat_channels WHERE id=? AND archived_at IS NULL LIMIT 1",
            (channel_id,),
        ).fetchone()
        if not ch:
            raise HTTPException(status_code=404, detail="Canal introuvable")
        if not is_admin and ch["created_by"] != user["id"]:
            raise HTTPException(status_code=403, detail="Réservé aux administrateurs ou au créateur du canal")
        msg = conn.execute(
            "SELECT id FROM chat_messages WHERE id=? AND channel_id=? AND deleted_at IS NULL LIMIT 1",
            (msg_id, channel_id),
        ).fetchone()
        if not msg:
            raise HTTPException(status_code=404, detail="Message introuvable")
        conn.execute(
            "UPDATE chat_messages SET pinned_at=?, pinned_by=? WHERE id=?",
            (_now_iso(), user["id"], msg_id),
        )
        conn.commit()
    return {"pinned": True}


@router.delete("/channels/{channel_id}/messages/{msg_id}/pin")
def unpin_message(channel_id: int, msg_id: int, request: Request):
    """Retirer l'épingle d'un message."""
    user = _require(request)
    is_admin = user.get("role") in {"superadmin", "direction", "administration", "administration_ventes", "administration_technique"}
    with get_db() as conn:
        ch = conn.execute(
            "SELECT created_by FROM chat_channels WHERE id=? LIMIT 1",
            (channel_id,),
        ).fetchone()
        if not is_admin and (not ch or ch["created_by"] != user["id"]):
            raise HTTPException(status_code=403, detail="Réservé aux administrateurs")
        conn.execute(
            "UPDATE chat_messages SET pinned_at=NULL, pinned_by=NULL WHERE id=? AND channel_id=?",
            (msg_id, channel_id),
        )
        conn.commit()
    return {"unpinned": True}


@router.delete("/channels/{channel_id}/messages/{msg_id}")
def delete_message(channel_id: int, msg_id: int, request: Request):
    """Soft-delete — réservé à l'auteur du message (les admins ne peuvent pas)."""
    user = _require(request)
    with get_db() as conn:
        row = conn.execute(
            "SELECT user_id, deleted_at FROM chat_messages WHERE id=? AND channel_id=? LIMIT 1",
            (msg_id, channel_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Message introuvable")
        if row["deleted_at"]:
            raise HTTPException(status_code=410, detail="Message déjà supprimé")
        if row["user_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Vous ne pouvez supprimer que vos propres messages")
        conn.execute(
            "UPDATE chat_messages SET deleted_at=? WHERE id=?",
            (_now_iso(), msg_id),
        )
        conn.commit()
    _signaler_changement()
    return {"deleted": True}


@router.post("/channels/{channel_id}/messages/{msg_id}/forward")
async def forward_message(channel_id: int, msg_id: int, request: Request):
    """Transférer un message vers un ou plusieurs utilisateurs (DMs).

    Body: { "user_ids": [1, 2, 3] }
    Crée un DM avec chaque utilisateur cible (ou réutilise l'existant)
    et y envoie le message avec is_forwarded=1.
    """
    user = _require(request)
    uid = user["id"]
    data = await request.json()
    target_user_ids: list[int] = [int(x) for x in (data.get("user_ids") or []) if x]
    if not target_user_ids:
        raise HTTPException(status_code=400, detail="Au moins un destinataire requis")
    if len(target_user_ids) > 20:
        raise HTTPException(status_code=400, detail="Maximum 20 destinataires")

    now = _now_iso()
    with get_db() as conn:
        _assert_member(conn, channel_id, uid)
        # Fetch original message
        orig = conn.execute(
            "SELECT id, user_nom, body, deleted_at, attachment_url, attachment_name, attachment_mime, attachment_size FROM chat_messages WHERE id=? AND channel_id=? LIMIT 1",
            (msg_id, channel_id),
        ).fetchone()
        if not orig:
            raise HTTPException(status_code=404, detail="Message introuvable")
        if orig["deleted_at"]:
            raise HTTPException(status_code=410, detail="Impossible de transférer un message supprimé")

        forwarded_from_nom = orig["user_nom"] or ""
        body = orig["body"] or ""
        att_url = orig["attachment_url"] or ""
        att_name = orig["attachment_name"] or ""
        att_mime = orig["attachment_mime"] or ""
        att_size = orig["attachment_size"] or 0

        created_channel_ids: list[int] = []

        for target_uid in target_user_ids:
            if target_uid == uid:
                continue
            # Check user exists
            tuser = conn.execute(
                "SELECT id FROM users WHERE id=? AND actif=1 LIMIT 1", (target_uid,)
            ).fetchone()
            if not tuser:
                continue
            # Find or create DM
            existing_dm = conn.execute(
                """SELECT c.id FROM chat_channels c
                   JOIN chat_members cm1 ON cm1.channel_id = c.id AND cm1.user_id = ?
                   JOIN chat_members cm2 ON cm2.channel_id = c.id AND cm2.user_id = ?
                   WHERE c.type = 'direct' AND c.archived_at IS NULL LIMIT 1""",
                (uid, target_uid),
            ).fetchone()
            if existing_dm:
                dm_id = existing_dm["id"]
            else:
                cur_dm = conn.execute(
                    "INSERT INTO chat_channels (type, created_by, created_at) VALUES ('direct', ?, ?)",
                    (uid, now),
                )
                dm_id = cur_dm.lastrowid
                conn.execute(
                    "INSERT OR IGNORE INTO chat_members (channel_id, user_id, joined_at) VALUES (?,?,?)",
                    (dm_id, uid, now),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO chat_members (channel_id, user_id, joined_at) VALUES (?,?,?)",
                    (dm_id, target_uid, now),
                )
            # Insert forwarded message
            conn.execute(
                """INSERT INTO chat_messages
                   (channel_id, user_id, user_nom, body, created_at,
                    attachment_url, attachment_name, attachment_mime, attachment_size,
                    is_forwarded, forwarded_from_nom)
                   VALUES (?,?,?,?,?,?,?,?,?,1,?)""",
                (
                    dm_id,
                    uid,
                    user.get("nom") or user.get("email", ""),
                    body,
                    now,
                    att_url or None,
                    att_name or None,
                    att_mime or None,
                    att_size or None,
                    forwarded_from_nom,
                ),
            )
            conn.execute(
                "UPDATE chat_members SET last_read_at=? WHERE channel_id=? AND user_id=?",
                (now, dm_id, uid),
            )
            created_channel_ids.append(dm_id)

        conn.commit()

    # Notifications push pour chaque DM créé par le forward (jamais bloquant).
    try:
        author_nom = user.get("nom") or user.get("email") or "MySifa"
        for dm_id in created_channel_ids:
            _push_notify_chat_message(
                channel_id=dm_id,
                author_id=uid,
                author_nom=author_nom,
                body=body or "",
                mentioned_ids=None,
                is_attachment=bool(att_url),
            )
    except Exception:
        pass

    return {"forwarded": True, "channel_ids": created_channel_ids}


@router.post("/channels/{channel_id}/messages/{msg_id}/reactions")
async def toggle_reaction(channel_id: int, msg_id: int, request: Request):
    """
    Réaction emoji — une seule par utilisateur et par message.
    Même emoji : retire la réaction.
    Autre emoji : remplace la réaction précédente.
    """
    user = _require(request)
    data = await request.json()
    emoji = (data.get("emoji") or "").strip()
    if not emoji:
        raise HTTPException(status_code=400, detail="Emoji manquant")
    # Validation permissive : longueur en bytes raisonnable, pas d'espaces / contrôles
    if len(emoji.encode("utf-8")) > _REACTION_MAX_BYTES:
        raise HTTPException(status_code=400, detail="Emoji invalide")
    if any(ch.isspace() or ord(ch) < 0x20 for ch in emoji):
        raise HTTPException(status_code=400, detail="Emoji invalide")

    now = _now_iso()
    with get_db() as conn:
        _assert_member(conn, channel_id, user["id"])
        msg = conn.execute(
            "SELECT id FROM chat_messages WHERE id=? AND channel_id=? AND deleted_at IS NULL LIMIT 1",
            (msg_id, channel_id),
        ).fetchone()
        if not msg:
            raise HTTPException(status_code=404, detail="Message introuvable")

        mine = conn.execute(
            "SELECT id, emoji FROM chat_reactions WHERE message_id=? AND user_id=?",
            (msg_id, user["id"]),
        ).fetchall()

        for row in mine:
            if row["emoji"] == emoji:
                conn.execute("DELETE FROM chat_reactions WHERE id=?", (row["id"],))
                conn.commit()
                return {"added": False, "emoji": emoji, "replaced": None}

        for row in mine:
            conn.execute("DELETE FROM chat_reactions WHERE id=?", (row["id"],))

        replaced = mine[0]["emoji"] if mine else None
        conn.execute(
            "INSERT INTO chat_reactions (message_id, user_id, user_nom, emoji, created_at) VALUES (?,?,?,?,?)",
            (msg_id, user["id"], user.get("nom") or user.get("email", ""), emoji, now),
        )
        conn.commit()
    return {"added": True, "emoji": emoji, "replaced": replaced}


# ─── Mentions, GIPHY, préférences ────────────────────────────────────────────

@router.get("/mentions/unread")
def unread_mentions(request: Request):
    """Nombre total de mentions non lues pour l'utilisateur connecté."""
    user = _require(request)
    uid = user["id"]
    with get_db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as n FROM chat_mentions WHERE mentioned_user_id=? AND read_at IS NULL",
            (uid,),
        ).fetchone()
    return {"count": int(row["n"] if row else 0)}


def _fmt_gif(g: dict) -> dict:
    images = g.get("images", {})
    preview = (
        images.get("fixed_height", {}).get("url", "")
        or images.get("fixed_height_small", {}).get("url", "")
    )
    original = images.get("original", {}).get("url", "")
    downsized = images.get("downsized", {}).get("url", original)
    return {
        "id": g.get("id", ""),
        "title": g.get("title", ""),
        "url": downsized or original,
        "preview_url": preview or downsized or original,
    }


@router.get("/giphy/search")
def giphy_search(request: Request, q: str = "", limit: int = 24):
    """Proxy GIPHY search. Nécessite GIPHY_API_KEY dans config.py."""
    _require(request)
    from config import GIPHY_API_KEY
    if not GIPHY_API_KEY:
        return {"data": [], "disabled": True}
    limit = max(1, min(int(limit), 48))
    try:
        import httpx
        r = httpx.get(
            "https://api.giphy.com/v1/gifs/search",
            params={"api_key": GIPHY_API_KEY, "q": q, "limit": limit, "rating": "pg", "lang": "fr"},
            timeout=8.0,
        )
        r.raise_for_status()
        gifs = r.json().get("data", [])
    except Exception:
        raise HTTPException(status_code=502, detail="Erreur GIPHY")
    return {"data": [_fmt_gif(g) for g in gifs], "disabled": False}


@router.get("/giphy/trending")
def giphy_trending(request: Request, limit: int = 24):
    """Proxy GIPHY trending."""
    _require(request)
    from config import GIPHY_API_KEY
    if not GIPHY_API_KEY:
        return {"data": [], "disabled": True}
    limit = max(1, min(int(limit), 48))
    try:
        import httpx
        r = httpx.get(
            "https://api.giphy.com/v1/gifs/trending",
            params={"api_key": GIPHY_API_KEY, "limit": limit, "rating": "pg"},
            timeout=8.0,
        )
        r.raise_for_status()
        gifs = r.json().get("data", [])
    except Exception:
        raise HTTPException(status_code=502, detail="Erreur GIPHY")
    return {"data": [_fmt_gif(g) for g in gifs], "disabled": False}


@router.patch("/notif-prefs")
async def update_notif_prefs(request: Request):
    """Enregistre la préférence notifications navigateur."""
    user = _require(request)
    data = await request.json()
    browser_notif = 1 if data.get("browser_notif") else 0
    now = _now_iso()
    with get_db() as conn:
        conn.execute(
            "UPDATE users SET notif_browser=?, notif_asked_at=? WHERE id=?",
            (browser_notif, now, user["id"]),
        )
        conn.commit()
    return {"ok": True}


# ─── Utilitaires ─────────────────────────────────────────────────────────────

@router.get("/users")
def list_users(request: Request, q: str = ""):
    """Liste des utilisateurs actifs (pour démarrer un DM ou ajouter à un canal)."""
    user = _require(request)
    uid = user["id"]
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, nom, role, avatar_url, humeur_active, humeur_valeur, humeur_date FROM users WHERE actif=1 ORDER BY nom",
        ).fetchall()
    users = [dict(r) for r in rows if r["id"] != uid]
    if q:
        ql = q.lower()
        users = [u for u in users if ql in (u.get("nom") or "").lower()]
    return users


@router.get("/unread")
def unread_total(request: Request):
    """Total non-lus + dernier message (preview barre portail).

    Les conversations en sourdine n'y comptent pas ; leurs mentions
    personnelles restent signalées par /mentions/unread.
    """
    user = _require(request)
    uid = user["id"]
    now = _now_iso()
    with get_db() as conn:
        row = conn.execute(
            """SELECT COUNT(*) as c
               FROM chat_messages m
               JOIN chat_members cm ON cm.channel_id = m.channel_id AND cm.user_id = ?
               WHERE m.deleted_at IS NULL AND m.user_id != ?
                 AND (cm.last_read_at IS NULL OR m.created_at > cm.last_read_at)
                 AND (cm.muted_until IS NULL OR cm.muted_until <= ?)
                 AND """ + _SQL_COMPTE_POUR_MOI,
            (uid, uid, now, uid, uid),
        ).fetchone()
        last = conn.execute(
            """SELECT m.body, m.user_nom, m.created_at, ch.name AS channel_name, ch.type AS channel_type
               FROM chat_messages m
               JOIN chat_members cm ON cm.channel_id = m.channel_id AND cm.user_id = ?
               JOIN chat_channels ch ON ch.id = m.channel_id
               WHERE m.deleted_at IS NULL AND m.user_id != ?
                 AND (cm.last_read_at IS NULL OR m.created_at > cm.last_read_at)
                 AND (cm.muted_until IS NULL OR cm.muted_until <= ?)
                 AND """ + _SQL_COMPTE_POUR_MOI + """
               ORDER BY m.created_at DESC LIMIT 1""",
            (uid, uid, now, uid, uid),
        ).fetchone()
    last_msg = None
    if last:
        last_msg = dict(last)
        last_msg["from_nom"] = last["user_nom"]
    return {"unread": row["c"], "last_message": last_msg}


@router.post("/channels/seed-defaults")
def seed_default_channels(request: Request):
    """Crée les canaux par défaut si absents. Réservé au superadmin. Idempotent."""
    user = _require(request)
    if user.get("role") != ROLE_SUPERADMIN:
        raise HTTPException(status_code=403, detail="Réservé au superadmin")

    with get_db() as conn:
        created = _seed_default_channels(conn, user["id"])
        conn.commit()
    return {"created": created}


# ─── Helpers privés ──────────────────────────────────────────────────────────

def _assert_member(conn, channel_id: int, user_id: int) -> None:
    row = conn.execute(
        "SELECT 1 FROM chat_members WHERE channel_id=? AND user_id=? LIMIT 1",
        (channel_id, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="Accès refusé à ce canal")


# ─── Sondages (polls) ────────────────────────────────────────────────────────
#
# Un sondage est rattaché à un chat_messages (body=""). Il porte question,
# options ordonnées, votes.
#
# Modes de vote :
#   • Nominatif  : chat_poll_votes stocke user_id + user_nom
#   • Anonyme    : chat_poll_votes stocke user_id=NULL, user_nom=NULL,
#                   voter_hash = SHA256(SECRET_KEY || poll_id || user_id)
#     → l'API ne renvoie JAMAIS la liste des votants pour un sondage anonyme.
#     → le hash reste déterministe pour permettre :
#         - déduplication (1 vote par option par utilisateur)
#         - affichage persistant du "vous avez voté ici" pour l'utilisateur
#     → un opérateur ayant accès simultanément à la DB et au SECRET_KEY pourrait
#       théoriquement reconstruire les votes ; c'est un trade-off documenté.

def _voter_hash(poll_id: int, user_id: int) -> str:
    from config import SECRET_KEY
    raw = f"{SECRET_KEY}::poll::{poll_id}::{user_id}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _compute_closes_at(preset: str) -> Optional[str]:
    """Convertit 'never|1h|24h|3d|7d' en ISO Paris ou None."""
    if not preset or preset == "never":
        return None
    now = datetime.now(_PARIS).replace(tzinfo=None)
    delta = {
        "1h": timedelta(hours=1),
        "24h": timedelta(days=1),
        "3d": timedelta(days=3),
        "7d": timedelta(days=7),
    }.get(preset)
    if not delta:
        return None
    return (now + delta).strftime("%Y-%m-%dT%H:%M:%S")


def _poll_is_closed(row) -> bool:
    if row["closed_at"]:
        return True
    if row["closes_at"]:
        try:
            return datetime.strptime(row["closes_at"], "%Y-%m-%dT%H:%M:%S") <= \
                   datetime.now(_PARIS).replace(tzinfo=None)
        except Exception:
            return False
    return False


def _can_manage_poll(user: dict, poll_row) -> bool:
    """Créateur, direction, superadmin peuvent clôturer un sondage."""
    if int(poll_row["created_by"]) == int(user["id"]):
        return True
    role = (user.get("role") or "").lower()
    return role in _POLL_ADMIN_ROLES


def _poll_dict(conn, poll_row, uid: int) -> dict:
    """Sérialise un sondage complet pour l'API (options + counts + voté_par_moi)."""
    pid = poll_row["id"]
    anonymous = bool(poll_row["anonymous"])
    options = conn.execute(
        "SELECT id, position, label FROM chat_poll_options "
        "WHERE poll_id=? ORDER BY position ASC, id ASC",
        (pid,),
    ).fetchall()
    counts_rows = conn.execute(
        "SELECT option_id, COUNT(*) AS c FROM chat_poll_votes "
        "WHERE poll_id=? GROUP BY option_id",
        (pid,),
    ).fetchall()
    counts_map = {r["option_id"]: r["c"] for r in counts_rows}

    if anonymous:
        vhash = _voter_hash(pid, uid)
        mine_rows = conn.execute(
            "SELECT option_id FROM chat_poll_votes WHERE poll_id=? AND voter_hash=?",
            (pid, vhash),
        ).fetchall()
    else:
        mine_rows = conn.execute(
            "SELECT option_id FROM chat_poll_votes WHERE poll_id=? AND user_id=?",
            (pid, uid),
        ).fetchall()
    mine_set = {r["option_id"] for r in mine_rows}

    total_votes = sum(counts_map.values())
    total_voters_row = conn.execute(
        "SELECT COUNT(DISTINCT COALESCE(user_id, voter_hash)) AS c "
        "FROM chat_poll_votes WHERE poll_id=?",
        (pid,),
    ).fetchone()
    total_voters = int(total_voters_row["c"]) if total_voters_row else 0

    is_closed = _poll_is_closed(poll_row)
    # closed_by peut être absent si migration v142 pas encore jouée
    try:
        closed_by = poll_row["closed_by"]
    except (KeyError, IndexError):
        closed_by = None
    closed_by_nom = ""
    if closed_by:
        r = conn.execute("SELECT nom FROM users WHERE id=? LIMIT 1", (closed_by,)).fetchone()
        if r:
            closed_by_nom = r["nom"] or ""
    if is_closed:
        if closed_by:
            closed_reason = "manual"
        elif poll_row["closes_at"]:
            closed_reason = "deadline"
        else:
            closed_reason = "unknown"
    else:
        closed_reason = ""

    return {
        "id": pid,
        "message_id": poll_row["message_id"],
        "channel_id": poll_row["channel_id"],
        "question": poll_row["question"] or "",
        "multi_choice": bool(poll_row["multi_choice"]),
        "anonymous": anonymous,
        "closes_at": poll_row["closes_at"] or "",
        "closed_at": poll_row["closed_at"] or "",
        "closed_by": closed_by,
        "closed_by_nom": closed_by_nom,
        "closed_reason": closed_reason,
        "is_closed": is_closed,
        "created_by": poll_row["created_by"],
        "created_at": poll_row["created_at"],
        "total_votes": total_votes,
        "total_voters": total_voters,
        "options": [
            {
                "id": o["id"],
                "position": o["position"],
                "label": o["label"] or "",
                "count": int(counts_map.get(o["id"], 0)),
                "voted_by_me": o["id"] in mine_set,
            }
            for o in options
        ],
    }


def _fetch_polls_map(conn, msg_ids: List[int], uid: int) -> dict[int, dict]:
    """Charge en batch les sondages liés à un lot de messages."""
    if not msg_ids:
        return {}
    ph = ",".join("?" * len(msg_ids))
    rows = conn.execute(
        f"""SELECT id, message_id, channel_id, question, multi_choice, anonymous,
                   closes_at, closed_at, closed_by, created_by, created_at
            FROM chat_polls WHERE message_id IN ({ph})""",
        msg_ids,
    ).fetchall()
    return {r["message_id"]: _poll_dict(conn, r, uid) for r in rows}


@router.post("/channels/{channel_id}/polls")
async def create_poll(channel_id: int, request: Request):
    """Créer un sondage dans un canal. Crée le chat_messages porteur + le poll."""
    user = _require(request)
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="JSON invalide")

    question = (data.get("question") or "").strip()
    raw_options = data.get("options") or []
    multi_choice = 1 if bool(data.get("multi_choice")) else 0
    anonymous = 1 if bool(data.get("anonymous")) else 0
    close_preset = str(data.get("close_preset") or "never").strip().lower()

    if not question:
        raise HTTPException(status_code=400, detail="Question requise")
    if len(question) > _POLL_MAX_QUESTION_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"Question trop longue (max {_POLL_MAX_QUESTION_LEN} car).",
        )
    if not isinstance(raw_options, list):
        raise HTTPException(status_code=400, detail="Options invalides")

    seen: set[str] = set()
    options: list[str] = []
    for raw in raw_options:
        if not isinstance(raw, str):
            continue
        lab = raw.strip()
        if not lab:
            continue
        if len(lab) > _POLL_MAX_OPTION_LEN:
            raise HTTPException(
                status_code=400,
                detail=f"Option trop longue (max {_POLL_MAX_OPTION_LEN} car).",
            )
        key = lab.lower()
        if key in seen:
            continue
        seen.add(key)
        options.append(lab)
        if len(options) >= _POLL_MAX_OPTIONS:
            break
    if len(options) < _POLL_MIN_OPTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Au moins {_POLL_MIN_OPTIONS} options distinctes requises.",
        )

    if close_preset not in _POLL_CLOSE_PRESETS:
        close_preset = "never"
    closes_at = _compute_closes_at(close_preset)

    now = _now_iso()
    with get_db() as conn:
        _assert_member(conn, channel_id, user["id"])
        cur = conn.execute(
            """INSERT INTO chat_messages
               (channel_id, user_id, user_nom, body, created_at)
               VALUES (?,?,?,?,?)""",
            (
                channel_id,
                user["id"],
                user.get("nom") or user.get("email", ""),
                "",
                now,
            ),
        )
        msg_id = cur.lastrowid
        pcur = conn.execute(
            """INSERT INTO chat_polls
               (message_id, channel_id, question, multi_choice, anonymous,
                closes_at, closed_at, created_by, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                msg_id,
                channel_id,
                question,
                multi_choice,
                anonymous,
                closes_at,
                None,
                user["id"],
                now,
            ),
        )
        poll_id = pcur.lastrowid
        for i, lab in enumerate(options):
            conn.execute(
                "INSERT INTO chat_poll_options (poll_id, position, label) VALUES (?,?,?)",
                (poll_id, i, lab),
            )
        conn.execute(
            "UPDATE chat_members SET last_read_at=? WHERE channel_id=? AND user_id=?",
            (now, channel_id, user["id"]),
        )
        conn.commit()

        msg_row = conn.execute(
            f"""SELECT {_MSG_SELECT}
                FROM chat_messages m
                LEFT JOIN users u ON u.id = m.user_id
                WHERE m.id=? LIMIT 1""",
            (msg_id,),
        ).fetchone()
        poll_row = conn.execute(
            """SELECT id, message_id, channel_id, question, multi_choice, anonymous,
                      closes_at, closed_at, closed_by, created_by, created_at
               FROM chat_polls WHERE id=?""",
            (poll_id,),
        ).fetchone()
        poll = _poll_dict(conn, poll_row, user["id"])

    try:
        _push_notify_chat_message(
            channel_id=channel_id,
            author_id=int(user["id"]),
            author_nom=(user.get("nom") or user.get("email") or "MySifa"),
            body=f"Sondage : {question}",
            mentioned_ids=set(),
            is_attachment=False,
        )
    except Exception:
        pass

    return _message_dict(msg_row, user["id"], [], None, poll)


@router.post("/polls/{poll_id}/vote")
async def vote_poll(poll_id: int, request: Request):
    """Voter sur un sondage. Remplace le(s) vote(s) précédents de l'utilisateur."""
    user = _require(request)
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="JSON invalide")

    raw_ids = data.get("option_ids") or []
    if not isinstance(raw_ids, list):
        raise HTTPException(status_code=400, detail="option_ids invalide")
    try:
        option_ids = [int(x) for x in raw_ids]
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="option_ids invalide")
    option_ids = list(dict.fromkeys(option_ids))

    with get_db() as conn:
        poll_row = conn.execute(
            """SELECT id, message_id, channel_id, question, multi_choice, anonymous,
                      closes_at, closed_at, closed_by, created_by, created_at
               FROM chat_polls WHERE id=? LIMIT 1""",
            (poll_id,),
        ).fetchone()
        if not poll_row:
            raise HTTPException(status_code=404, detail="Sondage introuvable")
        _assert_member(conn, poll_row["channel_id"], user["id"])
        if _poll_is_closed(poll_row):
            raise HTTPException(status_code=409, detail="Sondage clôturé")

        if not poll_row["multi_choice"] and len(option_ids) > 1:
            raise HTTPException(
                status_code=400, detail="Un seul choix autorisé sur ce sondage."
            )

        if option_ids:
            ph = ",".join("?" * len(option_ids))
            valid = conn.execute(
                f"SELECT id FROM chat_poll_options WHERE poll_id=? AND id IN ({ph})",
                [poll_id, *option_ids],
            ).fetchall()
            if len(valid) != len(option_ids):
                raise HTTPException(status_code=400, detail="Option invalide")

        anonymous = bool(poll_row["anonymous"])
        now = _now_iso()

        if anonymous:
            vhash = _voter_hash(poll_id, user["id"])
            conn.execute(
                "DELETE FROM chat_poll_votes WHERE poll_id=? AND voter_hash=?",
                (poll_id, vhash),
            )
            for oid in option_ids:
                conn.execute(
                    """INSERT INTO chat_poll_votes
                       (poll_id, option_id, user_id, user_nom, voter_hash, voted_at)
                       VALUES (?,?,?,?,?,?)""",
                    (poll_id, oid, None, None, vhash, now),
                )
        else:
            conn.execute(
                "DELETE FROM chat_poll_votes WHERE poll_id=? AND user_id=?",
                (poll_id, user["id"]),
            )
            uname = user.get("nom") or user.get("email", "")
            for oid in option_ids:
                conn.execute(
                    """INSERT INTO chat_poll_votes
                       (poll_id, option_id, user_id, user_nom, voter_hash, voted_at)
                       VALUES (?,?,?,?,?,?)""",
                    (poll_id, oid, user["id"], uname, None, now),
                )
        conn.commit()
        poll = _poll_dict(conn, poll_row, user["id"])

    return {"poll": poll}


@router.post("/polls/{poll_id}/close")
def close_poll(poll_id: int, request: Request):
    """Clôturer manuellement un sondage. Créateur, direction, superadmin."""
    user = _require(request)
    with get_db() as conn:
        poll_row = conn.execute(
            """SELECT id, message_id, channel_id, question, multi_choice, anonymous,
                      closes_at, closed_at, closed_by, created_by, created_at
               FROM chat_polls WHERE id=? LIMIT 1""",
            (poll_id,),
        ).fetchone()
        if not poll_row:
            raise HTTPException(status_code=404, detail="Sondage introuvable")
        _assert_member(conn, poll_row["channel_id"], user["id"])
        if not _can_manage_poll(user, poll_row):
            raise HTTPException(
                status_code=403,
                detail="Seul le créateur ou la direction peut clôturer.",
            )
        if poll_row["closed_at"]:
            return {"poll": _poll_dict(conn, poll_row, user["id"])}
        now = _now_iso()
        conn.execute(
            "UPDATE chat_polls SET closed_at=?, closed_by=? WHERE id=?",
            (now, user["id"], poll_id),
        )
        conn.commit()
        poll_row = conn.execute(
            """SELECT id, message_id, channel_id, question, multi_choice, anonymous,
                      closes_at, closed_at, closed_by, created_by, created_at
               FROM chat_polls WHERE id=? LIMIT 1""",
            (poll_id,),
        ).fetchone()
        return {"poll": _poll_dict(conn, poll_row, user["id"])}


@router.get("/polls/{poll_id}/voters")
def poll_voters(poll_id: int, request: Request):
    """Liste des votants par option. Refusé si le sondage est anonyme."""
    user = _require(request)
    with get_db() as conn:
        poll_row = conn.execute(
            "SELECT id, channel_id, anonymous FROM chat_polls WHERE id=? LIMIT 1",
            (poll_id,),
        ).fetchone()
        if not poll_row:
            raise HTTPException(status_code=404, detail="Sondage introuvable")
        _assert_member(conn, poll_row["channel_id"], user["id"])
        if poll_row["anonymous"]:
            raise HTTPException(
                status_code=403, detail="Sondage anonyme — votants non révélés."
            )
        rows = conn.execute(
            """SELECT option_id, user_id, user_nom, voted_at
               FROM chat_poll_votes WHERE poll_id=?
               ORDER BY option_id, voted_at ASC""",
            (poll_id,),
        ).fetchall()
        return {
            "voters": [
                {
                    "option_id": r["option_id"],
                    "user_id": r["user_id"],
                    "user_nom": r["user_nom"] or "",
                    "voted_at": r["voted_at"],
                }
                for r in rows
            ]
        }


@router.post("/polls/{poll_id}/reopen")
def reopen_poll(poll_id: int, request: Request):
    """Rouvrir un sondage clôturé. Créateur, direction, superadmin.
    Efface closed_at, closed_by ET closes_at (évite re-fermeture immédiate).
    """
    user = _require(request)
    with get_db() as conn:
        poll_row = conn.execute(
            """SELECT id, message_id, channel_id, question, multi_choice, anonymous,
                      closes_at, closed_at, closed_by, created_by, created_at
               FROM chat_polls WHERE id=? LIMIT 1""",
            (poll_id,),
        ).fetchone()
        if not poll_row:
            raise HTTPException(status_code=404, detail="Sondage introuvable")
        _assert_member(conn, poll_row["channel_id"], user["id"])
        if not _can_manage_poll(user, poll_row):
            raise HTTPException(
                status_code=403,
                detail="Seul le créateur ou la direction peut rouvrir.",
            )
        conn.execute(
            "UPDATE chat_polls SET closed_at=NULL, closed_by=NULL, closes_at=NULL WHERE id=?",
            (poll_id,),
        )
        conn.commit()
        poll_row = conn.execute(
            """SELECT id, message_id, channel_id, question, multi_choice, anonymous,
                      closes_at, closed_at, closed_by, created_by, created_at
               FROM chat_polls WHERE id=? LIMIT 1""",
            (poll_id,),
        ).fetchone()
        return {"poll": _poll_dict(conn, poll_row, user["id"])}


# ─── Préférences de conversation (sourdine, épinglage) ───────────────────────

_SOURDINE_DUREES = {"1h", "demain", "toujours"}


@router.patch("/channels/{channel_id}/prefs")
async def update_channel_prefs(channel_id: int, request: Request):
    """Sourdine et épinglage d'une conversation, pour le membre qui appelle.

    Body : {"sourdine": "1h" | "demain" | "toujours" | null, "epingle": bool}
    Une clé absente ne change rien.
    """
    user = _require(request)
    data = await request.json()
    sets, vals = [], []
    if "sourdine" in data:
        d = data.get("sourdine")
        now = datetime.now(_PARIS).replace(tzinfo=None)
        if d in (None, "", False):
            jusqua = None
        elif d == "1h":
            jusqua = (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S")
        elif d == "demain":
            demain = (now + timedelta(days=1)).replace(hour=7, minute=0, second=0)
            jusqua = demain.strftime("%Y-%m-%dT%H:%M:%S")
        elif d == "toujours":
            jusqua = _SOURDINE_TOUJOURS
        else:
            raise HTTPException(status_code=400, detail="Durée de sourdine invalide — 1h, demain ou toujours.")
        sets.append("muted_until=?")
        vals.append(jusqua)
    if "epingle" in data:
        sets.append("pinned_at=?")
        vals.append(_now_iso() if data.get("epingle") else None)
    if not sets:
        raise HTTPException(status_code=400, detail="Aucune préférence à modifier.")
    with get_db() as conn:
        _assert_member(conn, channel_id, user["id"])
        conn.execute(
            f"UPDATE chat_members SET {', '.join(sets)} WHERE channel_id=? AND user_id=?",
            (*vals, channel_id, user["id"]),
        )
        conn.commit()
        row = conn.execute(
            "SELECT muted_until, pinned_at FROM chat_members WHERE channel_id=? AND user_id=?",
            (channel_id, user["id"]),
        ).fetchone()
    return {"muted_until": row["muted_until"], "pinned_at": row["pinned_at"]}


# ─── Recherche dans les messages ─────────────────────────────────────────────

@router.get("/search")
def search_messages(request: Request, q: str = "", limit: int = 30):
    """Messages contenant le texte, dans les conversations dont on est membre."""
    user = _require(request)
    uid = user["id"]
    q = (q or "").strip()
    if len(q) < 2:
        return []
    limit = max(1, min(int(limit or 30), 60))
    motif = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with get_db() as conn:
        rows = conn.execute(
            r"""SELECT m.id, m.channel_id, m.user_id, m.user_nom, m.body, m.created_at,
                      m.thread_root_id, c.type AS channel_type, c.name AS channel_name
               FROM chat_messages m
               JOIN chat_members cm ON cm.channel_id = m.channel_id AND cm.user_id = ?
               JOIN chat_channels c ON c.id = m.channel_id AND c.archived_at IS NULL
               WHERE m.deleted_at IS NULL AND m.body LIKE ? ESCAPE '\'
               ORDER BY m.created_at DESC LIMIT ?""",
            (uid, motif, limit),
        ).fetchall()
        noms_dm: dict[int, str] = {}
        for r in rows:
            if r["channel_type"] == "direct" and r["channel_id"] not in noms_dm:
                o = conn.execute(
                    """SELECT u.nom FROM chat_members cm2 JOIN users u ON u.id = cm2.user_id
                       WHERE cm2.channel_id=? AND cm2.user_id != ? LIMIT 1""",
                    (r["channel_id"], uid),
                ).fetchone()
                noms_dm[r["channel_id"]] = o["nom"] if o else "Message"
    return [
        {
            "id": r["id"],
            "channel_id": r["channel_id"],
            "channel_label": noms_dm.get(r["channel_id"]) if r["channel_type"] == "direct" else (r["channel_name"] or "Canal"),
            "user_nom": r["user_nom"],
            "body": (r["body"] or "")[:300],
            "created_at": r["created_at"],
            "thread_root_id": r["thread_root_id"],
        }
        for r in rows
    ]


# ─── Réglages lus par le widget ──────────────────────────────────────────────

@router.get("/config")
def chat_config(request: Request):
    """Référentiel des liens « #référence » (config.py, surchargeable par .env)."""
    _require(request)
    return {"references": chat_liens_references()}


# ─── Canal rattaché à un dossier ─────────────────────────────────────────────

_RE_DOSSIER_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/-]{0,59}$")


@router.post("/dossier/canal")
async def dossier_canal(request: Request):
    """Ouvre la discussion d'un dossier : la crée au premier appel, y ajoute l'appelant.

    Body : {"ref": "<référence dossier>"}. Un seul canal actif par référence.
    """
    user = _require(request)
    data = await request.json()
    ref = str(data.get("ref") or "").strip()
    if not _RE_DOSSIER_REF.match(ref):
        raise HTTPException(status_code=400, detail="Référence dossier invalide.")
    now = _now_iso()
    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM chat_channels WHERE dossier_ref=? AND archived_at IS NULL ORDER BY id LIMIT 1",
            (ref,),
        ).fetchone()
        if row:
            ch_id = row["id"]
        else:
            cur = conn.execute(
                """INSERT INTO chat_channels (type, name, description, created_by, created_at, dossier_ref)
                   VALUES ('channel', ?, ?, ?, ?, ?)""",
                (f"Dossier {ref}", "Discussion rattachée au dossier.", user["id"], now, ref),
            )
            ch_id = cur.lastrowid
        conn.execute(
            "INSERT OR IGNORE INTO chat_members (channel_id, user_id, joined_at) VALUES (?,?,?)",
            (ch_id, user["id"], now),
        )
        conn.commit()
    _signaler_changement()
    return {"channel_id": ch_id, "ref": ref}


# ─── Temps réel (Server-Sent Events) ─────────────────────────────────────────
#
# Le flux n'envoie pas les messages : il dit « quelque chose a changé dans tes
# conversations », et le widget relit ce qu'il affiche. Deux sources de réveil :
# l'écriture faite par ce processus (immédiat), et un relevé en base toutes les
# 3 s, qui voit aussi les écritures d'un autre processus et les réactions,
# votes et épinglages. Le flux se ferme au bout de 10 min ; le navigateur se
# reconnecte seul.

_SSE_DUREE = 600
_SSE_RELEVE = 3.0


def _empreinte_chat(uid: int) -> tuple:
    with get_db() as conn:
        r = conn.execute(
            """SELECT
                 (SELECT MAX(m.id) FROM chat_messages m
                    JOIN chat_members cm ON cm.channel_id = m.channel_id AND cm.user_id = ?),
                 (SELECT MAX(COALESCE(m.edited_at,'') || '|' || COALESCE(m.deleted_at,'') || '|' || COALESCE(m.pinned_at,''))
                    FROM chat_messages m
                    JOIN chat_members cm ON cm.channel_id = m.channel_id AND cm.user_id = ?
                    WHERE m.edited_at IS NOT NULL OR m.deleted_at IS NOT NULL OR m.pinned_at IS NOT NULL),
                 (SELECT COUNT(*) || ':' || COALESCE(MAX(r.id), 0) FROM chat_reactions r
                    JOIN chat_messages m ON m.id = r.message_id
                    JOIN chat_members cm ON cm.channel_id = m.channel_id AND cm.user_id = ?),
                 (SELECT COUNT(*) FROM chat_members WHERE user_id = ?)""",
            (uid, uid, uid, uid),
        ).fetchone()
        votes = 0
        try:
            v = conn.execute(
                """SELECT COUNT(*) FROM chat_poll_votes pv
                   JOIN chat_polls p ON p.id = pv.poll_id
                   JOIN chat_members cm ON cm.channel_id = p.channel_id AND cm.user_id = ?""",
                (uid,),
            ).fetchone()
            votes = v[0] if v else 0
        except Exception:
            pass
    return tuple(r) + (votes,)


@router.get("/stream")
async def chat_stream(request: Request):
    user = _require(request)
    uid = int(user["id"])

    async def flux():
        debut = time.monotonic()
        try:
            derniere = await asyncio.to_thread(_empreinte_chat, uid)
        except Exception:
            derniere = None
        rev_vue = _rev
        prochain_releve = time.monotonic() + _SSE_RELEVE
        yield "retry: 3000\n\n"
        yield "event: pret\ndata: {}\n\n"
        while time.monotonic() - debut < _SSE_DUREE:
            if await request.is_disconnected():
                return
            await asyncio.sleep(0.5)
            change = False
            if _rev != rev_vue:
                rev_vue = _rev
                change = True
            if time.monotonic() >= prochain_releve:
                prochain_releve = time.monotonic() + _SSE_RELEVE
                try:
                    e = await asyncio.to_thread(_empreinte_chat, uid)
                except Exception:
                    e = derniere
                if e != derniere:
                    derniere = e
                    change = True
            if change:
                yield "event: maj\ndata: " + json.dumps({"t": _now_iso()}) + "\n\n"
            elif int(time.monotonic() - debut) % 25 == 0:
                # Commentaire de maintien : un proxy ne coupe pas un flux muet.
                yield ": ok\n\n"

    return StreamingResponse(
        flux(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            # Empêche la compression GZip (main.py) qui retiendrait les événements.
            "Content-Encoding": "identity",
        },
    )
