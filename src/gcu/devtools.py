"""Developer productivity tools: project memory, custom commands, task board, Git, and side-by-side diff."""
from .i18n import tr

import difflib
import json
import os
import re
import subprocess as sp
import tempfile
import time
import uuid
from pathlib import Path

from . import agent as a, core

BOARD_STATUSES = ("todo", "doing", "done")


def _atomic_write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", delete=False, dir=path.parent, encoding="utf8"
    ) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(f.name, path)


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return default


# --- 1. Persistent Project Memory ---


def _memory_path(root: Path) -> Path:
    return core.HOME / "memory" / f"{core.identity(root)}.json"


def memory_list(root: Path) -> list[dict]:
    return list(_read_json(_memory_path(root), []))


def memory_add(root: Path, note: str) -> dict:
    text = note.strip()
    if not text:
        raise ValueError(tr('Hafıza notu boş olamaz.'))
    items = memory_list(root)
    entry = {"id": uuid.uuid4().hex[:8], "text": text, "created": int(time.time())}
    items.append(entry)
    _atomic_write(_memory_path(root), items)
    return entry


def memory_remove(root: Path, index_or_id: str) -> bool:
    items = memory_list(root)
    if index_or_id.isdigit():
        idx = int(index_or_id) - 1
        if 0 <= idx < len(items):
            items.pop(idx)
            _atomic_write(_memory_path(root), items)
            return True
        return False
    kept = [x for x in items if x["id"] != index_or_id]
    if len(kept) == len(items):
        return False
    _atomic_write(_memory_path(root), kept)
    return True


def memory_clear(root: Path):
    _atomic_write(_memory_path(root), [])


# --- 2. Custom User Commands ---


def _commands_path(root: Path) -> Path:
    return core.HOME / "commands" / f"{core.identity(root)}.json"


def commands_list(root: Path) -> dict[str, str]:
    data = _read_json(_commands_path(root), {})
    return dict(data) if isinstance(data, dict) else {}


def commands_add(root: Path, name: str, template: str) -> str:
    clean = name.strip().lstrip("/!")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", clean):
        raise ValueError(tr('Komut adı 1–32 harf, rakam, tire veya alt çizgi içermeli.'))
    tpl = template.strip()
    if not tpl:
        raise ValueError(tr('Komut şablonu boş olamaz.'))
    cmds = commands_list(root)
    cmds[clean] = tpl
    _atomic_write(_commands_path(root), cmds)
    return clean


def commands_remove(root: Path, name: str) -> bool:
    clean = name.strip().lstrip("/!")
    cmds = commands_list(root)
    if clean not in cmds:
        return False
    del cmds[clean]
    _atomic_write(_commands_path(root), cmds)
    return True


def commands_expand(root: Path, name: str, args: str = "") -> str:
    clean = name.strip().lstrip("/!")
    cmds = commands_list(root)
    if clean not in cmds:
        raise KeyError(tr('Özel komut bulunamadı: {}', f'{clean}'))
    tpl = cmds[clean]
    if "{args}" in tpl:
        return tpl.replace("{args}", args.strip())
    return (tpl + " " + args.strip()).strip()


# --- 3. Visual Task Board ---


def _board_path(root: Path) -> Path:
    return core.HOME / "boards" / f"{core.identity(root)}.json"


def board_list(root: Path) -> list[dict]:
    data = _read_json(_board_path(root), [])
    return list(data) if isinstance(data, list) else []


def board_add(root: Path, title: str, status: str = "todo") -> dict:
    clean = title.strip()
    if not clean:
        raise ValueError(tr('Görev başlığı boş olamaz.'))
    if status not in BOARD_STATUSES:
        raise ValueError(tr('Geçersiz görev durumu (todo|doing|done).'))
    items = board_list(root)
    entry = {
        "id": uuid.uuid4().hex[:6],
        "title": clean,
        "status": status,
        "updated": int(time.time()),
    }
    items.append(entry)
    _atomic_write(_board_path(root), items)
    return entry


def board_move(root: Path, item_id: str, status: str) -> dict:
    if status not in BOARD_STATUSES:
        raise ValueError(tr('Geçersiz görev durumu (todo|doing|done).'))
    items = board_list(root)
    for item in items:
        if item["id"] == item_id:
            item["status"] = status
            item["updated"] = int(time.time())
            _atomic_write(_board_path(root), items)
            return item
    raise KeyError(tr('Görev bulunamadı: {}', f'{item_id}'))


