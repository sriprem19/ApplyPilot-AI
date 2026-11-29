# ApplyPilot AI — Setup & Operations Guide (Phase 1)

## 1. Prerequisites
- **Python**: 3.11+ (verified on 3.14.0)
- **Node.js**: 20+ (verified on v26.13.0) and `npm`
- **MongoDB**: MongoDB Atlas cluster (recommended) or local MongoDB / Docker (`docker-compose.yml`)

## 2. MongoDB Atlas Configuration
1. Create a free M0 cluster in [MongoDB Atlas](https://www.mongodb.com/atlas).
2. Create a database user (e.g., `applypilot_user`) with read/write permissions on the `applypilot` database.
3. Under **Network Access**, allow your current IP address (or `0.0.0.0/0` temporarily during initial setup; restrict to Render/Railway outbound IPs in production).
4. Copy the connection string (`mongodb+srv://...`) and set `MONGODB_URI` in `backend/.env`.
5. Indexes across all collections (`users`, `companies`, `contacts`, `resumes`, `campaigns`, `email_templates`, `email_logs`, `email_threads`, `applications`, `notifications`, `settings`, `audit_logs`) are created automatically on backend startup.

## 3. Backend Setup (Windows PowerShell)
```powershell
cd C:\Applypilot\backend
copy .env.example .env
# Edit .env and set JWT_SECRET and MONGODB_URI
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```
Health check: `http://127.0.0.1:8000/api/v1/health`

## 4. Frontend Setup (Windows PowerShell)
```powershell
cd C:\Applypilot\frontend
copy .env.example .env.local
npm install
npm run dev
```
Open `http://localhost:5173`. On first visit, you will be prompted to create your single-user administrator account (unless `ADMIN_EMAIL` and `ADMIN_PASSWORD` were set in `backend/.env`).

## 5. Environment Variables Reference (`backend/.env`)
| Variable | Required | Description |
| --- | --- | --- |
| `APP_ENV` | Yes | `development`, `staging`, `production`, or `test` |
| `JWT_SECRET` | Yes | Random secret >= 32 chars (`python -c "import secrets; print(secrets.token_urlsafe(64))"`) |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | No | Token lifetime in minutes (default `720`) |
| `AUTH_RATE_LIMIT_MAX_ATTEMPTS` | No | Failed logins allowed per window (default `5`) |
| `AUTH_RATE_LIMIT_WINDOW_SECONDS` | No | Rate-limit window in seconds (default `300`) |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | No | Optional auto-bootstrap credentials on first startup |
| `CORS_ORIGINS` | Yes | Comma-separated allowed frontend origins |
| `MONGODB_URI` | Yes | MongoDB Atlas or local MongoDB connection URI |
| `MONGODB_DB_NAME` | Yes | Database name (default `applypilot`) |
| `AI_PROVIDER` | No | `none` (default), `groq`, `gemini`, `openai_compatible` (Phase 8) |

## 6. Running with Docker (Optional)
```powershell
cd C:\Applypilot
copy backend\.env.example backend\.env
# Set MONGODB_URI=mongodb://mongodb:27017 for local container MongoDB, and set JWT_SECRET
docker compose up --build
```

## 7. Running Tests
```powershell
# Backend tests
cd C:\Applypilot\backend
.\.venv\Scripts\pytest.exe -v

# Frontend type-check & production build
cd C:\Applypilot\frontend
npm run build
```
