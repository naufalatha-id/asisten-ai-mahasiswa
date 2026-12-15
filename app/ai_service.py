"""Gemini AI integration for intent routing, task extraction, and student assistance."""

import logging
from datetime import datetime
from typing import Literal, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import (
    ensure_wib,
    format_wib_day_time,
    format_wib_full,
    now_wib,
    settings,
)
from app.models import ChatHistory, Task

logger = logging.getLogger(__name__)

_client = genai.Client(api_key=settings.GEMINI_API_KEY)


class ExtractedItem(BaseModel):
    """Structured schedule or assignment item extracted from natural language."""

    title: str = Field(description="Nama singkat dan jelas dari jadwal atau tugas")
    category: Literal["jadwal", "tugas"] = Field(
        description="'jadwal' untuk rapat/kelas/kegiatan, 'tugas' untuk PR/proyek/makalah"
    )
    deadline_iso: str = Field(
        description="Waktu tenggat atau mulai dalam format ISO 8601 WIB (contoh: 2026-12-17T16:00:00+07:00)"
    )
    weight: Literal["ringan", "sedang", "berat"] = Field(
        default="sedang",
        description="Perkiraan bobot beban: 'ringan', 'sedang', atau 'berat'",
    )


class IntentClassification(BaseModel):
    """Structured output for routing incoming WhatsApp messages."""

    intent: Literal[
        "log_items",
        "free_time",
        "outline",
        "list_tasks",
        "complete_task",
        "general_chat",
    ] = Field(description="Kategori intent utama pesan mahasiswa")
    items: list[ExtractedItem] = Field(
        default_factory=list,
        description="Daftar jadwal/tugas jika intent adalah 'log_items'",
    )
    free_minutes: Optional[int] = Field(
        default=None,
        description="Durasi waktu luang dalam menit jika intent adalah 'free_time'",
    )
    target_task_query: Optional[str] = Field(
        default=None,
        description="Judul atau kata kunci tugas yang dimaksud untuk 'outline' atau 'complete_task'",
    )
    reply_hint: Optional[str] = Field(
        default=None,
        description="Balasan singkat ramah dalam Bahasa Indonesia jika intent adalah 'general_chat'",
    )


def _build_system_prompt(current_time: datetime) -> str:
    """Build system prompt with live WIB date and time injected."""
    wib_str = format_wib_full(current_time)
    iso_str = current_time.isoformat()
    return (
        "Kamu adalah 'Asisten AI Mahasiswa', asisten pribadi mahasiswa Indonesia di WhatsApp "
        "yang ramah, ringkas, suportif, dan praktis.\n"
        f"Waktu saat ini (WIB): {wib_str} (ISO: {iso_str}).\n"
        "Aturan penting:\n"
        "1. Gunakan Bahasa Indonesia yang natural, santai tapi sopan, dengan emoji secukupnya.\n"
        "2. Saat mengekstrak tanggal/jam relatif (seperti 'besok', 'Kamis', 'Jumat jam 23.59', "
        "'minggu depan'), hitung secara akurat berdasarkan waktu saat ini di atas dan hasilkan "
        "deadline_iso dalam zona waktu +07:00 (WIB). Jika hari yang disebut sama dengan hari ini "
        "tetapi jamnya sudah lewat, atau disebut untuk hari berikutnya di pekan ini, pilih tanggal "
        "terdekat yang masuk akal di masa depan.\n"
        "3. Klasifikasikan intent:\n"
        "   - 'log_items': user mencatat jadwal, rapat, kelas, ujian, atau tugas beserta waktunya.\n"
        "   - 'free_time': user bilang sedang kosong/free/luang (misal 'lagi free 45 menit').\n"
        "   - 'outline': user minta dibuatkan kerangka, struktur, atau outline tugas.\n"
        "   - 'list_tasks': user ingin melihat daftar tugas atau jadwal yang belum selesai.\n"
        "   - 'complete_task': user menyatakan suatu tugas sudah selesai/beres.\n"
        "   - 'general_chat': sapaan, ucapan terima kasih, atau pertanyaan umum lainnya.\n"
    )


def _parse_deadline_iso(deadline_iso: str, fallback: datetime) -> datetime:
    """Parse ISO 8601 datetime string into WIB-aware datetime."""
    try:
        parsed = datetime.fromisoformat(deadline_iso)
        return ensure_wib(parsed)
    except ValueError:
        logger.warning("Invalid deadline_iso '%s', using fallback.", deadline_iso)
        return fallback


def _get_pending_tasks(db: Session, user_phone: str) -> list[Task]:
    """Fetch all pending tasks/schedules for a user ordered by earliest deadline."""
    return (
        db.query(Task)
        .filter(Task.user_phone == user_phone, Task.status == "pending")
        .order_by(Task.deadline.asc())
        .all()
    )


