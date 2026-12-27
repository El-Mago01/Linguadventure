import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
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


function provenance(operation, workflow = 'creator') {
    return {
        actor_id: 1, workflow, operation, model_name: 'test-model',
        temperature: 0.3, prompt_identifier: `${workflow}.${operation}.v1`,
        prompt_fingerprint: 'a'.repeat(64), request_fingerprint: 'b'.repeat(64),
        result_fingerprint: 'c'.repeat(64), issued_at: '2026-12-27T12:00:00Z',
        source_content_id: null, receipt: `signed-${workflow}-${operation}`,
    };
}


function outlineResult() {
    return {
        authoring_provenance: provenance('generate_outline'),
        status: 'outline_ready',
        persona_reuse_suggestions: {
            'bakery-owner': [{
                persona_id: 7,
                display_name: 'Sofia Silva',
                role: 'Bakery owner',
                status: 'published',
            }],
        },
        outline: {
            title: 'The Missing Cake Order',
            summary: 'Trace a missing order through Porto.',
            objectives: ['Ask about dates'],
            setting: 'A bakery in Porto',
            tone: 'Friendly',
            complexity: 'moderate',
            complexity_rationale: 'Two connected clues.',
            estimated_minutes: 20,
            personas: [{
                proposal_key: 'bakery-owner',
                name_or_role: 'Bakery owner',
                narrative_role: 'Helps trace the order',
                description: 'Helpful and practical',
                reuse_candidate_ids: [7],
            }],
            scenes: [{
                scene_key: 'bakery-counter',
                title: 'At the counter',
                story_purpose: 'Discover the missing order',
                learning_purpose: 'Ask about dates',
                goal: 'Find the receipt',
                persona_keys: ['bakery-owner'],
                transition: 'The receipt reveals a clue',
            }],
            ending: 'A replacement is arranged.',
            assumptions: ['The ending should be realistic'],
        },
    };
}


function fullDraftResult() {
    return {
        authoring_provenance: provenance('generate_draft'),
        adventure: {
            title: 'The Missing Cake Order', complexity: 'moderate', minutes: 20,
            setting: 'A bakery in Porto', description: 'Trace a missing order.',
            intro: 'Your order is missing.', objectives: 'Ask about dates',
            story_outline: 'Inspect the receipt', cliff_hanger: 'A replacement is arranged.',
        },
        new_personas: [],
        scenes: [{
            scene_key: 'bakery-counter', persona_key: 'bakery-owner',
            title: 'At the counter', situation: 'The order is missing.',
            goal: 'Find the receipt.', steps: 'Ask for the date.', location: 'Bakery',
            intro: 'Approach the counter.', learning_focus: 'Dates', vocabulary: 'data',
            grammar: 'Questions', must: 'Reveal the receipt.', must_not: 'End early.',
            exit: 'The receipt is found.', ending: 'A replacement is arranged.',
        }],
        assumptions: [],
    };
}


function refinableDraftResult() {
    const draft = fullDraftResult();
    delete draft.authoring_provenance;
    draft.new_personas = [{
        proposal_key: 'bakery-owner', first_name: 'Sofia', last_name: 'Silva',
        nationality: 'Portuguese', description: 'A practical bakery owner',
        gender: 'female', age: 35, role: 'Bakery owner',
    }];
    return draft;
}


function structureRevisionProposal() {
    const proposedOutline = JSON.parse(JSON.stringify(outlineResult().outline));
    proposedOutline.personas.push({
        proposal_key: 'second-bank-employee',
        name_or_role: 'Second bank employee',
        narrative_role: 'Handles the enquiry at the second bank',
        description: 'Works only at the second bank',
        reuse_candidate_ids: [],
    });
    proposedOutline.scenes.push({
        scene_key: 'second-bank-visit',
        title: 'At the second bank',
        story_purpose: 'Compare a second account record',
        learning_purpose: 'Explain the problem to a new employee',
        goal: 'Obtain the second bank account information',
        persona_keys: ['second-bank-employee'],
        transition: 'The records can now be compared',
    });
    return {
        summary: 'The second bank now has a distinct employee and scene.',
        changes: [{
            path: 'personas.second-bank-employee',
            before: null,
            after: 'Second bank employee',
        }],
        proposed_outline: proposedOutline,
        persona_reuse_suggestions: {},
    };
}


