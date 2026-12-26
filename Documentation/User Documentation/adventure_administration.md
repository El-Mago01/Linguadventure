
## Administrator workflow

Implementation status: the dedicated **Create with AI** page supports the full
workflow below. It may ask one round of up to three clarification questions,
suggests existing personas from the selected target locale, and keeps work in
the browser until the final save. Saving creates the adventure, scenes, and any
new personas together as drafts, then opens the normal Adventure Editor.

### Catalog backup and restore

Adventure Administration provides an administrator-only **Catalog backup and
restore** panel. **Download catalog backup** retrieves one versioned JSON file
containing all current
adventure editions, scenes, personas, family and localization relationships,
lifecycle states, and embedded managed JPEG images. Portable UUID references
are preserved; database-specific integer IDs are not included.

The download is validated before it is returned. Embedded images are
deduplicated and SHA-256 checked, and a whole-catalog digest detects later
changes to content or relationships. A missing or invalid managed image blocks
the download instead of silently producing an incomplete backup.

The browser normally saves this JSON in its configured Downloads directory. A
website can suggest the timestamped filename but cannot silently select another
directory on the administrator's computer. Server operators can instead use
`linguadventure backup` to place the catalog JSON and full application ZIP
together in one UTC-dated server-side backup directory.

To recover catalog content:

1. Select the catalog JSON file (maximum 64 MiB) and choose **Inspect backup**.
   Inspection validates the complete file without writing data and reports its
   digest, export time, entity and asset counts, destination-table counts,
   warnings, and blockers.
2. Restoration is offered only when adventure/persona families, adventures,
   personas, scenes, learner reservations, sessions, and messages are all
   empty. Existing student and administrator accounts may remain.
3. Type `RESTORE EMPTY CATALOG` exactly and choose **Restore inspected backup**
   within 15 minutes. Selecting a different file invalidates the inspection.
4. After success, the page refreshes the adventure catalog and reports restored
   counts. Portable identities, versions, statuses, lineage, scene/persona
   relationships, timestamps, authored fields, and exact managed image bytes
   are preserved; database integer IDs are newly allocated.

The restore is atomic: it rechecks the empty destination, rejects conflicting
digest-named images, and removes newly created files if database or filesystem
work fails. It never restores or deletes accounts or learner history. For a
full application recovery—including learners, progress, sessions, messages,
evaluations, SQL identities, catalog content, and managed images—use the
offline operator workflow below. Application and rollback ZIPs contain
sensitive account and transcript data and are intentionally unavailable in the
browser. The Adventure Editor's ordinary **Export JSON** remains a reusable
single-adventure authoring template, not a catalog backup.

### Full application backup for server administrators

These commands are for an administrator with access to the LinguAdventure
server, not for ordinary learners or browser-only content authors.

```bash
linguadventure backup
linguadventure verify
linguadventure restore
```

`linguadventure backup` creates one directory under
`secure/backup/<UTC timestamp>/` containing:

- `linguadventure-catalog.json`, the portable catalog recovery file; and
- `linguadventure-application.zip`, the complete persisted application state.

The application ZIP includes accounts and password hashes, administrator roles,
learner reservations and progress, sessions, messages, evaluations, all catalog
rows, and managed adventure/persona images. It excludes `.env`, API keys, logs,
caches, unrelated files, and unfinished in-memory conversations.

`linguadventure verify` validates the newest backup set without writing
application state. Supply a dated set directory to verify another set. Never
restore a set that does not verify successfully.

`linguadventure restore` verifies and restores the newest set by default. Stop
all web and worker processes first. The command requires the exact confirmation
text `RESTORE FULL APPLICATION`, replaces the complete persisted state, and can
recover when the SQLite file was deleted. The application ZIP already contains
the catalog, so do not import the catalog JSON first.

### Restore rollback options

Before replacing anything, every executing full restore creates a durable
pre-restore ZIP under `secure/backup/rollbacks/`. It then stages and verifies
the incoming database and images. If publication fails, the command
automatically restores the temporarily preserved original targets.

The two protections are different:

