# Volta.ai — Product & UI Design Brief

> **How to use this file.** Part A is the master prompt. Copy it into your design LLM (v0, Lovable, Galileo, Uizard, Figma AI, Claude, GPT and similar) first. Parts B to H are the full product reference the prompt points to. Paste the sections a screen needs, or paste the whole file if the tool accepts long context. Part I has ready-made prompts for one screen at a time.

---

## PART A — MASTER PROMPT (copy this first)

```text
You are a senior product designer and creative director at a world-class studio
(think Apple product pages, Tesla Energy, Linear, Stripe, Nothing). Design a
premium, enterprise-grade product called VOLTA.AI.

WHAT IT IS
Volta.ai is an AI energy co-pilot for solar-powered homes. It connects to a home's
solar panels, inverter, battery, grid meter and smart appliances, watches them
live, explains what is happening in plain language, predicts tomorrow, finds
savings, and (only with the owner's permission) automates appliances safely.
Its built-in AI assistant is called "Suryaa" (Sanskrit for "the Sun").
Primary market: Indian homeowners with rooftop solar (currency ₹, DISCOM utilities,
net metering, time-of-use tariffs, frequent grid outages). Tone works globally.

BRAND PROMISE
"Your sun, fully understood." Every number is real, every answer is explained,
and nothing touches your home without your say-so.

COLOUR SYSTEM (strict — use only these families)
- Obsidian Black  #0A0A0B   main dark canvas
- Graphite        #16171A   cards on dark
- Carbon          #22242A   raised surfaces, inputs on dark
- Steel           #8A9099   secondary text, icons
- Silver          #C7CBD1   borders, chrome accents, grid power
- Platinum        #E6E8EB   dividers on light, subtle fills
- Pearl White     #F7F7F5   light canvas
- Pure White      #FFFFFF   cards on light, primary text on dark
- Volta Orange    #FF6A13   primary brand, CTAs, battery energy, focus states
- Ember           #E85500   orange hover / pressed
- Solar Yellow    #FFC72C   solar energy, highlights, live indicators
- Soft Gold       #FFE08A   glows, chart fills, light-mode highlight
Signature gradient "Sunrise": #FFC72C → #FF6A13 (135°). Use it for the hero,
primary CTAs, the AI orb and key numbers only. Never as a large flat background.
Chrome effect: Silver → White → Steel linear gradient with a thin highlight edge.
Semantic (sparingly, small dots/badges only): success #3DBE8B, danger #E5484D.
Energy colour language (always the same everywhere):
  Solar = Yellow · Battery = Orange · Grid = Silver · Home load = White (dark) / Black (light)

THEMES
- Marketing site: dark first (Obsidian), cinematic, with white "paper" sections for
  contrast and readability.
- Product app: dark mode default (control-room feel), full light mode (Pearl White
  canvas, white cards, black text, orange accents).

TYPOGRAPHY
- Display: "Space Grotesk" or "Clash Display" — big, tight tracking (-2%), confident.
- UI/body: "Inter" — 14–16px body, 12px meta.
- Numbers & data: "JetBrains Mono" or "IBM Plex Mono" with tabular figures for
  kW, kWh, %, ₹ values and timestamps.

VISUAL LANGUAGE
- Brushed-metal and glass: dark glass cards (Graphite at 70% + 20px backdrop blur,
  1px Silver border at 12% opacity), soft orange inner glow on active cards.
- Radius: 20px cards, 14px inputs, 999px pills. 8pt spacing grid.
- Icons: 1.5px stroke line icons, rounded joins.
- Data viz: thin lines, gradient area fills fading to transparent, glowing live dots,
  animated particle flows between energy nodes.
- Generous whitespace, calm hierarchy, one hero number per card.

SIGNATURE 3D / MOTION IDEA — "THE SUN CORE"
A floating chrome sphere with a molten yellow-orange core, rendered in 3D.
On scroll it tells the whole product story as one continuous scene:
dawn → capture → store → think → act → protect → save → it reforms as the logo.
It idles with a slow breathing glow and orbiting light particles, reacts to the
cursor (parallax tilt), and never stops moving. Full storyboard is in Part D.

DELIVERABLES
1. Landing page (desktop 1440, tablet 834, mobile 390) with the 3D scroll story.
2. Auth screens, 6-step onboarding wizard.
3. Product app: dashboard, live energy flow, Ask Suryaa chat, insights, bills,
   automation, alerts, reports, documents, settings, admin.
4. Component sheet: buttons, inputs, cards, stat tiles, charts, chips, toasts,
   confirmation modal, empty/loading/error/stale-data states.
Use realistic Indian solar data (5 kW system, 10 kWh battery, ₹ values, Pune/Delhi).
Every screen must feel trustworthy, calm and premium. Not gamer-neon, not cartoon.

Use the attached product brief (features, screens, copy) as the source of truth
for content. Do not invent features that are not in it.
```