function storedCreatorState(draft = refinableDraftResult()) {
    return JSON.stringify({
        brief: {
            target_locale: 'pt-PT', authoring_locale: 'en-GB', complexity: 'moderate',
            premise: 'A bakery loses a cake order.', learning_objectives: '', setting: '',
            tone: '', language_focus: '', persona_requirements: '', required_events: '',
            prohibited_content: '', ending_preference: '', approximate_minutes: null,
            preferred_scene_count: null,
        },
        questions: [], clarification_answers: [], outline: outlineResult().outline,
        approved: true,
        persona_resolutions: [{proposal_key: 'bakery-owner', mode: 'create'}],
        full_draft: draft,
        active_refinement: null,
        refinement_proposal: null,
    });
}


function makeElement(id, handlers, scrolls) {
    const classes = new Set(['hidden']);
    const children = [];
    return {
        id,
        value: '',
        textContent: '',
        disabled: false,
        children,
        dataset: {},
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
        replaceChildren(...nodes) {
            children.splice(0, children.length, ...nodes);
        },
        scrollIntoView(options) { scrolls.push({id: this.id, options}); },
        setAttribute() {},
    };
}


async function loadCreator({responses, stored = null, failWrite = null}) {
    const template = readFileSync(
        new URL('../../templates/admin/adventure_creator.html', import.meta.url),
        'utf8',
    );
    const templateIds = new Set(
        [...template.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]),
    );
    const script = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
    const handlers = new Map();
    const elements = new Map();
    const requests = [];
    const writes = [];
    const navigations = [];
    const scrolls = [];
    const queue = [...responses];
    const getElement = id => {
        if (!templateIds.has(id)) return null;
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers, scrolls));
        return elements.get(id);
    };
    const localStorage = {
        getItem: () => stored,
        setItem(key, value) {
            if (failWrite?.(key, value, writes.length)) throw new Error('Quota exceeded');
            writes.push([key, value]);
        },
        removeItem(key) { writes.push([key, null]); },
    };
    const context = vm.createContext({
        console: {error() {}},
        confirm: () => true,
        document: {
            getElementById: getElement,
            createElement: id => makeElement(id, handlers, scrolls),
        },
        fetch: async (url, options) => {
            requests.push({url, options});
            return queue.shift();
        },
        localStorage,
        window: {location: {assign(url) { navigations.push(url); }}},
    });

    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    return {elements, handlers, requests, writes, navigations, scrolls};
}


test('creator sends the brief and renders a browser-local outline', async () => {
    const page = await loadCreator({responses: [response(200, outlineResult())]});
    page.elements.get('target_locale').value = 'pt-PT';
    page.elements.get('authoring_locale').value = 'en-GB';
    page.elements.get('complexity').value = 'moderate';
    page.elements.get('premise').value = 'A bakery loses a cake order.';

    await page.handlers.get('generate-outline:click')();

    const request = page.requests[0];
    assert.equal(request.url, '/api/adventures/ai/outline');
    assert.deepEqual(JSON.parse(request.options.body), {
        target_locale: 'pt-PT',
        authoring_locale: 'en-GB',
        complexity: 'moderate',
        premise: 'A bakery loses a cake order.',
        learning_objectives: '',
        setting: '',
        tone: '',
        language_focus: '',
        persona_requirements: '',
        required_events: '',
        prohibited_content: '',
        ending_preference: '',
        approximate_minutes: null,
        preferred_scene_count: null,
        clarification_answers: [],
        clarification_round: 0,
        use_sensible_defaults: false,
    });
    assert.equal(page.elements.get('outline-title').textContent, 'The Missing Cake Order');
    assert.equal(page.elements.get('outline-summary').textContent, 'Trace a missing order through Porto.');
    assert.match(page.elements.get('personas-list').children[0].textContent, /Sofia Silva/);
    assert.equal(page.elements.get('outline-panel').classList.contains('hidden'), false);
    assert.ok(page.writes.some(([key, value]) => (
        key === 'linguadventure_ai_creator_v1' && value.includes('The Missing Cake Order')
    )));
});


