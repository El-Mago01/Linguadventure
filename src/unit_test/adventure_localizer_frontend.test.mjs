import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';


function response(status, body) {
    return {
        status,
        ok: status >= 200 && status < 300,
        async json() { return body; },
    };
}


function provenance(operation) {
    return {
        actor_id: 1, workflow: 'localizer', operation, model_name: 'test-model',
        temperature: 0.3, prompt_identifier: `localizer.${operation}.v1`,
        prompt_fingerprint: 'a'.repeat(64), request_fingerprint: 'b'.repeat(64),
        result_fingerprint: 'c'.repeat(64), issued_at: '2026-12-27T12:00:00Z',
        source_content_id: sourceSnapshot().content_id,
        receipt: `signed-localizer-${operation}`,
    };
}


function sourceSnapshot() {
    return {
        content_id: '20000000-0000-4000-8000-000000000001',
        target_locale: 'pt-PT',
        authoring_locale: 'en-GB',
        title: 'The Missing Cake Order',
        complexity: 'moderate',
        minutes: 20,
        setting: 'Porto',
        description: 'Find a celebration order.',
        intro: 'A family is waiting for its cake.',
        objectives: 'Ask for information and confirm details.',
        story_outline: 'Follow two clues to recover the order.',
        cliff_hanger: 'The driver remembers a different address.',
        personas: [{
            content_id: '10000000-0000-4000-8000-000000000001',
            first_name: 'Sofia', last_name: 'Silva', nationality: 'Portuguese',
            description: 'Runs the neighborhood bakery.', gender: 'female',
            age: 46, role: 'Bakery owner', portrait_description: 'Apron.',
        }],
        scenes: [{
            scene_key: 'ask-at-bakery',
            persona_content_id: '10000000-0000-4000-8000-000000000001',
            title: 'Ask at the bakery', situation: 'The order has left.',
            goal: 'Learn who collected it.', steps: 'Ask for details.',
            location: 'Bakery', intro: 'The owner checks receipts.',
            learning_focus: 'Polite questions', vocabulary: 'order; receipt',
            grammar: 'Past questions', must: 'Name the driver.',
            must_not: 'Do not reveal the address.', exit: 'Identify the driver.',
            ending: 'Head toward the route.',
        }],
    };
}


function localizationPlan() {
    return {
        preserved_elements: ['Recover the missing celebration order.'],
        cultural_adaptations: [{
            source_element: 'Porto bakery',
            localized_element: 'Bologna pasticceria',
            rationale: 'A credible local setting.',
        }],
        persona_mappings: [{
            target_persona_key: 'pasticceria-owner',
            source_persona_content_id: sourceSnapshot().personas[0].content_id,
            adaptation_rationale: 'Preserve the clue-giving role.',
        }],
        scene_mappings: [{
            target_scene_key: 'ask-at-pasticceria',
            source_scene_keys: ['ask-at-bakery'],
            adaptation_rationale: 'Localize the encounter.',
        }],
        assumptions: ['The market is open.'],
        proposed_outline: {
            title: 'The Missing Torta Order',
            summary: 'Trace an order through Bologna.',
            objectives: ['Ask for information.'],
            setting: 'Bologna', tone: 'Warm mystery', complexity: 'moderate',
            complexity_rationale: 'The same causal clue chain.',
            estimated_minutes: 20,
            personas: [{
                proposal_key: 'pasticceria-owner',
                name_or_role: 'Pasticceria owner',
                narrative_role: 'Provides the dispatch clue.',
                description: 'A practical shopkeeper.', reuse_candidate_ids: [],
            }],
            scenes: [{
                scene_key: 'ask-at-pasticceria', title: 'Ask at the pasticceria',
                story_purpose: 'Discover where the order went.',
                learning_purpose: 'Ask polite questions.',
                goal: 'Obtain the route.', persona_keys: ['pasticceria-owner'],
                transition: '',
            }],
            ending: 'The order reaches the family.', assumptions: [],
        },
    };
}