---

## PART B — PRODUCT STORY

### B1. One-liners

| Use | Copy |
|---|---|
| Tagline | **Your sun, fully understood.** |
| Alt tagline | **Solar that thinks.** |
| Hero sub-line | Volta watches your panels, battery and grid every second, explains it in plain language, and quietly saves you money, without ever touching a switch you didn't approve. |
| Elevator pitch | Volta.ai turns a rooftop solar system into an intelligent home energy system. Its AI assistant, Suryaa, answers any question about your energy with real numbers, forecasts tomorrow's sun, finds the cheapest time to run your appliances, checks your electricity bill, and automates your home inside safety limits you set. |
| Meta description | AI energy co-pilot for solar homes. Live monitoring, plain-language answers, solar forecasts, bill analysis and safe automation, all in one app. |

### B2. The problem we solve

1. **Solar owners are flying blind.** Inverter apps show raw kW numbers and cryptic fault codes. People don't know if their system is healthy, if they're exporting at a loss, or why the bill is still high.
2. **Savings leak every day.** The geyser runs at 7 pm on grid power while the battery sat full at noon. The EV charges at peak tariff. Credits expire unused.
3. **Outages are stressful.** Families don't know how many hours of backup they have, or which appliances will drain the battery first.
4. **"Smart" automation is scary.** People don't trust a black box to switch things on and off in their home.

### B3. What Volta gives the customer

| Outcome | How Volta delivers it |
|---|---|
| **Clarity** | A live picture of where every watt comes from and goes to: sun, battery, grid, home. |
| **Answers** | Ask anything in plain language. Suryaa answers with real numbers from your own system, a clear explanation, a recommendation and the estimated impact in ₹. |
| **Foresight** | Tomorrow's solar forecast, battery level through the day, and backup hours if the grid fails. |
| **Savings** | Best times to run heavy appliances, export vs self-use advice, bill checks, "what-if" upgrades with payback. |
| **Peace of mind** | Alerts for faults, under-performance and sensor problems, plus an outage mode that protects essential loads. |
| **Control without risk** | Automation that you approve, can preview, can test against last week's data, and can stop at any time with one kill switch. |
| **Privacy** | You decide who sees what (family, installer), what data is used, and you can delete everything. |

### B4. Product principles (put these on the site and use them as design rules)

1. **Real numbers, never guesses.** Every figure comes from your system and is calculated, not made up by AI. The AI only explains it.
2. **Always explained.** Every answer and recommendation shows *what we saw, why it matters, what to do, and what it's worth.*
3. **You stay in charge.** Nothing in your home is switched without your confirmation or a rule you approved.
4. **Safety first.** Essential appliances are locked. Battery reserve is protected. A kill switch is always one tap away.
5. **Honest about data.** If data is old or missing, Volta says so instead of pretending.
6. **Private by design.** Your home's data belongs to you. Installers see system health, not your conversations.

### B5. Who it is for (personas)

| Persona | Who | Needs | Key screens |
|---|---|---|---|
| **Anika, the homeowner** (primary) | 38, Pune, 5 kW hybrid system, 10 kWh battery, two kids, EV | "Am I actually saving? When should I run the washing machine? Will the battery last tonight?" | Dashboard, Ask Suryaa, Bills, Automation |
| **Rakesh, the family member** | Parent living in the same home, not technical | Simple status, outage info, voice/easy language | Simplified dashboard, alerts |
| **Meera, the installer / maintenance partner** | Runs a solar installation business | System health, inverter faults, warnings across customers, without private data | Installer view, diagnostics |
| **Volta admin / operator** | Internal support and operations | Platform health, AI usage, incidents, kill switches | Admin monitoring |

### B6. Roles inside the app

| Role | Can see | Can do |
|---|---|---|
| **Owner** | Everything | Everything, including approving automation and device actions |
| **Family member** | Dashboard, alerts, chat | Ask questions; no device control unless the owner allows it |
| **Installer** | System health, inverter details, warnings | Diagnose and maintain. **Cannot** see chat, preferences or bills |
| **Admin** | Platform-wide health | Monitoring, kill switches, support |

---

## PART C — FEATURE CATALOG (theory, customer language)

Status tags: **Live** = in the product · **Soon** = show as "Coming soon" badge only.

