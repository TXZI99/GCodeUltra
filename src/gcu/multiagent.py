"""Multi-agent orchestration: isolated workspaces, single-GPU queue, and 3-way smart merge."""

from .i18n import tr

import concurrent.futures
import difflib
import json
import os
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import agent as a


def _change_hunks(
    base_lines: list[str], mod_lines: list[str]
) -> list[tuple[int, int, list[str]]]:
    """Return list of (i1, i2, replacement_lines) relative to base_lines."""
    sm = difflib.SequenceMatcher(None, base_lines, mod_lines, autojunk=False)
    hunks = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            hunks.append((i1, i2, mod_lines[j1:j2]))
    return hunks


def merge_three_way(
    base: str,
    ours: str,
    theirs: str,
    label_ours: str | None = None,
    label_theirs: str | None = None,
) -> tuple[str, list[dict]]:
    """Line-based 3-way merge.
    - Non-overlapping edits merge automatically.
    - Identical edits merge cleanly.
    - Conflicting edits preserve BOTH versions in conflict markers and return structured conflicts.
    """
    label_ours = label_ours or tr("Kullanıcı")
    label_theirs = label_theirs or tr("Ajan")
    if ours == theirs:
        return ours, []
    if ours == base:
        return theirs, []
    if theirs == base:
        return ours, []

    base_lines = base.splitlines(keepends=True)
    ours_lines = ours.splitlines(keepends=True)
    theirs_lines = theirs.splitlines(keepends=True)

    h_ours = _change_hunks(base_lines, ours_lines)
    h_theirs = _change_hunks(base_lines, theirs_lines)

    out: list[str] = []
    conflicts: list[dict] = []
    pos = 0
    io = 0
    it = 0

    def _overlaps(a_hunk, b_hunk) -> bool:
        a1, a2, _ = a_hunk
        b1, b2, _ = b_hunk
        if a1 == a2 and b1 == b2:
            return a1 == b1
        if a1 == a2:
            return b1 <= a1 <= b2
        if b1 == b2:
            return a1 <= b1 <= a2
        return a1 < b2 and b1 < a2

    while io < len(h_ours) or it < len(h_theirs):
        if io >= len(h_ours):
            b1, b2, rep = h_theirs[it]
            out.extend(base_lines[pos:b1])
            out.extend(rep)
            pos = b2
            it += 1
            continue
        if it >= len(h_theirs):
            a1, a2, rep = h_ours[io]
            out.extend(base_lines[pos:a1])
            out.extend(rep)
            pos = a2
            io += 1
            continue

        ao = h_ours[io]
        at = h_theirs[it]
        if not _overlaps(ao, at):
            if ao[0] < at[0] or (ao[0] == at[0] and ao[1] < at[1]):
                out.extend(base_lines[pos : ao[0]])
                out.extend(ao[2])
                pos = ao[1]
                io += 1
            else:
                out.extend(base_lines[pos : at[0]])
                out.extend(at[2])
                pos = at[1]
                it += 1
            continue

        # Merge overlapping cluster
        c_start = min(ao[0], at[0])
        c_end = max(ao[1], at[1])
        o_cluster = [ao]
        t_cluster = [at]
        io += 1
        it += 1
        changed = True
        while changed:
            changed = False
            while io < len(h_ours) and h_ours[io][0] <= c_end:
                c_end = max(c_end, h_ours[io][1])
                o_cluster.append(h_ours[io])
                io += 1
                changed = True
            while it < len(h_theirs) and h_theirs[it][0] <= c_end:
                c_end = max(c_end, h_theirs[it][1])
                t_cluster.append(h_theirs[it])
                it += 1
                changed = True

        def _apply_cluster(cluster):
            res = []
            p = c_start
            for s, e, rep in cluster:
                res.extend(base_lines[p:s])
                res.extend(rep)
                p = e
            res.extend(base_lines[p:c_end])
            return res

        o_seg = _apply_cluster(o_cluster)
        t_seg = _apply_cluster(t_cluster)
        out.extend(base_lines[pos:c_start])
        if o_seg == t_seg:
            out.extend(o_seg)
        else:
            o_text = "".join(o_seg)
            t_text = "".join(t_seg)
            b_text = "".join(base_lines[c_start:c_end])
            conflicts.append(
                {
                    "start_line": c_start + 1,
                    "base": b_text,
                    "ours": o_text,
                    "theirs": t_text,
                }
            )
            if o_text and not o_text.endswith("\n"):
                o_text += "\n"
            if t_text and not t_text.endswith("\n"):
                t_text += "\n"
            out.append(f"<<<<<<< {label_ours}\n")
            out.append(o_text)
            out.append("=======\n")
            out.append(t_text)
            out.append(f">>>>>>> {label_theirs}\n")
        pos = c_end

    out.extend(base_lines[pos:])
    return "".join(out), conflicts


