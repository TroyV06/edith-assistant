# EDITH: my personal AI assistant

EDITH is an AI assistant I built for myself and use every day. It plans my day, triages my email, tracks my
job applications and runs small automations, delivered through a web dashboard, a native iPhone app and a
Home Screen widget.

The full assistant is private because it is wired into my own accounts and data. This repo shares a
self-contained piece of it, **Job Scout**, plus an overview of how the whole system is built.

## What EDITH does

| Area | What it does |
|---|---|
| Morning briefing | Summarises calendar, email, weather and to-dos into one daily brief |
| Email triage | Sorts incoming mail, archives job alerts after reading them, and always asks before sending or deleting anything |
| Job Scout | Finds new listings, ranks them against my profile with an LLM, and learns from my 👍/👎 feedback (code in this repo) |
| Application tracker | Tracks each application's status and next step |
| Location reminders | Triggers reminders when I arrive at or leave places, using iPhone Shortcuts |
| Content curation | A background "scout" that watches and rates training videos and news, and learns my taste from ratings |

## Architecture

```
iPhone app (Swift) + widget ─┐
Web dashboard (HTML/JS) ─────┼──► Python back end (~7,400 lines, standard library HTTP server)
iPhone Shortcuts ────────────┘        │  always-on cloud VM, private network (Tailscale)
                                      ├── Google Calendar + Gmail APIs (OAuth)
                                      ├── Spotify API
                                      ├── LLMs: Gemini for cheap high-volume scoring, larger models for chat
                                      └── JSON files for state (atomic writes)
```

Design decisions I care about:

- **Human in the loop.** Anything that sends, deletes or spends money needs my approval first.
- **Cost-aware model choice.** I tested several models and use the cheapest one that's accurate enough for
  each job. For example, bulk job scoring runs on a "flash-lite" model.
- **Safe deploys.** A check script runs before every deploy. If it fails, nothing ships.
- **Secrets never in code.** Keys live in git-ignored files or environment variables, and the server
  refuses to serve hidden or secret files.

## Job Scout (this repo)

1. Pulls the newest listings from the Adzuna jobs API, with a cheap regex pre-filter to save LLM calls.
2. Sends them to Gemini with my profile and my **past feedback**, and gets back a 1–10 fit score, a reason,
   and any skill I'd need to learn.
3. Hides anything below 5. Thumbs up/down (with a reason) is fed into the next prompt, so the ranking
   improves over time.
4. Includes a small application tracker: a JSON API with two front ends, plain JavaScript (`tracker.html`)
   and **React** (`tracker-react.html`, using hooks: useState, useEffect, useMemo).

```bash
cp config.example.json config.json    # add free Gemini + Adzuna keys
cp profile.example.md profile.md      # describe yourself
python3 job_scout.py scan
python3 job_scout.py rate <id> up "exactly the kind of role I want"
python3 job_scout.py serve            # http://127.0.0.1:8890/tracker.html
python3 test_job_scout.py             # offline tests, no keys needed
```

Standard library only: no dependencies to install.

## How I built it

I built EDITH with AI coding tools (mainly Claude Code). I design the features, decide the trade-offs
(which model, what needs my approval, what runs on the server versus the phone), and test and debug
against real use every day. I am also running a structured comparison of ChatGPT, Copilot and Claude on the same
job-evaluation task to see where each one is strong.

**Stack:** Python · Swift · JavaScript/HTML/CSS · React · Google APIs · Gemini API · Linux cloud VM · Tailscale
