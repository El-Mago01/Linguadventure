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
                reuse_candidates: [{
                    persona_id: 7,
                    display_name: 'Sofia Silva',
                    role: 'Bakery owner',
                    status: 'published',
                }],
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
    });

    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    return {elements, handlers, requests, writes};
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
    const page = await loadCreator({responses: [response(200, outlineResult())]});
    page.elements.get('target_locale').value = 'pt-PT';
    page.elements.get('authoring_locale').value = 'en-GB';
    page.elements.get('complexity').value = 'moderate';
    page.elements.get('premise').value = 'A bakery loses a cake order.';
    await page.handlers.get('generate-outline:click')();

    await page.handlers.get('approve-outline:click')();

    const latest = JSON.parse(page.writes.at(-1)[1]);
    assert.equal(latest.approved, true);
    assert.match(page.elements.get('status').textContent, /saved in this browser/i);
    assert.equal(page.requests.length, 1);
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