def board_remove(root: Path, item_id: str) -> bool:
    items = board_list(root)
    kept = [x for x in items if x["id"] != item_id]
    if len(kept) == len(items):
        return False
    _atomic_write(_board_path(root), kept)
    return True


def board_format(root: Path) -> str:
    items = board_list(root)
    if not items:
        return tr('Görev panosu boş. Eklemek için: /todo add Görev başlığı')
    labels = {"todo": tr('Yapılacaklar'), "doing": tr('Devam Edenler'), "done": tr('Tamamlananlar')}
    lines = []
    for st in BOARD_STATUSES:
        group = [x for x in items if x["status"] == st]
        lines.append(f"[{labels[st]} ({len(group)})]")
        for x in group:
            lines.append(f"  {x['id']} · {x['title']}")
    return "\n".join(lines)


# --- 4. Git Integration & Side-by-Side Diff ---


def _run_git(root: Path, *args: str) -> str:
    proc = sp.run(
        ["git", *args],
        cwd=Path(root).resolve(),
        capture_output=True,
        stdin=sp.DEVNULL,
        timeout=15,
        creationflags=sp.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    out = proc.stdout.decode("utf8", "replace")
    err = proc.stderr.decode("utf8", "replace")
    if proc.returncode != 0:
        raise RuntimeError(err.strip() or tr('git {} başarısız.', f"{' '.join(args)}"))
    return out


def git_status(root: Path) -> str:
    out = _run_git(root, "status", "--short", "--branch").strip()
    return out or tr('Çalışma ağacı temiz.')


def git_log(root: Path, limit: int = 10) -> str:
    n = max(1, min(50, int(limit)))
    return _run_git(root, "log", f"-n{n}", "--oneline").strip() or tr('Henüz commit yok.')


def git_branches(root: Path) -> str:
    return _run_git(root, "branch", "--list").strip() or tr('Dal bulunamadı.')


def git_diff(root: Path, rel_path: str | None = None) -> str:
    if rel_path:
        a.ROOT = Path(root).resolve()
        a.safe(rel_path)
        out = _run_git(root, "diff", "--", rel_path)
    else:
        out = _run_git(root, "diff")
    return out.strip() or tr('Değişiklik yok.')


def side_by_side_diff(
    old_text: str,
    new_text: str,
    left_label: str = tr('Önceki'),
    right_label: str = tr('Yeni'),
    col_width: int = 42,
) -> str:
    """Format a clean two-column side-by-side diff."""
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    sm = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)

    def trunc(s: str) -> str:
        s = s.replace("\t", "  ")
        return (s[: col_width - 1] + "…") if len(s) > col_width else s.ljust(col_width)

    header = f"{'':>4} {trunc(left_label)} | {'':>4} {trunc(right_label)}"
    sep = "-" * len(header)
    rows = [header, sep]
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                rows.append(
                    f"{i1 + k + 1:>4} {trunc(old_lines[i1 + k])} | {j1 + k + 1:>4} {trunc(new_lines[j1 + k])}"
                )
        else:
            span = max(i2 - i1, j2 - j1)
            mark = {"replace": "~", "delete": "-", "insert": "+"}[tag]
            for k in range(span):
                l_num = str(i1 + k + 1) if i1 + k < i2 else ""
                r_num = str(j1 + k + 1) if j1 + k < j2 else ""
                l_txt = old_lines[i1 + k] if i1 + k < i2 else ""
                r_txt = new_lines[j1 + k] if j1 + k < j2 else ""
                rows.append(f"{l_num:>4} {trunc(l_txt)} {mark} {r_num:>4} {trunc(r_txt)}")
    return "\n".join(rows)


def git_side_by_side(root: Path, rel_path: str) -> str:
    root = Path(root).resolve()
    a.ROOT = root
    target = a.safe(rel_path)
    new_text = target.read_text(encoding="utf8", errors="replace") if target.exists() else ""
    try:
        old_text = _run_git(root, "show", "HEAD:" + rel_path.replace("\\", "/"))
    except RuntimeError:
        old_text = ""
    return side_by_side_diff(old_text, new_text, left_label=f"HEAD:{rel_path}", right_label=rel_path)
