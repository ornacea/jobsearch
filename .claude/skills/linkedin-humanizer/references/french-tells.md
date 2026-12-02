# French Tells — FR layer for Pass 1 (SCRUB) and audit mode

Load this file when the input is in French (see "Language detection" below). It adds the French equivalents of the strict-tier catalogs in `scrub-rules.md` and a French typography pass. Same philosophy as V3: vocabulary is scored **by density per paragraph** with `score_paragraph()` from `scrub-rules.md`, structural patterns that are always scrubbed stay single-hit, and Pass 4 (over-correction guard) applies unchanged.

Evidence tier: [blog] for everything in this file. No peer-reviewed French corpus exists yet; the lists are the overlap of several 2025-2026 French practitioner guides (iaSignal, cours-ndrc, prompt-inspiration, Loumina, Projet Voltaire) and of the Wikipedia "Signs of AI writing" taxonomy that French Wikipedia relies on since its September 2026 ban on AI-written articles. Treat a single hit as English-level noise: one marker is French, three in a paragraph is a signature.

## Contents

- Language detection and what still applies from the English catalogs
- A. Installation openers (single hit = delete)
- B. Vocabulary (density-scored)
- C. Mechanical connectors (density-scored)
- D. Structures (single hit or post-level count)
- E. Closers (single hit = fix)
- F. French typography (scope-dependent)
- Preserve these (do not scrub in French)
- Regex patterns

---

## Language detection and what still applies

Treat the text as French when at least 8% of its tokens are French function words (`le, la, les, des, du, une, est, et, que, qui, pour, dans, pas, sur, avec, nous, vous, je, j'`). For a mixed post, apply each layer to the paragraphs in its language.

For a French text:
- **Still applies from `scrub-rules.md`:** FORENSIC tier (tool markers, cutoff disclaimers, templates), em dash density, rule of three, Pass 2 rhythm rules (fragment runs, staccato, one-word paragraphs), Pass 3 fingerprints and forbidden insertions, Pass 4 guard.
- **Readability target:** the Flesch >55 target in Pass 2 is calibrated for English. For French use Kandel-Moles (`207 - 1.015 × words/sentence - 73.6 × syllables/word`) with the same >55 threshold, or skip the number and keep the "reads machine-flat?" check.
- **Replaced by this file:** the English vocabulary, LinkedIn-layer, reveal-bridge, negative-parallelism and cliché opener/closer lists. Running English regexes on French text only produces false negatives.
- French sincerity announcements to strip in Pass 3, with the same rule as in English (keep the flat fact, drop the frame): « pour être honnête », « soyons honnêtes », « je vais être franc », « je vais vous dire la vérité », « avis impopulaire : », « j'ose le dire ».

## A. Installation openers (single hit = delete, open on the point)

Preambles that delay the claim. Delete the clause and let the next sentence carry the paragraph.

- « Dans un monde où… », « Dans un monde en constante évolution », « À l'ère du numérique / de l'IA… », « Dans le paysage actuel… », « Dans le contexte actuel… »
- « Il est important de noter que… », « Il convient de souligner / noter que… », « Il est essentiel de comprendre que… », « Force est de constater que… »
- « Plongeons dans… », « Voici X éléments clés / leçons / conseils… », « Parlons de… », « Aujourd'hui, je veux vous parler de… »

## B. Vocabulary (density-scored)

Count hits per paragraph with `score_paragraph()`. 3+ = rewrite the paragraph, 2 = replace the weakest, 1 = leave. Never swap for a synonym from the same list (« optimiser » → « maximiser » is not a fix). The fix is the concrete effect: « permet d'optimiser la productivité » → « fait gagner 40 minutes par semaine sur la relecture ».

- **Catch-all verbs:** tirer parti de, capitaliser sur, exploiter (figurative), favoriser, cultiver, encourager, mettre en avant, mettre en lumière, valoriser, souligner, susciter, optimiser, enrichir, naviguer (figurative), accompagner (as a vague service verb), impulser, fédérer, insuffler, booster.
- **Inflated adjectives:** crucial, essentiel, indispensable, incontournable, central, clé (attributive: « un enjeu clé »), pivot, dynamique, vibrant, robuste, holistique, précieux, pérenne, sophistiqué, ingénieux, inédit, véritable (as an intensifier: « un véritable levier »).
- **Adjective pairs (single hit = keep one):** « robuste et fiable », « efficace et efficient », « clair et concis », « simple et efficace », « rapide et fiable ».
- **-ment adverbs used as stress:** notamment, essentiellement, particulièrement, véritablement, fondamentalement, indéniablement, incontestablement.
- **Worn metaphors:** pierre angulaire, au cœur de, tisser des liens, franchir un cap, fil conducteur, levier (« un levier de croissance »), jalon, ADN (« dans notre ADN »), boussole, feuille de route (figurative), écosystème, synergie, catalyseur.
- **Euphemistic optimism:** « défi à relever » for a problem, « opportunité d'apprentissage » for a failure, « l'avenir s'annonce prometteur », « ouvrir la voie », « relever les défis de demain ». Name the problem plainly.
- **Overwritten emotion** (more common in narrative posts): « un instant suspendu », « une promesse silencieuse / murmurée », « vibrant » for a feeling, « comme si le temps s'était figé ». Replace with the concrete gesture, sound or duration.

