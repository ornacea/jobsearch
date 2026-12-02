---
name: humanizer-candidature
description: "Audit and fix AI tells in the user's CV summaries, cover letters (Lettre / Cover Letter) and recruiter emails, FR and EN, in the formal register of an application. Use from the pipeline (verificateur, step 3) or when the user asks to humanize, de-AI or check a CV, a lettre de motivation or a recruiter message. Not for LinkedIn posts or comments (use linkedin-humanizer), not for beating AI detectors."
---

# Humanizer candidature

Goal: the text reads as written by a professional who writes fast and plainly, with facts. Not to fool a detector.
Light by design: this file only. Do not load `linkedin-humanizer` or its references.

## Modes
- `audit` (default from the pipeline): list problems, change nothing. Output: `OK`, or numbered lines `<where> : "<extract>" → <tell> → <fix in a few words>`, worst first.
- `fix`: apply the fixes, keep every fact, figure and name, then list briefly what changed.

## Voice (read `.claude/references/voice-profile.md` section 1 and 5 if not already in context)
Short sentences, one idea each, first person, concrete numbers. FR closing: key `cloture` of `Recherche/pipeline/utilisateur.json`. Plain, never lyrical. A limit is stated plainly, not dressed up.

## Tells to flag (single hit = flag)
**FR – formules de lettre type** : « C'est avec un (vif) intérêt que », « Fort de mon expérience », « Riche de », « Je me permets de », « Je suis convaincu que mon profil », « correspond pleinement à mes aspirations », « n'hésitez pas à », « je reste à votre entière disposition », « mettre mes compétences au service de », « relever de nouveaux défis », « accompagner X dans ses objectifs », « performance durable », « dans un contexte de », « véritable », « au cœur de », « levier », « ADN », « pierre angulaire », « incontournable », « dynamique ».
**EN – template letter** : "I am writing to express my interest", "I am excited/thrilled to", "passionate about", "proven track record", "results-driven", "I am confident that", "leverage", "spearhead", "foster", "robust", "seamless", "synergy", "dynamic", "in today's fast-paced", "I would welcome the opportunity", "hit the ground running", "value-add".
**Structures (both languages)** :
- triads (« clair, concis et efficace » / "people, process and performance") – one natural triad per page at most;
- negative parallelism (« ce n'est pas X, c'est Y » / "not just X but Y");
- reveal bridges (« Résultat ? », « La clé ? » / "The result?");
- every bullet of identical length or all starting with the same verb form;
- three paragraphs in a row of the same length;
- more than one em/en dash per page; a colon after every bullet theme on all bullets;
- generic sentence that could go to any company (test: swap the company name – still true? → flag).
**CV specific** : summary opening on adjectives (« Leader orienté résultats », "Results-driven transformational leader"); empty adjectives ("strong", "proven", "solide", "reconnu"); a skill listed without proof anywhere in the CV; figures rounded differently from the sources.

## Never flag
Facts and figures from the sources, company and product names, technical terms (ERP, KPI, SLA), the closing formula from the voice profile, the user's own sentence about why this company (keep as written, even if imperfect), the formal French typography of a letter (« », espaces insécables).

## Fix rules
Replace a tell with a fact or delete it; never with another adjective. Keep length within ±10 %. Keep the structure chosen for the letter.