### C1. Onboarding — "Set up your sun in 3 minutes" (Live)
A friendly wizard that learns your system. Steps adapt to your system type, so nobody answers irrelevant questions.
1. **Your solar panels:** panel type (Monocrystalline, Polycrystalline, Thin-film, Bifacial), number of panels, system type (On-grid, Off-grid, Hybrid), location, average monthly bill (optional).
2. **Your inverter:** brand, system capacity in kW.
3. **Battery & backup** *(Off-grid and Hybrid only):* battery capacity in kWh, backup needed (~2 h, ~4 h, 8 h+), minimum reserve slider 5–50% ("never discharge below this").
4. **Grid & tariff** *(On-grid and Hybrid only):* meter type (Net metering, Gross metering, No export), sanctioned load, tariff type (Flat, Time-of-use, Slab-based), utility/DISCOM.
5. **Your appliances:** pick from Washing machine, Water heater/geyser, EV charger, Water pump, AC, Refrigerator. Mark any as **"Critical — never auto-off"** with a lock toggle.
6. **Review & finish:** summary card, edit links per section, "Start monitoring" CTA.
Helper text explains each system type (e.g. "Hybrid systems use a battery for backup and stay connected to the grid; the next steps ask about both").

### C2. Live Dashboard — "Your home, right now" (Live)
- **Live energy flow:** animated diagram of Sun → Battery → Home ← → Grid with moving particles; thickness = power.
- **Live snapshot tiles:** Solar generation (kW), Home consumption (kW), Battery % and charging/discharging, Grid import/export (kW), Self-sufficiency today (%), Savings today (₹).
- **Weather chip:** Sunny / Cloudy / Rain with today's solar outlook.
- **Data freshness badge:** "Live · updated 4 s ago" / "Data 12 min old" (amber) / "Offline" (red).
- **Activity log:** human-readable timeline ("11:42 Battery reached 100%, exporting surplus to grid").

### C3. Ask Suryaa — AI energy assistant (Live)
- Chat in plain language: *"Why is my bill high this month?"*, *"How long will my battery last tonight?"*, *"Is now a good time to run the washing machine?"*, *"What does error E04 on my inverter mean?"*
- **Answer card format (always the same, strong design pattern):**
  1. **Observation:** what Suryaa sees in your data.
  2. **Explanation:** why it is happening.
  3. **Recommendation:** what to do.
  4. **Estimated impact:** ₹ / kWh saved.
  5. **Data time & confidence:** "Based on data from 14:32 · High confidence".
- **"Show the numbers"** expandable: facts used, sources, which part of the system was checked.
- **Cited answers from your documents:** answers from your inverter manual or warranty show source chips ("Growatt manual · p.42"). If the answer isn't in your documents, Suryaa says so.
- **Suggested prompts** ("Try asking…") chips; follow-up chips after each answer.
- **Remembers your preferences:** "You prefer running the washing machine before 10 am."
- **Safe refusals:** off-topic or unsafe requests get a polite, clear decline.
- **Feedback:** thumbs up/down on every answer.
- Soon: Hindi, Marathi, Hinglish and voice; WhatsApp channel.

### C4. Insights & Forecast (Live)
- **Solar forecast, next 24 h:** expected generation curve with a confidence band (low / likely / high).
- **Battery plan for the day:** predicted battery % through the day; when it will be full, when it will hit reserve.
- **Best time to run appliances:** recommended windows for washing machine, geyser, pump, EV with ₹ saved vs running now.
- **Monthly comparison:** this month vs last month vs same month last year: generation, consumption, import, export, savings.
- **Import vs export, last 14 days:** paired bars.
- **Banked credits:** net-metering units banked with a progress bar ("128 units banked · worth ~₹1,050").

### C5. Bills & Tariff (Live)
- **Bill upload:** upload a PDF/photo of the electricity bill, or enter it manually. Volta reads the key fields and shows confidence per field for you to confirm.
- **Bill check:** compares your bill against what your system actually imported/exported, flags mismatches.
- **Tariff management:** energy charge (₹/unit), fixed charge (₹/month), export credit (₹/unit), tax (%), ToD slots.
- **Bill simulator / What-if:** "What if I add 2 kW more panels?" "What if I add a 5 kWh battery?" "What if I switch to time-of-use?" Shows new monthly bill, yearly savings and payback period.

### C6. Recommendations (Live)
- Proactive cards that appear on their own: *"Tomorrow is sunny. Run the geyser at 12:30 instead of 7 pm: save ~₹18."*
- Each card: title, reason, action, impact, **Accept / Dismiss / Remind me later**.
- **Recommendation history:** what was suggested, what you did, what it actually saved (explainable, auditable).

### C7. Automation — "Smart, but on your terms" (Live)
- **Automation modes** (one-tap selector):
  - **Manual:** Volta only informs; you do everything.
  - **Suggest:** Volta recommends; you act.
  - **Assisted:** Volta prepares actions; you confirm each one.
  - **Auto within rules:** Volta runs only the rules you approved.
