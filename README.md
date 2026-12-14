# OCR Demo (Render — DB-Only Deployment)

This is a standalone, DB-only demo copy of the Bank Document Verification app.
It serves the exact same React frontend (including `/dashboard` for editing and publishing records) and PostgreSQL-backed APIs, with all local OCR/LLM inference removed.

- Uploading a document that matches a saved record in PostgreSQL renders it identically to the full app.
- `/dashboard` lets admins view, edit, and publish saved records.
- Unmatched uploads return a clean demo-mode message instead of running an OCR model.

## Deploy on Render

1. Push this `ocr-render-demo` folder to a new GitHub repository.
2. In the [Render Dashboard](https://dashboard.render.com/), click **New +** -> **Blueprint** and select that repository.
3. Render will read `render.yaml` and automatically create:
   - `ocr-demo` (Docker Web Service building `frontend` + running FastAPI)
   - `ocr-demo-db` (PostgreSQL database)
4. Wait for the first deploy to finish (migrations + default admin bootstrap run automatically on startup).

## Import Your Existing Local Database Data

Once `ocr-demo-db` is created on Render, copy its **External Database URL** from the Render dashboard, then run from your machine:

```powershell
# 1. Export your local database
pg_dump "<YOUR_LOCAL_DATABASE_URL>" --no-owner --no-acl -f demo_dump.sql

# 2. Import into Render's PostgreSQL
psql "<RENDER_EXTERNAL_DATABASE_URL>" -f demo_dump.sql
```

> Note: Your `uploads/approved/` files were copied into this folder so `/dashboard` file downloads/previews work out of the box on Render.
