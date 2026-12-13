"""Persistent multi-user profile and personal memory.md store for AIGIS."""

from datetime import datetime, timezone
import json
import os
import re
import shutil
from typing import Optional
import unicodedata

from qgis.core import QgsApplication, QgsSettings

from ..utils.sanitize import sanitize_text

_MAX_MEMORY_BYTES = 20 * 1024
_LEARNED_HEADING = "## Learned notes"
_LEARNED_LINE_RE = re.compile(r"^- \[\d{4}-\d{2}-\d{2}\]\s*")
_VALID_CATEGORIES = frozenset({"preference", "crs", "naming", "workflow", "other"})

MEMORY_LEARNING_INSTRUCTION = (
    "When the user states a lasting GIS preference (default CRS, layer naming convention, "
    "measurement units, output folder style, cartography defaults, language, or recurring "
    "workflow habit), call update_user_memory with one short factual sentence. "
    "Never store API keys, passwords, tokens, or one-off task details, and do not announce "
    "that you saved memory unless the user asks."
)


def slugify(name: str) -> str:
    """Convert a display name into a safe lowercase ASCII directory slug."""
    norm = unicodedata.normalize("NFKD", str(name or ""))
    ascii_str = norm.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_str).strip("-")
    return slug or "user"


def _default_memory_template(display_name: str) -> str:
    return (
        f"# Memory: {display_name}\n\n"
        "## Preferences\n"
        "- Add lasting CRS, layer naming, unit, or output preferences here.\n\n"
        f"{_LEARNED_HEADING}\n"
    )


