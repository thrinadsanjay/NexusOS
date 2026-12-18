"""Nexus AI: Ollama status, models and the native streaming chat. Loads nothing large by itself."""

from __future__ import annotations

import threading
from pathlib import Path

from nexus_center.base import ModuleController
from nexus_core import chat, notifications, ollama, services
from nexus_core.store import default_store
from PySide6.QtCore import Slot
from PySide6.QtGui import QGuiApplication

# System prompts offered by the persona menu of the message box ("Custom" is anything else).
PERSONAS = [
    {
        "name": "Linux assistant",
        "prompt": "You are Nexus AI, a concise assistant for a NexusOS (Ubuntu-based, KDE Plasma) desktop. "
        "Prefer shell and Python examples that run on Ubuntu, and say when a command needs sudo.",
    },
    {
        "name": "Coder",
        "prompt": "You are an expert programmer. Answer with working code first, then a short explanation. "
        "Use fenced code blocks with the language name.",
    },
    {"name": "Plain", "prompt": ""},
]
TEMPERATURES = [("Precise", 0.2), ("Balanced", 0.7), ("Creative", 1.1)]
MAX_ATTACHMENT_BYTES = 256 * 1024
MAX_ATTACHMENTS = 4


def read_attachment(path: str) -> dict:
    """A small UTF-8 text file to include in the next message (code, logs, configs)."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise ValueError(f"{p.name}: not a file")
    size = p.stat().st_size
    if size > MAX_ATTACHMENT_BYTES:
        raise ValueError(f"{p.name} is {size // 1024} KiB; attachments are limited to 256 KiB")
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{p.name} is not a text file") from exc
    return {"name": p.name, "size": size, "text": text, "lang": p.suffix.lstrip(".").lower()}


def compose_message(text: str, attachments: list[dict]) -> str:
    """The user's text followed by each attached file as a fenced block the model can read."""
    parts = [text.strip()]
    for a in attachments:
        parts.append(f"Attached file `{a['name']}`:\n\n```{a.get('lang', '')}\n{a['text'].rstrip()}\n```")
    return "\n\n".join(p for p in parts if p)


def stopped_reply(reply: str) -> str:
    """A reply cut short by Stop: close a code block left open, then mark it as stopped."""
    if reply.count("```") % 2:
        reply = reply.rstrip("`") + "\n```"
    return reply + "\n\n*(stopped)*"


