---
title: "🧩 TDS Captcha Solver Backend"
emoji: "🤖"
colorFrom: "blue"
colorTo: "green"
sdk: "docker"
pinned: false
---

# 🧠 TDS Captcha Solver Backend (FastAPI + Gemini + GitHub Automation)

This Hugging Face Space hosts an automated backend that:
- Receives evaluation tasks via POST `/api-endpoint`
- Generates static HTML apps (like a Captcha Solver) using **Gemini**
- Pushes them to **GitHub**
- Enables **GitHub Pages deployment**
- Notifies evaluators automatically via a callback URL

---

## 🚀 Deployment Info

This app runs with **FastAPI** on Hugging Face Spaces (Docker mode).  
Main endpoint:  