test('creator can answer clarification by requesting sensible defaults', async () => {
    const clarification = response(200, {
        status: 'needs_clarification',
        questions: [{
            question_id: 'desired-tone',
            question: 'Should the story be humorous or realistic?',
            reason: 'Tone changes the scene design.',
        }],
    });
    const page = await loadCreator({
        responses: [clarification, response(200, outlineResult())],
    });
    page.elements.get('target_locale').value = 'pt-PT';
    page.elements.get('authoring_locale').value = 'en-GB';
    page.elements.get('complexity').value = 'moderate';
    page.elements.get('premise').value = 'A bakery loses a cake order.';

    await page.handlers.get('generate-outline:click')();
    assert.equal(page.elements.get('questions-panel').classList.contains('hidden'), false);
    assert.match(page.elements.get('questions-list').children[0].textContent, /humorous or realistic/);

    await page.handlers.get('use-defaults:click')();
    const secondPayload = JSON.parse(page.requests[1].options.body);
    assert.equal(secondPayload.clarification_round, 1);
    assert.equal(secondPayload.use_sensible_defaults, true);
    assert.equal(page.elements.get('outline-title').textContent, 'The Missing Cake Order');
});


test('approving an outline remains browser-local', async () => {
    const page = await loadCreator({responses: [
        response(200, outlineResult()), response(200, []),
    ]});
    page.elements.get('target_locale').value = 'pt-PT';
    page.elements.get('authoring_locale').value = 'en-GB';
    page.elements.get('complexity').value = 'moderate';
    page.elements.get('premise').value = 'A bakery loses a cake order.';
    await page.handlers.get('generate-outline:click')();

    await page.handlers.get('approve-outline:click')();

    const latest = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(latest.approved, true);
    assert.match(page.elements.get('status').textContent, /saved in this browser/i);
    assert.equal(page.requests.length, 2);
    assert.equal(page.requests[1].url, '/api/personas?target_locale=pt-PT');
});


test('creator restores and can clear its browser-local authoring project', async () => {
    const stored = JSON.stringify({
        brief: {
            target_locale: 'it-IT', authoring_locale: 'en-GB', complexity: 'simple',
            premise: 'A traveler needs help at a station.', learning_objectives: '',
            setting: '', tone: '', language_focus: '', persona_requirements: '',
            required_events: '', prohibited_content: '', ending_preference: '',
            approximate_minutes: null, preferred_scene_count: null,
        },
        questions: [], clarification_answers: [],
        outline: outlineResult().outline, approved: true,
    });
    const page = await loadCreator({responses: [], stored});

    assert.equal(page.elements.get('target_locale').value, 'it-IT');
    assert.equal(page.elements.get('outline-title').textContent, 'The Missing Cake Order');
    assert.equal(page.elements.get('approve-outline').textContent, 'Outline approved');

    await page.handlers.get('reset-creator:click')();

    assert.equal(page.elements.get('target_locale').value, 'pt-PT');
    assert.equal(page.elements.get('outline-panel').classList.contains('hidden'), true);
    assert.deepEqual(page.writes.at(-1), ['linguadventure_ai_creator_v1', null]);
});


test('creator discards an incomplete browser-local outline safely', async () => {
    const stored = JSON.stringify({
        brief: {
            target_locale: 'it-IT', authoring_locale: 'en-GB', complexity: 'simple',
            premise: 'A traveler needs help.', learning_objectives: '',
        },
        questions: [], clarification_answers: [], outline: {}, approved: false,
    });

    const page = await loadCreator({responses: [], stored});

    assert.equal(page.elements.get('target_locale').value, 'pt-PT');
    assert.equal(page.elements.get('outline-panel').classList.contains('hidden'), true);
    assert.deepEqual(page.writes.at(-1), ['linguadventure_ai_creator_v1', null]);
});


test('approved outline requires an explicit reuse-or-create persona decision', async () => {
    const personas = [{
        persona_id: 7, first_name: 'Sofia', last_name: 'Silva',
        role: 'Bakery owner', status: 'published', target_locale: 'pt-PT',
    }];
    const page = await loadCreator({
        responses: [response(200, outlineResult()), response(200, personas)],
    });
    page.elements.get('premise').value = 'A bakery loses a cake order.';
    page.elements.get('target_locale').value = 'pt-PT';
    page.elements.get('authoring_locale').value = 'en-GB';
    page.elements.get('complexity').value = 'moderate';
    await page.handlers.get('generate-outline:click')();
    await page.handlers.get('approve-outline:click')();

    assert.equal(page.requests[1].url, '/api/personas?target_locale=pt-PT');
    assert.equal(page.elements.get('persona-resolution-panel').classList.contains('hidden'), false);
    const select = page.elements.get('persona-resolution-list').children[0].children[1];
    assert.equal(select.value, '');
    assert.match(select.children[0].textContent, /Choose reuse or create/i);
    assert.match(select.children.at(-1).textContent, /Sofia Silva/);
});