function localizedDraft() {
    return {
        adventure: {
            title: 'The Missing Torta Order', complexity: 'moderate', minutes: 20,
            setting: 'Bologna', description: 'Trace the missing order.',
            intro: 'A family is waiting.', objectives: 'Ask for information.',
            story_outline: 'Follow the clue.', cliff_hanger: 'The order arrives.',
        },
        new_personas: [],
        scenes: [{
            scene_key: 'ask-at-pasticceria', persona_key: 'pasticceria-owner',
            title: 'Ask at the pasticceria', situation: 'The order has left.',
            goal: 'Obtain the route.', steps: 'Ask politely.', location: 'Shop',
            intro: 'The owner checks receipts.', learning_focus: 'Questions',
            vocabulary: 'ordine', grammar: 'Past questions', must: 'Give clue.',
            must_not: 'End early.', exit: 'Route known.', ending: 'Follow route.',
        }],
        assumptions: [],
    };
}


function storedState() {
    return JSON.stringify({
        source_content_id: sourceSnapshot().content_id,
        brief: {
            target_locale: 'it-IT', authoring_locale: 'en-GB',
            destination: 'Bologna', must_preserve: 'Keep the delivery.',
            adaptation_direction: 'Use a food market.', prohibited_content: '',
        },
        plan: localizationPlan(),
        approved: true,
        persona_reuse_suggestions: {},
        persona_resolutions: [{
            proposal_key: 'pasticceria-owner', mode: 'create',
        }],
        full_draft: localizedDraft(),
        active_plan_refinement: null,
        plan_refinement_proposal: null,
        active_refinement: null,
        refinement_proposal: null,
        active_structure_revision: null,
        structure_revision_proposal: null,
    });
}


function makeElement(id, handlers) {
    const classes = new Set(['hidden']);
    const children = [];
    return {
        id,
        value: '',
        textContent: '',
        disabled: false,
        children,
        href: '',
        classList: {
            add(...names) { names.forEach(name => classes.add(name)); },
            remove(...names) { names.forEach(name => classes.delete(name)); },
            toggle(name, force) {
                const enabled = force ?? !classes.has(name);
                if (enabled) classes.add(name);
                else classes.delete(name);
            },
            contains(name) { return classes.has(name); },
        },
        addEventListener(type, handler) {
            handlers.set(`${this.id}:${type}`, handler);
        },
        append(...nodes) { children.push(...nodes); },
        replaceChildren(...nodes) { children.splice(0, children.length, ...nodes); },
        scrollIntoView() {},
    };
}


async function loadLocalizer({responses, stored = null}) {
    const template = readFileSync(
        new URL('../../templates/admin/adventure_localizer.html', import.meta.url),
        'utf8',
    );
    const templateIds = new Set(
        [...template.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]),
    );
    let script = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
    script = script
        .replace('{{ source_id | tojson }}', '11')
        .replace('{{ source | tojson }}', JSON.stringify(sourceSnapshot()));
    const handlers = new Map();
    const elements = new Map();
    const requests = [];
    const writes = [];
    const navigations = [];
    const queue = [...responses];
    const getElement = id => {
        if (!templateIds.has(id)) return null;
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };
    const context = vm.createContext({
        console: {error() {}},
        confirm: () => true,
        document: {
            getElementById: getElement,
            createElement: id => makeElement(id, handlers),
        },
        fetch: async (url, options) => {
            requests.push({url, options});
            return queue.shift();
        },
        localStorage: {
            getItem: () => stored,
            setItem(key, value) { writes.push([key, value]); },
            removeItem(key) { writes.push([key, null]); },
        },
        window: {location: {assign(url) { navigations.push(url); }}},
    });
    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    return {elements, handlers, requests, writes, navigations};
}


test('localizer generates a plan and stores it under the exact source edition', async () => {
    const page = await loadLocalizer({responses: [
        response(200, [
            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
            {code: 'it-IT', label: 'Italian (Italy)'},
        ]),
        response(200, {
            status: 'plan_ready',
            plan: localizationPlan(),
            persona_reuse_suggestions: {},
            authoring_provenance: provenance('generate_outline'),
        }),
    ]});
    page.elements.get('target_locale').value = 'it-IT';
    page.elements.get('authoring_locale').value = 'en-GB';
    page.elements.get('destination').value = 'Bologna';
    page.elements.get('must_preserve').value = 'Keep the mistaken delivery.';
    page.elements.get('adaptation_direction').value = 'Use a food market.';
    page.elements.get('prohibited_content').value = 'No alcohol.';

    await page.handlers.get('generate-plan:click')();

    assert.equal(page.requests[1].url, '/api/adventures/11/localization/outline');
    assert.deepEqual(JSON.parse(page.requests[1].options.body), {
        source_content_id: sourceSnapshot().content_id,
        project: {
            brief: {
                target_locale: 'it-IT', authoring_locale: 'en-GB',
                destination: 'Bologna',
                must_preserve: 'Keep the mistaken delivery.',
                adaptation_direction: 'Use a food market.',
                prohibited_content: 'No alcohol.',
            },
            plan: null,
            persona_resolutions: [],
        },
    });
    assert.equal(page.elements.get('plan-title').textContent, 'The Missing Torta Order');
    assert.ok(page.writes.some(([key, value]) => (
        key === `linguadventure_ai_localizer_v1:${sourceSnapshot().content_id}`
        && value.includes('The Missing Torta Order')
    )));
    const stored = JSON.parse(page.writes.at(-1)[1]);
    assert.deepEqual(stored.revision_history.revisions.map(item => item.operation), [
        'generate_outline',
    ]);
});


