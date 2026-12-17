# YouTube Agent Studio (Automated 11-Skill + 6-Tool + YouTube API v3 Publisher)

Built on [Jakeschincariol/youtube-agent-skill](https://github.com/Jakeschincariol/youtube-agent-skill) (MIT).

## Quick Start (Beginner Guide)
1. Install Python dependency (if not already installed):
   ```bash
   pip install -r requirements.txt
   ```
2. Start the Studio server:
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:8765` (or double-click `start.bat` on Windows).

## Connecting YouTube Data API v3 (OAuth2)
1. Go to [Google Cloud Console](https://console.cloud.google.com/), create a project, and enable **YouTube Data API v3**.
2. Create **OAuth 2.0 Client ID** (Desktop app or Web app with redirect URI `http://127.0.0.1:8765/api/youtube/oauth/callback`).
3. In the Studio UI, open **YouTube & GitHub Publish**, paste your Client ID & Secret (or `client_secret.json`), click **Save OAuth Client**, then click **Connect YouTube Channel**.
4. Test safely using **Test Dry-Run** before clicking **Publish Live to YouTube**.

## GitHub Actions Auto-Publish
This repo includes `.github/workflows/youtube-autopublish.yml`:
1. Push this folder to your GitHub repository.
2. Add GitHub Repository Secrets: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` (and optionally `GEMINI_API_KEY`).
3. Every push runs the full unit test suite automatically, and **Actions -> YouTube Auto-Publish Pipeline -> Run workflow** runs `cli_autopublish.py`.

## Features
- **Full Auto-Pilot Pipeline**: Runs all 11 skills + 6 Python tools and prepares YouTube-ready title, description, chapters, tags, and optional auto-publish.
- **YouTube Data API v3 Publisher**: OAuth2 token refresh, resumable chunked video upload, thumbnail upload, scheduled `publishAt`, and safe Dry-Run mode.
- **Background Folder Watcher**: Drop `.srt`, `.vtt`, Whisper `.json`, `retention.csv`, or video files (`.mp4`, `.mov`, `.mkv`, `.webm`) into `inbox/` for automatic processing.