test('creator generates a read-only full preview then saves and redirects', async () => {
    const personas = [{
        persona_id: 7, first_name: 'Sofia', last_name: 'Silva',
        role: 'Bakery owner', status: 'published', target_locale: 'pt-PT',
    }];
    const page = await loadCreator({responses: [
        response(200, outlineResult()), response(200, personas),
        response(200, fullDraftResult()),
        response(201, {
            adventure_id: 42, created_personas: {},
            reused_personas: {'bakery-owner': 7},
            redirect_url: '/admin/adventures/42/edit',
        }),
    ]});
    page.elements.get('premise').value = 'A bakery loses a cake order.';
    page.elements.get('target_locale').value = 'pt-PT';
    page.elements.get('authoring_locale').value = 'en-GB';
    page.elements.get('complexity').value = 'moderate';
    await page.handlers.get('generate-outline:click')();
    await page.handlers.get('approve-outline:click')();
    const select = page.elements.get('persona-resolution-list').children[0].children[1];
    select.value = 'reuse:7';
    await page.handlers.get('select:change')();

    await page.handlers.get('generate-draft:click')();
    const generation = page.requests[2];
    assert.equal(generation.url, '/api/adventures/ai/draft');
    const generationPayload = JSON.parse(generation.options.body);
    assert.deepEqual(generationPayload.persona_resolutions, [{
        proposal_key: 'bakery-owner', mode: 'reuse', persona_id: 7,
    }]);
    assert.equal(
        Object.hasOwn(generationPayload.outline.personas[0], 'reuse_candidates'),
        false,
    );
    assert.equal(page.elements.get('full-draft-panel').classList.contains('hidden'), false);
    assert.match(page.elements.get('full-draft-preview').textContent, /The Missing Cake Order/);

    await page.handlers.get('save-draft:click')();
    assert.equal(page.requests[3].url, '/api/adventures/ai/draft/save');
    const savePayload = JSON.parse(page.requests[3].options.body);
    assert.equal(savePayload.revision_history.version, 1);
    assert.equal(savePayload.revision_history.workflow, 'creator');
    assert.deepEqual(
        savePayload.revision_history.revisions.map(item => item.operation),
        ['generate_outline', 'generate_draft'],
    );
    assert.equal(savePayload.revision_history.revisions[1].snapshot.draft.adventure.title,
        'The Missing Cake Order');
    const canonical = value => {
        if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
        if (value && typeof value === 'object') return `{${Object.keys(value).sort().map(
            key => `${JSON.stringify(key)}:${canonical(value[key])}`
        ).join(',')}}`;
        return JSON.stringify(value);
    };
    assert.equal(
        savePayload.revision_history.revisions[1].content_fingerprint,
        createHash('sha256').update(canonical(
            savePayload.revision_history.revisions[1].snapshot
        )).digest('hex'),
    );
    assert.deepEqual(page.navigations, ['/admin/adventures/42/edit']);
    assert.deepEqual(page.writes.at(-1), ['linguadventure_ai_creator_v1', null]);
});


test('failed save keeps the preview and enables another save attempt', async () => {
    const stored = JSON.stringify({
        brief: {
            target_locale: 'pt-PT', authoring_locale: 'en-GB', complexity: 'moderate',
            premise: 'A bakery loses a cake order.', learning_objectives: '', setting: '',
            tone: '', language_focus: '', persona_requirements: '', required_events: '',
            prohibited_content: '', ending_preference: '', approximate_minutes: null,
            preferred_scene_count: null,
        },
        questions: [], clarification_answers: [], outline: outlineResult().outline,
        approved: true,
        persona_resolutions: [{proposal_key: 'bakery-owner', mode: 'create'}],
        full_draft: fullDraftResult(),
    });
    const page = await loadCreator({
        stored,
        responses: [response(500, {message: 'Storage failed.'})],
    });

    await page.handlers.get('save-draft:click')();

    assert.match(page.elements.get('status').textContent, /Storage failed/);
    assert.equal(page.elements.get('full-draft-panel').classList.contains('hidden'), false);
    assert.equal(page.elements.get('save-draft').disabled, false);
    assert.deepEqual(page.navigations, []);
});