test('plan review actions unlock after plan generation finishes', async () => {
    const page = await loadLocalizer({responses: [
        response(200, [
            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
            {code: 'it-IT', label: 'Italian (Italy)'},
        ]),
        response(200, {
            status: 'plan_ready',
            plan: localizationPlan(),
            persona_reuse_suggestions: {},
        }),
    ]});
    page.elements.get('target_locale').value = 'it-IT';
    page.elements.get('authoring_locale').value = 'en-GB';

    await page.handlers.get('generate-plan:click')();

    assert.equal(page.elements.get('approve-plan').disabled, false);
    assert.equal(page.elements.get('refine-plan').disabled, false);
});


test('changing localization guidance clears every downstream approval and draft', async () => {
    const page = await loadLocalizer({
        responses: [response(200, [
            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
            {code: 'it-IT', label: 'Italian (Italy)'},
        ])],
        stored: storedState(),
    });
    page.elements.get('adaptation_direction').value = 'Move the story to Palermo.';

    page.handlers.get('adaptation_direction:input')();

    const [, serialized] = page.writes.at(-1);
    const state = JSON.parse(serialized);
    assert.equal(state.brief.adaptation_direction, 'Move the story to Palermo.');
    assert.equal(state.plan, null);
    assert.equal(state.approved, false);
    assert.deepEqual(state.persona_resolutions, []);
    assert.equal(state.full_draft, null);
    assert.equal(state.plan_refinement_proposal, null);
    assert.equal(state.refinement_proposal, null);
    assert.equal(state.structure_revision_proposal, null);
    assert.equal(
        page.elements.get('persona-resolution-panel').classList.contains('hidden'),
        true,
    );
    assert.equal(
        page.elements.get('full-draft-panel').classList.contains('hidden'),
        true,
    );
});


test('approving a plan loads target personas and shows an explicit decision', async () => {
    const stored = JSON.parse(storedState());
    stored.approved = false;
    stored.persona_resolutions = [];
    stored.full_draft = null;
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(200, [{
                persona_id: 7,
                content_id: '70000000-0000-4000-8000-000000000001',
                family_id: '71000000-0000-4000-8000-000000000001',
                source_content_id: null,
                slug: 'italian-shopkeeper', target_locale: 'it-IT', version: 1,
                status: 'published', first_name: 'Giulia', last_name: 'Rossi',
                nationality: 'Italian', description: 'Runs a family food shop.',
                gender: 'female', age: 44, role: 'Shopkeeper',
                portrait_description: 'Green apron.', image_url: '/portrait.jpg',
            }]),
        ],
        stored: JSON.stringify(stored),
    });

    await page.handlers.get('approve-plan:click')();

    assert.equal(page.requests[1].url, '/api/personas?target_locale=it-IT');
    assert.equal(
        page.elements.get('persona-resolution-panel').classList.contains('hidden'),
        false,
    );
    const card = page.elements.get('persona-resolution-list').children[0];
    const select = card.children.at(-1);
    assert.equal(select.children[0].textContent, 'Choose reuse or create');
    assert.equal(select.children[1].textContent, 'Create a new draft persona');
    assert.match(select.children[2].textContent, /Reuse Giulia Rossi/);
});


