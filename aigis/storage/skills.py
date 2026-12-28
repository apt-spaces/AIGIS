"""Portable Agent Skills (SKILL.md) discovery, parsing, and prompt injection."""

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Optional

from qgis.core import QgsProject


@dataclass(frozen=True)
class SkillInfo:
    """Metadata for a discovered SKILL.md agent skill."""

    name: str
    description: str
    source: str  # "Built-in" | "User" | "Project"
    path: str
    id: str = ""

    def __post_init__(self):
        if not self.id:
            object.__setattr__(self, "id", f"skill:{self.name}")

    def to_candidate(self) -> dict:
        """Convert to a composer mention/slash candidate dict."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "source": self.source,
            "path": self.path,
            "entity_type": "skill",
            "trigger": "/",
        }


def _strip_quotes(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        return s[1:-1]
    return s


def parse_skill_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """Parse YAML frontmatter (name, description) and return (meta_dict, body_text)."""
    text = (raw or "").lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text

    end_idx = -1
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            end_idx = i
            break
    if end_idx < 0:
        return {}, text

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")

    meta: dict[str, str] = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in line:
            i += 1
            continue
        if line[0] in (" ", "\t"):
            i += 1
            continue
        key, rest = line.split(":", 1)
        key = key.strip().lower()
        val = rest.strip()
        if val in (">", ">-", "|", "|-"):
            block: list[str] = []
            j = i + 1
            while j < len(fm_lines):
                nxt = fm_lines[j]
                if nxt and not nxt[0].isspace() and ":" in nxt:
                    break
                if nxt.strip():
                    block.append(nxt.strip())
                elif block and val.startswith("|"):
                    block.append("")
                j += 1
            joiner = "\n" if val.startswith("|") else " "
            meta[key] = joiner.join(block).strip()
            i = j
            continue
        meta[key] = _strip_quotes(val)
        i += 1

    return meta, body


def _active_qgis_project_dir() -> str:
    try:
        proj = QgsProject.instance()
        if proj is not None:
            home = (proj.homePath() or "").strip()
            if home and os.path.isdir(home):
                return home
    except Exception:
        pass
    return ""


def default_skill_search_dirs(
    project_dir: Optional[str] = None,
    custom_dirs: Optional[list[str]] = None,
) -> list[tuple[Path, str]]:
    """Return ordered (directory, source_label) pairs using portable home/env/project paths."""
    dirs: list[tuple[Path, str]] = []
    seen: set[str] = set()

    def _add(p: Path, label: str) -> None:
        try:
            resolved = str(p.expanduser().resolve(strict=False)).lower()
        except Exception:
            resolved = str(p).lower()
        if resolved and resolved not in seen:
            seen.add(resolved)
            dirs.append((p.expanduser(), label))

    builtin_dir = Path(__file__).resolve().parent.parent / "skills"
    _add(builtin_dir, "Built-in")

    home = Path.home()
    for p in (
        home / ".gemini" / "config" / "skills",
        home / ".claude" / "skills",
        home / ".codex" / "skills",
        home / ".agents" / "skills",
    ):
        _add(p, "User")

    for env_key in ("GEMINI_SKILLS_DIR", "CLAUDE_SKILLS_DIR", "CODEX_SKILLS_DIR", "AIGIS_SKILLS_DIRS"):
        raw_env = (os.environ.get(env_key) or "").strip()
        if not raw_env:
            continue
        for part in raw_env.split(os.pathsep):
            clean = part.strip()
            if clean:
                _add(Path(clean), "User")

    for cdir in custom_dirs or ():
        clean = str(cdir or "").strip()
        if clean:
            _add(Path(clean), "User")

    proj_raw = (project_dir if project_dir is not None else _active_qgis_project_dir()).strip()
    if proj_raw:
        proj_path = Path(proj_raw)
        for sub in (
            proj_path / ".aigis" / "skills",
            proj_path / ".agents" / "skills",
            proj_path / "skills",
        ):
            _add(sub, "Project")

    return dirs


def _scan_dir_for_skills(root: Path, source_label: str) -> list[SkillInfo]:
    if not root.is_dir():
        return []
    found: list[SkillInfo] = []
    candidates: list[Path] = []
    direct = root / "SKILL.md"
    if direct.is_file():
        candidates.append(direct)
    try:
        entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        entries = []
    for entry in entries:
        if entry.is_dir():
            sk_file = entry / "SKILL.md"
            if sk_file.is_file():
                candidates.append(sk_file)

    for sk_path in candidates:
        try:
            raw = sk_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        meta, body = parse_skill_frontmatter(raw)
        name = (meta.get("name") or sk_path.parent.name).strip().lstrip("/")
        if not name:
            continue
        desc = " ".join((meta.get("description") or "").split())
        if not desc:
            for line in body.splitlines():
                clean = line.strip().lstrip("#").strip()
                if clean:
                    desc = clean
                    break
        found.append(
            SkillInfo(
                name=name,
                description=desc,
                source=source_label,
                path=str(sk_path),
            )
        )
    return found


_SOURCE_PRIORITY = {"Built-in": 1, "User": 2, "Project": 3}


def discover_skills(
    project_dir: Optional[str] = None,
    custom_dirs: Optional[list[str]] = None,
) -> list[SkillInfo]:
    """Scan built-in, user, custom, and project skill directories and deduplicate by name."""
    by_name: dict[str, SkillInfo] = {}
    for root, source_label in default_skill_search_dirs(
        project_dir=project_dir, custom_dirs=custom_dirs
    ):
        for sk in _scan_dir_for_skills(root, source_label):
            key = sk.name.lower()
            existing = by_name.get(key)
            if existing is None or _SOURCE_PRIORITY.get(sk.source, 0) >= _SOURCE_PRIORITY.get(
                existing.source, 0
            ):
                by_name[key] = sk
    return sorted(by_name.values(), key=lambda s: s.name.lower())


def load_skill_instructions(skill: SkillInfo, max_chars: int = 12000) -> str:
    """Read the markdown instruction body of *skill* with frontmatter stripped."""
    try:
        raw = Path(skill.path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    _meta, body = parse_skill_frontmatter(raw)
    body = body.strip()
    if max_chars > 0 and len(body) > max_chars:
        body = body[:max_chars].rstrip() + "\n..."
    return body


def build_skill_injection_block(
    skills: list[SkillInfo],
    for_acp: bool = False,
    max_chars_per_skill: int = 8000,
) -> str:
    """Format active SKILL.md instructions for prompt injection across BYOK and ACP."""
    if not skills:
        return ""
    blocks: list[str] = []
    for sk in skills:
        body = load_skill_instructions(sk, max_chars=max_chars_per_skill)
        header = f"[Active Agent Skill: /{sk.name} | Source: {sk.source}]"
        if for_acp:
            header += f"\nApply /{sk.name} instructions below:"
        if body:
            blocks.append(f"{header}\n{body}")
        else:
            blocks.append(f"{header}\n{sk.description}")
    return "\n\n".join(blocks)