test('legacy browser-local persona suggestions are migrated out of the outline', async () => {
    const legacyOutline = outlineResult().outline;
    legacyOutline.personas[0].reuse_candidates = [{
        persona_id: 7,
        display_name: 'Sofia Silva',
        role: 'Bakery owner',
        status: 'published',
    }];
    const stored = JSON.stringify({
        brief: {
            target_locale: 'pt-PT', authoring_locale: 'en-GB', complexity: 'moderate',
            premise: 'A bakery loses a cake order.', learning_objectives: '', setting: '',
            tone: '', language_focus: '', persona_requirements: '', required_events: '',
            prohibited_content: '', ending_preference: '', approximate_minutes: null,
            preferred_scene_count: null,
        },
        questions: [], clarification_answers: [], outline: legacyOutline,
        approved: true,
        persona_resolutions: [{
            proposal_key: 'bakery-owner', mode: 'reuse', persona_id: 7,
        }],
        full_draft: null,
    });
    const page = await loadCreator({
        stored,
        responses: [response(200, fullDraftResult())],
    });

    await page.handlers.get('generate-draft:click')();

    const payload = JSON.parse(page.requests[0].options.body);
    assert.equal(Object.hasOwn(payload.outline.personas[0], 'reuse_candidates'), false);
    assert.match(page.elements.get('personas-list').children[0].textContent, /Sofia Silva/);
    const migratedState = JSON.parse(page.writes[0][1]);
    assert.equal(migratedState.revision_history.revisions.length, 1);
    assert.equal(migratedState.revision_history.revisions[0].operation, 'legacy_save');
    assert.equal(migratedState.revision_history.revisions[0].provenance, null);
    assert.deepEqual(migratedState.persona_reuse_suggestions['bakery-owner'], [{
        persona_id: 7,
        display_name: 'Sofia Silva',
        role: 'Bakery owner',
        status: 'published',
    }]);
});


test('history panel restores a selected creator revision by appending history', async () => {
    const page = await loadCreator({responses: [
        response(200, outlineResult()), response(200, []),
        response(200, fullDraftResult()),
    ]});
    page.elements.get('premise').value = 'A bakery loses a cake order.';
    await page.handlers.get('generate-outline:click')();
    await page.handlers.get('approve-outline:click')();
    const select = page.elements.get('persona-resolution-list').children[0].children[1];
    select.value = 'create';
    await page.handlers.get('select:change')();
    await page.handlers.get('generate-draft:click')();

    assert.equal(page.elements.get('authoring-history-panel').classList.contains('hidden'), false);
    assert.equal(page.elements.get('authoring-history-list').children.length, 2);
    await page.handlers.get('restore-revision-1:click')();

    const restored = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(restored.full_draft, null);
    assert.deepEqual(
        restored.revision_history.revisions.map(item => item.operation),
        ['generate_outline', 'generate_draft', 'restore'],
    );
    assert.equal(restored.revision_history.revisions.at(-1).restored_revision, 1);
});


test('storage failure rejects an applied revision and preserves the prior draft', async () => {
    const proposedDraft = refinableDraftResult();
    proposedDraft.adventure.description = 'Changed description.';
    const proposal = {
        summary: 'Changed the description.',
        changes: [{path: 'adventure.description', before: 'Trace a missing order.', after: 'Changed description.'}],
        proposed_draft: proposedDraft,
        authoring_provenance: provenance('apply_section_refinement'),
    };
    const page = await loadCreator({
        responses: [response(200, proposal)],
        stored: storedCreatorState(),
        failWrite: (_key, value) => {
            const parsed = JSON.parse(value);
            return parsed.revision_history?.revisions?.length > 1
                && parsed.full_draft?.adventure?.description === 'Changed description.';
        },
    });
    await page.handlers.get('refine-adventure:click')();
    page.elements.get('refinement-feedback').value = 'Change the description.';
    await page.handlers.get('request-refinement:click')();
    await page.handlers.get('apply-refinement:click')();

    assert.match(page.elements.get('status').textContent, /browser storage is full/i);
    assert.equal(
        JSON.parse(page.writes.at(-1)[1]).full_draft.adventure.description,
        'Trace a missing order.',
    );
});