- **Rule builder in plain language:** type *"When the battery is above 80% and it's sunny, run the geyser for 30 minutes."*
  1. Suryaa turns it into a clear visual rule: **WHEN / IF / THEN / LIMITS** blocks.
  2. **Safety check:** device exists, not a critical appliance, sane thresholds.
  3. **Conflict check:** warns if it clashes with another rule.
  4. **Dry run:** "Over the last 7 days this would have run 5 times, saving 6.2 kWh (~₹49)."
  5. **Approve** to activate. Pause, edit or delete any time.
- **Device actions from chat:** *"Turn off the pump."* → Suryaa shows a **confirmation card** (device, action, duration, battery impact) → **"Yes, turn it on / No, cancel."** Confirmations expire after 2 minutes for safety.
- **Kill switch:** always visible in the automation area; stops all automation instantly.
- **Safety layer badge:** "Deterministic safety checks apply before any device command."
- **Critical appliances are never switched off automatically.** Battery reserve is never crossed.

### C8. Alerts & System Health (Live)
- **Active alerts** with severity: High (red), Medium (orange), Low (silver). Title, description, time.
- **Anomaly detection:** under-performing panels, unusual consumption, battery degrading, inverter faults.
- **Energy balance check:** confirms sun + grid + battery = home load (data integrity).
- **Sensor & data source health:** each sensor online/stale/offline with last-seen time.
- **Outage & backup:** "Grid is connected, no outage detected." In an outage: backup hours left, essential loads protected first, simulate-outage button to rehearse.

### C9. Reports (Live)
- **Weekly and monthly reports**, written by AI from real numbers: generation, savings, best day, worst day, what changed, one recommendation.
- Delivered in-app and by email. Shareable summary card.
- Soon: carbon & savings certificate; "homes like mine" benchmark.

### C10. My Documents / Knowledge (Live)
- Upload inverter manuals, warranty cards, installation reports, bills.
- Suryaa answers from them with page citations. Documents are private to the household.

### C11. Notifications (Live)
- Channels: in-app (live), push, email.
- Per-type control: alerts, recommendations, reports, automation activity, outage.
- Quiet hours.

### C12. Privacy, Consent & Account (Live)
- **Consent management:** toggles for using data for recommendations, sharing with installer, AI memory of preferences, product improvement.
- **Installer & maintenance access:** grant/revoke; clear statement of what they can and can't see.
- **Download my data / Delete my account and data** (full erasure).
- Email verification, Google sign-in, password reset.

### C13. Admin Monitoring (Live, internal)
- Platform health tiles: active homes, live data rate, alerts today, AI questions today, AI cost today, average answer time.
- Global and per-feature **kill switches**, incident list.

### C14. Coming soon (badges only)
Multi-household (several homes in one account) · Multilingual & voice · WhatsApp assistant · Installer fleet console · Outage-preparedness auto pre-charge · Carbon certificate · Homes-like-mine benchmarks · Tariff change watcher.

---

## PART D — LANDING PAGE: 3D SCROLL STORY "THE SUN CORE"

### D1. Concept
One continuous 3D scene pinned behind the page. A **chrome sphere with a molten yellow-orange core** (the "Sun Core") floats on Obsidian black. As the user scrolls, the camera travels and the sphere transforms through seven chapters. Each chapter has text that fades/slides in on the left or right, while the 3D object does the storytelling. The scene **never fully stops**: in each chapter there's an idle loop (breathing glow, drifting particles, slow rotation) and it reacts to the mouse with a subtle parallax tilt.

**Mood references:** Apple AirPods Pro scroll pages, Tesla Powerwall, liquid-chrome + molten-metal renders, Nothing Phone product films.
**Materials:** polished chrome (reflecting a warm studio HDRI), frosted glass, molten emissive core, fine yellow light particles, thin silver line work.

### D2. Storyboard (scroll %, visual, copy)

