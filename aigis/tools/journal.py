"""Task journal supporting 1-click LIFO undo across multi-step agent tasks."""

from dataclasses import dataclass, field
from typing import Callable, Optional
import uuid

from qgis.PyQt.QtCore import QObject, pyqtSignal


@dataclass
class UndoRecord:
    """Single reversible operation recorded within a task."""

    description: str
    undo_fn: Callable[[], None]


@dataclass
class TaskEntry:
    """Group of UndoRecords belonging to one user prompt/task."""

    task_id: str
    label: str
    records: list[UndoRecord] = field(default_factory=list)
    undone: bool = False


class TaskJournal(QObject):
    """Records mutation undo handlers per task and replays them in LIFO order."""

    taskUpdated = pyqtSignal(str, int)
    taskUndone = pyqtSignal(str, int, list)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._tasks: list[TaskEntry] = []
        self._active_task_id: Optional[str] = None

    @property
    def active_task_id(self) -> Optional[str]:
        """Return the ID of the currently active task, if any."""
        return self._active_task_id

    @property
    def tasks(self) -> list[TaskEntry]:
        """Return recorded task entries."""
        return list(self._tasks)

    def begin_task(self, label: str = "") -> str:
        """Start a new task group and make it active."""
        task_id = uuid.uuid4().hex[:12]
        entry = TaskEntry(task_id=task_id, label=label or "Task")
        self._tasks.append(entry)
        self._active_task_id = task_id
        return task_id

    def _get_or_create_active_task(self) -> TaskEntry:
        if self._active_task_id is not None:
            for entry in reversed(self._tasks):
                if entry.task_id == self._active_task_id and not entry.undone:
                    return entry
        task_id = self.begin_task("Task")
        for entry in reversed(self._tasks):
            if entry.task_id == task_id:
                return entry
        raise RuntimeError("Failed to create active TaskEntry")

    def record(self, description: str, undo_fn: Callable[[], None]) -> None:
        """Append an UndoRecord to the active task."""
        entry = self._get_or_create_active_task()
        entry.records.append(UndoRecord(description=description, undo_fn=undo_fn))
        self.taskUpdated.emit(entry.task_id, len(entry.records))

    def latest_undoable_task(self) -> Optional[TaskEntry]:
        """Return the most recent task that has records and has not been undone."""
        for entry in reversed(self._tasks):
            if not entry.undone and len(entry.records) > 0:
                return entry
        return None

    def can_undo(self) -> bool:
        """Return True if there is at least one undoable task."""
        return self.latest_undoable_task() is not None

    def pending_undo_count(self) -> int:
        """Return the number of recorded actions in the latest undoable task."""
        task = self.latest_undoable_task()
        return len(task.records) if task is not None else 0

    def undo_task(self, task_id: Optional[str] = None) -> tuple[int, list[str]]:
        """Replay all UndoRecords for *task_id* (or latest undoable task) in LIFO order."""
        target: Optional[TaskEntry] = None
        if task_id is None:
            target = self.latest_undoable_task()
        else:
            for entry in reversed(self._tasks):
                if entry.task_id == task_id and not entry.undone:
                    target = entry
                    break

        if target is None or not target.records:
            return (0, [])

        undone_count = 0
        errors: list[str] = []
        for rec in reversed(target.records):
            try:
                rec.undo_fn()
                undone_count += 1
            except Exception as exc:
                errors.append(f"{rec.description}: {exc}")

        target.undone = True
        if self._active_task_id == target.task_id:
            self._active_task_id = None

        self.taskUndone.emit(target.task_id, undone_count, errors)
        next_task = self.latest_undoable_task()
        if next_task is not None:
            self.taskUpdated.emit(next_task.task_id, len(next_task.records))
        else:
            self.taskUpdated.emit("", 0)
        return (undone_count, errors)

    def clear(self) -> None:
        """Clear all recorded tasks and emit an empty update."""
        self._tasks.clear()
        self._active_task_id = None
        self.taskUpdated.emit("", 0)
