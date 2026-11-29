# ApplyPilot AI

Personal internship outreach & application management platform built with FastAPI, PyMongo Async (MongoDB Atlas), React, Vite, TypeScript, and Tailwind CSS.

## Local Development (Windows PowerShell)
```powershell
# 1. Backend
cd C:\Applypilot\backend
copy .env.example .env
# Edit .env with MONGODB_URI, JWT_SECRET, and integration keys
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000

# 2. Frontend
cd C:\Applypilot\frontend
copy .env.example .env.local
npm run dev
```

## Production Deployment Architecture

- **Database**: MongoDB Atlas (`applypilot` database; indexes auto-created on startup)
- **Backend**: Render or Railway (`backend/` root, `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/api/v1/health`)
- **Frontend**: Vercel (`frontend/` root, `npm run build`, output `dist/`, SPA routing via `frontend/vercel.json`)

### Deployment Steps
1. **MongoDB Atlas**: Create an M0 cluster, database user, and allow backend outbound IPs.
2. **Backend (Render / Railway)**:
   - Deploy `backend/` using [render.yaml](render.yaml) or [backend/Procfile](backend/Procfile).
   - Set `APP_ENV=production`, `DEBUG=false`, `JWT_SECRET`, `MONGODB_URI`, `CORS_ORIGINS`, `FRONTEND_APP_URL`, Google OAuth keys, WhatsApp keys, and optional `AI_PROVIDER` / `AI_API_KEY`.
   - Note your live HTTPS backend URL (e.g. `https://applypilot-api.onrender.com`).
3. **Frontend (Vercel)**:
   - Import `frontend/` in Vercel, set `VITE_API_BASE_URL=https://<your-backend-domain>/api/v1`, and deploy.
   - Update `CORS_ORIGINS` and `FRONTEND_APP_URL` on the backend to your live `https://<your-app>.vercel.app` URL.
4. **Google Cloud Console**:
   - Add `https://<your-backend-domain>/api/v1/integrations/gmail/callback` to Authorized Redirect URIs.
5. **Meta Developer Dashboard**:
   - Set Callback URL to `https://<your-backend-domain>/api/v1/integrations/whatsapp/webhook` and Verify Token to `WHATSAPP_VERIFY_TOKEN`, then subscribe to `messages`.

See [docs/SETUP.md](docs/SETUP.md) for detailed configuration.