| # | Scroll | 3D visual | Headline / copy | Motion |
|---|---|---|---|---|
| 0 | 0% (load) | Pitch black. A thin yellow horizon line draws left to right. The Sun Core rises from below the line, chrome shell catching light. | **Your sun, fully understood.** / Volta.ai is the AI energy co-pilot for solar homes. / [Get started] [Watch how it works] | Rise 1.6 s ease-out; core pulses 4 s loop; 200 particles orbit slowly. Scroll cue: small chrome chevron bouncing. |
| 1 | 0–14% | **Capture.** Camera pulls back; a grid of chrome solar panels unfolds like petals beneath the sphere. Light rays (yellow) stream from the core into the panels, which glow edge-lit. | **Every ray, counted.** / Volta reads your panels, inverter, battery and meter every second. | Panels flip in sequentially (stagger 40 ms). Rays intensify with scroll. Live counter "4.82 kW" ticks in mono font. |
| 2 | 14–28% | **Store.** Particles flow down into a translucent glass battery cylinder that fills with molten orange liquid, level rising with scroll. | **Stored for when it matters.** / Know exactly how many hours of backup you have, before the grid drops. | Liquid surface ripples; level % in mono beside it (62% → 100%). |
| 3 | 28–44% | **Think.** The core rises and cracks into a neural lattice: silver nodes and glowing orange connections. Chat bubbles orbit it. | **Meet Suryaa. Ask anything.** / "How long will my battery last tonight?" → "About 6 h 40 m at your usual evening load. Shift the geyser to 1 pm and gain 1.5 h." | Nodes pulse in waves; a typed chat answer appears in a glass card with the 4-part answer format. |
| 4 | 44–60% | **Act.** Lattice collapses into a minimalist chrome house (cutaway). Appliances light up one by one in yellow: geyser, washer, pump, EV. A lock icon glows on the fridge (critical). | **Runs your home. On your rules.** / Plain-language automations, previewed on last week's data, activated only when you approve. | Each appliance switches on with a soft click-glow; a rule card ("WHEN battery > 80% AND sunny → Geyser 30 min") snaps together block by block. |
| 5 | 60–74% | **Protect.** A silver hexagonal shield ring forms around the house; grid line flickers out (outage); house stays lit on orange battery flow. A large chrome **kill switch** toggle appears. | **Safe by design.** / Critical appliances are never switched off. Battery reserve is never crossed. One tap stops everything. | Grid line cuts with a red-to-silver flicker, shield ripples, kill switch flips with a satisfying spring. |
| 6 | 74–88% | **Save.** Energy streams convert into rising golden ₹ glyphs and a monthly bill that shrinks. Charts draw themselves in thin lines. | **Savings you can see.** / ₹2,340 saved this month · 87% self-powered · 128 units banked. | Counters count up; bill paper shrinks/folds; area chart draws left→right. |
| 7 | 88–100% | **Reform.** Everything is pulled back into the sphere, which shrinks to the Volta logo mark and sits above the final CTA. | **Let your sun think for you.** / [Create free account] [Talk to us] | Implosion with motion blur; logo settles with a gentle bounce; idle glow continues forever. |

### D3. Motion rules
- Scroll-scrubbed (animation follows the scroll position, reversible), smooth inertia scrolling.
- Durations: micro 150–250 ms, UI 300–450 ms, cinematic 800–1600 ms. Easing: `cubic-bezier(0.22, 1, 0.36, 1)` (out-expo feel).
- Text: fade + 24px rise, words revealed with a slight stagger, never more than 2 lines moving at once.
- Continuous ambient loop: core breathing (scale 1.00 ↔ 1.03, 4 s), particle drift, slow 0.05 rad/s rotation.
- Cursor: sphere tilts max 8°, specular highlight follows the pointer.
- **Reduced motion:** replace the scrubbed scene with 7 static rendered frames and simple fades.
- **Mobile:** lighter scene (fewer particles), shorter chapters, the same story.

### D4. Landing sections after the 3D story (normal scrolling)

1. **Trust strip:** "Works with leading inverters" + silver monochrome logo row (placeholder logos: Growatt, Solis, Luminous, Havells, Tata Power Solar, Sungrow as generic placeholders) + "Built for Indian DISCOMs & net metering".
2. **Feature grid "Everything your solar never told you"** (bento layout, 6 tiles):
   - Live energy flow: *See every watt, live.*
   - Ask Suryaa: *Plain answers with real numbers.*
   - Forecast: *Know tomorrow's sun today.*
   - Bills: *Upload a bill. Find the leaks.*
   - Automation: *Smart, but on your terms.*
   - Alerts: *Problems caught before they cost you.*
3. **"How Suryaa answers" explainer:** an annotated answer card showing Observation → Explanation → Recommendation → Impact → Data time. Copy: *"Numbers come from your system. Suryaa only explains them. If the data is old, it tells you."*
4. **How it works (3 steps):** Connect your system → Tell Volta about your home (3 min) → Get answers, savings and safe automation.
5. **Safety & privacy:** 4 pillars with chrome icons: You approve every action · Critical appliances locked · One-tap kill switch · Your data, your control.
6. **What-if simulator teaser (interactive):** slider "Add panels: +0 to +5 kW" → live-updating yearly savings and payback.
7. **Numbers band (example figures, clearly labelled as illustrative):** "Up to 30% more self-consumption" · "< 3 min setup" · "24×7 monitoring" · "0 actions without consent".
8. **For installers:** "Give your customers a smarter system. See health and faults, never private data." (Coming soon: fleet console.)
9. **Testimonials:** 3 cards with placeholder names, city, system size.
10. **FAQ:** Does Volta control my appliances without asking? · Which inverters are supported? · What if the internet goes down? · Is my data shared? · Does it work without a battery? · How accurate are the savings numbers?
11. **Final CTA band:** Sunrise gradient on black. *"Let your sun think for you."*
12. **Footer:** black, silver text, product / company / legal / social.

