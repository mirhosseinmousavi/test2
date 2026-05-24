"""
Google Drive Backup Script
Uploads specified files/folders to Google Drive using the Drive API v3.

Setup:
1. Enable Google Drive API at https://console.cloud.google.com/
2. Create OAuth 2.0 credentials and download as 'credentials.json'
3. Install dependencies: pip install -r requirements.txt
4. Run: python backup_to_drive.py --paths /path/to/file /path/to/folder
"""

import os
import io
import zipfile
import argparse
import datetime
import mimetypes
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseUpload

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"


def authenticate():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())
    return creds


def get_or_create_folder(service, folder_name, parent_id=None):
    query = f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    if parent_id:
        query += f" and '{parent_id}' in parents"

    results = service.files().list(q=query, fields="files(id, name)").execute()
    files = results.get("files", [])

    if files:
        return files[0]["id"]

    metadata = {
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        metadata["parents"] = [parent_id]

    folder = service.files().create(body=metadata, fields="id").execute()
    return folder["id"]


def upload_file(service, file_path: Path, parent_id: str):
    mime_type, _ = mimetypes.guess_type(str(file_path))
    if mime_type is None:
        mime_type = "application/octet-stream"

    metadata = {"name": file_path.name, "parents": [parent_id]}
    media = MediaFileUpload(str(file_path), mimetype=mime_type, resumable=True)
    file = service.files().create(body=metadata, media_body=media, fields="id, name").execute()
    print(f"  Uploaded: {file_path.name} (id: {file['id']})")
    return file["id"]


def zip_and_upload_folder(service, folder_path: Path, parent_id: str):
    zip_name = f"{folder_path.name}.zip"
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in folder_path.rglob("*"):
            if file.is_file():
                zf.write(file, file.relative_to(folder_path.parent))

    buffer.seek(0)
    metadata = {"name": zip_name, "parents": [parent_id]}
    media = MediaIoBaseUpload(buffer, mimetype="application/zip", resumable=True)
    file = service.files().create(body=metadata, media_body=media, fields="id, name").execute()
    print(f"  Uploaded folder as zip: {zip_name} (id: {file['id']})")
    return file["id"]


def run_backup(paths: list[str], drive_folder: str):
    print("Authenticating with Google Drive...")
    creds = authenticate()
    service = build("drive", "v3", credentials=creds)

    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backup_folder_name = f"{drive_folder}/{timestamp}"

    print(f"Creating backup folder: {backup_folder_name}")
    root_id = get_or_create_folder(service, drive_folder)
    session_id = get_or_create_folder(service, timestamp, parent_id=root_id)

    for path_str in paths:
        path = Path(path_str).expanduser().resolve()
        if not path.exists():
            print(f"  Warning: path not found, skipping: {path}")
            continue

        print(f"Backing up: {path}")
        if path.is_file():
            upload_file(service, path, session_id)
        elif path.is_dir():
            zip_and_upload_folder(service, path, session_id)

    print(f"\nBackup complete. Files saved to Google Drive folder: '{drive_folder}/{timestamp}'")


def main():
    parser = argparse.ArgumentParser(description="Back up files/folders to Google Drive.")
    parser.add_argument(
        "--paths",
        nargs="+",
        required=True,
        help="File or folder paths to back up (e.g. --paths ./src ./config.yaml)",
    )
    parser.add_argument(
        "--folder",
        default="Backups",
        help="Google Drive destination folder name (default: Backups)",
    )
    args = parser.parse_args()
    run_backup(args.paths, args.folder)


if __name__ == "__main__":
    main()
