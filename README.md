# Smart Attendance AI

Webcam-based attendance system built with Python, Streamlit, OpenCV, face_recognition, SQLite, Pandas and Plotly, using the Modern Blue Classic theme.

## Pages
| Page | What it does |
|---|---|
| Dashboard | Total students, present today, absent today, attendance percentage, last 7 days chart |
| Student Registration | Student ID, name, class, semester, consent, webcam face capture, registered students list |
| Live Face Recognition | Start/Stop camera, live preview, recognises students, marks attendance automatically |
| Attendance Records | Present/Absent table with date range, class and name/ID search, CSV download |

## Requirements
* Windows 11, 64-bit **Python 3.10, 3.11 or 3.12** (https://www.python.org/downloads/, tick "Add python.exe to PATH")
* A webcam, and a modern browser (Chrome or Edge)
* No C++ compiler needed: the project uses the pre-built `dlib-bin` package

## Install (PowerShell)
Open PowerShell in the project folder (`smart_attendance`) and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Manual equivalent:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install face_recognition==1.3.0 --no-deps
```

## Run

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

or `.\.venv\Scripts\python.exe -m streamlit run app.py`. The app opens at http://localhost:8501.

## How to use
1. **Student Registration**: fill in the details, tick the consent box, take 3-5 photos (slightly different head angles), press **Save Student**.
2. **Live Face Recognition**: press **Start Camera**. Recognised students get a green box with name and ID; unmatched faces show **Unknown Student** in red. Attendance is marked after the same student is recognised in 3 consecutive checks, once per day. Press **Stop Camera** to release the webcam.
3. **Attendance Records**: pick a date range, optionally filter by class or search by name/ID, and press **Download CSV**.
4. **Dashboard**: shows today's totals and the last 7 days.

A student without a Present record on a day (since their registration date) is shown as Absent. Absent rows are calculated, not stored.

## Project structure
```
smart_attendance/
  app.py                  entry point, theme, sidebar navigation
  database.py             SQLite schema, queries, encryption of face data
  dashboard.py            Dashboard page
  student_management.py   Student Registration page
  face_service.py         face detection/recognition engine + Live Face Recognition page
  attendance.py           attendance marking, summaries, records + Attendance Records page
  requirements.txt  install.ps1  run.ps1
  assets/                 style.css, logo.svg
  faces/                  reserved (no photos are written here by default)
  database/               attendance.db and secret.key are created here at first run
  .streamlit/config.toml  theme settings
```
`face_service.py` is not named `face_recognition.py` on purpose: a local file with that name would shadow the real `face_recognition` library.

## Database
* `students`: unique Student ID (case-insensitive), name, class, semester, consent flag and time (consent is mandatory by a CHECK constraint)
* `face_encodings`: encrypted face templates, foreign key to `students`
* `attendance`: foreign key to `students`, `UNIQUE(student_pk, attendance_date)` so a student can only be marked once per day

## Privacy and biometric protection
* Consent must be ticked before the camera is enabled in registration and before saving.
* Photos are not stored. Only a 128-number face template is saved, **encrypted with Fernet** (AES + HMAC).
* The key is `database/secret.key`. Keep it private and back it up together with `database/attendance.db`: without it, stored face data cannot be read and students must be registered again.
* Do not share or commit the `database/` folder.

## Tuning (face_service.py)
`TOLERANCE` (0.50, lower = stricter), `CONFIRM_FRAMES` (3), `PROCESS_EVERY` (3, raise it on slow PCs).

## Troubleshooting
* **No camera available**: close Teams/Zoom/Camera app, allow desktop apps in Settings > Privacy & security > Camera, press Start Camera again.
* **Registration camera is blank**: allow camera access for localhost in the browser address bar.
* **`face_recognition` import error / `pkg_resources`**: re-run the install steps; `setuptools<81` is required by `face_recognition_models`.
* **dlib-bin has no wheel**: use Python 3.10-3.12 (64-bit).
* **Script execution blocked**: use the `-ExecutionPolicy Bypass` commands above.
* Names with non-English characters appear as `?` inside the video overlay only; tables and CSV show them correctly.