---

## PART E — APP SCREEN INVENTORY (content per screen)

Global app shell: left sidebar (dark Graphite), collapsible. Items: **Overview, Live Flow, Ask Suryaa, Insights, Bills, Automation, Alerts, Reports, Documents, Settings**. Top bar: home name + system chip ("5 kW Hybrid · Pune"), data-freshness badge, weather chip, notifications bell, Suryaa orb button (opens a chat drawer from anywhere), avatar. Mobile: bottom tab bar (Home, Flow, Suryaa, Automation, More) with the Suryaa orb as a raised centre button.

| # | Screen | Key content | Notable states |
|---|---|---|---|
| 1 | **Splash** | Sun Core logo animation, "Volta" wordmark | — |
| 2 | **Log in** | Email, password, "Continue with Google", forgot password, link to register. Split layout: form left, 3D Sun Core right | Wrong password, locked, loading |
| 3 | **Register** | Full name, email, password with strength meter, terms consent | Email already used |
| 4 | **Verify email** | "Check your inbox" illustration, resend timer, change email | Verified success |
| 5 | **Forgot / reset password** | Email → code/link → new password | Expired link |
| 6–11 | **Onboarding steps 1–6** | See C1. Top progress bar with 6 labelled steps (skipped steps shown greyed with "Not needed for On-grid"). Right panel: a live 3D/illustrated preview of the home updating as the user answers (panels appear, battery appears, appliances appear) | Validation, back/continue, save & exit |
| 12 | **Overview dashboard** | Greeting ("Good afternoon, Anika. The sun's doing the heavy lifting today."), 6 snapshot tiles, mini energy flow, Suryaa insight card of the day, recommendations (2), forecast sparkline, savings this month, alerts preview, activity log | First-day empty state, stale data, offline |
| 13 | **Live energy flow** | Full-screen animated flow diagram (Sun, Battery, Grid, Home, plus appliance branches), live kW on each line, battery ring, toggle Sunny/Cloudy weather overlay, timeline scrubber for "today replay" | Night mode (no solar), outage mode |
| 14 | **Ask Suryaa (chat)** | Left: conversation history. Centre: chat with 4-part answer cards, "Show the numbers" drawer, citation chips, follow-up chips. Right: context panel (live snapshot, what Suryaa checked). Composer with suggested prompts | Thinking (orb animation + "Checking battery and weather…" steps), refusal, stale-data warning, error |
| 15 | **Device action confirmation (modal/card in chat)** | Device icon, action, duration, impact on battery, safety checks passed list, 2-min countdown ring, "Yes, turn it on" / "No, cancel" | Blocked (reason shown: "Fridge is critical"), expired |
| 16 | **Insights** | Solar forecast 24 h with confidence band, battery plan curve, best-time-to-run cards per appliance, monthly comparison, import vs export 14 days, banked credits | No history yet |
| 17 | **Bills** | Bill upload dropzone (PDF/photo) or manual entry; extracted fields with confidence chips and edit; bill check result; bill history list | Low-confidence fields highlighted, mismatch found |
| 18 | **What-if simulator** | Sliders: add panels kW, add battery kWh, tariff type; outputs: new monthly bill, yearly savings, payback years; before/after bar chart | — |
| 19 | **Automation: modes & rules** | Mode selector (4 cards), kill switch (large, top-right), rule list (name, plain-language sentence, status toggle, last run, savings), "+ New rule" | Kill switch on (whole area dimmed with banner "All automation stopped") |
| 20 | **Rule builder** | Step 1: plain-language input. Step 2: visual WHEN / IF / THEN / LIMITS blocks. Step 3: safety & conflict checks. Step 4: dry-run chart (7 days, fire markers, kWh & ₹). Step 5: approve | Conflict warning, validation error |
| 21 | **Recommendations** | Active cards (Accept/Dismiss/Later), history table with outcome and actual savings | All caught up |
| 22 | **Alerts & health** | Active alerts by severity, anomaly cards with mini chart, energy balance check, sensor health table, outage & backup card + "Simulate outage" | No alerts ("All systems healthy") |
| 23 | **Outage mode (takeover)** | Black + orange critical theme: backup time left (big countdown), essential loads running, non-essential paused, battery curve | Grid restored |
| 24 | **Reports** | Weekly/monthly report cards; report detail: story-style summary, key numbers, best/worst day, recommendation; share/download | Generating |
| 25 | **Documents** | Upload area, document list (type, brand, pages, date), "Ask about this document" | Processing, failed |
| 26 | **Settings: Profile & home** | Name, email, password, home details, re-run onboarding sections | — |
| 27 | **Settings: Tariff** | Energy charge, fixed charge, export credit, tax, ToD slots editor | — |
| 28 | **Settings: Notifications** | Channel toggles per type, quiet hours | — |
| 29 | **Settings: Roles & access** | Role cards (Owner, Family, Installer, Admin), invite member, installer access grant/revoke with "can see / can't see" lists | — |
| 30 | **Settings: Privacy & consent** | Consent toggles with descriptions, download my data, delete account (danger zone with typed confirmation) | — |
| 31 | **Admin monitoring** | Platform tiles, live data rate chart, AI usage & cost, incidents, kill switches per feature | Incident active |
| 32 | **Multi-household (Soon)** | Home switcher teaser with "Coming soon" | — |