test('the 100 revision limit rejects another accepted browser change', async () => {
    const stored = JSON.parse(storedCreatorState());
    stored.revision_history = {
        version: 1,
        workflow: 'creator',
        current_revision: 100,
        revisions: Array.from({length: 100}, (_unused, index) => ({
            revision_number: index + 1,
            workflow: 'creator',
            stage: 'draft',
            operation: 'legacy_save',
            snapshot: {state: {}},
            summary: `Revision ${index + 1}`,
            changed_fields: ['draft'],
            parent_revision: index || null,
        })),
    };
    const page = await loadCreator({
        responses: [response(200, fullDraftResult())],
        stored: JSON.stringify(stored),
    });

    await page.handlers.get('regenerate-draft:click')();

    assert.match(page.elements.get('status').textContent, /already has 100 revisions/i);
    assert.equal(
        page.elements.get('full-draft-preview').textContent,
        'The Missing Cake Order',
    );
    assert.equal(page.writes.length, 0);
});


test('complete preview offers adventure, scene, and new-persona refinement', async () => {
    const page = await loadCreator({responses: [], stored: storedCreatorState()});

    assert.equal(typeof page.handlers.get('refine-adventure:click'), 'function');
    assert.equal(typeof page.handlers.get('refine-scene-bakery-counter:click'), 'function');
    assert.equal(typeof page.handlers.get('refine-persona-bakery-owner:click'), 'function');
});


test('scene feedback produces a reviewed proposal that can be applied', async () => {
    const proposedDraft = refinableDraftResult();
    proposedDraft.scenes[0].goal = 'Find the receipt and verify the collection date.';
    const proposal = {
        summary: 'The scene goal now makes the investigation more explicit.',
        changes: [{
            path: 'scenes.bakery-counter.goal',
            before: 'Find the receipt.',
            after: 'Find the receipt and verify the collection date.',
        }],
        proposed_draft: proposedDraft,
    };
    const page = await loadCreator({
        responses: [response(200, proposal)],
        stored: storedCreatorState(),
    });

    await page.handlers.get('refine-scene-bakery-counter:click')();
    assert.equal(page.elements.get('refinement-panel').classList.contains('hidden'), false);
    assert.equal(page.scrolls.at(-1).id, 'refinement-panel');
    assert.match(page.elements.get('refinement-scope-label').textContent, /At the counter/);
    page.elements.get('refinement-feedback').value = (
        'Make the learner verify the collection date before continuing.'
    );
    await page.handlers.get('request-refinement:click')();

    const request = page.requests[0];
    assert.equal(request.url, '/api/adventures/ai/draft/refine');
    const payload = JSON.parse(request.options.body);
    assert.deepEqual(payload.scope, {type: 'scene', key: 'bakery-counter'});
    assert.equal(
        payload.feedback,
        'Make the learner verify the collection date before continuing.',
    );
    assert.equal(page.elements.get('refinement-proposal-panel').classList.contains('hidden'), false);
    assert.equal(page.scrolls.at(-1).id, 'refinement-proposal-panel');
    assert.match(page.elements.get('refinement-proposal-summary').textContent, /more explicit/);
    assert.match(page.elements.get('refinement-changes').children[0].textContent, /Find the receipt\./);
    assert.match(page.elements.get('refinement-changes').children[0].textContent, /verify the collection date/);
    assert.equal(page.elements.get('save-draft').disabled, true);

    await page.handlers.get('apply-refinement:click')();

    const applied = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(
        applied.full_draft.scenes[0].goal,
        'Find the receipt and verify the collection date.',
    );
    assert.equal(applied.active_refinement, null);
    assert.equal(applied.refinement_proposal, null);
    assert.equal(page.elements.get('save-draft').disabled, false);
});


test('pending proposal survives reload and discard leaves the draft unchanged', async () => {
    const originalDraft = refinableDraftResult();
    const proposedDraft = refinableDraftResult();
    proposedDraft.adventure.description = 'A more detailed investigation.';
    const stored = JSON.parse(storedCreatorState(originalDraft));
    stored.active_refinement = {
        scope: {type: 'adventure'},
        label: 'Adventure overview',
        feedback: 'Explain the investigation more clearly.',
    };
    stored.refinement_proposal = {
        summary: 'The overview is more explicit.',
        changes: [{
            path: 'adventure.description',
            before: 'Trace a missing order.',
            after: 'A more detailed investigation.',
        }],
        proposed_draft: proposedDraft,
    };
    const page = await loadCreator({responses: [], stored: JSON.stringify(stored)});

    assert.equal(page.elements.get('refinement-proposal-panel').classList.contains('hidden'), false);
    assert.equal(page.elements.get('save-draft').disabled, true);
    await page.handlers.get('discard-refinement:click')();

    const discarded = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(discarded.full_draft.adventure.description, 'Trace a missing order.');
    assert.equal(discarded.active_refinement, null);
    assert.equal(discarded.refinement_proposal, null);
    assert.equal(page.elements.get('save-draft').disabled, false);
});