test('a sole persona resolution is selected without manual interaction', async () => {
    const stored = JSON.parse(storedState());
    stored.approved = false;
    stored.persona_resolutions = [];
    stored.full_draft = null;
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(200, []),
            response(200, localizedDraft()),
        ],
        stored: JSON.stringify(stored),
    });

    await page.handlers.get('approve-plan:click')();

    const card = page.elements.get('persona-resolution-list').children[0];
    const select = card.children.at(-1);
    assert.equal(select.value, 'create');
    assert.equal(select.disabled, true);

    await page.handlers.get('generate-draft:click')();

    const payload = JSON.parse(page.requests[2].options.body);
    assert.deepEqual(payload.project.persona_resolutions, [{
        proposal_key: 'pasticceria-owner', mode: 'create',
    }]);
});


test('localizer generates and renders the complete localized draft', async () => {
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(200, []),
            response(200, localizedDraft()),
        ],
        stored: storedState().replace(
            '"full_draft":' + JSON.stringify(localizedDraft()),
            '"full_draft":null',
        ),
    });

    await page.handlers.get('generate-draft:click')();

    assert.equal(page.requests[2].url, '/api/adventures/11/localization/draft');
    const payload = JSON.parse(page.requests[2].options.body);
    assert.equal(payload.source_content_id, sourceSnapshot().content_id);
    assert.equal(payload.project.brief.target_locale, 'it-IT');
    assert.equal(payload.project.plan.proposed_outline.title, 'The Missing Torta Order');
    assert.deepEqual(payload.project.persona_resolutions, [{
        proposal_key: 'pasticceria-owner', mode: 'create',
    }]);
    assert.equal(
        page.elements.get('full-draft-panel').classList.contains('hidden'),
        false,
    );
    assert.equal(page.elements.get('draft-title').textContent, 'The Missing Torta Order');
    const generatedState = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(generatedState.revision_history.revisions.at(-1).operation, 'generate_draft');
});


test('scoped refinement is proposed before it can replace the browser draft', async () => {
    const revised = localizedDraft();
    revised.scenes[0].goal = 'Conferma con precisione il nuovo indirizzo.';
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(200, {
                summary: 'The scene goal is more precise.',
                changes: [{
                    path: 'scenes.ask-at-pasticceria.goal',
                    before: 'Obtain the route.',
                    after: revised.scenes[0].goal,
                }],
                proposed_draft: revised,
            }),
        ],
        stored: storedState(),
    });

    page.handlers.get('refine-scene-ask-at-pasticceria:click')();
    page.elements.get('refinement-feedback').value = 'Make the goal precise.';
    await page.handlers.get('request-refinement:click')();

    assert.equal(
        page.requests[1].url,
        '/api/adventures/11/localization/draft/refine',
    );
    const payload = JSON.parse(page.requests[1].options.body);
    assert.deepEqual(payload.scope, {
        type: 'scene', key: 'ask-at-pasticceria',
    });
    assert.equal(payload.feedback, 'Make the goal precise.');
    assert.equal(
        page.elements.get('refinement-proposal-panel').classList.contains('hidden'),
        false,
    );

    page.handlers.get('apply-refinement:click')();

    const state = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(state.full_draft.scenes[0].goal, revised.scenes[0].goal);
    assert.equal(state.refinement_proposal, null);
    assert.equal(state.revision_history.revisions.at(-1).operation, 'apply_section_refinement');
});


test('applying a structural proposal clears decisions and returns to plan review', async () => {
    const proposedPlan = localizationPlan();
    proposedPlan.proposed_outline.title = 'The Missing Market Order';
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(200, {
                summary: 'The structure now centers on the market.',
                changes: [{
                    path: 'proposed_outline.title',
                    before: 'The Missing Torta Order',
                    after: 'The Missing Market Order',
                }],
                proposed_plan: proposedPlan,
                persona_reuse_suggestions: {},
            }),
        ],
        stored: storedState(),
    });

    page.handlers.get('revise-structure:click')();
    page.elements.get('structure-revision-feedback').value = (
        'Move one clue into a market scene.'
    );
    await page.handlers.get('request-structure-revision:click')();

    assert.equal(
        page.requests[1].url,
        '/api/adventures/11/localization/outline/refine',
    );
    const payload = JSON.parse(page.requests[1].options.body);
    assert.deepEqual(payload.project.persona_resolutions, []);
    assert.equal(payload.feedback, 'Move one clue into a market scene.');

    page.handlers.get('apply-structure-revision:click')();

    const state = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(state.plan.proposed_outline.title, 'The Missing Market Order');
    assert.equal(state.approved, false);
    assert.deepEqual(state.persona_resolutions, []);
    assert.equal(state.full_draft, null);
    assert.equal(state.revision_history.revisions.at(-1).operation, 'apply_structural_refinement');
});