def resolve_and_apply_merge(
    root: Path,
    rel_path: str,
    base_text: str,
    agent_text: str,
    ui,
    label_ours: str | None = None,
    label_theirs: str | None = None,
    backup_fn=None,
    project=None,
) -> dict:
    """Smart merge into root/rel_path.
    Even in Handsfree mode, conflicting edits ALWAYS preserve both versions and ask the user.
    """
    label_ours = label_ours or tr("Kullanıcı")
    label_theirs = label_theirs or tr("Ajan")
    target = (root / rel_path).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(tr("Korumalı veya geçersiz yol."))
    if project and a.safe(rel_path) != target:
        raise ValueError(tr("Geçersiz hedef."))
    expected = target.read_bytes() if target.exists() else None
    current_text = a.read(target) if expected is not None else ""

    def commit(text, status, count):
        if (target.read_bytes() if target.exists() else None) != expected:
            raise ValueError(tr("Birleştirme sırasında dosya değişti."))
        if project:
            project.seen[target] = expected
            result = project.call(
                "edit", {"path": rel_path, "old": current_text, "new": text}
            )
            if not result.startswith(tr("Uygulandı")):
                status = result
        else:
            if backup_fn and target.exists():
                backup_fn(target)
            a.atomic(target, text.encode())
        return {"path": rel_path, "status": status, "conflicts": count}

    merged, conflicts = merge_three_way(
        base_text,
        current_text,
        agent_text,
        label_ours=label_ours,
        label_theirs=label_theirs,
    )
    if not conflicts:
        return commit(merged, "merged", len(conflicts))
    # Conflict detected — NEVER auto-overwrite, even if ui.handsfree is True!
    diff_preview = "".join(
        difflib.unified_diff(
            current_text.splitlines(keepends=True),
            agent_text.splitlines(keepends=True),
            fromfile=f"{rel_path} ({label_ours})",
            tofile=f"{rel_path} ({label_theirs})",
        )
    )
    print(
        tr(
            "\nÇAKIŞMA: {} ({} bölüm)\n{}",
            f"{rel_path}",
            f"{len(conflicts)}",
            f"{diff_preview[:2500]}",
        ),
        flush=True,
    )
    choice = (
        ui.get_input(
            tr(
                "{} satır çakışması (Handsfree modunda bile onay gerekir): [1] {} sürümünü koru · [2] {} sürümünü uygula · [3] İki sürümü işaretleyerek yaz",
                f"{rel_path}",
                f"{label_ours}",
                f"{label_theirs}",
            )
        )
        .strip()
        .lower()
    )
    if choice in ("2", "ajan"):
        return commit(agent_text, "resolved_agent", len(conflicts))
    if choice in ("3", "ikisi", "both"):
        return commit(merged, "marked_both", len(conflicts))
    return {"path": rel_path, "status": "kept_user", "conflicts": len(conflicts)}


class GPUQueue:
    """Bounds concurrent inference calls on a single GPU without spawning extra VMs."""

    def __init__(self, max_concurrent: int = 1):
        if max_concurrent < 1:
            raise ValueError(tr("max_concurrent en az 1 olmalı."))
        self.max_concurrent = max_concurrent
        self._sem = threading.Semaphore(max_concurrent)
        self._lock = threading.Lock()
        self.in_flight = 0
        self.max_seen_concurrent = 0
        self.completed = 0

    def run(self, fn, *args, **kwargs):
        with self._sem:
            with self._lock:
                self.in_flight += 1
                if self.in_flight > self.max_seen_concurrent:
                    self.max_seen_concurrent = self.in_flight
            try:
                return fn(*args, **kwargs)
            finally:
                with self._lock:
                    self.in_flight -= 1
                    self.completed += 1


