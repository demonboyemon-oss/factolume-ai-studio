FACTOLUME AI STUDIO — NO TERMUX

This version is designed to run as a cloud web app. The phone only opens the app in Chrome; the server keeps the API key private and does transcription/AI planning/FFmpeg rendering.

You still need to deploy the included project to a server such as Render and add your own OPENAI_API_KEY as a server environment variable. I cannot create or access your private cloud account or API key from here.

Files:
- static/index.html: mobile UI/PWA
- server.py: AI + rendering backend
- Dockerfile: installs FFmpeg + fonts
- render.yaml: Render deployment config

After deployment, open the assigned HTTPS URL on Android. Chrome can then use "Add to Home screen" to make it behave like an app.