- **Automatic rollback** runs immediately when the current restore fails.
- **The pre-restore rollback ZIP** remains after a successful restore so an
  administrator can later return to the former application state.

To return to a normal pre-restore archive, keep the application offline and
run:

```bash
linguadventure verify secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
linguadventure restore secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
```

The rollback operation creates another safety archive before changing state.
If the former SQLite database was missing or corrupt, the saved rollback may be
a raw forensic archive rather than an automatically restorable backup. Preserve
such an archive for controlled manual recovery; do not force it through the
restore command.

Keep every application or rollback ZIP protected until login, catalog, learner
progress, completed sessions, feedback, and representative images have been
verified. Rollback ZIPs are not automatically deleted or rotated. The complete
operator procedure, exit codes, recovery drill, and retention requirements are
documented in the
[application backup and restore runbook](../Operations/application_backup_and_restore.md).

### 1. Start with an authoring brief

The administrator opens “Create adventure with AI” and provides as much or as little information as available:

- Target locale and authoring locale.
- Adventure complexity (`Simple`, `Moderate`, or `Complex`).
- Approximate duration or number of scenes.
- Short story, premise or rough idea.
- Desired setting and tone.
- Learning objectives.
- Vocabulary or grammar to practise.
- Rough persona descriptions.
- Required events or facts.
- Things that must not happen.
- Desired ending or cliffhanger.

Example:

> A moderate-complexity Portuguese adventure in a small bakery in Porto. The learner has ordered a birthday cake, but the order cannot be found. The baker is friendly but stressed. Include asking about dates, describing the cake and negotiating an alternative.

The administrator should also be able to lock important instructions:

Must preserve:
✓ Porto setting
✓ Missing birthday cake
✓ Friendly baker
✓ Moderate complexity

AI may decide:
• Baker’s name and background
• Exact number of scenes
• Supporting persona
• Final resolution

### 2. AI asks focused clarification questions

If essential information is missing, the AI asks a small number of useful questions, for example:

- Should this be humorous or realistic?
- Should the cake eventually be found?
- May the AI create an additional delivery-driver persona?
- Which grammar point matters most?

The administrator can also choose “Use sensible defaults” instead of answering everything.

### 3. Generate an outline first

I recommend a two-stage generation process.

First, the AI proposes:

- Adventure title and summary.
- Personas and narrative roles.
- Scene sequence.
- Learning objectives per scene.
- Story progression.
- Ending.
- Assumptions it made.

This is considerably cheaper and easier to correct than immediately generating every field.

The administrator can approve the outline or say:

> Make the baker older and calmer. Remove the delivery driver. Add a second scene at the market.

A “Generate full draft immediately” option can still be available for administrators who do not need the intermediate outline.

### 4. Generate the complete draft

After outline approval, the AI fills the actual LinguAdventure structure:

- Adventure overview.
- Personas.
- Scenes.
- Scene situations and introductions.
- Goals and conversation steps.
- Learning focus.
- Vocabulary and grammar.
- Required story facts.
- Prohibited outcomes.
- Exit conditions.
- Scene endings and transitions.
- Adventure ending or cliffhanger.

The output must pass the existing structured validation before it can enter the editor.

### 5. Preview, save, and continue in the existing editor

The page first shows the complete generated content as a read-only preview. The
administrator can return to persona choices, regenerate the full draft, or save
it. Save is the first database write. After it succeeds, the normal Adventure
Editor opens for manual changes.

The final preview supports controlled section-level refinement. Choose **Refine
this** on the adventure overview, one scene, or one newly generated persona,
then describe what should improve. The page scrolls to the feedback form and,
after generation, to the proposed changes. Existing reused personas cannot be
edited; refine the relevant scene to adjust how they behave in the adventure.
When a proposal is rejected, the status message includes a safe reason, such as
an unchanged section, a changed stable key, or an existing persona-name
collision.

When the AI proposes an existing name while refining a new persona, it is asked
once automatically to generate a different name. The administrator does not
need to supply a replacement name. Older browser-local drafts with more than
one colliding persona can be repaired one persona at a time; all names are
checked together before the adventure is saved.