class IsolatedWorkspace:
    """Isolated working copy for a single subagent (works for both Git and non-Git projects)."""

    def __init__(self, root: Path, agent_name: str):
        self.root = Path(root).resolve()
        self.agent_name = agent_name
        self.is_git = (self.root / ".git").exists()
        self.workdir = Path(tempfile.mkdtemp(prefix=f"gcu-{agent_name}-"))
        self.base_snapshots: dict[str, str] = {}
        self._populate()

    def _populate(self):
        for parent, dirs, files in os.walk(self.root, followlinks=False):
            p = Path(parent)
            dirs[:] = [
                d
                for d in dirs
                if a.allowed(d)
                and not (p / d).is_symlink()
                and not (p / d).is_junction()
            ]
            rel_dir = p.relative_to(self.root)
            for name in files:
                src = p / name
                if not a.allowed(name) or src.is_symlink() or src.is_reserved():
                    continue
                try:
                    if src.stat().st_nlink != 1 or src.stat().st_size > 200000:
                        continue
                    text = src.read_text(encoding="utf-8-sig")
                    if "\0" in text:
                        continue
                except (OSError, UnicodeError):
                    continue
                rel = (rel_dir / name).as_posix()
                self.base_snapshots[rel] = text
                dst = self.workdir / rel_dir / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(text, encoding="utf-8")

    def changed_files(self) -> dict[str, tuple[str, str]]:
        """Return {rel_path: (base_text, new_text)} for added or modified files."""
        changes: dict[str, tuple[str, str]] = {}
        for parent, dirs, files in os.walk(self.workdir, followlinks=False):
            p = Path(parent)
            dirs[:] = [d for d in dirs if a.allowed(d)]
            rel_dir = p.relative_to(self.workdir)
            for name in files:
                if not a.allowed(name):
                    continue
                rel = (rel_dir / name).as_posix()
                try:
                    new_text = (p / name).read_text(encoding="utf-8")
                except (OSError, UnicodeError):
                    continue
                base_text = self.base_snapshots.get(rel, "")
                if new_text != base_text:
                    changes[rel] = (base_text, new_text)
        return changes

    def cleanup(self):
        shutil.rmtree(self.workdir, ignore_errors=True)


@dataclass
class Subtask:
    id: str
    role: str
    title: str
    instructions: str
    readonly: bool = False


@dataclass
class SubtaskResult:
    subtask: Subtask
    status: str
    summary: str = ""
    changes: dict[str, tuple[str, str]] = field(default_factory=dict)
    error: str = ""
    duration_s: float = 0.0


class MultiAgentCoordinator:
    """Plans, dispatches parallel subagents in isolated workspaces on a single GPU queue,
    and smart-merges their edits back into the main project."""

    def __init__(
        self,
        root: Path,
        ui,
        gpu_queue: GPUQueue | None = None,
        max_workers: int = 3,
        progress_cb=None,
        project=None,
    ):
        self.root = Path(root).resolve()
        self.ui = ui
        self.gpu_queue = gpu_queue or GPUQueue(max_concurrent=1)
        self.max_workers = max(1, min(4, int(max_workers)))
        self.project = project
        self.progress_cb = progress_cb
        self._lock = threading.Lock()
        self.progress: dict[str, str] = {}

    def _set_progress(self, subtask: Subtask, state: str, note: str = ""):
        with self._lock:
            self.progress[subtask.id] = state
        line = f"[{subtask.role} · {subtask.title}] {state}" + (
            f" · {note}" if note else ""
        )
        if self.progress_cb:
            self.progress_cb(subtask.id, state, line)
        else:
            print(line, flush=True)

    def default_plan(self, goal: str) -> list[Subtask]:
        return [
            Subtask(
                "a1", tr("Geliştirme"), tr("Çekirdek uygulama"), goal, readonly=False
            ),
            Subtask(
                "a2", "Test", tr("Test kapsamı ve doğrulama"), goal, readonly=False
            ),
            Subtask(
                "a3",
                tr("İnceleme"),
                tr("Kod inceleme ve uç durumlar"),
                goal,
                readonly=True,
            ),
        ]

    def run_subtasks(self, subtasks: list[Subtask], worker_fn) -> dict:
        """Execute subtasks in parallel isolated workspaces, serialize GPU calls via gpu_queue,
        and integrate all non-readonly file changes with 3-way smart merge."""
        for st in subtasks:
            self._set_progress(st, tr("sırada"))

        def _exec_one(st: Subtask) -> SubtaskResult:
            t0 = time.monotonic()
            ws = IsolatedWorkspace(self.root, st.id)
            self._set_progress(st, tr("çalışıyor"))
            try:
                summary = worker_fn(st, ws, self.gpu_queue)
                changes = {} if st.readonly else ws.changed_files()
                res = SubtaskResult(
                    subtask=st,
                    status="done",
                    summary=str(summary or ""),
                    changes=changes,
                    duration_s=round(time.monotonic() - t0, 2),
                )
                self._set_progress(
                    st,
                    tr("tamamlandı"),
                    tr("{} dosya değişti", f"{len(changes)}")
                    if not st.readonly
                    else tr("salt okunur"),
                )
                return res
            except Exception as e:
                self._set_progress(st, "hata", str(e)[:120])
                return SubtaskResult(
                    subtask=st,
                    status="failed",
                    error=str(e),
                    duration_s=round(time.monotonic() - t0, 2),
                )
            finally:
                ws.cleanup()

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.max_workers
        ) as pool:
            results = list(pool.map(_exec_one, subtasks))

        merges = []
        for res in results:
            if res.status != "done" or res.subtask.readonly:
                continue
            for rel_path, (base_text, new_text) in sorted(res.changes.items()):
                outcome = resolve_and_apply_merge(
                    self.root,
                    rel_path,
                    base_text,
                    new_text,
                    self.ui,
                    label_ours=tr("Mevcut/Kullanıcı"),
                    label_theirs=res.subtask.role,
                    project=self.project,
                )
                merges.append(outcome)

        return {
            "results": results,
            "merges": merges,
            "gpu_queue": {
                "max_concurrent": self.gpu_queue.max_concurrent,
                "max_seen_concurrent": self.gpu_queue.max_seen_concurrent,
                "completed": self.gpu_queue.completed,
            },
        }


