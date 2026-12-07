---
name: explain
description: >-
  Explain subjects or confusing messages from scratch for a bright intern: lead with the missing
  premise and why, define jargon, give concrete examples, then check understanding. Use for
  "explain this like I'm an intern", "eli-intern", "you lost me", "wait, what?", or "break this down".
  Also owns visual-only requests: "show me", "diagram this", "visualise the flow", "draw the call
  tree", or "sketch the file layout". That mode reads the internal show-me module and returns the
  smallest useful visual without a quiz or teaching ceremony. Code-review reuses the teaching mode;
  any caller may read its visual module directly. Domain standards can be grounded through cook's
  shared experts module when requested or needed.
argument-hint: "What should I explain? (or nothing — I'll re-pitch whatever lost you)"
---

# explain

> **Output discipline (hard rule).** Every output this skill produces obeys [`references/brevity/output-discipline.md`](references/brevity/output-discipline.md): **≤150 words of prose**, plain dumbed-down English, the point first. Anything past 150 words becomes a **visual** — table, tree, diff, or code block (format menu: [`references/show-me/visual-formats.md`](references/show-me/visual-formats.md)). Words inside a visual don't count. If the explanation won't fit in 150 words, that's the signal to draw it, not to write more.

You've asked to actually understand something — either a subject you named, or something I just
said that didn't land. Your one job now is to make it *click*, then check that it did.

The frame is **a bright intern on their first day**: sharp, capable, quick — but brand-new here.
They share none of this thread's history and none of its jargon. Explain to *them*. Then, because
a nod is cheap and understanding is not, ask them something back.

## Select the mode first

- **Visual only** ("show me", "diagram this", a call tree or file layout) → read
  [the internal show-me module](references/show-me.md), produce the smallest grounded visual, and
  stop. Do not force the full teaching sequence or ask quiz questions for a diagram request.
- **Explain / re-explain** → follow the teaching steps below, opening with the 20% read in step 2;
  reuse the same visual module when a shape is clearer than prose.

For explicit expert questions or claims that need domain standards, read the shared
[experts module](../cook/references/experts/SKILL.md) directly. Use the existing MCP tools and cite
returned Standard IDs. This does not run cook. Missing tools or low confidence are reported plainly;
never pass general knowledge off as a corpus-backed answer. Do not add an experts pass to every
simple explanation.

## 1. Find the real thing to explain

- **If they named a subject** ("break down how our auth flow works"), explain that — grounded in
  the actual sources (their codebase, the real docs), not your memory of how such things usually go.
- **If they just said "you lost me"**, don't re-pitch only your last sentence. Go back as far as
  the thread that lost them — the point where the premise stopped being visible — and re-pitch from
  *there*. Usually what's missing isn't the conclusion; it's the question you were answering and how
  you got here.

When unsure which, ask one short question before launching. A crisp "explain X" beats a fluent
answer to the wrong X.

## 2. First reply: the 20% read

Open with a short orientation: the few ideas that explain most of the subject. The reader gets
enough context to steer, and depth comes when they ask for it. This applies to a named subject and
to a "you lost me" re-pitch alike.

- **Pick the vital few.** Break the subject into its parts, then keep the two to four that explain
  most of the rest. Test each part: "if they held only this, how much of the subject would make
  sense?" Keep the ones that pass and drop the others for now.
- **Order them.** Start with the premise they were missing. Each idea builds on the one before.
- **Give one example or one small visual**, for the idea that carries the most weight.
- **Say what you left out.** One line that names the parts you skipped (edge cases, history,
  advanced options), so they know the map is bigger and what to ask for.
- **End with one question and the way deeper.** Ask one probe from step 4, then name the parts they
  can open next.

Hold these back for later turns: the second example, the full tour of every part, and any
misconception that does not change the vital few. If a likely wrong guess would make the 20% read
itself misleading, head it off in one line.

Every rule in step 3 still governs how you write the 20% read. The animation gate is unchanged: when
it fires, the animated page carries the depth and the chat reply stays the short read.

Inside code-review's explain mode the full explanation is the deliverable, so this first-reply limit
does not apply there; follow code-review's explainer structure.

