
## Administrator workflow

Implementation status: the dedicated **Create with AI** page supports the full
workflow below. It may ask one round of up to three clarification questions,
suggests existing personas from the selected target locale, and keeps work in
the browser until the final save. Saving creates the adventure, scenes, and any
new personas together as drafts, then opens the normal Adventure Editor.

For an existing installation, the person who manages the server must stop the
application and run these repeatable database upgrades before using authoring
history and readiness submission:

```bash
linguadventure migrate-authoring-history
linguadventure migrate-authoring-readiness
```

Each command reports whether it added its table or the database was already
current. The commands do not change existing adventures.

### AI models and usage

Choose **AI models and usage** in Adventure Administration to see a
plain-language overview of the application's three AI jobs:

- talking with learners and evaluating conversations;
- helping administrators create and localize adventures; and
- creating persona portraits and adventure posters.

The page shows the configured model name for each job and explains where its
activity can be checked. It also explains these terms:

- A **trace** is a detailed record of one AI-assisted action and its steps.
- An **accepted revision** is authoring work that an administrator accepted and
  saved. It is not the same as one AI request.

Scene-player traces are available in Langfuse only when its settings are
complete, tracing is switched on, and the service can be reached. The page
reports the configuration status, but it does not make a test request to
Langfuse. The local accepted-revision count covers
saved creator and localizer history only. It excludes failed, discarded, and
unsaved attempts. Image generation currently has audit and error logs but no
durable local usage count. The page therefore does not present a combined call,
token, cost, or billing total that the application cannot prove.

The page never shows API keys, Langfuse keys, prompts, learner messages, or
model output.

Speech input is different from the three server-side models. The learner's
browser recognizes speech. LinguAdventure does not choose the browser
provider's model or receive its request, token, or cost totals, so the page
explains this separately instead of presenting an unreliable model name or
usage count.

### Catalog backup and restore

Adventure Administration provides an administrator-only **Catalog backup and
restore** panel. **Download catalog backup** retrieves one versioned JSON file
containing all current adventures, scenes, personas, language-version links,
publication states, and images. Stable content references are preserved, but
database-specific number IDs are not included.

The application checks the file before the download starts. It stores only one
copy of each identical image. It also records digital fingerprints that show
whether the content or an image changed later. A missing or invalid image stops
the download instead of producing an incomplete backup.

The browser normally saves this JSON in its configured Downloads directory. A
website can suggest the timestamped filename but cannot silently select another
directory on the administrator's computer. Server operators can instead use
`linguadventure backup` to place the catalog JSON and full application ZIP
together in one UTC-dated server-side backup directory.

To recover catalog content:

1. Select the catalog JSON file (maximum 64 MiB) and choose **Inspect backup**.
   Inspection validates the complete file without writing data and reports its
   digital fingerprint, export time, content and image counts, current database
   counts, warnings, and reasons why a restore may be blocked.
2. Restoration is offered only when adventure/persona families, adventures,
   personas, scenes, AI authoring revisions, readiness-review evidence,
   learner reservations, sessions, and messages are all empty. Existing
   student and administrator accounts may remain.
3. Type `RESTORE EMPTY CATALOG` exactly and choose **Restore inspected backup**
   within 15 minutes. Selecting a different file invalidates the inspection.
4. After success, the page refreshes the adventure catalog and reports restored
   counts. Stable content references, versions, publication states, source
   links, scene/persona links, dates, written content, and exact images are
   preserved. The database creates new number IDs.

The catalog restore is all-or-nothing. It checks again that the catalog and
learning-history tables are empty. If a database or image error occurs, it
undoes all changes made by that restore. It never restores or deletes accounts
or learner history. For a
full application recovery—including learners, progress, sessions, messages,
feedback, database IDs, catalog content, and images—use the
offline operator workflow below. Application and rollback ZIPs contain
sensitive account and transcript data and are intentionally unavailable in the
browser. The Adventure Editor's ordinary **Export JSON** remains a reusable
single-adventure authoring template, not a catalog backup.

### Full application backup for the person who manages the server

These commands must be entered in a terminal on the LinguAdventure server. They
are not for learners or administrators who only use the browser.

```bash
linguadventure backup
linguadventure verify
linguadventure restore
```

`linguadventure backup` creates one directory under
`secure/backup/<UTC timestamp>/` containing:

- `linguadventure-catalog.json`, the portable catalog recovery file; and
- `linguadventure-application.zip`, all saved application data.

The application ZIP includes accounts and password hashes, administrator roles,
learner plans and progress, conversations, feedback, AI authoring history, all
catalog content, and adventure/persona images. It excludes `.env`, API keys,
logs, temporary files, unrelated files, and unfinished conversations that
existed only in memory.