Use **Revise structure** when feedback requires different numbers or ordering of
scenes or personas—for example, four separate bank employees at four banks.
Discard keeps the current draft. Apply replaces the outline, clears every
reuse-or-create persona choice and the generated full draft, and returns to
Step 3. Approve the revised outline and make all persona choices again before
generating the new full draft.

Administrator:
Scene 2 resolves the problem too quickly. Let the learner discover
that the cake was delivered to the wrong address.

AI:
I propose changing:
• Scene 2 goal
• Scene 2 required facts
• Scene 2 exit condition

[Review changes] [Apply proposal] [Discard proposal]

The AI never silently replaces the draft. The page shows each changed field
with its before and after values. Apply accepts the complete scoped proposal;
Discard keeps the current draft. Feedback and pending proposals remain in this
browser across a reload. Undo, selective field application, and revision
history are intentionally deferred.

### Writing natural scene endings

Treat **Exit condition** and **Ending** as different instructions:

- The exit condition says what the learner must accomplish before the
  conversation may close.
- The ending describes the persona's final declarative response after that
  accomplishment and the resulting story transition.
- A non-final ending should provide the last needed information and lead
  naturally into the next scene.
- A final-scene ending should resolve or deliberately conclude the complete
  adventure and say farewell.
- An ending must not introduce a new question, offer, decision, or required
  learner action. A deliberate cliffhanger may remain, but it must not ask the
  learner to respond.

The AI creator and localizer receive this contract for outlines, full drafts,
and refinements. The runtime remains authoritative for existing and manually
authored content: it classifies the learner's contribution before choosing an
ordinary reply or a dedicated closing reply, rejects question-like closings,
retries once, and then uses a short target-locale fallback. Reaching the turn
limit without satisfying the exit condition ends the temporary attempt without
completing the scene or unlocking the next one.

Ordinary persona turns are synchronous as well. A persona may briefly narrate
checking a system, searching for something, calling someone, or investigating,
but it must provide the supported outcome in that same response. It must not ask
the learner to wait for a background action because the persona cannot return
without another learner turn. The runtime repairs a deferred or wait-only reply
once; if the repair still defers, it uses a target-locale response that states
the limitation and asks for information the learner can provide now.

### Troubleshooting AI creation

Validation messages identify the affected field, including the persona or scene
index where applicable. Reloading the creator page preserves and upgrades an
existing browser-local project; it does not clear the project unless **Start
over** is confirmed or a save succeeds.

Application diagnostics are written to `app.log` in the repository root when
the application is launched normally. The location no longer depends on the
terminal's working directory. Deployments can override it with
`LINGUADVENTURE_LOG_FILE`; a relative override is resolved from the repository
root. Authoring validation logs contain field paths and error types but not the
brief, generated content, persona descriptions, or credentials.

Implemented refinement scopes are:

- Adventure overview.
- Selected scene.
- Selected newly generated persona.

### 6. Keep an authoring revision history

AI refinement rounds should not increment the public adventure version.

The distinction should be:

Content version:
Adventure v1 — remains v1 while being authored

Authoring revisions:
Revision 1 — initial generation
Revision 2 — calmer baker
Revision 3 — revised scene ending
Revision 4 — reduced scene dependencies

The administrator should be able to compare and restore previous revisions.

The formal content version should increase only after published content is revised, following the versioning rules already implemented.

### 7. Mark it ready for review

When satisfied, the administrator selects “Submit for review.”

That changes:

draft → review

Before allowing this, the system should run deterministic readiness checks.

## Readiness checks

The AI can help explain problems, but objective rules should be checked by application code:

- Target locale is supported.
- All personas use the adventure’s target locale.
- Every scene has a persona.
- Required fields are complete.
- Scene keys and ordering are valid.
- Each scene has a clear goal and exit condition.
- The selected complexity matches the story and task structure.
- Required facts do not contradict prohibited outcomes.
- Story progression is coherent.
- The final scene resolves or deliberately continues the story.
- Estimated duration roughly matches the amount of content.
- Images and alt text are present where required.
- Safety and cultural-review warnings have been addressed.

The administrator should receive a report such as:

Ready for review: 8 checks passed, 2 warnings