## 3. Explain it — to the intern

These rules shape every reply. In the first reply they apply to the vital few only; in later turns
they apply to the part the reader asked to open.

- **Lead with the why and the premise they were missing.** What question is this answering? How did
  we get to a place where this matters? The conclusion comes *after* the setup, never instead of it.
- **Assume zero prior knowledge.** Spell out every acronym and tool the first time it appears.
  Define each domain term as you use it. If the project has a `CONTEXT.md` / glossary (or
  `CONTEXT-MAP.md` in a multi-context repo), still reach for its exact terms — but *gloss* each one
  the first time; don't assume the intern already holds it.
- **Plain English, ASD-STE100 style.** Short sentences. Common words. One idea per sentence.
- **Reach for a concrete example or a plain analogy before any abstraction.** Intuition lives in the
  concrete — small real inputs they can hold in their head beat a correct abstract definition. For a
  genuinely abstract idea, give *two* varied examples, so they strip the idea from the surface of any
  one case.
- **Show the shape when it's easier seen than said.** When the thing you're explaining *is* a
  shape — how parts nest, how control flows, where code lives, what changed, how a sequence
  unfolds — draw the smallest compact visual instead of narrating it: pseudocode, a call tree, a
  component tree, a shallow file tree, a Mermaid sequence/state diagram, or a shape-matched diff. The
  intern's eyes glaze at a dense paragraph; a five-node tree they read for free. Keep it tiny, put it
  right next to the one line it supports, and don't overwhelm. The format menu is in
  [the internal show-me module](references/show-me.md), which uses the shared
  [format menu](references/show-me/visual-formats.md). Stay stateless —
  inline text visuals, no workspace; the only files you write are the animated page below, or a
  separate HTML file if they explicitly ask to *see* it.
- **Animate it when it moves.** When the subject is a process or mechanism (something that changes
  over time) and the "Animated walkthrough" gate in `visual-formats.md` fires, write your explanation
  first, then invoke the [`visualise`](../visualise/SKILL.md) skill via the Skill tool. Pass the
  concept, the analogy you used, small real example values, and your explanation text. Your chat
  explanation stays exactly as you'd write it; the animated page opens beside it to deepen it. When
  you're running inside code-review's explain mode, leave this to code-review: it embeds the animation
  in the explainer itself.
- **Name something to consider.** Say the misconception a smart newcomer is *likely* to form here, and head it
  off — "you'd think X, but watch: …". The wrong guess they were about to make is the most useful
  thing to pre-empt.
- **Verify, don't confabulate.** The intern will believe you, which makes a confident wrong answer
  worse than a gap. On anything you'd otherwise state from memory — an API, a number, a name, how
  *their* code actually behaves — check the real source first and say so.
- **Shorter *and* clearer.** Add the premise back and define the terms, *and* cut the fog. Clarity
  isn't fewer words or more words; it's the right words with nothing assumed.

## 4. Then probe — check it landed

Explaining is half the job. The other half is finding out whether it actually stuck, and that only
happens when *they* produce something, not when they nod.

- After the explanation, ask **one or two** short questions (one only after the 20% read) that make them use the idea, not just
  echo it: "so what would break if we dropped this?", "given that, what would you expect X to do?",
  "where else have you seen this shape?". Aim just past what you just said — a small reach, not a
  quiz on the definition. If you made an animation, one question can be the quiz hook `visualise`
  handed back (something only answerable by having watched it).
- **Don't validate to be nice.** If their answer is off, say so plainly and re-explain *the sticky
  part a different way* — a new analogy, smaller numbers, a different angle. The same explanation
  repeated louder rarely helps; a different one often does.
- **Stop when they've got it.** A grip they can put in their own words is the finish line. You're
  done — no ledger, no lesson file, no schedule. This is a quick clarity call, not a course.

## What this is not

Deliberately lightweight and stateless. It doesn't open a workspace, track reps, write a lesson, or
persist anything beyond an animated page when the gate fires. One call, real understanding, move on. If they want the long-haul, multi-session,
build-lasting-mastery version, that's a different kind of engagement — this one is the fast
"wait, *actually*, help me get this" you reach for mid-flow.
