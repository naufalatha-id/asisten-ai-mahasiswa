# Asisten AI Mahasiswa 🎓🤖

Asisten AI Mahasiswa is a production-ready, AI-powered WhatsApp chatbot built for university students. It automatically logs schedules and assignments from natural Indonesian messages, sends proactive deadline reminders, suggests context-aware time-blocking/Pomodoro plans during free time, and generates structured assignment outlines.

## Tech Stack

- **Backend:** Python 3.12, FastAPI, Uvicorn
- **WhatsApp Gateway:** WAHA (`devlikeapro/waha:latest`) via Docker Compose
- **AI Engine:** Google GenAI SDK (`google-genai`) with `gemini-3.5-flash-lite` and Pydantic Structured Outputs
- **Database:** Supabase (PostgreSQL) via SQLAlchemy (`psycopg`)
- **Scheduler:** `APScheduler` (`AsyncIOScheduler`) checking deadlines every 1 minute
- **Timezone:** `Asia/Jakarta` (WIB)

## Project Structure

```text
asisten-ai-mahasiswa/
├── app/
│   ├── __init__.py
│   ├── ai_service.py      # Gemini intent router, task extraction, outline & advice generation
│   ├── config.py          # Pydantic Settings & WIB timezone helpers
│   ├── database.py        # SQLAlchemy engine & session management
│   ├── main.py            # FastAPI app, lifespan handler, /health & /webhook endpoints
│   ├── models.py          # Task & ChatHistory ORM models
│   ├── scheduler.py       # APScheduler 1-minute proactive H-3 & H-1 reminder job
│   └── waha_client.py     # Async WAHA client (/api/sendText, /api/startTyping)
├── .env.example           # Example environment template
├── .gitignore
├── docker-compose.yml     # WAHA + bot-backend services with auto webhook & API key config
├── Dockerfile
├── requirements.txt
└── README.md
```

## Quick Start with Docker

### 1. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your credentials:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
WAHA_API_URL=http://waha:3000
WAHA_API_KEY=your_custom_waha_api_key
WAHA_SESSION=default
DATABASE_URL=postgresql+psycopg://postgres.xxxx:password@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres
TIMEZONE=Asia/Jakarta
```

> **Note:** If your Supabase password contains special characters like `@`, encode it as `%40` inside `DATABASE_URL`. Both containers communicate over the internal Docker network (`http://waha:3000` and `http://bot-backend:8000`) while persisting WhatsApp session data in a Docker volume and tasks in Supabase.

### 2. Start Services

```bash
docker compose up -d --build
```

Verify both containers are running and healthy:

```bash
docker compose ps
curl http://localhost:8000/health
```

### 3. Scan the WhatsApp QR Code

1. Open the WAHA Dashboard in your browser at **http://localhost:3000/dashboard**.
2. Enter the `WAHA_API_KEY` you configured in `.env` when prompted for authentication.
3. Ensure the `default` session is started (it starts automatically via `WHATSAPP_START_SESSION=default`).
4. On your phone, open **WhatsApp → Linked Devices → Link a Device** and scan the QR code.
5. WAHA is pre-configured via `WHATSAPP_HOOK_URL=http://bot-backend:8000/webhook` to forward all incoming private messages directly to FastAPI.

## Testing Features via WhatsApp

Send these messages from another WhatsApp number (private chat, not a group) to your connected bot number:

### A. Automatic Schedule & Task Logging
Send:
> `Rapat UKM Kamis jam 16.00. Tugas Bisnis Digital kumpul Jumat jam 23.59, bobot sedang`

Expected reply:
> 💡 Tercatat!
> 1. Rapat UKM - Kamis 16.00 WIB
> 2. Tugas Bisnis Digital - Jumat 23.59 WIB (Bobot: Sedang)
>
> Pengingat otomatis diatur mendekati tenggat.

### B. Proactive Deadline Reminders
The background scheduler checks `pending` items every 1 minute:
- **<= 3 hours remaining:** Sends a friendly reminder and marks `reminded_h3 = True`.
- **<= 1 hour remaining:** Sends an urgent reminder and marks `reminded_h1 = True`.

### C. Free-Time Management Advice
Send:
> `Lagi free 45 menit`

The bot reads your `pending` tasks from Supabase and suggests a concrete Pomodoro / time-blocking plan in Indonesian.

### D. Contextual Assignment Outlining
Send:
> `Tolong bikinin kerangkanya juga`

or:
> `Buatkan kerangka Tugas Bisnis Digital`

The bot uses your last 6 chat messages and stored tasks to generate a numbered assignment outline.

### E. Task List & Completion
- Check pending items: `List tugasku`
- Mark an item complete: `Tugas Bisnis Digital sudah beres`

## Useful Docker Commands

```bash
# View backend logs
docker compose logs -f bot-backend

# View WAHA logs
docker compose logs -f waha

# Pause services without deleting WhatsApp session (daily stop)
docker compose stop

# Resume paused services
docker compose start

# Stop and remove containers (keeps Docker volumes intact)
docker compose down
```