`linguadventure verify` validates the newest backup set without writing
application state. Supply a dated set directory to verify another set. Never
restore a set that does not verify successfully.

`linguadventure restore` verifies and restores the newest set by default. Stop
all web and worker processes first. The command requires the exact confirmation
text `RESTORE FULL APPLICATION`, replaces all saved application data, and can
recover when the SQLite file was deleted. The application ZIP already contains
the catalog, so do not import the catalog JSON first.

### Restore rollback options

Before replacing anything, every full restore creates a safety ZIP under
`secure/backup/rollbacks/`. It then opens and checks the incoming database and
images in temporary folders. If the restore fails, the command puts the old
database and images back automatically.

The two protections are different:

- **Automatic rollback** puts the old files back immediately when the current
  restore fails.
- **The rollback ZIP** remains after a successful restore. It can be used later
  to return to the former data.

To return to a normal rollback ZIP, stop the application and use the full path:

```bash
linguadventure verify /absolute/path/to/Linguadventure/secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
linguadventure restore /absolute/path/to/Linguadventure/secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
```

This operation creates another safety ZIP before changing anything. The new ZIP
stays in the same configured `rollbacks/` folder. If the former SQLite database
was missing or damaged, the saved ZIP may contain only the remaining raw data.
The normal commands may not be able to restore it. Keep it for a database
specialist; do not force it through the restore command.

Keep every application or rollback ZIP protected until login, catalog, learner
progress, completed sessions, feedback, and representative images have been
verified. Rollback ZIPs are not automatically deleted or rotated. The complete
server procedure, exit codes, practice-restore instructions, and rules for
keeping or deleting old backups are documented in the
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
browser across a reload. Selective field application remains deferred.

The creator and localizer now show an **Authoring history** panel. It records
only accepted AI-assisted states, lists them oldest first, and compares each
with its predecessor. Use **Restore this revision** to return to an earlier
state before the first database save. Restoration adds a new history entry, so
the newer entries remain visible. Failed requests, clarification questions, and
discarded proposals do not create entries. If browser storage is full, the new
applied change is rejected and the previous project remains intact.

Saving stores the complete history with the adventure. The normal Adventure
Editor displays **AI authoring history** read-only; manual changes made in that
editor are not added. Saved history cannot yet be restored.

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

### 6. Authoring revision history

AI refinement rounds should not increment the public adventure version.

The distinction should be:

Content version:
Adventure v1 — remains v1 while being authored

Authoring revisions:
Revision 1 — initial generation
Revision 2 — calmer baker
Revision 3 — revised scene ending
Revision 4 — reduced scene dependencies

This behavior is implemented for both AI workflows before their first save.
Saved history remains view-only in the normal editor.

The formal content version increases only after published content is revised,
following the versioning rules already implemented.

### 7. Mark it ready for review

When the saved draft is ready, open it in the ordinary Adventure Editor and
select **Check readiness**. The report always uses the currently saved database
content, not unsaved browser changes.

The server checks supported locale, required overview and scene fields, scene
keys and order, persona availability and locale, declarative endings, and exact
contradictions between required and prohibited outcomes. Missing visual
guidance is a warning. Difficulty fit, story coherence, duration, and safety or
cultural suitability require human judgment, so the report shows them as
warnings rather than pretending to decide them automatically.

Fix every blocking problem. For each warning, write a short reason explaining
why it is acceptable. Then select **Submit for review**.

That changes:

draft → review

The server repeats the checks during submission. If content changed after the
report was created, submission is refused and the administrator must run the
checks again. A successful submission saves the report, warning reasons,
administrator, content fingerprint, and time together with the status change.
Editing the content while it is in review returns it to draft. Only an edition
in review can be published.

## Readiness checks

The AI can help explain problems, but objective rules are checked by application code:

- Target locale is supported.
- All personas use the adventure’s target locale.
- Every scene has a persona.
- Required fields are complete.
- Scene keys and ordering are valid.
- Each scene has a clear goal and exit condition.
- The selected complexity is present and valid. Its fit with the story and task
  structure remains a human-review warning.
- No exact required-fact line also appears as a prohibited outcome.
- Story progression and the final resolution or deliberate continuation are
  human-review warnings.
- Duration fit is a human-review warning.
- The adventure has a poster and visual direction. Each used persona has an
  image or portrait description. Missing visual information is a warning.
- Safety and cultural-review warnings have been addressed.

The administrator receives a report such as:

Ready for review: 8 checks passed, 2 warnings

Warning: Difficulty fit still needs an administrator decision.

Warning: Duration fit still needs an administrator decision.

Warnings must be accepted with a reason; structural errors must be fixed.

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
