import os
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

ACTIVITIES_CHANNEL_NAME = os.getenv("ACTIVITIES_CHANNEL_NAME", "registro-actividades")
ACTIVITIES_CHANNEL_ID = os.getenv("ACTIVITIES_CHANNEL_ID", "").strip()
TRANSACTIONS_CHANNEL_ID = int(os.getenv("TRANSACTIONS_CHANNEL_ID", "1575251539361140826").strip() or "1575251539361140826")
VERIFIED_ROLE_NAME = os.getenv("VERIFIED_ROLE_NAME", "Verificado")
HIGH_RANK_ROLE_NAME = os.getenv("HIGH_RANK_ROLE_NAME", "🏅 Gobierno 🏅")

# Solo "Puntos dobles" (o "x2") activa el multiplicador x2 en actividades por defecto.
DOUBLE_POINTS_ROLES_RAW = os.getenv(
    "DOUBLE_POINTS_ROLES",
    "Puntos dobles, x2",
)
DOUBLE_POINTS_KEYWORDS = [r.strip().casefold() for r in DOUBLE_POINTS_ROLES_RAW.split(",") if r.strip()]

POINTS_PARTICIPANT = 1
POINTS_WINNER = 3
POINTS_GUIDE = 5

REWARDS_CATALOG: dict[str, dict] = {
    "digito_1": {
        "name": "1 Dígito Habbo",
        "cost": 60,
        "period": "Mensual",
        "max_per_period": 2,
        "cooldown_days": 30,
        "emoji": "1️⃣",
        "desc": "Dígito básico. Mínimo de puntos para canjear (Máx. 2/mes).",
    },
    "digitos_3": {
        "name": "3 Dígitos Habbo",
        "cost": 120,
        "period": "Mensual",
        "max_per_period": 2,
        "cooldown_days": 30,
        "emoji": "3️⃣",
        "desc": "Paquete de 3 dígitos (Máx. 2/mes).",
    },
    "creditos_5": {
        "name": "5 Créditos Habbo",
        "cost": 80,
        "period": "Mensual",
        "max_per_period": 4,
        "cooldown_days": 30,
        "emoji": "💰",
        "desc": "Créditos para decorar o comprar en Habbo (Máx. 4/mes).",
    },
    "creditos_15": {
        "name": "15 Créditos Habbo",
        "cost": 170,
        "period": "Mensual",
        "max_per_period": 4,
        "cooldown_days": 30,
        "emoji": "💎",
        "desc": "Paquete mayor de créditos Habbo (Máx. 4/mes).",
    },
    "membresia_vip": {
        "name": "Membresía VIP",
        "cost": 230,
        "period": "Mensual",
        "max_per_period": 1,
        "cooldown_days": 30,
        "emoji": "👑",
        "desc": "Premio exclusivo de membresía (Máx. 1/mes).",
    },
    "caja_hc": {
        "name": "Caja HC",
        "cost": 320,
        "period": "Mensual",
        "max_per_period": 1,
        "cooldown_days": 30,
        "emoji": "📦",
        "desc": "Caja sorpresa HC de Habbo (Máx. 1/mes).",
    },
    "membresia_titanium": {
        "name": "Membresía Titanium",
        "cost": 380,
        "period": "Mensual",
        "max_per_period": 1,
        "cooldown_days": 30,
        "emoji": "🛡️",
        "desc": "Premio exclusivo de membresía (Máx. 1/mes).",
    },
}

MIN_REDEEM_COST = min(item["cost"] for item in REWARDS_CATALOG.values())

HABBO_ALIASES: dict[str, str] = {
    "rubenandres09": "rubenandres",
    "rubenandre09": "rubenandres",
    "rubenandres": "rubenandres",
    "danopsmash": "dan",
    "danospsmash": "dan",
    "danopsmas": "dan",
    "danopsma": "dan",
    "dan": "dan",
    "100mar100": "100mar",
    "100mar": "100mar",
    "felipefrancis": "felipefrancisc",
    "felipefrancisc": "felipefrancisc",
    "cruzazulista": "cruz",
    "cruz": "cruz",
    "luisito32": "luisito",
    "luisito": "luisito",
    "rudamn": "ruda",
    "ruda": "ruda",
    "walesk": "walezk",
    "walezk": "walezk",
    "xavierfeijoo": "xavierfeijo",
    "xavierjeijo": "xavierfeijo",
    "xavierfeijo": "xavierfeijo",
    "vittoriojoss": "vittorio.joss",
    "vitorrio.joss": "vittorio.joss",
    "vittori.joss": "vittorio.joss",
    "vittorio.joss": "vittorio.joss",
    "nicol1312": "nicole1312",
    "nicole1312": "nicole1312",
    "kali1": "kali_1",
    "kali_1": "kali_1",
    "freddy!": "freddy",
    "freddy": "freddy",
    "juand@": "juanda",
    "juanda": "juanda",
    "leisverjose": "leisver",
    "leiverjose": "leisver",
    "leisver": "leisver",
    "multyreplay": "multyrecplay",
    "multyrecplay": "multyrecplay",
    "dominusursus": "dominusursus",
    "andre": "andre",
    "andré": "andre",
    "habbodavid": "habbo_david",
    "habbo_david": "habbo_david",
    "nicol": ":=nicol=:",
    "=nicol=": ":=nicol=:",
    "milkyway": "milkyway",
    "lyra": "-lyra.-",
    "adrianav": "adrianav",
    "adrianette2": "adrinette2",
    "adrinette2": "adrinette2",
    "ypjn19": "yjpn19",
    "yjpn19": "yjpn19",
    "3n3ria": "3n3ri4",
    "3n3ri4": "3n3ri4",
    "solofelicidad": ".solofelicidad.",
    "juan__2000": "juan2000",
    "juan_2000": "juan2000",
    "juan 2000": "juan2000",
    "juan2000": "juan2000",
    "karladayana12": "karladayana12",
}


def clean_raw_name(text: str) -> str:
    cleaned = re.sub(r"[\u200b-\u200f\ufeff`*]", "", text)
    cleaned = cleaned.replace(r"\_", "_").replace(r"\.", ".")
    cleaned = re.sub(r"\[[^\]]+\]", "", cleaned)
    return cleaned.strip()


def normalize_habbo_key(name: str) -> str:
    base = clean_raw_name(name).casefold()
    stripped = re.sub(r"^[._\-:!@]+|[._\-:!@]+$", "", base).strip()
    if stripped in HABBO_ALIASES:
        return HABBO_ALIASES[stripped]
    if base in HABBO_ALIASES:
        return HABBO_ALIASES[base]
    return stripped


def is_high_rank(member: discord.Member) -> bool:
    if member.guild_permissions.administrator:
        return True
    target = HIGH_RANK_ROLE_NAME.casefold()
    for role in member.roles:
        role_cf = role.name.casefold()
        if role_cf == target or "gobierno" in role_cf:
            return True
    return False


def _is_double_points_label(label: str) -> bool:
    cf = label.strip().casefold()
    return "puntos dobles" in cf or cf == "x2"


