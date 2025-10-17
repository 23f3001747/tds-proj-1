import os
import base64
import time
import requests
import google.generativeai as genai
from github import Github, GithubException
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

load_dotenv()

# ======== ENVIRONMENT VARIABLES ========
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_USERNAME = os.getenv("GITHUB_USERNAME")
STUDENT_SECRET = os.getenv("STUDENT_SECRET")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# ======== CONFIGURE GEMINI ========
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel("models/gemini-2.5-flash")

# ======== FASTAPI APP ========
app = FastAPI()


def create_or_update_file(repo, path, message, content):
    """Safely create or update a file in the repo."""
    try:
        existing = repo.get_contents(path)
        repo.update_file(existing.path, message, content, existing.sha)
        print(f"✅ Updated {path}")
    except GithubException as e:
        if e.status == 404:
            repo.create_file(path, message, content)
            print(f"✅ Created {path}")
        else:
            raise


@app.post("/api-endpoint")
async def handle_request(request: Request):
    """Main entrypoint for instructor requests."""
    data = await request.json()

    # 1. Verify student secret
    if data.get("secret") != STUDENT_SECRET:
        return JSONResponse(status_code=403, content={"error": "Invalid secret"})

    email = data["email"]
    task = data["task"]
    round_num = data["round"]
    nonce = data["nonce"]
    brief = data["brief"]
    attachments = data.get("attachments", [])
    evaluation_url = data["evaluation_url"]

    print(f"📩 Received task: {task}, round {round_num}")

    # 2. Decode attachments
    decoded_attachments = {}
    for att in attachments:
        if "base64," in att["url"]:
            _, b64 = att["url"].split("base64,")
            binary_data = base64.b64decode(b64)

            # detect if it’s an image or text
            if att["name"].lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")):
                decoded_attachments[att["name"]] = binary_data  # keep bytes
            else:
                decoded_attachments[att["name"]] = binary_data.decode("utf-8", errors="ignore")


    # 3. Generate app files using Gemini
    print("🤖 Generating app via Gemini...")
    prompt = f"""
    You are building a small static web app based on this brief:
    {brief}

    - Output pure HTML (no markdown, no code fences).
    - Use HTML, JS, and CSS only (no frameworks , no markdowns , no code fences).
    - Must work on GitHub Pages.
    - Keep the code minimal but functional.
    - If there are attachments, reference or load them as needed.
    - Include a heading and any output areas (like #output or #result).

    Respond with the full HTML code.
    """
    response = model.generate_content(prompt)
    html_code = response.text.strip()

    if "sample.png" in decoded_attachments:
        html_code = html_code.replace(
            "https://via.placeholder.com/250x80/EEEEEE/333333?text=SAMPLE123",
            "sample.png"
        )

    readme = f"# {task}\n\nGenerated automatically for {email}\n\n## Brief\n{brief}\n"

    license_text = """MIT License

Copyright (c) 2025

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files...
"""

    # 4. Push to GitHub
    print("🐙 Creating GitHub repo...")
    g = Github(GITHUB_TOKEN)
    user = g.get_user()
    repo_name = f"{task}-{round_num}".replace(" ", "-").lower()

    # Try to create repo or fetch if exists
    try:
        repo = user.create_repo(repo_name, private=False, auto_init=False, license_template="mit")
        print("✅ New repo created.")
    except GithubException as e:
        if e.status == 422:  # Repo already exists
            repo = user.get_repo(repo_name)
            print("♻️ Repo already exists, updating files.")
        else:
            raise

    create_or_update_file(repo, "index.html", "Add or update index.html", html_code)
    create_or_update_file(repo, "README.md", "Add or update README", readme)
    create_or_update_file(repo, "LICENSE", "Add or update LICENSE", license_text)

    # Add attachments if any
    for fname, content in decoded_attachments.items():
        if isinstance(content, bytes):  # binary image or file
            encoded = base64.b64encode(content).decode("utf-8")
            print(f"🖼️ Uploading binary file {fname}...")

            api_url = f"https://api.github.com/repos/{GITHUB_USERNAME}/{repo_name}/contents/{fname}"
            headers = {
                "Authorization": f"token {GITHUB_TOKEN}",
                "Accept": "application/vnd.github.v3+json",
            }

            # Check if file exists (to decide create/update)
            existing = requests.get(api_url, headers=headers)
            if existing.status_code == 200:
                sha = existing.json()["sha"]
                payload = {
                    "message": f"Update {fname}",
                    "content": encoded,
                    "branch": "main",
                    "sha": sha,
                }
            else:
                payload = {
                    "message": f"Add {fname}",
                    "content": encoded,
                    "branch": "main",
                }

            res = requests.put(api_url, headers=headers, json=payload)
            if res.status_code not in (200, 201):
                print(f"⚠️ Failed to upload {fname}: {res.text}")
            else:
                print(f"✅ Uploaded {fname}")
        else:
            create_or_update_file(repo, fname, f"Add or update {fname}", content)



    # Enable GitHub Pages
    headers = {"Authorization": f"token {GITHUB_TOKEN}"}
    pages_api = f"https://api.github.com/repos/{GITHUB_USERNAME}/{repo_name}/pages"
    requests.post(pages_api, headers=headers, json={"source": {"branch": "main"}})

    pages_url = f"https://{GITHUB_USERNAME}.github.io/{repo_name}/"
    commit_sha = repo.get_commits()[0].sha

    print(f"✅ Deployed to: {pages_url}")

    # 5. Notify evaluator
    payload = {
        "email": email,
        "task": task,
        "round": round_num,
        "nonce": nonce,
        "repo_url": repo.html_url,
        "commit_sha": commit_sha,
        "pages_url": pages_url,
    }

    delay = 1
    for attempt in range(5):
        try:
            res = requests.post(evaluation_url, json=payload)
            if res.status_code == 200:
                print("✅ Evaluation notified successfully")
                break
            else:
                print(f"⚠️ Eval notify failed ({res.status_code}), retrying...")
        except Exception as e:
            print("Error notifying evaluator:", e)
        time.sleep(delay)
        delay *= 2

    return {"status": "ok", "repo_url": repo.html_url, "pages_url": pages_url}