class Controller(ModuleController):
    def __init__(self, tasks, app=None) -> None:
        super().__init__(tasks, app)
        self._stop = threading.Event()
        store = default_store()
        self.set(
            status=None,
            models=[],
            running=[],
            gpu=None,
            pull=None,
            conversations=[],
            conversation=None,
            messages=[],
            streaming=False,
            draft="",
            info={},
            stats={},
            attachments=[],
            installDoc=ollama.INSTALL_DOC,
            personas=PERSONAS,
            temperatures=[{"name": n, "value": v} for n, v in TEMPERATURES],
            defaultModel=store.get_setting("ai.model", ""),
            systemPrompt=store.get_setting("ai.system_prompt", PERSONAS[0]["prompt"]),
            options=store.get_setting("ai.options", {}),
        )

    @Slot()
    def refresh(self) -> None:
        def load() -> dict:
            st = ollama.ollama_status()
            out = {
                "status": st,
                "conversations": chat.conversations(),
                "gpu": ollama.gpu_inference_support(),
                "serviceState": services.is_active("ollama.service"),
            }
            if st.reachable:
                out["models"] = ollama.list_models()
                out["running"] = [{**r.model_dump(), "mode": r.mode} for r in ollama.running()]
            return out

        self.run(load, lambda d: self.set(**d))

    @Slot(str)
    def service(self, action: str) -> None:
        self.run(
            lambda: services.control("ollama.service", action),
            lambda _: self.refresh(),
            record=(f"ai.service.{action}", "ollama.service"),
        )

    @Slot(str)
    def showModel(self, name: str) -> None:
        if not name or name in (self._data.get("info") or {}):
            return
        self.run(lambda: ollama.show(name), lambda info: self.set(info={**self._data.get("info", {}), name: info}))

    @Slot(str)
    def pull(self, name: str) -> None:
        self._stop.clear()

        def work(emit, cancel):
            for event in ollama.pull(name, cancel=self._stop):
                emit(event)

        def progress(e: dict) -> None:
            total, done = e.get("total") or 0, e.get("completed") or 0
            self.set(pull={"name": name, "status": e.get("status", ""), "fraction": done / total if total else 0})

        def done(_):
            self.set(pull=None)
            notifications.notify(f"Model {name} downloaded", severity="success", category="ai", source="nexus-ai")
            self.refresh()

        self.set(pull={"name": name, "status": "starting", "fraction": 0})
        self.run(
            work,
            done,
            progress=progress,
            record=("ai.pull", name),
            notify_category="ai",
            label=f"pull {name}",
            on_error=lambda m, h: self.set(pull=None),
        )

    @Slot()
    def cancelPull(self) -> None:
        self._stop.set()

    @Slot(str)
    def deleteModel(self, name: str) -> None:
        self.run(lambda: ollama.delete(name), lambda _: self.refresh(), record=("ai.delete", name))

    # ------------------------------------------------------------ conversations
    def _conversation(self) -> dict | None:
        return self._data.get("conversation")

    def _reload(self, cid: int | None = None) -> None:
        convs = chat.conversations()
        cid = cid if cid is not None else (self._conversation() or {}).get("id")
        conv = next((c for c in convs if c.id == cid), None)
        self.set(conversations=convs, conversation=conv, messages=chat.messages(cid) if conv else [])

    @Slot(str)
    def setDefaultModel(self, model: str) -> None:
        """The model for new chats, or the current chat's model when one is open."""
        default_store().set_setting("ai.model", model)
        self.set(defaultModel=model)
        conv = self._conversation()
        if conv and conv["model"] != model and not self._data.get("streaming"):
            chat.set_model(conv["id"], model)
            self._reload()
        self.showModel(model)

    @Slot()
    def newChat(self) -> None:
        """Back to the empty state; the conversation is created with the first message."""
        self._stop.set()
        self.set(conversation=None, messages=[], draft="", stats={}, attachments=[])

    @Slot(str)
    def newConversation(self, model: str) -> None:
        cid = chat.create(model, self._data.get("systemPrompt", ""))
        self._reload(cid)

    @Slot(int)
    def openConversation(self, cid: int) -> None:
        if self._data.get("streaming"):
            return
        self._reload(cid)
        conv = self._conversation()
        self.set(draft="", stats={})
        if conv:
            self.showModel(conv["model"])

    @Slot(int, str)
    def renameConversation(self, cid: int, title: str) -> None:
        chat.rename(cid, title)
        self._reload()

    @Slot(int)
    def deleteConversation(self, cid: int) -> None:
        chat.delete(cid)
        if (self._conversation() or {}).get("id") == cid:
            self.set(conversation=None, messages=[])
        self._reload()

    @Slot()
    def clearConversation(self) -> None:
        conv = self._conversation()
        if conv:
            chat.clear(conv["id"])
            self.set(messages=[], stats={})

    @Slot(str)
    def exportConversation(self, url_or_path: str) -> None:
        conv = self._conversation()
        if not conv:
            return
        path = Path(url_or_path.removeprefix("file://"))
        path.write_text(chat.to_markdown(conv["id"]), encoding="utf-8")
        self.toast.emit("success", f"Saved {path.name}")

    # ------------------------------------------------------------ message box settings
    @Slot(str)
    def setSystemPrompt(self, prompt: str) -> None:
        """Persona / system prompt: the default for new chats and, if one is open, this chat's."""
        prompt = prompt[:4000]
        default_store().set_setting("ai.system_prompt", prompt)
        self.set(systemPrompt=prompt)
        conv = self._conversation()
        if conv:
            chat.set_system_prompt(conv["id"], prompt)
            self._reload()

    @Slot(float, int)
    def setOptions(self, temperature: float, num_ctx: int) -> None:
        opts = {"temperature": round(temperature, 2), "num_ctx": num_ctx or None}
        default_store().set_setting("ai.options", opts)
        self.set(options=opts)

    @Slot(str)
    def attach(self, url_or_path: str) -> None:
        current = list(self._data.get("attachments") or [])
        if len(current) >= MAX_ATTACHMENTS:
            self.toast.emit("error", f"At most {MAX_ATTACHMENTS} files per message")
            return
        try:
            current.append(read_attachment(url_or_path.removeprefix("file://")))
        except (OSError, ValueError) as exc:
            self.toast.emit("error", str(exc))
            return
        self.set(attachments=current)

    @Slot(int)
    def detach(self, index: int) -> None:
        current = list(self._data.get("attachments") or [])
        if 0 <= index < len(current):
            current.pop(index)
            self.set(attachments=current)

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.toast.emit("success", "Copied to the clipboard")

    @Slot(str, str)
    def saveText(self, url_or_path: str, text: str) -> None:
        path = Path(url_or_path.removeprefix("file://"))
        try:
            path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        except OSError as exc:
            self.toast.emit("error", str(exc))
            return
        self.toast.emit("success", f"Saved {path}")

    # ------------------------------------------------------------ chat
    @Slot(str, str)
    def sendNew(self, model: str, text: str) -> None:
        """First message from the empty state: create the conversation, then send."""
        if not model or not (text.strip() or self._data.get("attachments")):
            return
        self.newConversation(model)
        self.send(text)

    @Slot(str)
    def send(self, text: str) -> None:
        conv = self._conversation()
        attachments = self._data.get("attachments") or []
        content = compose_message(text, attachments)
        if not conv or not content or self._data.get("streaming"):
            return
        chat.add_message(conv["id"], "user", content)
        self.set(attachments=[])
        self._generate(conv["id"], conv["model"])

    @Slot()
    def regenerate(self) -> None:
        conv = self._conversation()
        if not conv or self._data.get("streaming"):
            return
        if chat.drop_last_reply(conv["id"]) is not None:
            self._generate(conv["id"], conv["model"])

    def _generate(self, cid: int, model: str) -> None:
        self._stop.clear()
        self.set(messages=chat.messages(cid), streaming=True, draft="", stats={})
        parts: list[str] = []
        stats: dict = {}
        opts = ollama.ChatOptions(**{k: v for k, v in (self._data.get("options") or {}).items() if v is not None})

        def work(emit, cancel):
            for chunk in ollama.chat_stream(model, chat.context(cid), opts, cancel=self._stop, stats=stats):
                emit(chunk)

        def progress(chunk: str) -> None:
            parts.append(chunk)
            self.set(draft="".join(parts))

        def finish(_=None) -> None:
            reply = "".join(parts)
            if reply:
                chat.add_message(cid, "assistant", stopped_reply(reply) if self._stop.is_set() else reply)
            self.set(streaming=False, draft="", stats={**stats, "model": model})
            self._reload(cid if (self._conversation() or {}).get("id") == cid else None)

        self.run(work, finish, progress=progress, on_error=lambda m, h: finish())

    @Slot()
    def stop(self) -> None:
        self._stop.set()