test('failed refinement retains the feedback and original draft', async () => {
    const page = await loadCreator({
        responses: [response(502, {
            message: 'The AI could not produce a valid refinement.',
            reason: 'The proposed persona name already exists; choose a different name.',
        })],
        stored: storedCreatorState(),
    });
    await page.handlers.get('refine-adventure:click')();
    page.elements.get('refinement-feedback').value = 'Make the overview warmer.';

    await page.handlers.get('request-refinement:click')();

    const retained = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(retained.active_refinement.feedback, 'Make the overview warmer.');
    assert.equal(retained.full_draft.adventure.description, 'Trace a missing order.');
    assert.equal(retained.refinement_proposal, null);
    assert.match(page.elements.get('status').textContent, /could not produce/);
    assert.match(page.elements.get('status').textContent, /persona name already exists/);
    assert.equal(page.elements.get('request-refinement').disabled, false);
});


test('structural revision proposal applies by returning to unapproved outline', async () => {
    const proposal = structureRevisionProposal();
    const page = await loadCreator({
        responses: [response(200, proposal)],
        stored: storedCreatorState(),
    });

    await page.handlers.get('revise-structure:click')();
    assert.equal(
        page.elements.get('structure-revision-panel').classList.contains('hidden'),
        false,
    );
    assert.equal(page.scrolls.at(-1).id, 'structure-revision-panel');
    page.elements.get('structure-revision-feedback').value = (
        'Use a distinct employee at each bank.'
    );
    await page.handlers.get('request-structure-revision:click')();

    const request = page.requests[0];
    assert.equal(request.url, '/api/adventures/ai/outline/refine');
    const payload = JSON.parse(request.options.body);
    assert.equal(payload.feedback, 'Use a distinct employee at each bank.');
    assert.equal(payload.project.persona_resolutions.length, 1);
    assert.equal(payload.draft.adventure.title, 'The Missing Cake Order');
    assert.equal(
        page.elements.get('structure-revision-proposal-panel')
            .classList.contains('hidden'),
        false,
    );
    assert.equal(page.elements.get('save-draft').disabled, true);

    await page.handlers.get('apply-structure-revision:click')();

    const applied = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(applied.outline.scenes.at(-1).scene_key, 'second-bank-visit');
    assert.equal(applied.approved, false);
    assert.deepEqual(applied.persona_resolutions, []);
    assert.deepEqual(applied.persona_reuse_suggestions, {});
    assert.equal(applied.full_draft, null);
    assert.equal(applied.active_refinement, null);
    assert.equal(applied.refinement_proposal, null);
    assert.equal(applied.active_structure_revision, null);
    assert.equal(applied.structure_revision_proposal, null);
    assert.equal(page.scrolls.at(-1).id, 'outline-panel');
});


test('discarding a persisted structural proposal keeps the current draft', async () => {
    const stored = JSON.parse(storedCreatorState());
    stored.active_structure_revision = {
        feedback: 'Use a distinct employee at each bank.',
    };
    stored.structure_revision_proposal = structureRevisionProposal();
    const page = await loadCreator({responses: [], stored: JSON.stringify(stored)});

    assert.equal(
        page.elements.get('structure-revision-proposal-panel')
            .classList.contains('hidden'),
        false,
    );
    assert.equal(page.elements.get('save-draft').disabled, true);
    await page.handlers.get('discard-structure-revision:click')();

    const discarded = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(discarded.outline.title, 'The Missing Cake Order');
    assert.equal(discarded.full_draft.adventure.title, 'The Missing Cake Order');
    assert.equal(discarded.persona_resolutions.length, 1);
    assert.equal(discarded.active_structure_revision, null);
    assert.equal(discarded.structure_revision_proposal, null);
    assert.equal(page.elements.get('save-draft').disabled, false);
});
