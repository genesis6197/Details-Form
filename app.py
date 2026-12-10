"""
Contact Form -> Google Sheet
─────────────────────────────────────────────────────────────────────────────
Receives submissions from the Assiduus Global contact form (name, email,
phone, company, message) and saves each one as a row in a Google Sheet.

NO EMAIL IS SENT. This project has no email code, no Gmail credentials and
no email templates. A submission is validated, saved, and the visitor sees
the on-page success message.

Submissions are saved to Google Sheets rather than a local file because
Render's free tier has no persistent disk — anything written to disk is
wiped on every restart/redeploy. See the "Google Sheets setup" comment
further down for the one-time setup steps.

Run:
    python app.py
    -> server listens on http://localhost:5000
─────────────────────────────────────────────────────────────────────────────
"""

import os
import re
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import gspread
from google.oauth2.service_account import Credentials
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

# ── Config ─────────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).resolve().parent

# Allow the form (served from a different origin, e.g. a file:// preview
# or a different domain) to call this API. Lock this down to your real
# domain before going to production.
ALLOWED_ORIGIN = "*"

LOG_FILE_PATH = "form.log"

# Every submission gets appended as a new row in this Google Sheet instead
# of a local file — Render's free tier has no persistent disk, so anything
# written to disk disappears on every restart/redeploy. A Google Sheet
# lives outside Render entirely, so it survives that just fine and your
# team can view submissions live without downloading anything.
#
# Setup (one-time):
# 1. Go to https://console.cloud.google.com, create/select a project.
# 2. Enable the "Google Sheets API" and "Google Drive API" for it
#    (APIs & Services > Library > search each > Enable).
# 3. APIs & Services > Credentials > Create Credentials > Service Account.
#    Give it any name, no roles needed. Create it.
# 4. Open the new service account > Keys > Add Key > Create new key > JSON.
#    This downloads a .json file — keep it secret, never commit it.
# 5. Create a Google Sheet (or use an existing one). Add a header row:
#    timestamp_utc | name | email | phone | company | message | form
#    The last column tags every row with which regional form it came from,
#    for internal reference. See FORM_LABEL below.
# 6. Share that Sheet with the service account's email address (looks like
#    xxxxx@xxxxx.iam.gserviceaccount.com — find it inside the JSON file's
#    "client_email" field). Give it "Editor" access.
# 7. Set these environment variables on Render (Settings > Environment):
#      GOOGLE_SERVICE_ACCOUNT_JSON = <paste the ENTIRE contents of the
#                                     downloaded .json file as one line>
#      GOOGLE_SHEET_ID             = <the long ID from the sheet's URL,
#                                     e.g. docs.google.com/spreadsheets/d/
#                                     THIS_PART/edit>
GOOGLE_SERVICE_ACCOUNT_JSON = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
GOOGLE_SHEET_ID = os.environ.get("GOOGLE_SHEET_ID")
GOOGLE_SHEET_WORKSHEET = os.environ.get("GOOGLE_SHEET_WORKSHEET", "Sheet1")
CSV_FIELDS = ["timestamp_utc", "name", "email", "phone", "company", "message", "form"]

# Written into the "form" column of every saved row, so submissions from each
# regional deployment stay tellable apart in one sheet. Override per deployment
# with the FORM_LABEL environment variable.
FORM_LABEL = os.environ.get("FORM_LABEL", "Details Form")

# ── Logging ────────────────────────────────────────────────────────────────

logger = logging.getLogger("form")
logger.setLevel(logging.DEBUG)
fmt = logging.Formatter("%(asctime)s [%(levelname)-8s] %(message)s", "%Y-%m-%d %H:%M:%S")

ch = logging.StreamHandler(sys.stdout)
ch.setFormatter(fmt)
logger.addHandler(ch)

if LOG_FILE_PATH:
    fh = logging.FileHandler(LOG_FILE_PATH, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

# ── Helpers ────────────────────────────────────────────────────────────────

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_gspread_client = None
_worksheet = None


def get_worksheet():
    """Lazily connects to Google Sheets on first use and caches the
    worksheet handle for subsequent calls (avoids re-authenticating on
    every single form submission)."""
    global _gspread_client, _worksheet
    if _worksheet is not None:
        return _worksheet

    if not GOOGLE_SERVICE_ACCOUNT_JSON:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON environment variable is not set.")
    if not GOOGLE_SHEET_ID:
        raise RuntimeError("GOOGLE_SHEET_ID environment variable is not set.")

    creds_info = json.loads(GOOGLE_SERVICE_ACCOUNT_JSON)
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    credentials = Credentials.from_service_account_info(creds_info, scopes=scopes)
    _gspread_client = gspread.authorize(credentials)

    spreadsheet = _gspread_client.open_by_key(GOOGLE_SHEET_ID)
    try:
        _worksheet = spreadsheet.worksheet(GOOGLE_SHEET_WORKSHEET)
    except gspread.exceptions.WorksheetNotFound:
        _worksheet = spreadsheet.sheet1

    # Add the header row if the sheet is currently empty.
    if not _worksheet.get_all_values():
        _worksheet.append_row(CSV_FIELDS)

    return _worksheet


def save_submission(full_name: str, email: str, phone: str, company: str = "", message: str = ""):
    """Appends one row per submission to the configured Google Sheet."""
    row = [
        datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        full_name,
        email,
        phone or "",
        company or "",
        message or "",
        FORM_LABEL,
    ]
    worksheet = get_worksheet()
    worksheet.append_row(row, value_input_option="USER_ENTERED")
    logger.info("Submission saved to Google Sheet")


# ── Flask app ────────────────────────────────────────────────────────────────

# static_folder=None: only the form page itself is served (below),
# so app.py, the log file and everything else in the repo stay private.
app = Flask(__name__, static_folder=None)
CORS(app, resources={r"/submit": {"origins": ALLOWED_ORIGIN}})


@app.route("/", methods=["GET"])
def contact_form():
    """Serves the form itself, so the same Render service hosts both the
    page and the API."""
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/submit", methods=["POST"])
def submit():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    phone = (data.get("phone") or "").strip()
    company = (data.get("company") or "").strip()[:200]
    message = (data.get("message") or "").strip()[:2000]

    if not full_name:
        return jsonify(ok=False, error="Name is required."), 400
    if not phone:
        return jsonify(ok=False, error="A phone number is required."), 400
    if email and not EMAIL_RE.match(email):
        return jsonify(ok=False, error="Please enter a valid email address."), 400

    logger.info("Submission received: %s <%s> phone=%s", full_name, email, phone or "—")

    # Save to the Google Sheet. No email is sent.
    try:
        save_submission(full_name, email, phone, company, message)
    except Exception as exc:
        logger.error("Failed to save submission for %s: %s", email, exc)
        return jsonify(ok=False, error="Could not save your details. Please try again."), 500

    return jsonify(ok=True)


@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    # Render sets the PORT env var and expects the app to bind to it.
    # Locally this just falls back to 5000.
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