## C. Mechanical connectors (density-scored, counted with B)

Additive connectors that stack without linking: « en outre », « de plus », « par ailleurs », « qui plus est », « cela étant dit », « dans cette optique », « dans ce cadre », « à cet égard ». School-style signposting « tout d'abord… ensuite… enfin… » counts as one marker per occurrence of the sequence.

Fix: a connector that turns the argument (« or », « pourtant », « donc », « sauf que », « en réalité », « résultat » only as a noun, not as a reveal), or no connector at all.

## D. Structures

Single hit = scrub (these are in the `always` group of `score_paragraph()`):
- **Negative parallelism, all French forms:** « ce n'est pas X, c'est Y », « il ne s'agit pas (seulement) de X, mais de Y », « non pas X, mais Y », « pas seulement X, mais aussi Y », « plus qu'un X, un Y », « moins X que Y » used as a reveal, « X ? Non. Y. ». Rewrite as two plain declaratives, flag for the user (meaning needs human judgment).
- **Reveal bridges:** « Résultat ? », « Résultat : » opening a line, « La clé ? », « Le secret ? », « La vérité ? », « Le plus fou ? », « Ma conclusion ? », « Voici pourquoi : », « Voici ce que j'ai appris : ». Delete the bridge; the next sentence was the point.

Post-level counts:
- **Triads:** « clair, concis et efficace ». Same rule as English: one natural triad stays, stacked or perfectly parallel ones and any third triad get scrubbed.
- **Anaphora by template:** three consecutive lines starting with the same word (« Moins de… Moins de… Moins de… ») = scrub one, unless the author's profile marks anaphora as a quirk.
- **Uniform paragraphs:** every paragraph 3-4 sentences of the same length = Pass 2 fix on one paragraph, not all.
- **Academic semicolon:** more than one « ; » in a LinkedIn post = replace the excess with a period or a comma.

## E. Closers (single hit = fix)

« En conclusion », « Pour conclure », « Pour résumer », « En résumé », « En somme », « En définitive », « N'hésitez pas à… » (commenter, partager, me contacter), « J'espère que ce post vous a plu / inspiré », « Et vous, qu'en pensez-vous ? », « Qu'en pensez-vous ? » alone, « Partagez si… », « Identifiez quelqu'un qui… ».

Fix: end on the fact, on a reservation, or on a specific question tied to the post.

## F. French typography (scope-dependent)

French AI output is typographically perfect: Imprimerie nationale rules applied on every character. Few people type that on an AZERTY keyboard in a LinkedIn composer, so perfect typography in an informal post reads as pasted from a chat. In a formal document it reads as normal.

**Scope:**
- **Informal scope (default for this skill):** LinkedIn posts, comments, replies, DMs, emails written as messages. Apply the normalization table below.
- **Formal scope:** CV, cover letter (`Lettre`), interview notes, reports, anything produced by `candidature` or `prep-entretien`. French typography is expected there. **Skip this section entirely.**

**Normalization table (informal scope):**

| Character | AI default | Normalize to | Why |
|---|---|---|---|
| Narrow no-break space U+202F, no-break space U+00A0 before `: ; ! ? »` and after `«` | always present | plain space U+0020 | The invisible character is the copy-paste trace. A plain space before `: ; ! ?` stays: it is correct French and people type it. |
| Spaced em dash ` — ` | frequent (« tiret ChatGPT ») | cap at 1 per post; excess → comma, colon or parentheses, never a period | Same density rule as `em_dash_excess()`; in French the spaced cadratin is the most cited single tell. Zero is fine too. |
| Spaced en dash ` – ` between clauses | frequent | same as em dash, counted in the same cap | Word autocorrects `-` into `–`, so one is human; several are not. |
| Curly apostrophe `’` | always | straight `'` | AZERTY default. |
| French guillemets `« »` | always | straight `"…"` for informal quotes; keep `« »` only for a real quotation of someone's words | Perfect guillemets around a single word or a concept are the tell. |
| Ellipsis character `…` | always | three dots `...` | Keyboard default. |
| Bold via Unicode math letters (𝗕𝗼𝗹𝗱) | sometimes | plain text | Also hurts accessibility and search. |