test('plan refinement stays pending until the administrator applies it', async () => {
    const stored = JSON.parse(storedState());
    stored.approved = false;
    stored.persona_resolutions = [];
    stored.full_draft = null;
    const proposedPlan = localizationPlan();
    proposedPlan.assumptions = ['The market closes after the final scene.'];
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(200, {
                summary: 'The timing assumption is explicit.',
                changes: [{
                    path: 'assumptions', before: 'The market is open.',
                    after: 'The market closes after the final scene.',
                }],
                proposed_plan: proposedPlan,
                persona_reuse_suggestions: {},
            }),
        ],
        stored: JSON.stringify(stored),
    });

    page.handlers.get('refine-plan:click')();
    page.elements.get('plan-refinement-feedback').value = (
        'Clarify when the market closes.'
    );
    await page.handlers.get('request-plan-refinement:click')();

    const beforeApply = JSON.parse(page.writes.at(-1)[1]);
    assert.deepEqual(beforeApply.plan.assumptions, ['The market is open.']);
    assert.ok(beforeApply.plan_refinement_proposal);

    page.handlers.get('apply-plan-refinement:click')();

    const afterApply = JSON.parse(page.writes.at(-1)[1]);
    assert.deepEqual(afterApply.plan.assumptions, [
        'The market closes after the final scene.',
    ]);
    assert.equal(afterApply.plan_refinement_proposal, null);
    assert.equal(afterApply.revision_history.revisions.at(-1).operation, 'apply_plan_refinement');
});


test('saving clears only this source draft and redirects to the normal editor', async () => {
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(201, {
                adventure_id: 44,
                created_personas: {'pasticceria-owner': 21},
                reused_personas: {},
                redirect_url: '/admin/adventures/44/edit',
                message: 'Localized adventure draft saved successfully',
            }),
        ],
        stored: storedState(),
    });

    await page.handlers.get('save-draft:click')();

    assert.equal(page.requests[1].url, '/api/adventures/11/localization/save');
    const payload = JSON.parse(page.requests[1].options.body);
    assert.equal(payload.source_content_id, sourceSnapshot().content_id);
    assert.equal(payload.draft.adventure.title, 'The Missing Torta Order');
    assert.equal(payload.revision_history.workflow, 'localizer');
    assert.equal(payload.revision_history.revisions[0].operation, 'legacy_save');
    assert.ok(page.writes.some(([key, value]) => (
        key === `linguadventure_ai_localizer_v1:${sourceSnapshot().content_id}`
        && value === null
    )));
    assert.deepEqual(page.navigations, ['/admin/adventures/44/edit']);
});


test('target-edition conflicts expose a safe link to the existing edition', async () => {
    const page = await loadLocalizer({responses: [
        response(200, [
            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
            {code: 'it-IT', label: 'Italian (Italy)'},
        ]),
        response(409, {
            code: 'target_variant_exists',
            message: 'This adventure already has an Italian edition.',
            existing_adventure_id: 42,
            redirect_url: '/admin/adventures/42/edit',
        }),
    ]});
    page.elements.get('target_locale').value = 'it-IT';
    page.elements.get('authoring_locale').value = 'en-GB';

    await page.handlers.get('generate-plan:click')();

    const link = page.elements.get('conflict-link');
    assert.equal(link.classList.contains('hidden'), false);
    assert.equal(link.href, '/admin/adventures/42/edit');
    assert.equal(link.textContent, 'Open the existing edition');
});


test('restoring an approved project reloads its target persona catalog', async () => {
    const stored = JSON.parse(storedState());
    stored.full_draft = null;
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(200, [{
                persona_id: 7,
                content_id: '70000000-0000-4000-8000-000000000001',
                family_id: '71000000-0000-4000-8000-000000000001',
                source_content_id: null,
                slug: 'italian-shopkeeper', target_locale: 'it-IT', version: 1,
                status: 'published', first_name: 'Giulia', last_name: 'Rossi',
                nationality: 'Italian', description: 'Runs a family food shop.',
                gender: 'female', age: 44, role: 'Shopkeeper',
                portrait_description: 'Green apron.', image_url: '/portrait.jpg',
            }]),
        ],
        stored: JSON.stringify(stored),
    });

    assert.equal(page.requests[1].url, '/api/personas?target_locale=it-IT');
    const card = page.elements.get('persona-resolution-list').children[0];
    assert.match(card.children.at(-1).children.at(-1).textContent, /Giulia Rossi/);
});


