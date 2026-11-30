# Live demo script (To Do 11) - 10 minutes

**Date:** the live class demo, first set for 8 December 2026, is postponed by one week: expected **15 December 2026**
(to be confirmed).

Goal: show the main feature (F1 attendance) working with the real class on their own phones, then F3, F2 and F5,
in 10 minutes. F4 (video summary, D34) runs as a background job during the polls.

Roles: **Presenter** = lecturer-side laptop (projected). **Classmates** = phones. **Helper** (optional) = takes the
class photo and watches the clock.

## 1. Setup checklist (before class, 20 min before)

**Quick setup (D39):** double-click `HereOrNot` (the Desktop alias of `scripts/HereOrNot.command`, first time: right-click > Open). It starts the tunnel and the app with the public URL as `BASE_URL`, then opens Safari on `/lecturer/login`; keep its window open. Then continue at step 2 (the manual steps 1, 4 and 5 below are the **fallback** if the launcher fails; `scripts/HereOrNot.command --check` says what is missing). `.env` must exist once with `SECRET_KEY`, `LECTURER_PIN` and, optionally, `ANTHROPIC_API_KEY`.

Manual fallback, from the repository root (`python -m app` loads `.env` itself; variables already set in the environment win).

1. Environment: copy `.env.example` to `.env`, set a long random `SECRET_KEY`, a `LECTURER_PIN`, and `BASE_URL`
   (the public tunnel URL, or `http://<laptop IP>:<port>` for the hotspot plan B). Optional: `ANTHROPIC_API_KEY` (F5 and F4).
2. Database: **the live class starts from an empty database (no seed)**, so every row shown and exported comes from
   the live session. After the phone rehearsals and before the class, start from a fresh database so no rehearsal
   rows remain: stop the app, then move or delete the local database file at `DATABASE_PATH` (default
   `instance/app.db`, with its `app.db-wal` and `app.db-shm` companions if present); it is recreated empty at the next
   start. `python scripts/seed_demo.py instance/app.db --force` (3 past sessions, a closed poll, a few comments, fake
   peer URLs, all fictional) stays available for rehearsals only.
3. YuNet model present at `YUNET_MODEL_PATH` (default `models/face_detection_yunet_2023mar.onnx`); check:
   `ls models/`. Prepare a **class photo** on the laptop (taken in the room, shown only live, never committed).
4. Start the app: `python -m app` (port 5000, or `PORT`; **on a Mac use `PORT=5050`**, AirPlay takes 5000, and set `BASE_URL`
   and the commands below with 5050). Check `http://127.0.0.1:<port>/ping` answers `ok`.
5. Tunnel (plan A): `cloudflared tunnel --no-autoupdate --url http://127.0.0.1:<port>`; copy the printed
   `https://<random>.trycloudflare.com` into `BASE_URL`, then **restart the app**. The URL changes at every run
   (phones then treat themselves as first-time visitors, D31/OI-4).
6. Lecturer login: open `/lecturer/login` and enter the PIN.
7. Projector: on the laptop (logged in), open `/lecturer/projector` full-screen on the projector. Open a second browser tab on
   `/lecturer` (dashboard) for yourself. Leave **no session open** yet.
8. Quick test with your own phone: scan, confirm, then check the row appears. On the phone, open the class photo
   page, take a photo, and check that the result page shows the annotated preview (green boxes, caption "Shown once,
   not saved. Green boxes = detected faces.") and that a reload shows no image (D41). Then reset to a fresh database
   (step 2). Do not leave test rows: the figures to report are those of the live session.
9. F4 (D34): install `ffmpeg` (`ffmpeg -version`) and run one real summary beforehand, so the Whisper `small` model
   (about 460 MB) is already in the cache (the first use downloads it). Keep a short lecture clip (about 4 minutes,
   local only, never committed) on the laptop, and keep the finished summary (`.md`) of that clip for plan B.
10. F5: the repository reviewed live is the presenter's own public Ex1 repository (own work, so no classmate's
    submission is shown to the class); keep its URL ready in a note on the laptop. Before the class, check the
    repository is still public and run one review at rehearsal (needs `ANTHROPIC_API_KEY`).