class MemoryStore:
    """Manage user profiles and per-user memory.md files in QGIS settings dir."""

    def __init__(self, base_dir: Optional[str] = None):
        if base_dir is None:
            settings_dir = QgsApplication.qgisSettingsDirPath() or os.path.expanduser("~")
            base_dir = os.path.join(settings_dir, "aigis", "users")
        self.base_dir = os.path.abspath(base_dir)

    def _safe_user_dir(self, slug: str) -> Optional[str]:
        clean = str(slug or "").strip()
        if not clean or "/" in clean or "\\" in clean or ".." in clean:
            return None
        base_real = os.path.realpath(self.base_dir)
        target = os.path.realpath(os.path.join(self.base_dir, clean))
        if target == base_real or not target.startswith(base_real + os.sep):
            return None
        return target

    def _read_profile(self, slug: str, user_dir: str) -> dict:
        prof_path = os.path.join(user_dir, "profile.json")
        mem_path = os.path.join(user_dir, "memory.md")
        name = slug
        created_at = ""
        if os.path.isfile(prof_path):
            try:
                with open(prof_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    name = str(data.get("name") or slug).strip() or slug
                    created_at = str(data.get("created_at") or "")
            except (OSError, ValueError):
                pass
        return {
            "slug": slug,
            "name": name,
            "created_at": created_at,
            "memory_path": mem_path,
        }

    def list_users(self) -> list[dict]:
        """Return all user profiles sorted by display name."""
        if not os.path.isdir(self.base_dir):
            return []
        users: list[dict] = []
        for entry in sorted(os.listdir(self.base_dir)):
            user_dir = self._safe_user_dir(entry)
            if user_dir is None or not os.path.isdir(user_dir):
                continue
            prof_path = os.path.join(user_dir, "profile.json")
            mem_path = os.path.join(user_dir, "memory.md")
            if not (os.path.isfile(prof_path) or os.path.isfile(mem_path)):
                continue
            users.append(self._read_profile(entry, user_dir))
        users.sort(key=lambda u: u["name"].lower())
        return users

    def add_user(self, name: str) -> dict:
        """Create a new user profile and initialize its memory.md file."""
        display_name = str(name or "").strip() or "User"
        base_slug = slugify(display_name)
        os.makedirs(self.base_dir, exist_ok=True)

        slug = base_slug
        counter = 2
        while os.path.exists(os.path.join(self.base_dir, slug)):
            slug = f"{base_slug}-{counter}"
            counter += 1

        user_dir = os.path.join(self.base_dir, slug)
        os.makedirs(user_dir, exist_ok=True)
        created_at = datetime.now(timezone.utc).isoformat()
        prof_path = os.path.join(user_dir, "profile.json")
        with open(prof_path, "w", encoding="utf-8") as fh:
            json.dump(
                {"name": display_name, "created_at": created_at},
                fh,
                ensure_ascii=False,
                indent=2,
            )

        mem_path = os.path.join(user_dir, "memory.md")
        with open(mem_path, "w", encoding="utf-8") as fh:
            fh.write(_default_memory_template(display_name))

        if self.active_user() is None:
            self.set_active_user(slug)

        return {
            "slug": slug,
            "name": display_name,
            "created_at": created_at,
            "memory_path": mem_path,
        }

    def delete_user(self, slug: str) -> bool:
        """Delete a user profile directory safely; clear active_user if needed."""
        user_dir = self._safe_user_dir(slug)
        if user_dir is None or not os.path.isdir(user_dir):
            return False
        shutil.rmtree(user_dir)
        cur = str(QgsSettings().value("aigis/active_user", "", type=str) or "").strip()
        if cur == slug:
            QgsSettings().setValue("aigis/active_user", "")
        return True

    def active_user(self) -> Optional[dict]:
        """Return the active user profile dict if set and valid, else None."""
        slug = str(QgsSettings().value("aigis/active_user", "", type=str) or "").strip()
        if not slug:
            return None
        user_dir = self._safe_user_dir(slug)
        if user_dir is None or not os.path.isdir(user_dir):
            return None
        return self._read_profile(slug, user_dir)

    def set_active_user(self, slug: str) -> bool:
        """Select *slug* as the active user profile, or clear when empty."""
        clean = str(slug or "").strip()
        if not clean:
            QgsSettings().setValue("aigis/active_user", "")
            return True
        user_dir = self._safe_user_dir(clean)
        if user_dir is None or not os.path.isdir(user_dir):
            return False
        QgsSettings().setValue("aigis/active_user", clean)
        return True

    def memory_path(self, slug: Optional[str] = None) -> Optional[str]:
        """Return path to *slug*'s memory.md (defaults to active user)."""
        target = slug
        if target is None:
            active = self.active_user()
            if active is None:
                return None
            target = active["slug"]
        user_dir = self._safe_user_dir(target)
        if user_dir is None or not os.path.isdir(user_dir):
            return None
        return os.path.join(user_dir, "memory.md")

    def read_memory(self, slug: Optional[str] = None) -> str:
        """Read memory.md for *slug* or active user."""
        path = self.memory_path(slug)
        if not path or not os.path.isfile(path):
            return ""
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""

    def write_memory(self, text: str, slug: Optional[str] = None) -> bool:
        """Overwrite memory.md for *slug* or active user."""
        path = self.memory_path(slug)
        if not path:
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(text or ""))
        return True

    @staticmethod
    def auto_learn_enabled() -> bool:
        """Return True if automatic memory learning from chats is enabled."""
        return bool(QgsSettings().value("aigis/memory_auto_learn", True, type=bool))

    @staticmethod
    def set_auto_learn_enabled(enabled: bool) -> None:
        """Persist automatic memory learning setting."""
        QgsSettings().setValue("aigis/memory_auto_learn", bool(enabled))

    def append_learned_note(
        self,
        note: str,
        category: str = "preference",
        slug: Optional[str] = None,
    ) -> dict:
        """Sanitize and append a learned note to memory.md, capping file size."""
        if not self.auto_learn_enabled():
            return {"ok": False, "reason": "auto_learn_disabled"}

        cleaned = sanitize_text(str(note or ""))
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if len(cleaned) > 300:
            cleaned = cleaned[:297].rstrip() + "..."
        if not cleaned:
            return {"ok": False, "reason": "empty_note"}

        cat = str(category or "preference").strip().lower()
        if cat not in _VALID_CATEGORIES:
            cat = "other"

        if slug is None:
            active = self.active_user()
            if active is None:
                active = self.add_user("Default")
                self.set_active_user(active["slug"])
            target_slug = active["slug"]
            display_name = active["name"]
        else:
            user_dir = self._safe_user_dir(slug)
            if user_dir is None or not os.path.isdir(user_dir):
                return {"ok": False, "reason": "user_not_found"}
            prof = self._read_profile(slug, user_dir)
            target_slug = prof["slug"]
            display_name = prof["name"]

        existing = self.read_memory(target_slug)
        if not existing.strip():
            existing = _default_memory_template(display_name)

        if cleaned.lower() in existing.lower():
            return {
                "ok": True,
                "user": target_slug,
                "saved": False,
                "duplicate": True,
            }

        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        entry_line = f"- [{stamp}] ({cat}) {cleaned}"

        lines = existing.splitlines()
        if any(line.strip().lower() == _LEARNED_HEADING.lower() for line in lines):
            lines.append(entry_line)
        else:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(_LEARNED_HEADING)
            lines.append(entry_line)

        updated = "\n".join(lines).rstrip() + "\n"
        updated = self._trim_to_cap(updated, _MAX_MEMORY_BYTES)
        self.write_memory(updated, target_slug)
        return {
            "ok": True,
            "user": target_slug,
            "saved": True,
            "note": entry_line,
        }

    @staticmethod
    def _trim_to_cap(text: str, max_bytes: int) -> str:
        if len(text.encode("utf-8")) <= max_bytes:
            return text
        lines = text.splitlines()
        learned_idx = None
        for idx, line in enumerate(lines):
            if line.strip().lower() == _LEARNED_HEADING.lower():
                learned_idx = idx
                break
        if learned_idx is None:
            encoded = text.encode("utf-8")[:max_bytes]
            return encoded.decode("utf-8", errors="ignore")

        while len(("\n".join(lines).rstrip() + "\n").encode("utf-8")) > max_bytes:
            removed = False
            for idx in range(learned_idx + 1, len(lines)):
                if _LEARNED_LINE_RE.match(lines[idx]):
                    lines.pop(idx)
                    removed = True
                    break
            if not removed:
                break
        return "\n".join(lines).rstrip() + "\n"

    def build_prompt_section(self, max_chars: int = 4000) -> str:
        """Build the user memory + auto-learning block for the agent system prompt."""
        user = self.active_user()
        auto_learn = self.auto_learn_enabled()
        if user is None and not auto_learn:
            return ""

        parts: list[str] = []
        if user is not None:
            raw_mem = self.read_memory(user["slug"]).strip()
            if len(raw_mem) > max_chars:
                raw_mem = raw_mem[: max_chars - 20].rstrip() + "\n...(truncated)"
            parts.append(f"Active user profile: {user['name']} (slug: {user['slug']})")
            if raw_mem:
                parts.append(f"<user_memory>\n{raw_mem}\n</user_memory>")
        if auto_learn:
            parts.append(MEMORY_LEARNING_INSTRUCTION)
        return "\n".join(parts)