def _get_recent_history(db: Session, user_phone: str, limit: int = 6) -> list[ChatHistory]:
    """Fetch the most recent chat messages for a user in chronological order."""
    rows = (
        db.query(ChatHistory)
        .filter(ChatHistory.user_phone == user_phone)
        .order_by(ChatHistory.id.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(rows))


def _format_tasks_context(tasks: list[Task]) -> str:
    """Format pending tasks into readable context lines for Gemini prompts."""
    if not tasks:
        return "Tidak ada tugas atau jadwal pending."
    lines = []
    for idx, task in enumerate(tasks, start=1):
        dt_label = format_wib_day_time(task.deadline)
        lines.append(
            f"{idx}. [{task.category.upper()}] {task.title} | Tenggat: {dt_label} | Bobot: {task.weight}"
        )
    return "\n".join(lines)


async def _classify_intent(
    message: str,
    recent_history: list[ChatHistory],
    current_time: datetime,
) -> IntentClassification:
    """Classify user intent and extract structured entities via Gemini Structured Outputs."""
    history_text = "\n".join(f"{h.role}: {h.message}" for h in recent_history)
    prompt = (
        f"Riwayat chat terakhir:\n{history_text or '(kosong)'}\n\n"
        f"Pesan terbaru mahasiswa:\n{message}"
    )
    response = await _client.aio.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=_build_system_prompt(current_time),
            response_mime_type="application/json",
            response_schema=IntentClassification,
            temperature=0.1,
        ),
    )
    if response.parsed is not None:
        return response.parsed
    return IntentClassification.model_validate_json(response.text)


async def _generate_free_time_advice(
    free_minutes: Optional[int],
    pending_tasks: list[Task],
    current_time: datetime,
) -> str:
    """Generate actionable time-blocking / Pomodoro advice based on pending tasks."""
    if not pending_tasks:
        duration_label = f"{free_minutes} menit" if free_minutes else "sekarang"
        return (
            f"✨ Wah, kamu lagi free {duration_label} dan belum ada tugas/jadwal pending nih!\n"
            "Manfaatkan buat istirahat, review materi kuliah sebentar, atau catat tugas baru kalau ada ya. 😊"
        )

    duration_text = f"{free_minutes} menit" if free_minutes else "waktu luang yang tersedia"
    tasks_context = _format_tasks_context(pending_tasks)
    prompt = (
        f"Mahasiswa sedang memiliki waktu luang: {duration_text}.\n"
        f"Daftar tugas/jadwal pending saat ini:\n{tasks_context}\n\n"
        "Berikan saran manajemen waktu taktis yang ramah, ringkas, dan langsung bisa dieksekusi "
        "(misal teknik Pomodoro, prioritas tugas terdekat/terberat, dan jeda istirahat singkat). "
        "Maksimal 120 kata."
    )
    response = await _client.aio.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=_build_system_prompt(current_time),
            temperature=0.6,
        ),
    )
    return (response.text or "").strip() or (
        "⏱️ Yuk manfaatkan waktu luangmu dengan 1 sesi fokus 25 menit untuk tugas terdekat, lalu istirahat 5 menit!"
    )


def _find_matching_task(tasks: list[Task], query: Optional[str], prefer_tugas: bool = False) -> Optional[Task]:
    """Find best matching task from list by substring query or recency."""
    if not tasks:
        return None
    if query:
        q_lower = query.lower().strip()
        for task in tasks:
            if q_lower in task.title.lower() or task.title.lower() in q_lower:
                return task
        q_words = [w for w in q_lower.split() if len(w) > 2]
        best_task = None
        best_score = 0
        for task in tasks:
            title_lower = task.title.lower()
            score = sum(1 for w in q_words if w in title_lower)
            if score > best_score:
                best_score = score
                best_task = task
        if best_task and best_score > 0:
            return best_task

    if prefer_tugas:
        tugas_only = [t for t in tasks if t.category == "tugas"]
        if tugas_only:
            return tugas_only[-1]
    return tasks[-1]


async def _generate_assignment_outline(
    user_message: str,
    target_query: Optional[str],
    recent_history: list[ChatHistory],
    pending_tasks: list[Task],
    current_time: datetime,
) -> str:
    """Generate a structured, numbered assignment outline from context or DB."""
    matched_task = _find_matching_task(pending_tasks, target_query, prefer_tugas=True)
    task_info = (
        f"Tugas terkait di database: {matched_task.title} "
        f"(Tenggat: {format_wib_day_time(matched_task.deadline)}, Bobot: {matched_task.weight})"
        if matched_task
        else "Tidak ada tugas spesifik ditemukan di database."
    )
    history_text = "\n".join(f"{h.role}: {h.message}" for h in recent_history)
    prompt = (
        f"Permintaan mahasiswa: {user_message}\n"
        f"{task_info}\n\n"
        f"6 pesan terakhir untuk konteks:\n{history_text or '(kosong)'}\n\n"
        "Buatkan kerangka/outline tugas yang jelas, terstruktur bernomor (1, 2, 3...), "
        "dan langsung siap dikerjakan mahasiswa. Gunakan Bahasa Indonesia yang rapi dan ringkas."
    )
    response = await _client.aio.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=_build_system_prompt(current_time),
            temperature=0.5,
        ),
    )
    return (response.text or "").strip() or (
        "📝 Maaf, aku belum menangkap detail tugasnya. Bisa sebutkan judul atau topik tugas yang mau dibuatkan kerangkanya?"
    )