---

## PART F — MICROCOPY LIBRARY

**Greetings:** Good morning, Anika. Sun's up, panels are warming up. / Good afternoon. You're running 92% on sunshine right now. / Good evening. Battery at 78%, enough for about 7 hours.

**Suggested prompts:** How much did I save this week? · Will my battery last tonight? · Best time to run the washing machine today? · Why did I import from the grid at noon? · Is my system performing normally? · What does error E04 mean? · What if I add a 5 kWh battery?

**Thinking states (Suryaa):** Reading your live data… · Checking battery and weather… · Comparing with last week… · Writing your answer…

**Freshness:** Live · updated 3 s ago · Data is 12 min old, so answers may be less precise · Can't reach your inverter. Showing last known data from 09:14.

**Empty states:** No alerts. Your system is healthy. · No rules yet. Describe one in plain words and Suryaa will build it. · Reports appear after your first full week.

**Safety:** This appliance is marked critical and will never be switched off automatically. · This would drop your battery below your 20% reserve, so Suryaa won't do it. · Confirmation expired for your safety. Ask again to continue. · All automation stopped. Turn the kill switch off to resume.

**Refusal:** I can help with your home's energy, solar, bills and appliances. That one's outside what I can do.

**CTA labels:** Get started · Start monitoring · Ask Suryaa · Run dry test · Approve rule · Yes, turn it on · No, cancel · Simulate outage · Upload bill.

---

## PART G — COMPONENT & DATA-VIZ GUIDE

- **Stat tile:** label (12px Steel, uppercase, +4% tracking), value (32px mono, white), unit (14px Steel), delta chip (▲ 12% vs yesterday), tiny sparkline. Active/live tiles get a 1px orange top border glow.
- **Energy node:** circular chrome ring; inner icon; colour by energy type; live value under it.
- **Flow lines:** 2–6px width by power, animated dashes/particles in the energy colour, direction arrows.
- **Battery ring:** 270° arc, orange fill, reserve threshold marked as a silver tick with label.
- **Answer card:** glass card; 4 labelled sections with small icons (eye, lightbulb, arrow-right, ₹); footer with data time + confidence pill + 👍👎 + "Show the numbers".
- **Rule blocks:** WHEN (silver), IF (yellow), THEN (orange), LIMITS (steel outline); connected by a thin line like a circuit.
- **Confirmation card:** orange border, countdown ring, safety checklist with ticks.
- **Kill switch:** large pill toggle, chrome thumb, label "Automation ON/STOPPED". When stopped, thumb turns red-orange and the page gets a banner.
- **Alerts:** left border by severity (red / orange / silver), dot, title, description, time (mono).
- **Charts:** thin 1.5px lines, gradient area fills (Yellow for solar, Orange for battery, Silver for grid, White/Black for load), forecast as dashed line + soft band, grid lines at 6% opacity, mono axis labels, rich hover tooltip.
- **Buttons:** Primary (Sunrise gradient, black text, 14px radius, glow on hover), Secondary (chrome outline), Ghost (text + arrow), Danger (red outline, used only in danger zone).
- **Accessibility:** WCAG AA contrast (never yellow text on white, so use black on yellow), focus ring 2px orange + 2px offset, never rely on colour alone (icons + labels for severity), tap targets ≥ 44px.

---

## PART H — SAMPLE DATA FOR MOCKUPS

| Field | Value |
|---|---|
| User | Anika Sharma · Pune, Maharashtra |
| System | 5 kW Hybrid · 12 × Monocrystalline panels · Growatt inverter |
| Battery | 10 kWh · reserve 20% · currently 78% · charging +1.2 kW |
| Live | Solar 4.82 kW · Home 2.10 kW · Grid export 1.52 kW |
| Today | Generated 21.4 kWh · Self-powered 87% · Saved ₹186 |
| Month | Saved ₹2,340 · Imported 64 kWh · Exported 182 kWh · 128 units banked |
| Tariff | ₹8.50/unit · fixed ₹150/mo · export credit ₹3.20/unit · ToD peak 18:00–22:00 |
| Appliances | Geyser 2 kW · Washer 0.5 kW · Pump 1 kW · AC 1.5 kW · EV charger 3.3 kW · Fridge (critical) |
| Alert examples | High: "Inverter fault E04 · 10:12" · Medium: "Panel string B 18% below expected" · Low: "Weather sensor stale for 25 min" |
| Recommendation | "Run the geyser at 12:30 instead of 19:00 · Save ~₹18 today" |
| Rule | "When battery > 80% and sunny, run geyser for 30 min · max once a day" · Dry run: fired 5× in 7 days, 6.2 kWh, ₹49 |

