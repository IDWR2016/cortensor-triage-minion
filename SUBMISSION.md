# Submission Checklist — Triage Minion (Cortensor Hackathon #5)

Hackathon: https://dorahacks.io/hackathon/2418/detail
Deadline: **19 Dec 2026 14:59 WIB** (18 Dec 2026 Pacific, per the page)
Prize pool: $1,150 in $COR (1st $500, 2nd $300, 3rd $200, 4th $100, 5th $50)

## Ready ✅

- [x] **Public source repo + README with setup/run instructions**
  https://github.com/IDWR2016/cortensor-triage-minion
  (MIT; setup, Z.ai config, env vars, and the deterministic fallbacks
  are documented honestly in `README.md` + `config/agents.zai.example.json`)
- [x] **Working agent + verified model-backed run**
  11 Dec 2026 18:17 WIB, Z.ai `glm-4.7-flash`, 8/8 issues triaged,
  `out/run_log.json` (curated copy in `example-output/`)
- [x] **Demo video (2 min 52 s)** — file ready, local only:
  `demo-video/triage-minion-demo.mp4`
  (see "Still needs Bos" — it must be uploaded to YouTube first)
- [x] **Building Blocks Tested note** — `BUILDING_BLOCKS_TESTED.md`
- [x] **What We Learned note** — `WHAT_WE_LEARNED.md`
- [x] **One working example** — `issues/` (8 sample issues) + expected
  counts in `README.md`

## Still needs Bos ⏳

- [ ] **Demo video → YouTube.** Upload `demo-video/triage-minion-demo.mp4`
  (2 min 52 s) to YouTube (public or unlisted) and paste the URL into
  the DoraHacks "Submit Build" form. The agent does NOT upload videos.
- [ ] **Telegram contact + one backup contact (Discord / WhatsApp /
  WeChat).** The DoraHacks form requires both. Provide the handles and
  they go straight into the form.
- [ ] **Decision: PR vs form.** The written rules still say "Submit a
  PR … to the dedicated Hackathon #5 repository. The repository URL
  will be added before kickoff" — but the URL is STILL missing from
  the page (re-checked 11 Dec 2026 ~21:22 WIB; the fetched copy is
  cached from 15 Oct 2026). The DoraHacks "Submit Build" form DOES
  accept a GitHub repo URL + a YouTube video URL (checked while logged
  in, 11 Dec ~20:50 WIB) and has no PR field. Recommended path:
  **submit via the form** (repo URL + video URL + contacts) before the
  deadline, and ask the organizers in the Cortensor Discord where the
  submission-repo URL is — if they publish it, open the PR as well so
  both routes are covered. Do NOT wait for the PR repo to appear; the
  form is the only submission route that exists today.

## Do NOT do

- Do not submit a PR to an organizer repo whose URL was guessed — the
  URL is unpublished; a wrong repo means a lost submission.
- Do not put any API key/secret in the repo, the form, or the video.