11. Plan C material (fallback if the live app cannot be shown). Minimum, recommended: 5-6 screenshots taken at a
    rehearsal (projector QR, dashboard with check-ins, class photo with green boxes, exported XLSX, poll, F5 review or
    F4 summary). Optional: a screen recording of a full rehearsal, possibly made the day before the presentation
    (macOS Cmd+Shift+5), with fictional nicknames only; screenshots and recording are kept locally only, never committed.

Rehearsal status (30/11/2026, local trial, not a class result): the five features were run for real. F4 summarised
the local lecture clip in about 1 minute; F5 reviewed the presenter's own public Ex1 repository in about 30 s; the
one-time annotated photo preview (D41) was shown as expected. The quick tunnel was blocked on a university Wi-Fi;
switching the laptop to a phone's connection sharing (hotspot) worked, so keep that ready (section 3).

## 2. Timeline

| Time | Who | Action | Audience sees |
|---|---|---|---|
| 0:00-0:45 | Presenter | One-sentence problem; "five features, one phone browser, no install, nicknames only, no personal data". | Slide or lecturer dashboard |
| 0:45-1:15 | Presenter | Dashboard: click **Open session** (PIN already entered). Page jumps to the projector. | Rotating QR (10 s) and a 4-digit code (5 s) |
| 1:15-3:45 | Classmates | Scan the QR with the **native camera**, tap the link, type a nickname (first time), type the 4-digit code, **Confirm**. | Phones show "You are checked in" |
| 1:15-3:45 | Presenter | Switch to the dashboard tab and watch N rise; note the time when N stops rising (this is the measured check-in duration, NFR-6). Count the refusals told by students (wrong code, expired QR). | Live table: nickname + time, N counter |
| 3:45-5:00 | Helper + Presenter | Presenter asks the class to **look up** at the camera (hidden or lowered faces are not counted, D42); Helper takes a photo of the room; Presenter uploads it in **Count heads on a class photo** and shows the result on the projector. | "Checked in N / detected D / consistent or anomaly", then the photo with a green box on each detected face |
| 5:00-5:30 | Presenter | Say: the boxes show what was counted (detection, no identification); the preview is shown once and not saved, the photo is discarded, only D is kept (D7, D41). If anomaly: say it is an alert, not an accusation, and use the boxes to show missed faces. Click **Close session**. | Result page, then QR disappears |
| 5:30-6:00 | Presenter | Dashboard: **Download XLSX**; open it. | Sheets "Check-ins" and "Summary" (live session only) |
| 6:00-7:30 | Presenter + classmates | **F4 start (about 20 s):** in a second tab open `http://localhost:<port>/lecturer/video` (**localhost, not the tunnel**: the free Cloudflare plan limits a request to about 100 MB per its documentation), upload the clip; the job runs in the background (about 70 s measured for a 244 s clip, T18f). Then **Polls**: create "Which topic next?" with 2-3 options; classmates open the menu page of the app, tap **Poll**, vote; watch the bars rise, then **Close**. | Live counts, closed poll; the video page shows the step (a **Cancel** button is available while the job is active, D36) |
| 7:30-8:30 | Classmates + Presenter | Classmates open **Comments** and post a suggestion; Presenter opens `/lecturer/comments`; comments appear within a few seconds. | Newest comments first, no names |
| 8:30-9:30 | Presenter | **F5 Homework review**: with a key, paste the URL of the presenter's own public Ex1 repository (own work, so no classmate's submission is shown to the class; URL kept ready in a note on the laptop, checklist step 10) and show the review with anonymised "Submission B/C" comparison. Without a key, submit anyway and show the clear message "The review service is unavailable right now. Please try again later." | Review text and metrics, or the unavailable message |
| 9:30-10:00 | Presenter | Wrap-up: what was measured today (N, D, duration), open the finished **Video summary** page (four sections, `.md`/`.txt` download; no recording or transcript is kept, D34), known limits (section 4). | Dashboard |

If time runs short, cut in this order: F5, comments, poll, F4 display. Never cut check-in, photo count or export.

## 3. Plan B for each risk