test('returning to persona choices discards only the generated full draft', async () => {
    const page = await loadLocalizer({
        responses: [
            response(200, [
                {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                {code: 'it-IT', label: 'Italian (Italy)'},
            ]),
            response(200, []),
        ],
        stored: storedState(),
    });

    await page.handlers.get('back-to-personas:click')();

    const state = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(state.full_draft, null);
    assert.equal(state.approved, true);
    assert.ok(state.plan);
    assert.deepEqual(state.persona_resolutions, [{
        proposal_key: 'pasticceria-owner', mode: 'create',
    }]);
    assert.equal(page.requests[1].url, '/api/personas?target_locale=it-IT');
    assert.equal(
        page.elements.get('persona-resolution-panel').classList.contains('hidden'),
        false,
    );
});


test('a pending proposal locks save regeneration and navigation controls', async () => {
    const stored = JSON.parse(storedState());
    stored.active_refinement = {
        scope: {type: 'scene', key: 'ask-at-pasticceria'},
        label: 'Ask at the pasticceria',
        feedback: 'Clarify the goal.',
    };
    stored.refinement_proposal = {
        summary: 'The scene goal is clearer.',
        changes: [{path: 'scenes.ask-at-pasticceria.goal', before: 'Old', after: 'New'}],
        proposed_draft: localizedDraft(),
    };
    const page = await loadLocalizer({
        responses: [response(200, [
            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
            {code: 'it-IT', label: 'Italian (Italy)'},
        ])],
        stored: JSON.stringify(stored),
    });

    for (const id of [
        'save-draft', 'regenerate-draft', 'back-to-personas', 'revise-structure',
    ]) {
        assert.equal(page.elements.get(id).disabled, true, id);
    }
});


test('starting over clears this source project without navigating away', async () => {
    const page = await loadLocalizer({
        responses: [response(200, [
            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
            {code: 'it-IT', label: 'Italian (Italy)'},
        ])],
        stored: storedState(),
    });

    page.handlers.get('reset-localizer:click')();

    assert.deepEqual(page.writes.at(-1), [
        `linguadventure_ai_localizer_v1:${sourceSnapshot().content_id}`,
        null,
    ]);
    assert.equal(page.elements.get('plan-panel').classList.contains('hidden'), true);
    assert.equal(page.navigations.length, 0);
});


test('a pending plan proposal locks approval and regeneration', async () => {
    const stored = JSON.parse(storedState());
    stored.approved = false;
    stored.persona_resolutions = [];
    stored.full_draft = null;
    stored.active_plan_refinement = {feedback: 'Clarify the timing.'};
    stored.plan_refinement_proposal = {
        summary: 'Timing clarified.',
        changes: [{path: 'assumptions', before: 'Old', after: 'New'}],
        proposed_plan: localizationPlan(),
        persona_reuse_suggestions: {},
    };
    const page = await loadLocalizer({
        responses: [response(200, [
            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
            {code: 'it-IT', label: 'Italian (Italy)'},
        ])],
        stored: JSON.stringify(stored),
    });

    for (const id of ['approve-plan', 'regenerate-plan', 'refine-plan']) {
        assert.equal(page.elements.get(id).disabled, true, id);
    }
});


test('malformed browser state is cleared instead of breaking the page', async () => {
    const malformed = JSON.stringify({
        source_content_id: sourceSnapshot().content_id,
        brief: {
            target_locale: 'it-IT', authoring_locale: 'en-GB',
            destination: '', must_preserve: '', adaptation_direction: '',
            prohibited_content: '',
        },
        plan: {unexpected: true},
        approved: true,
    });

    const page = await loadLocalizer({
        responses: [response(200, [
            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
            {code: 'it-IT', label: 'Italian (Italy)'},
        ])],
        stored: malformed,
    });

    assert.ok(page.writes.some(([key, value]) => (
        key === `linguadventure_ai_localizer_v1:${sourceSnapshot().content_id}`
        && value === null
    )));
    assert.equal(page.elements.get('plan-panel').classList.contains('hidden'), true);
});