class PointsStore:
    def __init__(self) -> None:
        default_path = Path(__file__).resolve().parents[1] / "data" / "verification.sqlite3"
        self.path = Path(os.getenv("VERIFICATION_DB", str(default_path)))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    @contextmanager
    def database(self):
        connection = self.connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self.database() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS verified_links (
                    discord_id INTEGER PRIMARY KEY,
                    guild_id INTEGER NOT NULL,
                    habbo_unique_id TEXT NOT NULL UNIQUE,
                    habbo_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    verified_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS military_points (
                    discord_id INTEGER PRIMARY KEY,
                    habbo_name TEXT NOT NULL COLLATE NOCASE,
                    points_participation INTEGER NOT NULL DEFAULT 0,
                    points_wins INTEGER NOT NULL DEFAULT 0,
                    points_guide INTEGER NOT NULL DEFAULT 0,
                    points_adjusted INTEGER NOT NULL DEFAULT 0,
                    points_spent INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activity_logs (
                    message_id INTEGER PRIMARY KEY,
                    guild_id INTEGER NOT NULL,
                    guide_discord_id INTEGER NOT NULL,
                    guide_habbo TEXT NOT NULL,
                    game_name TEXT NOT NULL,
                    activity_date TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS redemptions_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    discord_id INTEGER NOT NULL,
                    habbo_name TEXT NOT NULL,
                    membership_name TEXT NOT NULL,
                    cost INTEGER NOT NULL,
                    admin_id INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS transfers_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sender_discord_id INTEGER NOT NULL,
                    sender_habbo TEXT NOT NULL,
                    receiver_discord_id INTEGER NOT NULL,
                    receiver_habbo TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS board_config (
                    guild_id INTEGER PRIMARY KEY,
                    channel_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS member_memberships (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    habbo_name TEXT NOT NULL COLLATE NOCASE,
                    discord_id INTEGER,
                    membership_name TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(habbo_name, membership_name)
                );
                """
            )

    @staticmethod
    def parse_expiration_date(date_str: str):
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(date_str.strip(), fmt).date()
            except ValueError:
                continue
        return None

    def upsert_membership(
        self,
        habbo_name: str,
        membership_name: str,
        expires_at_str: str,
        discord_id: int | None = None,
    ) -> tuple[bool, str]:
        parsed = self.parse_expiration_date(expires_at_str)
        if not parsed:
            return False, "Fecha inválida. Usa `DD/MM/YYYY` (ejemplo: `21/12/2026`)."
        clean_habbo = clean_raw_name(habbo_name)
        clean_mem = membership_name.strip()
        if not clean_habbo or not clean_mem:
            return False, "Falta el nombre de Habbo o el nombre de la membresía."
        formatted = parsed.strftime("%d/%m/%Y")
        now = int(time.time())
        with self.database() as db:
            db.execute(
                """INSERT INTO member_memberships (habbo_name, discord_id, membership_name, expires_at, updated_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(habbo_name, membership_name) DO UPDATE SET
                     discord_id = COALESCE(excluded.discord_id, member_memberships.discord_id),
                     expires_at = excluded.expires_at,
                     updated_at = excluded.updated_at""",
                (clean_habbo, discord_id, clean_mem, formatted, now),
            )
        return True, formatted

    def get_memberships_status(self, habbo_filter: str | None = None) -> list[dict]:
        today = datetime.now(timezone.utc).date()
        norm_filter = normalize_habbo_key(habbo_filter) if habbo_filter else ""
        with self.database() as db:
            rows = db.execute("SELECT * FROM member_memberships ORDER BY habbo_name ASC").fetchall()

        results: list[dict] = []
        for r in rows:
            d = dict(r)
            exp_dt = self.parse_expiration_date(d["expires_at"])
            if not exp_dt:
                continue
            days_left = (exp_dt - today).days
            is_x2 = _is_double_points_label(d["membership_name"]) and days_left >= 0
            if days_left < 0:
                status = "vencida"
                status_label = f"Vencida hace {abs(days_left)} día(s)"
            elif days_left <= 5:
                status = "alerta"
                status_label = "⚠️ Vence hoy" if days_left == 0 else f"⚠️ Quedan {days_left} día(s)"
            else:
                status = "activa"
                status_label = f"Activa · {days_left} día(s)"

            item = {
                "habbo_name": d["habbo_name"],
                "discord_id": d["discord_id"],
                "membership_name": d["membership_name"],
                "expires_at": exp_dt.strftime("%d/%m/%Y"),
                "days_left": days_left,
                "status": status,
                "status_label": status_label,
                "alert_5_days": 0 <= days_left <= 5,
                "is_double_points": is_x2,
            }
            if habbo_filter:
                cf = habbo_filter.strip().casefold()
                if cf in item["habbo_name"].casefold() or (norm_filter and normalize_habbo_key(item["habbo_name"]) == norm_filter):
                    results.append(item)
            else:
                results.append(item)

        results.sort(
            key=lambda x: (
                0 if x["alert_5_days"] else (1 if x["status"] == "activa" else 2),
                x["days_left"],
                x["habbo_name"].casefold(),
            )
        )
        return results

    def has_active_double_points_membership(self, habbo_name: str, discord_id: int | None = None) -> bool:
        today = datetime.now(timezone.utc).date()
        target_norm = normalize_habbo_key(habbo_name) if habbo_name else ""
        with self.database() as db:
            rows = db.execute("SELECT * FROM member_memberships").fetchall()
        for r in rows:
            if not _is_double_points_label(r["membership_name"]):
                continue
            same_habbo = habbo_name and (
                r["habbo_name"].casefold() == habbo_name.strip().casefold()
                or (target_norm and normalize_habbo_key(r["habbo_name"]) == target_norm)
            )
            same_discord = bool(discord_id and r["discord_id"] and int(r["discord_id"]) == int(discord_id))
            if not (same_habbo or same_discord):
                continue
            exp_dt = self.parse_expiration_date(r["expires_at"])
            if exp_dt and (exp_dt - today).days >= 0:
                return True
        return False

    def get_verified_user(self, habbo_name: str):
        cleaned = clean_raw_name(habbo_name)
        target_norm = normalize_habbo_key(cleaned)
        with self.database() as db:
            exact = db.execute(
                "SELECT * FROM verified_links WHERE habbo_name=? COLLATE NOCASE LIMIT 1",
                (cleaned,),
            ).fetchone()
            if exact and int(exact["discord_id"]) > 0:
                return exact

            all_rows = db.execute("SELECT * FROM verified_links").fetchall()
            if target_norm:
                for row in all_rows:
                    if int(row["discord_id"]) > 0 and normalize_habbo_key(row["habbo_name"]) == target_norm:
                        return row
                for row in all_rows:
                    if normalize_habbo_key(row["habbo_name"]) == target_norm:
                        return row
            if exact:
                return exact
        return None

    def restore_verified_from_guild(self, discord_id: int, guild_id: int, habbo_name: str):
        cleaned = clean_raw_name(habbo_name)
        with self.database() as db:
            db.execute(
                """INSERT INTO verified_links (discord_id, guild_id, habbo_unique_id, habbo_name, verified_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(discord_id) DO UPDATE SET
                     habbo_name=excluded.habbo_name""",
                (discord_id, guild_id, f"discord-sync-{discord_id}", cleaned, int(time.time())),
            )
            return db.execute(
                "SELECT * FROM verified_links WHERE discord_id=? LIMIT 1",
                (discord_id,),
            ).fetchone()

    def create_provisional_user(self, habbo_name: str):
        cleaned = clean_raw_name(habbo_name)
        prov_id = -(abs(hash(cleaned.casefold())) % 900_000_000 + 100_000_000)
        with self.database() as db:
            db.execute(
                """INSERT INTO verified_links (discord_id, guild_id, habbo_unique_id, habbo_name, verified_at)
                   VALUES (?, 0, ?, ?, ?)
                   ON CONFLICT(habbo_name) DO NOTHING""",
                (prov_id, f"provisional-{cleaned.casefold()}", cleaned, int(time.time())),
            )
            return db.execute(
                "SELECT * FROM verified_links WHERE habbo_name=? COLLATE NOCASE LIMIT 1",
                (cleaned,),
            ).fetchone()

    def merge_provisional_to_discord(self, real_discord_id: int, guild_id: int, habbo_name: str) -> int:
        cleaned = clean_raw_name(habbo_name)
        target_norm = normalize_habbo_key(cleaned)
        merged_count = 0
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            provs = db.execute("SELECT * FROM verified_links WHERE discord_id < 0").fetchall()
            matching_provs = [
                p for p in provs
                if p["habbo_name"].casefold() == cleaned.casefold()
                or (target_norm and normalize_habbo_key(p["habbo_name"]) == target_norm)
            ]

            for prov in matching_provs:
                prov_id = int(prov["discord_id"])
                prov_pts = db.execute(
                    "SELECT * FROM military_points WHERE discord_id=? LIMIT 1",
                    (prov_id,),
                ).fetchone()

                if prov_pts:
                    self._upsert_points(
                        db,
                        real_discord_id,
                        cleaned,
                        part_pts=prov_pts["points_participation"],
                        win_pts=prov_pts["points_wins"],
                        guide_pts=prov_pts["points_guide"],
                        adj_pts=prov_pts["points_adjusted"],
                        spent_pts=prov_pts["points_spent"],
                        now=int(time.time()),
                    )
                    db.execute("DELETE FROM military_points WHERE discord_id=?", (prov_id,))

                db.execute("DELETE FROM verified_links WHERE discord_id=?", (prov_id,))
                merged_count += 1

            db.execute(
                """INSERT INTO verified_links (discord_id, guild_id, habbo_unique_id, habbo_name, verified_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(discord_id) DO UPDATE SET habbo_name=excluded.habbo_name""",
                (real_discord_id, guild_id, f"discord-sync-{real_discord_id}", cleaned, int(time.time())),
            )
        return merged_count

    def get_verified_by_discord(self, discord_id: int):
        with self.database() as db:
            return db.execute(
                "SELECT * FROM verified_links WHERE discord_id=? LIMIT 1",
                (discord_id,),
            ).fetchone()

    def is_activity_processed(self, message_id: int) -> bool:
        with self.database() as db:
            row = db.execute(
                "SELECT 1 FROM activity_logs WHERE message_id=? LIMIT 1",
                (message_id,),
            ).fetchone()
            return bool(row)

    def record_activity(
        self,
        message_id: int,
        guild_id: int,
        guide: dict,
        game_name: str,
        activity_date: str,
        participants: list[dict],
        winners: list[dict],
        summary_text: str,
        multipliers: dict[int, int] | None = None,
    ) -> None:
        now = int(time.time())
        mults = multipliers or {}
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            exists = db.execute("SELECT 1 FROM activity_logs WHERE message_id=?", (message_id,)).fetchone()
            if exists:
                return

            g_id = int(guide["discord_id"])
            g_mult = mults.get(g_id, 1)
            self._upsert_points(db, g_id, guide["habbo_name"], guide_pts=POINTS_GUIDE * g_mult, now=now)

            for p in participants:
                p_id = int(p["discord_id"])
                p_mult = mults.get(p_id, 1)
                self._upsert_points(db, p_id, p["habbo_name"], part_pts=POINTS_PARTICIPANT * p_mult, now=now)

            for w in winners:
                w_id = int(w["discord_id"])
                w_mult = mults.get(w_id, 1)
                self._upsert_points(db, w_id, w["habbo_name"], win_pts=POINTS_WINNER * w_mult, now=now)

            db.execute(
                """INSERT INTO activity_logs
                   (message_id, guild_id, guide_discord_id, guide_habbo, game_name, activity_date, summary_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (message_id, guild_id, g_id, guide["habbo_name"], game_name, activity_date, summary_text, now),
            )

    def _upsert_points(
        self,
        db: sqlite3.Connection,
        discord_id: int,
        habbo_name: str,
        part_pts: int = 0,
        win_pts: int = 0,
        guide_pts: int = 0,
        adj_pts: int = 0,
        spent_pts: int = 0,
        now: int = 0,
    ) -> None:
        db.execute(
            """INSERT INTO military_points
               (discord_id, habbo_name, points_participation, points_wins, points_guide, points_adjusted, points_spent, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(discord_id) DO UPDATE SET
                 habbo_name = excluded.habbo_name,
                 points_participation = military_points.points_participation + excluded.points_participation,
                 points_wins = military_points.points_wins + excluded.points_wins,
                 points_guide = military_points.points_guide + excluded.points_guide,
                 points_adjusted = military_points.points_adjusted + excluded.points_adjusted,
                 points_spent = military_points.points_spent + excluded.points_spent,
                 updated_at = excluded.updated_at""",
            (discord_id, habbo_name, part_pts, win_pts, guide_pts, adj_pts, spent_pts, now or int(time.time())),
        )

    def get_user_balance(self, discord_id: int):
        with self.database() as db:
            row = db.execute("SELECT * FROM military_points WHERE discord_id=? LIMIT 1", (discord_id,)).fetchone()
            if not row:
                return None
            data = dict(row)
            earned = data["points_participation"] + data["points_wins"] + data["points_guide"] + data["points_adjusted"]
            data["earned"] = earned
            data["available"] = earned - data["points_spent"]
            return data

    def check_reward_limit(self, discord_id: int, reward_key: str) -> tuple[bool, int, int, int]:
        reward = REWARDS_CATALOG[reward_key]
        cooldown_secs = reward["cooldown_days"] * 86400
        max_allowed = reward["max_per_period"]
        now = int(time.time())
        cutoff = now - cooldown_secs
        with self.database() as db:
            rows = db.execute(
                """SELECT created_at FROM redemptions_log
                   WHERE discord_id=? AND membership_name=? COLLATE NOCASE AND created_at > ?
                   ORDER BY created_at ASC""",
                (discord_id, reward["name"], cutoff),
            ).fetchall()
            used_count = len(rows)
            if used_count >= max_allowed:
                next_available = int(rows[0]["created_at"]) + cooldown_secs
                return False, next_available, used_count, max_allowed
            return True, 0, used_count, max_allowed

    def transfer_points(
        self,
        sender_id: int,
        sender_habbo: str,
        receiver_id: int,
        receiver_habbo: str,
        amount: int,
        reason: str,
    ) -> bool:
        now = int(time.time())
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM military_points WHERE discord_id=? LIMIT 1", (sender_id,)).fetchone()
            if not row:
                return False
            earned = row["points_participation"] + row["points_wins"] + row["points_guide"] + row["points_adjusted"]
            available = earned - row["points_spent"]
            if available < amount:
                return False

            self._upsert_points(db, sender_id, sender_habbo, adj_pts=-amount, now=now)
            self._upsert_points(db, receiver_id, receiver_habbo, adj_pts=amount, now=now)

            db.execute(
                """INSERT INTO transfers_log
                   (sender_discord_id, sender_habbo, receiver_discord_id, receiver_habbo, amount, reason, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (sender_id, sender_habbo, receiver_id, receiver_habbo, amount, reason, now),
            )
            return True

    def redeem_reward_atomic(self, discord_id: int, habbo_name: str, reward_key: str, admin_id: int) -> tuple[bool, str]:
        reward = REWARDS_CATALOG[reward_key]
        cost = reward["cost"]
        cooldown_secs = reward["cooldown_days"] * 86400
        max_allowed = reward["max_per_period"]
        now = int(time.time())
        cutoff = now - cooldown_secs

        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            recent = db.execute(
                """SELECT created_at FROM redemptions_log
                   WHERE discord_id=? AND membership_name=? COLLATE NOCASE AND created_at > ?
                   ORDER BY created_at ASC""",
                (discord_id, reward["name"], cutoff),
            ).fetchall()
            if len(recent) >= max_allowed:
                next_ts = int(recent[0]["created_at"]) + cooldown_secs
                return False, f"Límite mensual alcanzado ({len(recent)}/{max_allowed}). Próximo cupo disponible <t:{next_ts}:R>."

            row = db.execute("SELECT * FROM military_points WHERE discord_id=? LIMIT 1", (discord_id,)).fetchone()
            if not row:
                return False, "El usuario no tiene puntos acumulados."
            earned = row["points_participation"] + row["points_wins"] + row["points_guide"] + row["points_adjusted"]
            available = earned - row["points_spent"]
            if available < cost:
                return False, f"Saldo insuficiente (tiene **{available} pts**, requiere **{cost} pts**)."

            self._upsert_points(db, discord_id, habbo_name, spent_pts=cost, now=now)
            db.execute(
                """INSERT INTO redemptions_log (discord_id, habbo_name, membership_name, cost, admin_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (discord_id, habbo_name, reward["name"], cost, admin_id, now),
            )
            return True, "OK"

    def adjust_points(self, discord_id: int, habbo_name: str, amount: int) -> None:
        with self.database() as db:
            self._upsert_points(db, discord_id, habbo_name, adj_pts=amount, now=int(time.time()))

    def get_leaderboard(self) -> list[dict]:
        with self.database() as db:
            rows = db.execute("SELECT * FROM military_points").fetchall()
            result = []
            for r in rows:
                d = dict(r)
                earned = d["points_participation"] + d["points_wins"] + d["points_guide"] + d["points_adjusted"]
                available = earned - d["points_spent"]
                if earned > 0 or available > 0:
                    d["earned"] = earned
                    d["available"] = available
                    result.append(d)
            result.sort(key=lambda x: (x["available"], x["earned"]), reverse=True)
            return result

    def save_board_message(self, guild_id: int, channel_id: int, message_id: int) -> None:
        with self.database() as db:
            db.execute(
                """INSERT INTO board_config (guild_id, channel_id, message_id)
                   VALUES (?, ?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET
                     channel_id=excluded.channel_id,
                     message_id=excluded.message_id""",
                (guild_id, channel_id, message_id),
            )

    def get_board_message(self, guild_id: int):
        with self.database() as db:
            return db.execute("SELECT * FROM board_config WHERE guild_id=? LIMIT 1", (guild_id,)).fetchone()

    def reset_monthly_cycle(self) -> None:
        with self.database() as db:
            db.execute("DELETE FROM military_points")
            db.execute("DELETE FROM activity_logs")


def get_member_multiplier(
    guild: discord.Guild | None,
    discord_id: int,
    habbo_name: str = "",
    store: PointsStore | None = None,
) -> int:
    if store and store.has_active_double_points_membership(habbo_name, discord_id):
        return 2
    if not guild or discord_id <= 0:
        return 1
    member = guild.get_member(discord_id)
    if not member:
        return 1
    for role in member.roles:
        role_cf = role.name.casefold()
        for kw in DOUBLE_POINTS_KEYWORDS:
            if kw and kw in role_cf:
                return 2
    return 1


async def send_transaction_log(guild: discord.Guild | None, embed: discord.Embed) -> bool:
    if not guild or TRANSACTIONS_CHANNEL_ID <= 0:
        return False
    channel = guild.get_channel(TRANSACTIONS_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        try:
            fetched = await guild.fetch_channel(TRANSACTIONS_CHANNEL_ID)
            if isinstance(fetched, discord.TextChannel):
                channel = fetched
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return False
    if isinstance(channel, discord.TextChannel):
        try:
            await channel.send(embed=embed)
            return True
        except (discord.Forbidden, discord.HTTPException):
            return False
    return False


async def delete_request_message(message: discord.Message | None) -> bool:
    if not message:
        return False
    try:
        await message.delete()
        return True
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return False


class RewardSelect(discord.ui.Select):
    def __init__(self, cog, requester_id: int, habbo_name: str, available_pts: int) -> None:
        self.cog = cog
        self.requester_id = requester_id
        self.habbo_name = habbo_name
        self.available_pts = available_pts

        options = []
        for key, item in REWARDS_CATALOG.items():
            options.append(
                discord.SelectOption(
                    label=f"{item['name']} — {item['cost']} pts (Máx. {item['max_per_period']}/mes)",
                    value=key,
                    description=item["desc"][:100],
                    emoji=item["emoji"],
                )
            )
        super().__init__(
            placeholder="Selecciona el premio que deseas canjear...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.requester_id:
            return await interaction.response.send_message("❌ Este menú pertenece a otro usuario.", ephemeral=True)

        reward_key = self.values[0]
        reward = REWARDS_CATALOG[reward_key]

        allowed, next_ts, used_count, max_allowed = self.cog.store.check_reward_limit(self.requester_id, reward_key)
        if not allowed:
            return await interaction.response.edit_message(
                content=(
                    f"⛔ **Límite Mensual de Canje Alcanzado ({used_count}/{max_allowed})**\n"
                    f"Ya alcanzaste el tope mensual permitido para **{reward['name']}** (máximo **{max_allowed} por mes**).\n"
                    f"• **Próximo cupo habilitado:** <t:{next_ts}:F> (<t:{next_ts}:R>)."
                ),
                embed=None,
                view=None,
            )

        bal = self.cog.store.get_user_balance(self.requester_id)
        disp = bal["available"] if bal else 0
        if disp < reward["cost"]:
            return await interaction.response.edit_message(
                content=(
                    f"❌ **Puntos Insuficientes**\n"
                    f"Para canjear **{reward['name']}** necesitas **{reward['cost']} pts**, pero tu saldo disponible actual es de **{disp} pts**."
                ),
                embed=None,
                view=None,
            )

        req_embed = discord.Embed(
            title="📋 Solicitud de Canje de Puntos — Pendiente de Autorización",
            description=(
                f"El oficial <@{self.requester_id}> (**{self.habbo_name}**) solicita canjear puntos de su cuenta.\n"
                f"*Requiere aprobación de **{HIGH_RANK_ROLE_NAME}** o Administración.*"
            ),
            color=discord.Color.orange(),
            timestamp=datetime.now(timezone.utc),
        )
        req_embed.add_field(name="Premio Solicitado", value=f"{reward['emoji']} **{reward['name']}**", inline=True)
        req_embed.add_field(name="Costo", value=f"**{reward['cost']} pts**", inline=True)
        req_embed.add_field(name="Cupo Mensual", value=f"**{used_count + 1}/{max_allowed} este mes**", inline=True)
        req_embed.add_field(name="Saldo Actual del Oficial", value=f"{disp} pts *(Quedarían {disp - reward['cost']} pts)*", inline=False)
        req_embed.set_footer(text="Ejército GFS · Control de Recompensas y Ascensos")

        approval_view = RedemptionApprovalView(
            cog=self.cog,
            requester_id=self.requester_id,
            habbo_name=self.habbo_name,
            reward_key=reward_key,
        )

        await interaction.channel.send(embed=req_embed, view=approval_view)
        await interaction.response.edit_message(
            content=f"✅ **Solicitud enviada.** Un miembro de **{HIGH_RANK_ROLE_NAME}** revisará y autorizará tu canje de **{reward['name']}** en este canal.",
            embed=None,
            view=None,
        )


class RewardCatalogView(discord.ui.View):
    def __init__(self, cog, requester_id: int, habbo_name: str, available_pts: int) -> None:
        super().__init__(timeout=180)
        self.add_item(RewardSelect(cog, requester_id, habbo_name, available_pts))


class RedemptionApprovalView(discord.ui.View):
    def __init__(self, cog, requester_id: int, habbo_name: str, reward_key: str) -> None:
        super().__init__(timeout=None)
        self.cog = cog
        self.requester_id = requester_id
        self.habbo_name = habbo_name
        self.reward_key = reward_key

    @discord.ui.button(
        label="Autorizar Canje",
        style=discord.ButtonStyle.success,
        emoji="✅",
        custom_id="gfs_redeem_approve",
    )
    async def approve_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        if not is_high_rank(interaction.user):
            return await interaction.response.send_message(
                f"❌ Solo miembros con el rango **{HIGH_RANK_ROLE_NAME}** o Administradores pueden autorizar canjes.",
                ephemeral=True,
            )

        success, reason = self.cog.store.redeem_reward_atomic(
            discord_id=self.requester_id,
            habbo_name=self.habbo_name,
            reward_key=self.reward_key,
            admin_id=interaction.user.id,
        )

        if not success:
            return await interaction.response.send_message(f"⚠️ No se pudo completar el canje: {reason}", ephemeral=True)

        reward = REWARDS_CATALOG[self.reward_key]
        bal = self.cog.store.get_user_balance(self.requester_id)
        remaining = bal["available"] if bal else 0
        _, _, used_now, max_allowed = self.cog.store.check_reward_limit(self.requester_id, self.reward_key)

        tx_embed = discord.Embed(
            title="🎉 CANJE OFICIAL AUTORIZADO — HISTORIAL DE TRANSACCIONES",
            description=(
                f"El oficial <@{self.requester_id}> (**{self.habbo_name}**) canjeó puntos exitosamente "
                f"y fue autorizado por {interaction.user.mention}."
            ),
            color=discord.Color.green(),
            timestamp=datetime.now(timezone.utc),
        )
        tx_embed.add_field(name="Premio Obtenido", value=f"{reward['emoji']} **{reward['name']}**", inline=True)
        tx_embed.add_field(name="Puntos Descontados", value=f"`-{reward['cost']} pts`", inline=True)
        tx_embed.add_field(name="Uso Mensual", value=f"{used_now}/{max_allowed} este mes", inline=True)
        tx_embed.add_field(name="Saldo Restante", value=f"**{remaining} pts**", inline=True)
        tx_embed.add_field(name="Autorizado por", value=interaction.user.mention, inline=True)
        tx_embed.set_footer(text="Ejército GFS · Tesorería y Historial de Transacciones")

        await send_transaction_log(interaction.guild, tx_embed)
        await self.cog.refresh_live_board(interaction.guild)
        await interaction.response.send_message(
            f"✅ Canje de **{reward['name']}** para **{self.habbo_name}** autorizado y enviado al canal de transacciones.",
            ephemeral=True,
        )
        await delete_request_message(interaction.message)

    @discord.ui.button(
        label="Rechazar",
        style=discord.ButtonStyle.danger,
        emoji="❌",
        custom_id="gfs_redeem_reject",
    )
    async def reject_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        if not is_high_rank(interaction.user):
            return await interaction.response.send_message(
                f"❌ Solo miembros con el rango **{HIGH_RANK_ROLE_NAME}** o Administradores pueden rechazar solicitudes.",
                ephemeral=True,
            )

        reward = REWARDS_CATALOG[self.reward_key]
        bal = self.cog.store.get_user_balance(self.requester_id)
        current_pts = bal["available"] if bal else 0

        tx_embed = discord.Embed(
            title="❌ SOLICITUD DE CANJE RECHAZADA — HISTORIAL DE TRANSACCIONES",
            description=(
                f"La solicitud de canje de <@{self.requester_id}> (**{self.habbo_name}**) fue rechazada "
                f"por {interaction.user.mention}. No se descontaron puntos."
            ),
            color=discord.Color.red(),
            timestamp=datetime.now(timezone.utc),
        )
        tx_embed.add_field(name="Premio Solicitado", value=f"{reward['emoji']} **{reward['name']}**", inline=True)
        tx_embed.add_field(name="Costo Requerido", value=f"`{reward['cost']} pts`", inline=True)
        tx_embed.add_field(name="Saldo Actual del Oficial", value=f"**{current_pts} pts**", inline=True)
        tx_embed.add_field(name="Rechazado por", value=interaction.user.mention, inline=True)
        tx_embed.set_footer(text="Ejército GFS · Tesorería y Historial de Transacciones")

        await send_transaction_log(interaction.guild, tx_embed)
        await interaction.response.send_message(
            f"❌ Solicitud de **{reward['name']}** para **{self.habbo_name} rechazada y registrada en transacciones.",
            ephemeral=True,
        )
        await delete_request_message(interaction.message)


class LeaderboardView(discord.ui.View):
    def __init__(self, cog, page: int = 0) -> None:
        super().__init__(timeout=None)
        self.cog = cog
        self.page = page
        web_url = os.getenv("RENDER_EXTERNAL_URL", "https://bot-discord-yau4.onrender.com").rstrip("/") + "/tablero"
        self.add_item(discord.ui.Button(label="Tablero Web", style=discord.ButtonStyle.link, url=web_url, emoji="🌐"))

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, emoji="⬅️", custom_id="pts_prev")
    async def prev_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        new_page = max(0, self.page - 1)
        embed = self.cog.build_leaderboard_embed(interaction.guild, new_page)
        await interaction.response.edit_message(embed=embed, view=LeaderboardView(self.cog, new_page))

    @discord.ui.button(label="Siguiente", style=discord.ButtonStyle.secondary, emoji="➡️", custom_id="pts_next")
    async def next_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        ranking = self.cog.store.get_leaderboard()
        max_page = max(0, (len(ranking) - 1) // 15)
        new_page = min(max_page, self.page + 1)
        embed = self.cog.build_leaderboard_embed(interaction.guild, new_page)
        await interaction.response.edit_message(embed=embed, view=LeaderboardView(self.cog, new_page))

    @discord.ui.button(label="Consultar Mi Saldo", style=discord.ButtonStyle.primary, emoji="💳", custom_id="pts_balance")
    async def balance_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        link = self.cog.resolve_verified_by_member(interaction.guild, interaction.user)
        if not link:
            return await interaction.response.send_message(
                "❌ No estás verificado en la base militar. Completa tu registro primero.", ephemeral=True
            )
        bal = self.cog.store.get_user_balance(int(link["discord_id"]))
        mult = get_member_multiplier(interaction.guild, int(link["discord_id"]), link["habbo_name"], self.cog.store)
        if not bal:
            return await interaction.response.send_message(
                f"🎖️ **, aún no registras puntos en el ciclo mensual actual (**0 pts**).",
                ephemeral=True,
            )
        embed = discord.Embed(
            title=f"💳 Estado de Cuenta Militar — {link['habbo_name']}" + (" ⚡ [Puntos Dobles x2]" if mult == 2 else ""),
            color=discord.Color.gold(),
        )
        embed.add_field(name="💰 Puntos Disponibles (Canjeables)", value=f"**{bal['available']} pts**", inline=False)
        embed.add_field(name=f"🎮 Participación (+{POINTS_PARTICIPANT * mult})", value=f"{bal['points_participation']} pts", inline=True)
        embed.add_field(name=f"🏆 Victorias (+{POINTS_WINNER * mult})", value=f"{bal['points_wins']} pts", inline=True)
        embed.add_field(name=f"🎖️ Guía/Encargado (+{POINTS_GUIDE * mult})", value=f"{bal['points_guide']} pts", inline=True)
        embed.add_field(name="🔄 Ajustes / Cesiones", value=f"{bal['points_adjusted']:+d} pts", inline=True)
        embed.add_field(name="🛍️ Canjeados en Premios", value=f"{bal['points_spent']} pts", inline=True)
        embed.add_field(name="📊 Total Neto del Mes", value=f"{bal['earned']} pts", inline=True)
        if mult == 2:
            embed.set_footer(text="⚡ Tienes activa la membresía Puntos dobles (x2) en tus actividades.")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Canjear Puntos", style=discord.ButtonStyle.success, emoji="🛍️", custom_id="pts_redeem_btn")
    async def redeem_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self.cog.open_redeem_menu(interaction)


class PointsCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = PointsStore()

    async def cog_load(self) -> None:
        self.bot.add_view(LeaderboardView(self, 0))

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        await self.sync_all_verified_members()

    async def sync_all_verified_members(self) -> int:
        merged_total = 0
        for guild in self.bot.guilds:
            verified_role = discord.utils.get(guild.roles, name=VERIFIED_ROLE_NAME)
            if not verified_role:
                continue
            for member in guild.members:
                if member.bot or verified_role not in member.roles:
                    continue
                habbo_nick = clean_raw_name(member.display_name)
                if habbo_nick:
                    merged_total += self.store.merge_provisional_to_discord(member.id, guild.id, habbo_nick)
                    if not self.store.get_verified_by_discord(member.id):
                        self.store.restore_verified_from_guild(member.id, guild.id, habbo_nick)
        return merged_total

    def resolve_verified_by_member(self, guild: discord.Guild, member: discord.Member):
        verified_role = discord.utils.get(guild.roles, name=VERIFIED_ROLE_NAME)
        if verified_role and verified_role in member.roles:
            habbo_nick = clean_raw_name(member.display_name)
            self.store.merge_provisional_to_discord(member.id, guild.id, habbo_nick)
            restored = self.store.restore_verified_from_guild(member.id, guild.id, habbo_nick)
            return dict(restored) if restored else None
        row = self.store.get_verified_by_discord(member.id)
        return dict(row) if row else None

    def resolve_verified_member(self, guild: discord.Guild, habbo_name: str):
        cleaned = clean_raw_name(habbo_name)
        target = cleaned.casefold()
        target_norm = normalize_habbo_key(cleaned)

        if guild:
            verified_role = discord.utils.get(guild.roles, name=VERIFIED_ROLE_NAME)
            for member in guild.members:
                if member.bot:
                    continue
                if verified_role and verified_role not in member.roles:
                    continue
                raw_candidates = [clean_raw_name(member.display_name), clean_raw_name(member.name)]
                exact_candidates = {c.casefold() for c in raw_candidates if c}
                norm_candidates = {normalize_habbo_key(c) for c in raw_candidates if normalize_habbo_key(c)}

                if target in exact_candidates or (target_norm and target_norm in norm_candidates):
                    official_name = clean_raw_name(member.display_name) or cleaned
                    self.store.merge_provisional_to_discord(member.id, guild.id, official_name)
                    restored = self.store.restore_verified_from_guild(member.id, guild.id, official_name)
                    return dict(restored) if restored else None

        row = self.store.get_verified_user(cleaned)
        if row:
            return dict(row)

        return None

    def compute_activity_multipliers(
        self,
        guild: discord.Guild,
        guide_row: dict,
        participants: list[dict],
        winners: list[dict],
    ) -> tuple[dict[int, int], list[str]]:
        multipliers: dict[int, int] = {}
        x2_names: list[str] = []
        seen_x2: set[int] = set()

        all_entries = [guide_row, *participants, *winners]
        for entry in all_entries:
            did = int(entry["discord_id"])
            h_name = str(entry.get("habbo_name", ""))
            if did not in multipliers:
                mult = get_member_multiplier(guild, did, h_name, self.store)
                multipliers[did] = mult
                if mult == 2 and did not in seen_x2:
                    seen_x2.add(did)
                    x2_names.append(h_name)
        return multipliers, x2_names

    async def open_redeem_menu(self, interaction: discord.Interaction) -> None:
        link = self.resolve_verified_by_member(interaction.guild, interaction.user)
        if not link:
            return await interaction.response.send_message(
                "❌ No estás verificado en la base militar. Completa tu registro antes de canjear puntos.",
                ephemeral=True,
            )

        bal = self.store.get_user_balance(int(link["discord_id"]))
        available = bal["available"] if bal else 0
        if available < MIN_REDEEM_COST:
            return await interaction.response.send_message(
                f"❌ **Saldo insuficiente:** Tienes **{available} pts** disponibles y el premio mínimo cuesta **{MIN_REDEEM_COST} pts** (1 Dígito Habbo).",
                ephemeral=True,
            )

        catalog_lines = []
        for key, item in REWARDS_CATALOG.items():
            allowed, next_ts, used_count, max_allowed = self.store.check_reward_limit(int(link["discord_id"]), key)
            if allowed:
                status = f"✅ Disponible ({used_count}/{max_allowed} este mes)"
            else:
                status = f"⏳ Tope mensual {used_count}/{max_allowed} (<t:{next_ts}:R>)"
            catalog_lines.append(
                f"{item['emoji']} **{item['name']}** — `{item['cost']} pts` · *Máx. {max_allowed}/mes* ({status})"
            )

        embed = discord.Embed(
            title=f"🛍️ Catálogo Oficial de Canjes — {link['habbo_name']}",
            description=(
                f"💰 **Tu saldo disponible:** **{available} pts**\n"
                f"Selecciona un premio en el menú desplegable inferior. Un rango alto (**{HIGH_RANK_ROLE_NAME}**) autorizará tu entrega.\n\n"
                + "\n".join(catalog_lines)
            ),
            color=discord.Color.gold(),
        )
        view = RewardCatalogView(self, int(link["discord_id"]), link["habbo_name"], available)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    def find_activities_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        if ACTIVITIES_CHANNEL_ID and ACTIVITIES_CHANNEL_ID.isdigit():
            ch = guild.get_channel(int(ACTIVITIES_CHANNEL_ID))
            if isinstance(ch, discord.TextChannel):
                return ch
        for ch in guild.text_channels:
            if ACTIVITIES_CHANNEL_NAME.lower() in ch.name.lower():
                return ch
        return None

    def is_activities_channel(self, channel: discord.abc.GuildChannel) -> bool:
        if not channel:
            return False
        if ACTIVITIES_CHANNEL_ID and ACTIVITIES_CHANNEL_ID.isdigit():
            return channel.id == int(ACTIVITIES_CHANNEL_ID)
        return ACTIVITIES_CHANNEL_NAME.lower() in getattr(channel, "name", "").lower()

    def parse_activity_template(self, text: str):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return None

        date_str = None
        game_str = None
        guide_str = None
        section = None
        raw_participants = []
        raw_winners = []

        for line in lines:
            clean = clean_raw_name(line)
            lower = clean.lower()

            if "ausentes" in lower:
                section = None
                continue
            if "fecha:" in lower:
                date_str = clean.split(":", 1)[1].strip()
                section = None
            elif "juego:" in lower:
                game_str = clean.split(":", 1)[1].strip()
                section = None
            elif "encargado" in lower and ":" in lower:
                guide_str = clean_raw_name(clean.split(":", 1)[1])
                section = None
            elif "participantes" in lower:
                section = "participants"
            elif "ganadores" in lower:
                section = "winners"
            elif section == "participants":
                name = re.sub(r"^[\-\•\*\d\)\s]+", "", clean).strip()
                name = re.sub(r"\s*\(.*?\)\s*$", "", name).strip()
                name = clean_raw_name(name)
                if name:
                    raw_participants.append(name)
            elif section == "winners":
                if ":" in clean:
                    name = clean.split(":", 1)[1].strip()
                else:
                    name = re.sub(r"^[\-\•\*\d\)\s]+", "", clean).strip()
                name = re.sub(r"\s*\(.*?\)\s*$", "", name).strip()
                name = clean_raw_name(name)
                if name and name.lower() not in ("nadie", "ninguno", "-", "n/a"):
                    raw_winners.append(name)

        if not (date_str and game_str and guide_str and (raw_participants or raw_winners)):
            return None

        return {
            "date": date_str,
            "game": game_str,
            "guide": guide_str,
            "participants": raw_participants,
            "winners": raw_winners,
        }

    def validate_and_extract_entries(self, guild: discord.Guild, parsed: dict):
        unverified = []

        guide_row = self.resolve_verified_member(guild, parsed["guide"])
        if not guide_row:
            unverified.append(f"Encargado(a): `{parsed['guide']}`")

        seen_part = set()
        valid_participants = []
        for p_name in parsed["participants"]:
            key = normalize_habbo_key(p_name) or p_name.casefold()
            if key in seen_part:
                continue
            seen_part.add(key)
            row = self.resolve_verified_member(guild, p_name)
            if not row:
                unverified.append(f"Participante: `{p_name}`")
            else:
                valid_participants.append(row)

        valid_winners = []
        for w_name in parsed["winners"]:
            row = self.resolve_verified_member(guild, w_name)
            if not row:
                unverified.append(f"Ganador(a): `{w_name}`")
            else:
                valid_winners.append(row)

        return guide_row, valid_participants, valid_winners, unverified

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild:
            return
        if not self.is_activities_channel(message.channel):
            return
        await self.process_activity_message(message)

    @commands.Cog.listener()
    async def on_message_edit(self, _before: discord.Message, after: discord.Message) -> None:
        if after.author.bot or not after.guild:
            return
        if not self.is_activities_channel(after.channel):
            return
        await self.process_activity_message(after)

    async def process_activity_message(self, message: discord.Message) -> None:
        if self.store.is_activity_processed(message.id):
            return

        parsed = self.parse_activity_template(message.content)
        if not parsed:
            return

        guide_row, valid_participants, valid_winners, unverified = self.validate_and_extract_entries(
            message.guild, parsed
        )

        if unverified:
            try:
                await message.clear_reactions()
                await message.add_reaction("⚠️")
            except discord.HTTPException:
                pass
            error_list = "\n".join(f"• {item}" for item in dict.fromkeys(unverified))
            await message.reply(
                "⚠️ **Registro en pausa — Personal no verificado detectado**\n"
                "Los siguientes nombres no coinciden con ningún oficial verificado en el servidor:\n"
                f"{error_list}\n\n"
                "*Edita tu mensaje corrigiendo la ortografía o pide al recluta que se verifique. El bot lo procesará automáticamente al editarlo.*",
                delete_after=45,
            )
            return

        multipliers, x2_names = self.compute_activity_multipliers(
            message.guild, guide_row, valid_participants, valid_winners
        )
        x2_tag = f" | x2: {', '.join(x2_names)}" if x2_names else ""
        summary = f"Guía: {guide_row['habbo_name']} | Part: {len(valid_participants)} | Rondas: {len(valid_winners)}{x2_tag}"

        self.store.record_activity(
            message_id=message.id,
            guild_id=message.guild.id,
            guide=guide_row,
            game_name=parsed["game"],
            activity_date=parsed["date"],
            participants=valid_participants,
            winners=valid_winners,
            summary_text=summary,
            multipliers=multipliers,
        )

        try:
            await message.clear_reactions()
            await message.add_reaction("✅")
            if x2_names:
                await message.add_reaction("⚡")
        except discord.HTTPException:
            pass

        await self.refresh_live_board(message.guild)

    def build_leaderboard_embed(self, guild: discord.Guild, page: int = 0) -> discord.Embed:
        ranking = self.store.get_leaderboard()
        per_page = 15
        total_pages = max(1, (len(ranking) - 1) // per_page + 1)
        page = max(0, min(page, total_pages - 1))

        embed = discord.Embed(
            title="🏆 TABLERO OFICIAL DE PUNTOS — EJÉRCITO GFS",
            description=(
                "Clasificación mensual de mérito militar y saldo disponible para canje de premios y membresías.\n"
                f"**Escala:** Participación `+{POINTS_PARTICIPANT} pt` · Ronda Ganada `+{POINTS_WINNER} pts` · Guía `+{POINTS_GUIDE} pts` *(⚡ Membresía Puntos dobles: x2)*"
            ),
            color=discord.Color.gold(),
        )

        if not ranking:
            embed.add_field(
                name="Sin registros en el ciclo actual",
                value="Aún no se han contabilizado actividades este mes.",
                inline=False,
            )
        else:
            start = page * per_page
            chunk = ranking[start : start + per_page]
            lines = []
            medals = {0: "🥇", 1: "🥈", 2: "🥉"}
            for idx, entry in enumerate(chunk, start=start):
                prefix = medals.get(idx, f"`#{idx + 1:02d}`")
                bolt = " ⚡" if get_member_multiplier(guild, int(entry["discord_id"]), entry["habbo_name"], self.store) == 2 else ""
                lines.append(
                    f"{prefix} **{entry['habbo_name']}**{bolt} — **{entry['available']} pts** disp. *(Total: {entry['earned']})*"
                )
            embed.add_field(name=f"Clasificación General (Página {page + 1}/{total_pages})", value="\n".join(lines), inline=False)

        embed.set_footer(text="Ejército GFS · Actualización automática en tiempo real")
        return embed

    async def refresh_live_board(self, guild: discord.Guild) -> None:
        cfg = self.store.get_board_message(guild.id)
        if not cfg:
            return
        channel = guild.get_channel(int(cfg["channel_id"]))
        if not channel:
            return
        try:
            msg = await channel.fetch_message(int(cfg["message_id"]))
            embed = self.build_leaderboard_embed(guild, 0)
            await msg.edit(embed=embed, view=LeaderboardView(self, 0))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            pass

    @app_commands.command(
        name="membresias",
        description="Consulta membresías, días restantes y alertas de vencimiento (5 días o menos).",
    )
    async def membresias(self, interaction: discord.Interaction, usuario_habbo: str | None = None) -> None:
        await interaction.response.defer(ephemeral=True)
        items = self.store.get_memberships_status(usuario_habbo)
        if not items:
            msg = (
                f"ℹ️ No hay membresías registradas para **{usuario_habbo}**."
                if usuario_habbo
                else "ℹ️ No hay membresías registradas todavía. Usa `/importar_membresias` para cargarlas."
            )
            return await interaction.followup.send(msg, ephemeral=True)

        alerts = [it for it in items if it["alert_5_days"]]
        lines = []
        for it in items[:25]:
            x2_badge = " ⚡`x2`" if it["is_double_points"] else ""
            lines.append(
                f"• **{it['habbo_name']}** — *{it['membership_name']}*{x2_badge} · Vence `{it['expires_at']}` → **{it['status_label']}**"
            )

        embed = discord.Embed(
            title="🪪 Control de Membresías — Ejército GFS",
            description="\n".join(lines),
            color=discord.Color.orange() if alerts else discord.Color.blue(),
            timestamp=datetime.now(timezone.utc),
        )
        if alerts:
            alert_txt = "\n".join(
                f"⚠️ **{a['habbo_name']}** ({a['membership_name']}): vence `{a['expires_at']}` ({a['status_label']})"
                for a in alerts[:12]
            )
            embed.add_field(
                name=f"🚨 Alerta de Vencimiento (5 días o menos): {len(alerts)}",
                value=alert_txt,
                inline=False,
            )
        embed.set_footer(text="Solo 'Puntos dobles' vigente aplica multiplicador x2 en actividades")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(
        name="importar_membresias",
        description="Carga o actualiza membresías en formato Habbo | Membresia | DD/MM/YYYY (Solo Admins).",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def importar_membresias(self, interaction: discord.Interaction, datos: str) -> None:
        await interaction.response.defer(ephemeral=True)
        saved = 0
        alerts_5d = []
        errors = []

        for raw_line in datos.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) != 3:
                errors.append(f"`{line}` (usa `Habbo | Membresia | DD/MM/YYYY`)")
                continue
            habbo_n, mem_n, exp_s = parts
            link = self.resolve_verified_member(interaction.guild, habbo_n)
            did = int(link["discord_id"]) if link else None
            ok, info = self.store.upsert_membership(habbo_n, mem_n, exp_s, did)
            if not ok:
                errors.append(f"`{line}` ({info})")
                continue
            saved += 1
            status_list = self.store.get_memberships_status(habbo_n)
            for st in status_list:
                if st["membership_name"].casefold() == mem_n.casefold() and st["alert_5_days"]:
                    alerts_5d.append(f"**{st['habbo_name']}** ({st['membership_name']}) → {st['status_label']}")

        await self.refresh_live_board(interaction.guild)
        out = [f"✅ **Membresías guardadas/actualizadas:** `{saved}`"]
        if alerts_5d:
            out.append("⚠️ **En alerta de 5 días o menos:**\n• " + "\n• ".join(dict.fromkeys(alerts_5d)))
        if errors:
            out.append("❌ **Con error:**\n• " + "\n• ".join(errors))
        await interaction.followup.send("\n\n".join(out), ephemeral=True)

    @app_commands.command(
        name="recalcular_historial",
        description="Escanea los mensajes del canal de actividades y reconstruye los puntos perdidos (Solo Admins).",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def recalcular_historial(
        self,
        interaction: discord.Interaction,
        solo_mes_actual: bool = True,
        limite_mensajes: int = 500,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        channel = self.find_activities_channel(interaction.guild)
        if not channel:
            return await interaction.followup.send(
                "❌ No se encontró el canal de registro de actividades.", ephemeral=True
            )

        limite = max(10, min(limite_mensajes, 2000))
        now = datetime.now(timezone.utc)
        after_dt = datetime(now.year, now.month, 1, tzinfo=timezone.utc) if solo_mes_actual else None

        recovered = 0
        already_counted = 0
        skipped_unverified = []

        async for msg in channel.history(limit=limite, after=after_dt, oldest_first=True):
            if msg.author.bot:
                continue

            if self.store.is_activity_processed(msg.id):
                already_counted += 1
                continue

            parsed = self.parse_activity_template(msg.content)
            if not parsed:
                continue

            guide_row, valid_participants, valid_winners, unverified = self.validate_and_extract_entries(
                interaction.guild, parsed
            )

            if unverified:
                skipped_unverified.append(f"• [Mensaje]({msg.jump_url}): {', '.join(dict.fromkeys(unverified))}")
                continue

            multipliers, x2_names = self.compute_activity_multipliers(
                interaction.guild, guide_row, valid_participants, valid_winners
            )
            x2_tag = f" | x2: {', '.join(x2_names)}" if x2_names else ""
            summary = f"Guía: {guide_row['habbo_name']} | Part: {len(valid_participants)} | Rondas: {len(valid_winners)}{x2_tag}"

            self.store.record_activity(
                message_id=msg.id,
                guild_id=interaction.guild.id,
                guide=guide_row,
                game_name=parsed["game"],
                activity_date=parsed["date"],
                participants=valid_participants,
                winners=valid_winners,
                summary_text=summary,
                multipliers=multipliers,
            )
            recovered += 1

            has_check = any(str(r.emoji) == "✅" for r in msg.reactions)
            if not has_check:
                try:
                    await msg.clear_reactions()
                    await msg.add_reaction("✅")
                    if x2_names:
                        await msg.add_reaction("⚡")
                except discord.HTTPException:
                    pass

        await self.refresh_live_board(interaction.guild)

        report = [
            "🔄 **Reconstrucción de Historial Completada**",
            f"• **Canal escaneado:** {channel.mention}",
            f"• **Actividades recuperadas y sumadas:** `{recovered}`",
            f"• **Actividades ya registradas (omitidas):** `{already_counted}`",
        ]
        if skipped_unverified:
            preview = "\n".join(skipped_unverified[:10])
            report.append(f"\n⚠️ **Registros omitidos por personal no verificado ({len(skipped_unverified)}):**\n{preview}")

        await interaction.followup.send("\n".join(report), ephemeral=True)

    @app_commands.command(name="regalar_puntos", description="Cede o regala puntos de tu saldo disponible a otro oficial verificado.")
    async def regalar_puntos(
        self,
        interaction: discord.Interaction,
        destinatario_habbo: str,
        cantidad: int,
        motivo: str = "Cesión voluntaria de puntos",
    ) -> None:
        await interaction.response.defer()
        if cantidad <= 0:
            return await interaction.followup.send("❌ La cantidad a transferir debe ser mayor a **0 pts**.", ephemeral=True)

        sender = self.resolve_verified_by_member(interaction.guild, interaction.user)
        if not sender:
            return await interaction.followup.send(
                "❌ No estás verificado en la base militar. Completa tu registro primero.", ephemeral=True
            )

        receiver = self.resolve_verified_member(interaction.guild, destinatario_habbo)
        if not receiver:
            return await interaction.followup.send(
                f"❌ El destinatario **{destinatario_habbo}** no figura como oficial verificado.", ephemeral=True
            )

        if int(sender["discord_id"]) == int(receiver["discord_id"]):
            return await interaction.followup.send("❌ No puedes transferirte puntos a ti mismo.", ephemeral=True)

        success = self.store.transfer_points(
            sender_id=int(sender["discord_id"]),
            sender_habbo=sender["habbo_name"],
            receiver_id=int(receiver["discord_id"]),
            receiver_habbo=receiver["habbo_name"],
            amount=cantidad,
            reason=motivo,
        )
        if not success:
            bal = self.store.get_user_balance(int(sender["discord_id"]))
            disp = bal["available"] if bal else 0
            return await interaction.followup.send(
                f"❌ No tienes saldo suficiente para realizar esta transferencia. Disponible actual: **{disp} pts**.",
                ephemeral=True,
            )

        sender_bal = self.store.get_user_balance(int(sender["discord_id"]))
        receiver_bal = self.store.get_user_balance(int(receiver["discord_id"]))

        embed = discord.Embed(
            title="🤝 Cesión Oficial de Puntos Registrada",
            description=f"<@{sender['discord_id']}> ha transferido puntos de su saldo a <@{receiver['discord_id']}>.",
            color=discord.Color.teal(),
        )
        embed.add_field(name="Emisor", value=f"**{sender['habbo_name']}**\n*(Saldo restante: {sender_bal['available']} pts)*", inline=True)
        embed.add_field(name="Beneficiario", value=f"**{receiver['habbo_name']}**\n*(Nuevo saldo: {receiver_bal['available']} pts)*", inline=True)
        embed.add_field(name="Monto Transferido", value=f"**{cantidad} pts**", inline=True)
        embed.add_field(name="Motivo", value=motivo, inline=False)
        embed.set_footer(text="Ejército GFS · Registro Transparente de Mérito")

        await self.refresh_live_board(interaction.guild)
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="vincular_oficial", description="Vincula manualmente un Discord con su nombre de Habbo (Solo Admins).")
    @app_commands.checks.has_permissions(administrator=True)
    async def vincular_oficial(self, interaction: discord.Interaction, usuario_discord: discord.Member, habbo_usuario: str) -> None:
        await interaction.response.defer(ephemeral=True)
        clean_nick = clean_raw_name(habbo_usuario)
        merged = self.store.merge_provisional_to_discord(usuario_discord.id, interaction.guild.id, clean_nick)
        self.store.restore_verified_from_guild(usuario_discord.id, interaction.guild.id, clean_nick)
        await self.refresh_live_board(interaction.guild)
        await interaction.followup.send(
            f"✅ Oficial {usuario_discord.mention} vinculado con **{clean_nick}** (cuentas provisionales fusionadas: `{merged}`).",
            ephemeral=True,
        )

    @app_commands.command(
        name="fusionar_provisionales",
        description="Sincroniza y fusiona puntos provisionales con los miembros verificados de Discord (Solo Admins).",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def fusionar_provisionales(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        merged = await self.sync_all_verified_members()
        await self.refresh_live_board(interaction.guild)
        await interaction.followup.send(
            f"🔄 **Sincronización completada:** `{merged}` cuenta(s) provisional(es) vinculadas y fusionadas con Discord.",
            ephemeral=True,
        )

    @app_commands.command(name="tablero_puntos", description="Publica el tablero dinámico de puntos en este canal (Solo Admins).")
    @app_commands.checks.has_permissions(administrator=True)
    async def tablero_puntos(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        embed = self.build_leaderboard_embed(interaction.guild, 0)
        msg = await interaction.channel.send(embed=embed, view=LeaderboardView(self, 0))
        self.store.save_board_message(interaction.guild.id, interaction.channel.id, msg.id)
        await interaction.followup.send("✅ Tablero dinámico publicado y vinculado para actualización automática.", ephemeral=True)

    @app_commands.command(
        name="canjear_puntos",
        description="Abre el catálogo interactivo para canjear tus puntos por dígitos, créditos, cajas o membresías.",
    )
    async def canjear_puntos(self, interaction: discord.Interaction) -> None:
        await self.open_redeem_menu(interaction)

    @app_commands.command(name="ajustar_puntos", description="Suma o resta puntos manualmente a un oficial verificado (Solo Admins).")
    @app_commands.checks.has_permissions(administrator=True)
    async def ajustar_puntos(self, interaction: discord.Interaction, habbo_usuario: str, puntos: int, motivo: str) -> None:
        await interaction.response.defer(ephemeral=True)
        link = self.resolve_verified_member(interaction.guild, habbo_usuario)
        if not link:
            return await interaction.followup.send(f"❌ El usuario **{habbo_usuario}** no está verificado.", ephemeral=True)

        habbo_oficial = link["habbo_name"]
        self.store.adjust_points(int(link["discord_id"]), habbo_oficial, puntos)
        bal = self.store.get_user_balance(int(link["discord_id"]))
        await self.refresh_live_board(interaction.guild)
        await interaction.followup.send(
            f"✅ Ajuste aplicado a **{habbo_oficial}**: `{puntos:+d} pts`.\n"
            f"• **Motivo:** {motivo}\n"
            f"• **Nuevo saldo disponible:** **{bal['available']} pts**",
            ephemeral=True,
        )

    @app_commands.command(
        name="importar_puntos",
        description="Carga masiva de puntos desde una lista Usuario:Puntos (Solo Admins).",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def importar_puntos(self, interaction: discord.Interaction, lista_puntos: str) -> None:
        await interaction.response.defer(ephemeral=True)
        entries = re.split(r"[\n,;]+", lista_puntos.strip())
        loaded = 0
        provisional_created = []
        invalid = []

        for raw in entries:
            item = raw.strip()
            if not item:
                continue
            m = re.match(r"^(.+?)\s*[:=\t]\s*(-?\d+)$", item) or re.match(r"^(\S+)\s+(-?\d+)$", item)
            if not m:
                invalid.append(f"`{item}`")
                continue

            habbo_name = clean_raw_name(m.group(1))
            pts = int(m.group(2))
            link = self.resolve_verified_member(interaction.guild, habbo_name)
            if not link:
                link = dict(self.store.create_provisional_user(habbo_name))
                provisional_created.append(habbo_name)

            self.store.adjust_points(int(link["discord_id"]), link["habbo_name"], pts)
            loaded += 1

        await self.refresh_live_board(interaction.guild)
        msg = [f"✅ **Importación completada:** `{loaded}` oficiales cargados en el tablero."]
        if provisional_created:
            msg.append(
                f"⏳ **Cargados como provisionales ({len(provisional_created)})** *(se vincularán solos cuando se verifiquen)*:\n"
                + ", ".join(f"`{u}`" for u in provisional_created)
            )
        if invalid:
            msg.append("⚠️ **Con error de formato:** " + ", ".join(invalid))
        await interaction.followup.send("\n\n".join(msg), ephemeral=True)

    @app_commands.command(name="reiniciar_ciclo_puntos", description="Reinicia los puntos del ciclo mensual a cero (Solo Admins).")
    @app_commands.checks.has_permissions(administrator=True)
    async def reiniciar_ciclo_puntos(self, interaction: discord.Interaction, confirmar: str) -> None:
        await interaction.response.defer(ephemeral=True)
        if confirmar.strip().upper() != "CONFIRMAR":
            return await interaction.followup.send(
                "⚠️ Acción cancelada. Para reiniciar el ciclo mensual debes escribir exactamente `CONFIRMAR` en el parámetro.",
                ephemeral=True,
            )

        self.store.reset_monthly_cycle()
        await self.refresh_live_board(interaction.guild)
        await interaction.followup.send(
            "🔄 **Ciclo mensual de puntos reiniciado a 0.** Todos los registros anteriores han sido limpiados.",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PointsCommands(bot))