**Do not degrade correct spelling** (Pass 4 guard applies): keep accented capitals (« À », « État », « Évidemment »), the ligature « œ » (cœur, œuvre), and correct agreement. Some guides list these as tells; removing them introduces spelling errors, which is the "writing slightly worse on purpose" fingerprint. Only invisible spacing characters and punctuation glyphs are normalized.

## Preserve these (do not scrub in French)

- Domain vocabulary that is precise, not inflated: « ROI », « marge brute », « délai de paiement », « dans le cadre de » in a formal B2B context.
- The author's own quirks recorded in `voice-profile.md` (an anaphora, a recurring phrase, a hashtag habit).
- The passé composé / présent alternation of a narrative post: it is the normal French storytelling tense system, not a rhythm tell.
- « vous » address and formal register: a professional French audience expects it; do not "casualize" into « tu ».

## Regex patterns

Same conventions as `audit-ai-tells.md`: compile with `re.I`; inline flags only at position 0. French verbs need conjugation coverage, so stems end in `\w*`. `(?:e|é)` absorbs missing accents.

```python
import re

# ['’] accepts both apostrophes: AI text arrives with curly ones before the typography pass.
FR_SINGLE_HIT = {
    "fr_opener": r"\b(?:dans un monde (?:où|en constante)|à l'ère (?:du|de l')|dans le (?:paysage|contexte) actuel|il est (?:important|essentiel|crucial) de (?:noter|souligner|comprendre)|il convient de (?:noter|souligner)|force est de constater|plongeons dans)\b",
    "fr_neg_parallel": r"(?:\bce n['’]est pas\b[^.!?\n]{1,80}?,\s*c['’]est\b|\bil ne s['’]agit pas (?:seulement |uniquement )?de\b[^.!?\n]{1,80}?\bmais\b|\bnon pas\b[^.!?\n]{1,60}?\bmais\b|\bpas seulement\b[^.!?\n]{1,60}?\bmais (?:aussi|également)\b|\bplus qu['’]une? \w+,\s*une? \w+)",
    "fr_reveal_bridge": r"(?m)^\s*(?:résultat|la clé|le secret|la vérité|le plus fou|ma conclusion)\s*[?:]",
    "fr_closer": r"\b(?:en conclusion|pour conclure|pour résumer|en résumé|en somme|en définitive|n['’]hésitez pas à|j['’]espère que (?:ce|cet) (?:post|article)|qu['’]en pensez-vous\s*\?)",
    "fr_sincerity": r"\b(?:pour être (?:honnête|franc)|soyons honnêtes|je vais être (?:franc|honnête)|avis impopulaire\s*:)",
}

FR_DENSITY = {
    "fr_verb": r"\b(?:tir\w* parti|capitalis\w* sur|favoris\w*|cultiv\w*|mett\w* en (?:avant|lumière)|valoris\w*|suscit\w*|optimis\w*|enrich\w*|navigu\w*|impuls\w*|fédér\w*|insuffl\w*|boost\w*)\b",
    "fr_adj": r"\b(?:crucia(?:l|le|ux|les)|essentiel(?:le)?s?|indispensables?|incontournables?|robustes?|holistiques?|précieu(?:x|se|ses)|pérennes?|véritables?|inédit(?:e|s|es)?|dynamiques?|vibrant(?:e|s|es)?)\b",
    "fr_adverb": r"\b(?:notamment|essentiellement|particulièrement|véritablement|fondamentalement|indéniablement|incontestablement)\b",
    "fr_metaphor": r"\b(?:pierre angulaire|au cœur de|tiss\w* des liens|franchi\w* un cap|fil conducteur|levier|jalon|(?:notre|son|leur) ADN|écosystème|synergies?|catalyseur)\b",
    "fr_connector": r"\b(?:en outre|de plus|par ailleurs|qui plus est|cela étant dit|dans cette optique|à cet égard)\b",
    "fr_euphemism": r"\b(?:défis? à relever|opportunité d['’]apprentissage|ouvr\w* la voie|s['’]annonce prometteu\w*)\b",
}

# Typography (informal scope only).
FR_TYPO = {
    "nbsp": r"[  ]",
    "curly_apostrophe": r"’",
    "ellipsis_char": r"…",
    "spaced_dash": r"\s[—–]\s",
    "guillemets": r"«\s?[^»]{1,40}\s?»",   # short « » spans: likely a concept in quotes, not a real quotation
}

# Add the French single-hit groups to the "always" list of score_paragraph():
#   always = [h for h in hits if h[0] in ("reveal_bridge", "neg_parallel", "sincerity_marker",
#                                         "fr_neg_parallel", "fr_reveal_bridge", "fr_sincerity")]
```