def _handle_log_items(
    db: Session,
    user_phone: str,
    items: list[ExtractedItem],
    current_time: datetime,
) -> str:
    """Persist extracted schedule/task items and format confirmation message."""
    if not items:
        return (
            "🤔 Aku belum menangkap jadwal atau tugas yang jelas. "
            "Coba tulis contohnya: _\"Tugas Basis Data kumpul Jumat jam 23.59, bobot berat\"_"
        )

    lines = ["💡 Tercatat!"]
    for idx, item in enumerate(items, start=1):
        deadline_dt = _parse_deadline_iso(item.deadline_iso, current_time)
        task = Task(
            user_phone=user_phone,
            title=item.title.strip(),
            category=item.category,
            deadline=deadline_dt,
            weight=item.weight,
            status="pending",
            reminded_h3=False,
            reminded_h1=False,
        )
        db.add(task)

        time_label = format_wib_day_time(deadline_dt)
        if item.category == "tugas":
            lines.append(f"{idx}. {task.title} - {time_label} (Bobot: {task.weight.capitalize()})")
        else:
            lines.append(f"{idx}. {task.title} - {time_label}")

    db.commit()
    lines.append("")
    lines.append("Pengingat otomatis diatur mendekati tenggat.")
    return "\n".join(lines)


def _handle_list_tasks(pending_tasks: list[Task]) -> str:
    """Format all pending tasks and schedules for the user."""
    if not pending_tasks:
        return "🎉 Yeay! Semua tugas dan jadwalmu sudah beres, belum ada yang pending saat ini."

    lines = ["📋 *Daftar Jadwal & Tugas Pending:*"]
    for idx, task in enumerate(pending_tasks, start=1):
        icon = "🗓️" if task.category == "jadwal" else "📌"
        time_label = format_wib_day_time(task.deadline)
        if task.category == "tugas":
            lines.append(
                f"{idx}. {icon} {task.title} - {time_label} (Bobot: {task.weight.capitalize()})"
            )
        else:
            lines.append(f"{idx}. {icon} {task.title} - {time_label}")
    lines.append("\nKetik judul tugas + _\"sudah beres\"_ kalau ada yang sudah selesai ya! 💪")
    return "\n".join(lines)


def _handle_complete_task(
    db: Session,
    pending_tasks: list[Task],
    target_query: Optional[str],
) -> str:
    """Mark a matching pending task as done."""
    if not pending_tasks:
        return "✨ Saat ini tidak ada tugas pending di daftarmu."

    matched = _find_matching_task(pending_tasks, target_query)
    if not matched:
        return (
            "🤔 Aku belum yakin tugas mana yang sudah selesai. "
            "Coba ketik _\"List tugasku\"_ dulu lalu sebutkan judul tugasnya ya!"
        )

    matched.status = "done"
    db.commit()
    return f"✅ Mantap! *{matched.title}* sudah ditandai selesai. Keren banget! 🎉"


async def process_incoming_message(db: Session, user_phone: str, message: str) -> str:
    """Route an incoming student message through Gemini and execute the appropriate action."""
    current_time = now_wib()
    recent_history = _get_recent_history(db, user_phone, limit=6)

    try:
        classification = await _classify_intent(message, recent_history, current_time)
    except Exception as exc:
        logger.error("Gemini intent classification failed: %s", exc)
        return (
            "🙏 Maaf, asisten AI lagi agak sibuk sebentar. "
            "Coba kirim ulang pesanmu beberapa saat lagi ya!"
        )

    pending_tasks = _get_pending_tasks(db, user_phone)

    try:
        if classification.intent == "log_items":
            return _handle_log_items(db, user_phone, classification.items, current_time)

        if classification.intent == "free_time":
            return await _generate_free_time_advice(
                classification.free_minutes, pending_tasks, current_time
            )

        if classification.intent == "outline":
            return await _generate_assignment_outline(
                message,
                classification.target_task_query,
                recent_history,
                pending_tasks,
                current_time,
            )

        if classification.intent == "list_tasks":
            return _handle_list_tasks(pending_tasks)

        if classification.intent == "complete_task":
            return _handle_complete_task(db, pending_tasks, classification.target_task_query)

        if classification.reply_hint:
            return classification.reply_hint

        return (
            "👋 Halo! Aku Asisten AI Mahasiswa. Kamu bisa kirim jadwal/tugas untuk dicatat, "
            "tanya _\"List tugasku\"_, bilang _\"Lagi free 45 menit\"_, atau minta dibuatkan kerangka tugas!"
        )
    except Exception as exc:
        logger.error("Error handling intent '%s': %s", classification.intent, exc)
        return (
            "🙏 Maaf, terjadi kendala saat memproses permintaanmu. "
            "Silakan coba lagi sebentar lagi ya!"
        )
