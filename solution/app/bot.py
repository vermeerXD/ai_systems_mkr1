from __future__ import annotations

import asyncio
import html
import logging

from telegram import (InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions,
                      Message, Update)
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

from app.stats import StatsReport
from core.config import Settings
from core.models import Verdict
from pipeline.factchecker import FactChecker
from presentation.formatter import ResultFormatter, TelegramHtmlFormatter
from storage.storage import FeedbackRepository, RunRepository

log = logging.getLogger(__name__)


class FactCheckBot:
    MIN_TEXT_LEN = 40

    def __init__(self, token: str, checker: FactChecker, feedback: FeedbackRepository,
                 formatter: ResultFormatter, stats: StatsReport, allowed_users: frozenset[int]):
        self._token = token
        self._checker = checker
        self._feedback = feedback
        self._formatter = formatter
        self._stats = stats
        self._allowed = allowed_users

    def run(self) -> None:
        app = Application.builder().token(self._token).build()
        app.add_handler(CommandHandler("start", self._on_start))
        app.add_handler(CommandHandler("stats", self._on_stats))
        app.add_handler(CallbackQueryHandler(self._on_feedback, pattern=r"^fb\|"))
        app.add_handler(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, self._on_post))
        log.info("Бот запущено")
        app.run_polling()

    def _is_allowed(self, update: Update) -> bool:
        user = update.effective_user
        return not self._allowed or (user is not None and user.id in self._allowed)

    @staticmethod
    def _links(msg: Message) -> list[str]:
        links = []
        entities = {**msg.parse_entities(), **msg.parse_caption_entities()}
        for ent, txt in entities.items():
            if ent.type == "url":
                links.append(txt)
            elif ent.type == "text_link" and ent.url:
                links.append(ent.url)
        return list(dict.fromkeys(links))

    @staticmethod
    def _channel(msg: Message) -> str | None:
        origin = getattr(msg, "forward_origin", None)
        chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
        return getattr(chat, "title", None)

    @staticmethod
    def _keyboard(run_id: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup([[
            InlineKeyboardButton("Правильно", callback_data=f"fb|{run_id}|{Verdict.OK.value}"),
            InlineKeyboardButton("Частково", callback_data=f"fb|{run_id}|{Verdict.PARTIAL.value}"),
            InlineKeyboardButton("Не те", callback_data=f"fb|{run_id}|{Verdict.BAD.value}"),
        ]])

    async def _on_start(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(
            "Перешли мені пост з новиною — я знайду першоджерело.\n/stats — статистика")

    async def _on_stats(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_allowed(update):
            return
        await update.effective_message.reply_text(
            f"<pre>{html.escape(self._stats.render())}</pre>", parse_mode="HTML")

    async def _on_post(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_allowed(update):
            return
        msg = update.effective_message
        text = msg.text or msg.caption or ""
        if len(text) < self.MIN_TEXT_LEN:
            await msg.reply_text("Замало тексту. Перешли пост з новиною.")
            return

        status = await msg.reply_text("Шукаю першоджерело… (~30–60 с)")
        try:
            result = await asyncio.to_thread(
                self._checker.check, text, self._links(msg), self._channel(msg))
        except Exception as e:
            log.exception("Помилка перевірки")
            await status.edit_text(f"Помилка: {html.escape(str(e))[:500]}")
            return

        await status.edit_text(
            self._formatter.format(result),
            parse_mode="HTML",
            reply_markup=self._keyboard(result.run_id),
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )

    async def _on_feedback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        try:
            _, run_id, raw = query.data.split("|")
        except ValueError:
            await query.answer()
            return
        verdict = Verdict.parse(raw)
        if verdict:
            user = update.effective_user
            self._feedback.add(run_id, verdict, user.id if user else None)
        await query.answer("Записано, дякую!")
        await query.edit_message_reply_markup(None)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in ("httpx", "httpx2", "primp", "google_genai", "urllib3.connectionpool"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    s = Settings.from_env()
    if not s.tg_token:
        raise SystemExit("TG_TOKEN не задано")

    runs = RunRepository(s.evidence_dir)
    feedback = FeedbackRepository(s.evidence_dir)
    FactCheckBot(
        token=s.tg_token,
        checker=FactChecker.from_settings(s),
        feedback=feedback,
        formatter=TelegramHtmlFormatter(),
        stats=StatsReport(runs, feedback),
        allowed_users=s.allowed_users,
    ).run()


if __name__ == "__main__":
    main()