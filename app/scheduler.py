"""Proactive background reminder scheduler using APScheduler."""

import logging
from datetime import timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import ensure_wib, format_wib_day_time, get_timezone, now_wib
from app.database import SessionLocal
from app.models import Task
from app.waha_client import send_whatsapp_message

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(timezone=get_timezone())


async def check_upcoming_deadlines() -> None:
    """Check pending tasks every minute and send H-3 / H-1 WhatsApp reminders."""
    db = SessionLocal()
    try:
        current_time = now_wib()
        pending_tasks = db.query(Task).filter(Task.status == "pending").all()

        for task in pending_tasks:
            deadline_wib = ensure_wib(task.deadline)
            remaining = deadline_wib - current_time

            if remaining <= timedelta(hours=1) and not task.reminded_h1:
                time_label = format_wib_day_time(deadline_wib)
                message = (
                    f"🚨 *PENGINGAT MENDESAK (<= 1 Jam)!*\n"
                    f"*{task.title}* ({task.category}) tenggatnya pukul *{time_label}*!\n"
                    f"Yuk segera selesaikan atau bersiap sekarang! 💪"
                )
                sent = await send_whatsapp_message(task.user_phone, message, simulate_typing=False)
                if sent:
                    task.reminded_h1 = True
                    task.reminded_h3 = True
                    logger.info("Sent H-1 reminder for task id=%s to %s", task.id, task.user_phone)

            elif remaining <= timedelta(hours=3) and not task.reminded_h3:
                time_label = format_wib_day_time(deadline_wib)
                message = (
                    f"⏰ *Pengingat Tenggat (<= 3 Jam)*\n"
                    f"Jangan lupa, *{task.title}* ({task.category}) jatuh tempo pada *{time_label}*.\n"
                    f"Semangat menyelesaikannya ya! ✨"
                )
                sent = await send_whatsapp_message(task.user_phone, message, simulate_typing=False)
                if sent:
                    task.reminded_h3 = True
                    logger.info("Sent H-3 reminder for task id=%s to %s", task.id, task.user_phone)

        db.commit()
    except Exception as exc:
        logger.error("Error during scheduled deadline check: %s", exc)
        db.rollback()
    finally:
        db.close()


def start_scheduler() -> None:
    """Register the 1-minute deadline check job and start APScheduler."""
    if not scheduler.running:
        scheduler.add_job(
            check_upcoming_deadlines,
            trigger=IntervalTrigger(minutes=1),
            id="check_upcoming_deadlines",
            replace_existing=True,
            max_instances=1,
        )
        scheduler.start()
        logger.info("APScheduler started (1-minute deadline check active).")


def shutdown_scheduler() -> None:
    """Gracefully shut down APScheduler."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("APScheduler stopped.")