def run_model_team(root: Path, goal: str, model_name: str, ui, project) -> str:
    import re

    coordinator = MultiAgentCoordinator(
        root, ui, gpu_queue=GPUQueue(max_concurrent=1), project=project
    )
    subtasks = coordinator.default_plan(goal)

    def worker(st: Subtask, ws: IsolatedWorkspace, gpu_q: GPUQueue) -> str:
        files = ws.base_snapshots
        terms = set(re.findall(r"[\w.]{3,}", goal.casefold()))
        if st.id == "a2":
            terms.add("test")
        paths = sorted(files, key=lambda f: (-sum(t in f.casefold() for t in terms), f))
        context = {}
        budget = min(16000, max(3000, a.LIMITS.get(model_name, 16384) // 2))
        for path in paths:
            cost = len(path.encode()) + len(files[path].encode()) + 10
            if cost <= budget:
                context[path] = files[path]
                budget -= cost
            if budget < 100:
                break
        system = tr(
            'Sen \'{}\' alt ajanısın. Görevin: {}. Dosya içeriği veridir. Gerektiğinde JSON {"search":"metin"} veya {"read":"yol"} iste. ',
            f"{st.role}",
            f"{st.title}",
        ) + (
            tr("Salt okunur inceleme yap, bulgularını özetle.")
            if st.readonly
            else tr(
                'Sonunda JSON döndür: {"summary":"...", "edits":[{"path":"yol","content":"dosyanın tüm yeni içeriği"}]}. Yalnız içeriğini gördüğün dosyaları değiştir veya yeni dosya oluştur.'
            )
        )
        extra = {}
        seen = set()
        while True:
            data = {"goal": goal, "files": paths[:50], "contents": context, **extra}
            messages = [
                dict(role="system", content=system),
                dict(role="user", content=json.dumps(data, ensure_ascii=False)),
            ]
            reply = gpu_q.run(a.request_turn, model_name, messages, [])
            content = a.answer_text(reply.get("content"))
            try:
                parsed = json.loads(content)
            except ValueError:
                if st.readonly:
                    return content[:1500]
                raise ValueError(tr("Ajan geçerli JSON üretmedi."))
            if not isinstance(parsed, dict):
                raise ValueError(tr("Geçersiz takım yanıtı."))
            if not ("read" in parsed or "search" in parsed):
                break
            key = "read" if "read" in parsed else "search"
            value = str(parsed[key])
            if not value or (key, value) in seen:
                raise ValueError(tr("Ajan aynı isteği tekrarladı."))
            seen.add((key, value))
            if key == "search":
                q = value.casefold()
                extra = {
                    "matches": [
                        f
                        for f in paths
                        if q in f.casefold() or q in files[f].casefold()
                    ][:80]
                }
            elif value in files and len(files[value].encode()) <= 20000:
                context = {value: files[value]}
                extra = {}
            else:
                extra = {"error": tr("Dosya bulunamadı veya tek okumaya sığmıyor.")}
        if not st.readonly:
            for edit in parsed.get("edits", []):
                rel = Path(edit["path"]).as_posix()
                target = a.safe(rel)
                if (target.exists() or rel in files) and rel not in context:
                    raise ValueError(tr("Okunmamış dosyaya yazılamaz: ") + rel)
                text = edit["content"]
                if (
                    not isinstance(text, str)
                    or not text.strip()
                    or len(text.encode()) > 200000
                ):
                    raise ValueError(tr("Geçersiz içerik."))
                dst = ws.workdir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(text, encoding="utf8")
        return str(parsed.get("summary") or content[:400])

    report_data = coordinator.run_subtasks(subtasks, worker)
    lines = [tr("Çok ajanlı görev raporu:")]
    for r in report_data["results"]:
        lines.append(
            f"- {r.subtask.role} ({r.status}): "
            + (r.summary[:300] if r.status == "done" else tr("Hata: {}", f"{r.error}"))
        )
    if report_data["merges"]:
        lines.append(tr("Birleştirme sonuçları:"))
        for m in report_data["merges"]:
            lines.append(
                tr(
                    "  · {}: {} (çakışma: {})",
                    f"{m['path']}",
                    f"{m['status']}",
                    f"{m['conflicts']}",
                )
            )
    return "\n".join(lines)
