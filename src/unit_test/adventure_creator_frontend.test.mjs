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


function outlineResult() {
    return {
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


function makeElement(id, handlers) {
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
            handlers.set(`${id}:${type}`, handler);
        },
        append(...nodes) { children.push(...nodes); },
        replaceChildren(...nodes) {
            children.splice(0, children.length, ...nodes);
        },
        setAttribute() {},
    };
}


async function loadCreator({responses, stored = null}) {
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
    const queue = [...responses];
    const getElement = id => {
        if (!templateIds.has(id)) return null;
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };
    const localStorage = {
        getItem: () => stored,
        setItem(key, value) { writes.push([key, value]); },
        removeItem(key) { writes.push([key, null]); },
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
        localStorage,
        window: {location: {assign(url) { navigations.push(url); }}},
    });

    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    return {elements, handlers, requests, writes, navigations};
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
    assert.deepEqual(migratedState.persona_reuse_suggestions['bakery-owner'], [{
        persona_id: 7,
        display_name: 'Sofia Silva',
        role: 'Bakery owner',
        status: 'published',
    }]);
});
