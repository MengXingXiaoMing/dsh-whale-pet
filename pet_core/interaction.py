"""Two-way live interaction while a task is running.

- Questions: the running DSH agent can call `whale_ask_user`; that blocks on
  `InteractionBroker.ask()` until the user clicks an option / types / speaks an
  answer in the pet chat panel. The answer is returned to the same tool call,
  so the agent resumes the task in the same DSH session.
- Interjections: while a task is running the chat input / microphone stay free.
  User messages are queued here; the headless-tools plugin pulls them at every
  whale_* tool call and appends them to the tool result as `[主人刚刚插话]`.
  If a message arrives too late for any tool call, DialogueService sees it is
  still undelivered when the run finishes and automatically continues with a
  follow-up turn, so it is never silently swallowed.
"""
from __future__ import annotations

import threading
import time
from typing import Any


class InteractionBroker:
    def __init__(self, *, history_limit: int = 80, interjection_limit: int = 80):
        self._cond = threading.Condition()
        self._question: dict[str, Any] | None = None
        self._questions_log: list[dict[str, Any]] = []
        self._interjections: list[dict[str, Any]] = []
        self._say_messages: list[dict[str, Any]] = []
        self._say_seq = 0
        self._seq = 0
        self._paused_total = 0.0
        self._history_limit = int(history_limit)
        self._interjection_limit = int(interjection_limit)
        self._min_timeout = 10.0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}{int(time.time() * 1000)}-{self._seq}"

    # ---------------------------------------------------------------- questions
    def ask(
        self,
        question: str,
        *,
        options: list[str] | None = None,
        allow_free_text: bool = True,
        timeout_sec: float = 600.0,
        kind: str = "question",
    ) -> dict[str, Any]:
        qtext = str(question or "").strip()
        if not qtext:
            return {"ok": False, "error": "empty_question"}
        qtext = qtext[:600]
        clean_opts: list[str] = []
        if isinstance(options, (list, tuple)):
            for o in options:
                s = str(o).strip()
                if s and s not in clean_opts:
                    clean_opts.append(s[:60])
                if len(clean_opts) >= 6:
                    break
        try:
            timeout = max(float(self._min_timeout), min(1800.0, float(timeout_sec or 600.0)))
        except Exception:
            timeout = 600.0
        started = time.time()
        with self._cond:
            if self._question is not None and self._question.get("status") == "pending":
                return {"ok": False, "error": "already_asking", "pendingQuestion": dict(self._question)}
            qid = self._next_id("q")
            q: dict[str, Any] = {
                "id": qid,
                "question": qtext,
                "options": clean_opts,
                "allowFreeText": bool(allow_free_text),
                "kind": str(kind or "question")[:30],
                "createdAt": started,
                "status": "pending",
                "answer": "",
                "answeredAt": None,
                "endedAt": None,
                "timeoutSec": timeout,
            }
            self._question = q
            self._cond.notify_all()
        deadline = started + timeout
        with self._cond:
            while self._question is q and q.get("status") == "pending" and time.time() < deadline:
                self._cond.wait(timeout=min(0.8, max(0.03, deadline - time.time())))
            if q.get("status") == "answered":
                self._paused_total += max(0.0, time.time() - started)
                self._archive_question(q)
                self._question = None
                self._cond.notify_all()
                return {
                    "ok": True,
                    "answered": True,
                    "questionId": qid,
                    "answer": q.get("answer", ""),
                    "timedOut": False,
                    "elapsedSec": round(time.time() - started, 2),
                }
            if self._question is q:
                self._paused_total += max(0.0, time.time() - started)
                q["status"] = "timeout"
                q["endedAt"] = time.time()
                self._archive_question(q)
                self._question = None
                self._cond.notify_all()
                return {
                    "ok": False,
                    "answered": False,
                    "questionId": qid,
                    "timedOut": True,
                    "error": "主人暂时没有回答",
                    "elapsedSec": round(time.time() - started, 2),
                }
            return {
                "ok": False,
                "answered": False,
                "questionId": qid,
                "timedOut": False,
                "error": "question_closed",
            }

    def _archive_question(self, q: dict[str, Any]) -> None:
        self._questions_log.append(dict(q))
        if len(self._questions_log) > self._history_limit:
            self._questions_log = self._questions_log[-self._history_limit:]

    def pending_question(self) -> dict[str, Any] | None:
        with self._cond:
            q = self._question
            if q is not None and q.get("status") == "pending":
                return dict(q)
            return None

    def answer(self, question_id: str, answer: str) -> dict[str, Any]:
        text = str(answer or "").strip()
        if not text:
            return {"ok": False, "error": "empty_answer"}
        text = text[:1000]
        with self._cond:
            q = self._question
            if q is None or q.get("status") != "pending":
                return {"ok": False, "error": "no_pending_question"}
            if question_id and str(question_id) != str(q.get("id")):
                return {"ok": False, "error": "question_mismatch"}
            opts = list(q.get("options") or [])
            if opts and not q.get("allowFreeText") and text not in opts:
                return {"ok": False, "error": "请点选项回答"}
            q["answer"] = text
            q["status"] = "answered"
            q["answeredAt"] = time.time()
            self._cond.notify_all()
            return {"ok": True, "questionId": q["id"], "answer": text}

    def cancel_pending_question(self, question_id: str = "") -> bool:
        with self._cond:
            q = self._question
            if q is None or q.get("status") != "pending":
                return False
            if question_id and str(question_id) != str(q.get("id")):
                return False
            q["status"] = "cancelled"
            q["endedAt"] = time.time()
            self._paused_total += max(0.0, float(q["endedAt"]) - float(q.get("createdAt") or q["endedAt"]))
            self._archive_question(q)
            self._question = None
            self._cond.notify_all()
            return True

    def paused_seconds(self) -> float:
        """Time spent waiting for the user's answers; task timeout should not count it."""
        with self._cond:
            extra = 0.0
            q = self._question
            if q is not None and q.get("status") == "pending":
                extra = max(0.0, time.time() - float(q.get("createdAt") or time.time()))
            return self._paused_total + extra

    def questions_log_len(self) -> int:
        with self._cond:
            return len(self._questions_log)

    def questions_since(self, start_index: int = 0) -> list[dict[str, Any]]:
        with self._cond:
            return [dict(q) for q in self._questions_log[max(0, int(start_index)):]]

    def all_questions(self) -> list[dict[str, Any]]:
        with self._cond:
            items = [dict(q) for q in self._questions_log]
            if self._question is not None:
                items.append(dict(self._question))
            return items

    # ------------------------------------------------------------- interjections
    def add_interjection(self, text: str) -> dict[str, Any]:
        clean = str(text or "").strip()
        if not clean:
            return {"ok": False, "error": "empty_interjection"}
        clean = clean[:1000]
        with self._cond:
            item = {
                "id": self._next_id("i"),
                "text": clean,
                "createdAt": time.time(),
                "delivered": False,
                "deliveredAt": None,
            }
            self._interjections.append(item)
            if len(self._interjections) > self._interjection_limit:
                # Keep undelivered ones even if old.
                undelivered = [x for x in self._interjections if not x.get("delivered")]
                delivered = [x for x in self._interjections if x.get("delivered")]
                keep = max(0, self._interjection_limit - len(undelivered))
                self._interjections = delivered[-keep:] + undelivered if keep else undelivered[-self._interjection_limit:]
            self._cond.notify_all()
            return {"ok": True, "interjection": dict(item)}

    def pull_interjections(self, limit: int = 5, *, mark_delivered: bool = True) -> list[dict[str, Any]]:
        max_items = max(1, min(20, int(limit or 5)))
        with self._cond:
            pending = [x for x in self._interjections if not x.get("delivered")]
            picked = pending[:max_items]
            if mark_delivered:
                now = time.time()
                for x in picked:
                    x["delivered"] = True
                    x["deliveredAt"] = now
                self._cond.notify_all()
            return [dict(x) for x in picked]

    def pending_interjection_count(self) -> int:
        with self._cond:
            return sum(1 for x in self._interjections if not x.get("delivered"))

    def interjections(self) -> list[dict[str, Any]]:
        with self._cond:
            return [dict(x) for x in self._interjections]

    def discard_pending_interjections(self) -> int:
        """用户喊停时丢弃还没送到 DSH 的插话，避免下一轮又翻出来。"""
        with self._cond:
            n = 0
            now = time.time()
            for x in self._interjections:
                if not x.get("delivered"):
                    x["delivered"] = True
                    x["deliveredAt"] = now
                    x["discarded"] = True
                    n += 1
            self._cond.notify_all()
            return n

    # ------------------------------------------------------------ live progress
    def add_say(self, text: str) -> dict[str, Any]:
        clean = str(text or "").strip()
        if not clean:
            return {"ok": False, "error": "empty_say"}
        clean = clean[:500]
        with self._cond:
            self._say_seq += 1
            msg = {
                "seq": self._say_seq,
                "id": f"s{int(time.time() * 1000)}-{self._say_seq}",
                "text": clean,
                "createdAt": time.time(),
            }
            self._say_messages.append(msg)
            if len(self._say_messages) > 60:
                self._say_messages = self._say_messages[-60:]
            self._cond.notify_all()
            return {"ok": True, "message": dict(msg), "saySeq": self._say_seq}

    def say_messages_since(self, since_seq: int = 0) -> list[dict[str, Any]]:
        with self._cond:
            return [dict(x) for x in self._say_messages if int(x.get("seq") or 0) > int(since_seq or 0)]

    def state(self, since_say: int = 0) -> dict[str, Any]:
        with self._cond:
            q = self._question
            pending_q = dict(q) if q is not None and q.get("status") == "pending" else None
            pending_i = sum(1 for x in self._interjections if not x.get("delivered"))
            delivered_i = sum(1 for x in self._interjections if x.get("delivered"))
            return {
                "pendingQuestion": pending_q,
                "interjectionsPending": pending_i,
                "interjectionsDelivered": delivered_i,
                "interjectionsTotal": len(self._interjections),
                "questionsCount": len(self._questions_log),
                "messages": [dict(x) for x in self._say_messages if int(x.get("seq") or 0) > int(since_say or 0)],
                "saySeq": self._say_seq,
            }
