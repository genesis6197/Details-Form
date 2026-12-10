# UAE Form (direct, no email)

Opens straight onto the form (no intro animation, English only). Each submission is saved as a
row in a Google Sheet. **No email is sent**, and there is no email code in this project.

## Files
- `index.html` – the form page
- `app.py` – Flask server: serves the page and handles `POST /submit`
- `requirements.txt`, `Procfile` – Render deployment

## Render setup (new Web Service from this repo)
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app` (already in `Procfile`)
- Environment variables:
  - `GOOGLE_SERVICE_ACCOUNT_JSON` – full contents of the service account key, as one line
  - `GOOGLE_SHEET_ID` – the ID from the sheet's URL
  - `GOOGLE_SHEET_WORKSHEET` – optional, defaults to `Sheet1`
  - `FORM_LABEL` – optional, defaults to `UAE`

Share the Google Sheet with the service account's `client_email` as Editor.

You do NOT need any of the old Gmail / email variables
(`GOOGLE_OAUTH_*`, `SENDER_EMAIL`, `EMAIL_CC`, `SIGNATURE_*`).
