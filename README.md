# Fergusson Junior College — Campus Certificate Portal

A Flask web portal for students to request college certificates, staff to review applications and issue PDFs, and the public to verify certificates by ID.

## Tech stack

- Python and Flask
- Flask-SQLAlchemy, SQLite, and Flask-Migrate
- Flask-Login and Flask-WTF
- ReportLab for A4 PDF generation
- Pytest for automated tests

## Windows PowerShell setup

Run these commands from the project folder:

```powershell
Set-Location C:\Campus_Certificate_Port
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
# Replace SECRET_KEY in .env with a long, random value for local use.
python -m pip install --upgrade pip
pip install -r requirements.txt
flask db upgrade
flask seed-demo
python run.py
```

The portal runs at `http://127.0.0.1:5000`. The demo seed command creates missing demo accounts and leaves existing accounts unchanged. For an existing database, back up `instance\portal.db` before applying migrations.

## Demo accounts

| Role | Email | Password |
| --- | --- | --- |
| Student | `student@demo.fjc` | `Student@123` |
| Faculty | `faculty@demo.fjc` | `Faculty@123` |
| Admin | `admin@demo.fjc` | `Admin@123` |

These credentials are for local demonstration only.

## Features

- [x] Students submit certificate requests and track their status.
- [x] Faculty and admins review, approve, or reject applications.
- [x] Approved requests generate a ReportLab A4 PDF with a unique Certificate ID.
- [x] Public verification by Certificate ID, without QR codes, with SHA-256 integrity checks for newly issued certificates.
- [x] Admin certificate registry and certificate revocation.
- [x] Audit logs for important actions and denied access.

## Certificate request proofs

The portal supports Bonafide (BC), Transfer / Leaving (TC), Character (CC), PMPML Bus Pass Concession (BP), Fees Paid / Tuition (FP), Medium of Instruction (MI), and Undertaking (UC) certificates. Every request requires a Student Fee Receipt. PMPML Bus Pass requests also require a Student Marksheet and Bonafide Certificate; a passport-size photo is optional.

## Tests

With the virtual environment activated, run:

```powershell
pytest
```

The pytest fixtures use an in-memory SQLite database and a temporary PDF output directory; they do not modify `instance\portal.db` or the normal generated certificate directory.

## Prototype limitations

This is a prototype: official institutional seal and signature assets are not configured, and the application has not yet been deployed behind live HTTPS.