---

## PART I — PER-SCREEN PROMPTS (use after the master prompt)

**I1. Landing hero + 3D scroll story**
```text
Design the Volta.ai landing page, desktop 1440 wide, dark Obsidian (#0A0A0B).
Build the "Sun Core" 3D scroll story from Part D: a chrome sphere with a molten
yellow-to-orange core, 7 pinned chapters (Capture, Store, Think, Act, Protect,
Save, Reform) with the exact headlines and copy given. Show each chapter as a
frame with annotations for the scroll position, 3D state and motion. Then design
the sections from D4 below it. Use Space Grotesk for display, Inter for body,
JetBrains Mono for numbers. Primary CTA uses the Sunrise gradient #FFC72C→#FF6A13
with black text. Also give the mobile 390 version.
```

**I2. Onboarding wizard**
```text
Design the 6-step Volta onboarding wizard (Part C1) in dark mode. Left: form card
with step title, helper text and inputs (segmented controls for system type, a
slider for battery reserve 5–50%, appliance tiles with a "Critical — never
auto-off" lock toggle). Top: 6-step progress bar; skipped steps shown muted with
"Not needed for On-grid". Right: an illustrated/3D home preview that updates as the
user answers. Include the Review step. Desktop + mobile.
```

**I3. Overview dashboard**
```text
Design the Volta Overview dashboard (Part E #12) in dark mode and light mode.
Sidebar, top bar with freshness badge and weather chip, greeting, 6 stat tiles
using Part H data, mini animated energy flow (Solar=yellow, Battery=orange,
Grid=silver, Home=white), "Suryaa's insight" card in the 4-part answer format,
2 recommendation cards with Accept/Dismiss, 24 h forecast sparkline, alerts
preview, activity log. Enterprise-grade, calm, premium, glass cards on black.
```

**I4. Ask Suryaa chat**
```text
Design the Ask Suryaa chat screen (Part C3, E #14). Three columns: history, chat,
context panel. Show a user question "Will my battery last tonight?" and an answer
card with Observation / Explanation / Recommendation / Estimated impact / Data
time + confidence, a "Show the numbers" expanded drawer, citation chips, follow-up
chips, and the Suryaa orb thinking state with step text. Include an inline device
confirmation card with a 2-minute countdown ("Yes, turn it on" / "No, cancel").
```

**I5. Automation & rule builder**
```text
Design the Automation screen (Part C7, E #19–20): 4 mode cards (Manual, Suggest,
Assisted, Auto within rules), a large chrome kill switch, rule list. Then the
5-step rule builder: plain-language input → visual WHEN/IF/THEN/LIMITS blocks →
safety & conflict checks → 7-day dry-run chart with fire markers and ₹ saved →
Approve. Also show the "All automation stopped" kill-switch state.
```

**I6. Alerts, health & outage**
```text
Design Alerts & Health (Part C8, E #22) and the Outage mode takeover (E #23).
Severity-coded alert list, anomaly cards with mini charts, energy balance check,
sensor health table, outage card with "Simulate outage". Outage takeover: black
with orange, huge backup-time countdown, essential loads running, non-essential
paused, battery curve to reserve.
```

**I7. Bills, what-if & insights**
```text
Design Bills (upload + extracted fields with confidence + bill check), the What-if
simulator (sliders → new bill, yearly savings, payback) and Insights (24 h solar
forecast with confidence band, battery plan, best-time-to-run cards, monthly
comparison, import vs export 14 days, banked credits). Use Part H data.
```

**I8. Settings, privacy & admin**
```text
Design Settings: Tariff, Notifications (channels × types matrix, quiet hours),
Roles & access (role cards, installer can-see / can't-see lists), Privacy &
consent (toggles, download data, delete account danger zone), and the internal
Admin monitoring dashboard (platform tiles, AI usage & cost, incidents, feature
kill switches). Keep the same design system.
```

**I9. Design system sheet**
```text
Create the Volta design-system sheet: colour tokens (Part A) for dark and light,
type scale, spacing, radii, elevation/glass, buttons, inputs, segmented controls,
sliders, toggles, kill switch, stat tile, energy node, flow line, battery ring,
answer card, rule blocks, confirmation card, alerts, toasts, charts, empty,
loading (skeleton + Suryaa orb), error and stale-data states.
```