| Risk | Detect | Plan B |
|---|---|---|
| No Wi-Fi in the room | Phones cannot load the page | Phones on mobile data still work if the tunnel is up (the check-in does not depend on the network, D33). Otherwise use the plan C screenshots (or the optional recording), show the pages from the laptop browser only. |
| Tunnel down or URL not reachable | `cloudflared` exits, phones time out (seen on 30/11 on a university Wi-Fi that blocked the tunnel) | Restart `cloudflared`, update `BASE_URL`, restart the app (1 min). If the room Wi-Fi blocks the tunnel, put the laptop on a phone's connection sharing (worked on 30/11). If still down: plan B phone hotspot with `BASE_URL=http://<laptop IP>:<port>`. |
| Code typed wrongly by many students | Many "Wrong code" messages | Remind them to type the code shown now (the current or previous one is accepted); after 5 attempts they scan again (D30, D33). |
| YuNet model missing or corrupt | Upload shows "Head count is not available right now." | Show the message as the designed behaviour; continue; show the recorded photo-count screenshot (plan C) and give D from the rehearsal. Check `ls models/` during setup. |
| Photo preview missing on the result page | N / D / status shown without a picture | Designed fallback (D41): D is stored; say so and continue. If the count looks wrong, ask the class to look up and take a new photo (it replaces D, D31). |
| No API key | F5 shows the unavailable message | Show the message (designed behaviour, 503); explain the key is an environment variable; show a rehearsal screenshot of a real review. |
| F4 not finished or failed (slow CPU, no key, model missing) | Status page not "done" at 9:30, or a plain failure message | Open the pre-made summary of the same clip (plan B file or an earlier finished job) and say it is the result of the same pipeline; never promise a time (NFR-13). |
| LLM slow (> 30 s) | Spinner / no answer | Do F5 last; if no answer after 30 s, switch to the screenshot of the rehearsal review and move on. The call times out after 60 s with the same message. |
| Student phone cannot scan | One student blocked | Nothing in the app (by design, D30): the lecturer adds the student by hand in the exported spreadsheet after class. |
| App crashes or laptop freezes | Page unreachable | Restart `python -m app` (data persists in SQLite); worst case plan C (screenshots, or the optional recording). |
| QR too small / unreadable on projector | Students cannot scan | Zoom the browser (Ctrl +) on the projector page. |

Optional step (D37, 30 s, only if time allows): a classmate who has just checked in clears the cookies of the site in the phone browser and scans the next QR; the page answers "You are already checked in for this class." Say that clearing all site data or a private tab would not be blocked.

## 4. What to say about known residual risks (neutral wording)

- The check-in proves "a device scanned the projector QR and typed the code shown in the room", not that a person is
  physically present (D33). A remote student with a live accomplice relaying the QR and the code can check in. The
  rotating QR (10 s), the 4-digit code (5 s), the 1-minute window, 5 attempts, one check-in per device and the photo
  head count alert reduce this; they do not remove it. Guessing the code by rescanning needs about 5,000 tries on average.
- The identity is a nickname and a random signed device token mirrored in cookie, localStorage and IndexedDB (D37): clearing
  the cookies alone does not give a second check-in, but clearing all site data, a private tab or a second browser gives a
  new device (identifying the student is forbidden, D5); nicknames are not verified or unique.
- The head count is an estimate (about 94 % recall and 96 % precision on the test photos, tools report); the alert
  has a tolerance (D42: up to `max(6, 10 % of N)` missing faces, e.g. N = 30 -> D from 24 to 34) and is meant to
  prompt a look, not to decide; the boxes of the preview (D41) are there for that look.
- The homework review page has no PIN in the demo (decision D31/OI-10); the cost is limited by the account limit.
- Real-time is short polling every 1-3 s, not push; "offline" means a downloadable spreadsheet and comments posted
  later, not an offline-first app.
- The quick-tunnel address changes at each run, so phones may ask for the nickname again.
- F4 (video summary): the summary is a model output, not a transcript check; the 244 s clip took about 70 s but a 90-minute lecture takes roughly 15-20 minutes (R7, NFR-13); a long recording slows the check-in, so it is started after it.