Warning:
Scene 3 requires the learner to track four independent clues, which may exceed Moderate complexity.

Warning:
The adventure is estimated at 28 minutes rather than the requested 15.

Warnings may be accepted with a reason; structural errors must be fixed.

## Image generation

Image generation fits naturally, but it should happen after the textual persona and story details are reasonably stable.

### Persona images

For every new persona, the AI can derive an image prompt from:

- Target locale and cultural setting.
- Age and appearance.
- Role.
- Personality.
- Clothing.
- Environment.
- Chosen visual style.

The administrator could receive two or three candidates:

Miguel — bakery owner

[Candidate 1] [Candidate 2] [Candidate 3]

Use candidate 2
Regenerate with changes…

The administrator might request:

> Keep candidate 2, but remove the chef’s hat and make the bakery more modern.

Approved images should be stored through the existing managed persona-image mechanism.

### Adventure poster

The adventure poster should derive from:

- Setting.
- Central problem.
- Tone.
- Important visual motifs.
- Approved persona appearances.
- The chosen visual style.

I recommend avoiding generated text inside posters. Text generation in images is unreliable and makes later localization difficult.

### Visual consistency

A small “visual direction” section should be part of the brief:

- Cinematic photography.
- Friendly illustrated storybook.
- Graphic novel.
- Soft 3D animation.
- Realistic travel photography.
- Custom style description.

Once selected, it should become a style guide for all persona and adventure images. Approved persona portraits can be used as references when generating the poster so the character remains recognizable.

Image generation metadata should be retained:

- Prompt.
- Model.
- Generation date.
- Selected candidate.
- Optional seed/reference.
- Administrator modifications.
- Safety/moderation result.

## Personas: reuse or create

For every proposed persona, the AI should first search the current target-locale catalog.

It can offer:

Required role: Friendly bakery owner

Possible existing personas:
• Miguel Pereira — Café owner
• Ana Costa — Restaurant manager

[Reuse Miguel] [Reuse Ana] [Create new persona]

This avoids unnecessary duplicates.

If an existing persona is reused, the AI may adapt how that persona behaves in the scene, but it must not silently change the persona’s stored identity or core traits.

New AI-generated personas should start as draft.

## Further ideas

### Story and learning maps

Show how scenes contribute to both narrative and educational goals:

| Scene | Story purpose | Learning purpose |
|---|---|---|
| Bakery | Discover missing order | Dates and descriptions |
| Market | Trace delivery | Directions and past tense |
| Apartment | Resolve mistake | Polite requests and negotiation |

This makes weak or unnecessary scenes easy to spot.

### Scene simulation

Before review, the AI can simulate several plausible learner conversations:

- A successful learner.
- A learner who makes language mistakes.
- A learner who asks an unexpected question.
- A learner who tries to skip the story objective.

This can expose missing instructions, contradictions and scenes that complete too easily.

### Complexity calibration

Provide a separate “Adjust complexity” action:

> Change this adventure from Complex to Moderate without changing the central premise.

The AI should explain what it changed:

- Fewer simultaneous dependencies.
- Less ambiguity in the route to the goal.
- More explicit story clues.
- Narrower scene goals.

Complexity is the same comparison label for every learner; it does not predict
whether a specific learner will find an adventure comfortable or challenging.
During play, persona language adapts separately to the learner's current CEFR
profile level and observed responses. Proficiency evaluators receive neither
the profile level nor the adventure complexity, so their estimate is based only
on the conversation.

### Generate alternatives

Allow the administrator to compare alternatives for selected parts:

- Three possible endings.
- Two supporting personas.
- A humorous versus serious version.
- Different scene sequences.
- Different cultural settings.

This is more controlled than regenerating the entire adventure.

### Protected sections

The administrator should be able to lock approved sections. For example, after approving personas, later requests to revise a scene should not unexpectedly rename or rewrite those personas.

### Cost and generation controls

Before a large operation, show what will be generated:

This action will generate:
• 1 adventure outline
• 4 detailed scenes
• 2 personas
• No images yet

Images should normally be generated on demand because they are slower and more expensive than text refinements.
