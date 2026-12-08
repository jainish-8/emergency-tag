Hamrah: Security and Real-World Hardening Plan
This is the list of rules, features and habits that move Hamrah from a good student project to something you can trust with real people's health information. Each item says why it matters (often because a well-known product does the same) and how to know it is done. Give the agent one section at a time, tests first.
Tiers: MUST = before any real user. SHOULD = before public launch. LATER = after the pilot.
Top 12 to do first (all MUST)
1.  Rate-limit sign-in requests per email and per IP, and invalidate older codes when a new one is issued.
2.  Count OTP attempts atomically before comparing, so parallel guesses cannot beat the limit.
3.  Bind the Google sign-in state to a short-lived cookie (nonce) to stop login CSRF.
4.  Exempt the public scan endpoints from the Origin check, and add a test that a scan from any origin still queues alerts.
5.  Make alert sending idempotent: a unique constraint on (scan event, contact, channel), so a retry never sends two SMS.
6.  Add a global SMS kill switch and a daily spending cap with an alarm.
7.  Redact secrets in logs and error tracking (tokens, OTPs, phone numbers, emails).
8.  Add security headers on every response (see section 5).
9.  Support encryption key rotation (MultiFernet) and a re-encrypt script.
10.  Show the owner a 'Sign out everywhere' button and an active-sessions list.
11.  Send security emails: new device sign-in, contact changed, data export, deletion requested.
12.  Run the whole test suite on PostgreSQL in CI, plus dependency and secret scanning.
1. Accounts and sessions
Feature
Why
Done when
Tier
Active sessions page
GitHub and Google let you see and revoke devices. If a phone is lost you can cut it off.
Owner sees device, rough location, last active; can revoke one or all; revoked session fails on the next request.
MUST
Session lifetime rules
Banks use idle and absolute limits.
30 days idle, 90 days absolute; a new session id is issued at every login; all sessions die on account deletion.
MUST
Step-up verification
GitHub 'sudo mode', banking apps.
Deleting the account, exporting data, or changing a contact number requires a sign-in within the last 15 minutes, else an email code.
SHOULD
Security notification emails
Every serious service tells you about new sign-ins.
Email on new device, contact added or changed, export, deletion request. Email contains a 'This was not me' link that revokes all sessions.
MUST
Deletion grace period with undo
Apple, Google. Prevents regret and takeover damage.
Deletion is soft for 30 days; email has a cancel link; hard purge job already planned.
SHOULD
Cookie hardening
Prevents cookie tossing and subdomain tricks.
In production the session cookie is named with the __Host- prefix (Secure, Path=/, no Domain), HttpOnly, SameSite=Lax.
SHOULD
Passkeys (WebAuthn)
Phishing-proof sign-in used by Google and Apple.
Optional passkey registration and sign-in next to email link.
LATER
2. Protecting the public scan endpoints
The scan page must never be blocked for a real person in an emergency, so defenses are silent and never show a challenge on it.
Feature
Why
Done when
Tier
Identical responses for unknown, paused and revoked tags
Stops attackers learning which tokens exist.
Same status, body and similar timing in all three cases (tested).
MUST
Token-guessing defense
128-bit tokens cannot be brute forced, but scanners still try.
More than a set number of 404s per IP per minute triggers a temporary block at the CDN.
SHOULD
Per-tag anomaly detection
Fraud and spam systems watch for spikes.
Many distinct IP hashes scanning one tag within an hour pauses alerts (not the page) and emails the owner 'Unusual scan activity'.
SHOULD
Turnstile or similar on sign-in only
Stops bots without touching emergency flows.
Challenge appears on sign-in and contact confirmation pages only, never on /t/ or /a/.
SHOULD
Alert caps at three levels
Prevents SMS bill attacks.
Per tag per day (exists), per account per day, and a global monthly cap with 80% alarm and an environment kill switch.
MUST
Scanner location privacy
Location is sensitive.
Stored only if the scanner taps share; deleted after 30 days; shown only to the alerted contacts and the owner.
MUST
Abuse reporting
Real platforms give a way to flag misuse.
Footer link 'Report misuse of this tag' creates a case the admin can see.
SHOULD
3. Data protection and privacy
Feature
Why
Done when
Tier
Key rotation for field encryption
Keys leak or staff change; you must be able to rotate.
MultiFernet with a list of keys (first encrypts, all decrypt) and a script that re-encrypts all rows.
MUST
Key id for tag tokens
Today rotating the secret kills every printed sticker.
Each tag stores a key id used for its HMAC, so new keys can be added without breaking old stickers.
SHOULD
Log hygiene
Most real leaks come from logs.
A test greps captured logs for tokens, OTPs, phone patterns and emails; error tracking has a redaction hook.
MUST
Retention jobs
Data minimization is also a legal duty.
Login challenges 24 hours, expired sessions removed, scanner callback numbers 30 days, scan events 12 months, deleted accounts 30 days.
MUST
Owner-visible account activity log
GitHub security log.
Owner can see profile edits, tag regenerate, exports and sign-ins from the audit log.
SHOULD
Encrypted, tested backups
Backups are the other copy of your data.
Backups are encrypted; a restore into a clean database is tested monthly and the steps are written down.
MUST
Minors
Children's data needs extra care.
Profiles for under-18s are created by a guardian account with a consent record.
SHOULD
4. Alert reliability (functionality that protects people)
Feature
Why
Done when
Tier
Idempotent outbox
Payment systems never double charge; here, never double alert.
Unique key on (scan event, contact, channel); worker claims rows with SKIP LOCKED; crash mid-send never creates duplicates.
MUST
Retry with backoff and jitter
Provider outages are normal.
Exponential backoff, maximum attempts, then status failed and the owner is told.
MUST
Channel fallback
SMS can fail where email works.
If SMS fails twice, email is sent immediately and the failure is logged.
MUST
Signed delivery webhooks
Providers call you back with receipts; attackers can fake them.
Webhook signature verified, timestamp checked, replays rejected.
MUST
End-to-end canary
SRE practice: test the real path continuously.
Every 5 minutes a synthetic scan on a test tag must produce a queued alert; weekly it sends a real SMS to you. Page if the oldest pending alert is older than 60 seconds.
SHOULD
Worker heartbeat and backlog alarm
A silent dead worker is the worst failure.
Uptime monitor pages you when the heartbeat stops or backlog grows.
MUST
Second SMS provider behind the same interface
Avoid single point of failure.
Switch by a config flag; tested with a fake provider.
LATER
Escalation
Emergency systems escalate when nobody answers.
If contact 1 does not acknowledge in a set time, alert contact 2, then optional voice call.
LATER
5. Web and infrastructure hardening
Area
Rules
Tier
HTTP headers
HSTS; strict CSP on the React app (no inline scripts); on public pages keep nonce CSP plus base-uri none, form-action none, frame-ancestors none; X-Content-Type-Options nosniff; Referrer-Policy no-referrer; Permissions-Policy with geolocation allowed only on the scan page and camera, microphone, payment off; X-Robots-Tag noindex on /t/, /a/, /c/.
MUST
Request limits
Body size limit (for example 64 KB), request timeouts, JSON size limits, and no file uploads in V1.
MUST
Database
Separate users for the app and for migrations; the app user cannot drop or alter tables; TLS required; connection limits.
SHOULD
Containers
Run as non-root, minimal image, read-only filesystem where possible, health check, pinned base image, no secrets baked into the image, image scan in CI.
SHOULD
Secrets
Production secrets live in the host's secret store, never in git; separate keys per environment; pre-commit secret scanning.
MUST
Supply chain
Lock files, Dependabot or Renovate, pip-audit and npm audit in CI, CodeQL or a similar scanner.
SHOULD
Edge
Cloudflare in front: DDoS protection, rate-limit rules, only the CDN can reach the origin, real client IP only from the trusted header.
SHOULD
Disclosure
Publish /.well-known/security.txt and a short vulnerability disclosure policy.
SHOULD
Monitoring
Uptime checks, error tracking, a status page, and a one-page incident runbook (SMS provider down, database down, suspected leak).
MUST
6. Product and UX features inspired by real products
Feature
Inspiration
Done when
Tier
Prove the sticker scans
Apps that verify setup before you rely on them
The owner's own scan of the printed sticker marks the tag 'scan-tested' automatically (replaces the manual 'Mark done').
SHOULD
Live test alert result
Delivery receipts in messaging apps
After 'Send test alert' the owner sees per-contact status: Sent, Delivered in 4 seconds, Seen.
MUST
Phone Emergency Info backup
Apple Medical ID, Android Emergency Information
A help card with steps to also fill the phone's built-in emergency info, because many bystanders know it.
SHOULD
Lend and pause
Smart-lock temporary access
Pause a tag for a number of days and it resumes automatically (for a lent helmet).
LATER
Sticker health reminders
Smoke-alarm battery reminders
Yearly email: check the sticker is not faded or peeling; profile review every 6 months.
SHOULD
Family circle
Google Family, Life360
Invite a relative to co-manage a profile with roles (owner, editor, viewer).
LATER
Language by browser
Maps and banking apps
The public page picks English or Hindi from the browser language and offers a toggle; audio read-aloud later.
SHOULD
Plain-language explainer
Trust pages of banking apps
A 'What happens when someone scans my tag?' page with the exact flow and what is shared.
SHOULD
Privacy-friendly analytics
Plausible-style tools
No third-party trackers on public pages; app analytics cookieless and aggregate only.
SHOULD
Emergency alerts ignore quiet hours
Safety products
Any notification preferences never apply to emergency alerts (explicit rule, tested).
MUST
7. Legal, trust and operations
• Consent records: store version and time for privacy policy and terms, and for each emergency contact's confirmation or opt-out.
• Grievance contact and breach runbook: name a contact point in the privacy policy; write down who does what in the first hours of a suspected leak. Confirm exact legal duties under India's data protection law with a qualified professional before public launch.
• Bystander data: do not store scanner identity; the optional callback number is shown only to alerted contacts and deleted after 30 days.
• Clear limits: the disclaimer ('information entered by the owner, not medical advice, call 112') appears on every emergency surface.
• Admin access: admin pages behind the admin flag, every admin action written to the audit log, no admin view of decrypted medical data by default.
8. What not to add yet (scope guard)
Native mobile apps, in-app chat, live GPS tracking, medical record uploads, AI features, payment flows, multi-region deployment, microservices. Each one multiplies the security surface. Finish the list above first.
9. Suggested order
1.  The Top 12 list.
2.  Alert reliability section (MUST items) together with the alert worker.
3.  Data protection MUST items and retention jobs.
4.  Headers, limits, secrets, monitoring.
5.  UX items that raise trust (live test alert, scan-tested sticker).
6.  SHOULD items one by one after the pilot starts.
10. Prompt for the agent (example, for the first item)
Read docs/hardening.md. Implement only the first four items of the Top 12 list. Write failing tests first (rate limit per email and per IP, atomic OTP attempts, Google state nonce cookie, scan endpoints exempt from the Origin check). Keep ruff and pytest green on SQLite and PostgreSQL. Do not weaken any existing check. Explain each change in 3 bullets and stop.