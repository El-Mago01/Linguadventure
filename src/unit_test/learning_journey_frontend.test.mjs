import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const template = readFileSync(
    new URL('../../templates/site_landing/student_home.html', import.meta.url),
    'utf8',
);
const inlineScripts = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const studentHomeScript = inlineScripts.at(-1)[1];

function makeElement(id, handlers) {
    const classes = new Set(id === 'journey-content' ? ['hidden'] : []);
    return {
        id,
        value: '',
        textContent: '',
        innerHTML: '',
        classList: {
            add(...names) { names.forEach(name => classes.add(name)); },
            remove(...names) { names.forEach(name => classes.delete(name)); },
            contains(name) { return classes.has(name); },
            toggle(name, force) {
                const enabled = force ?? !classes.has(name);
                if (enabled) classes.add(name);
                else classes.delete(name);
                return enabled;
            },
        },
        addEventListener(type, handler) {
            handlers.set(`${id}:${type}`, handler);
        },
        setAttribute() {},
        contains() { return false; },
    };
}

async function renderJourney() {
    const handlers = new Map();
    const elements = new Map();
    const getElement = id => {
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };
    const journey = {
        summary: {
            adventures_started: 1,
            adventures_completed: 0,
            scenes_completed: 1,
            highest_estimated_CEFR_level: 'B1',
        },
        recent_feedback: [{
            adventure_title: 'Lisbon Adventure',
            scene_title: 'At the café',
            summary: 'Ordered and asked for the price.',
            estimated_CEFR_level: 'B1',
            strengths: ['Quanto custa?'],
            improvements: ['Add por favor'],
            completed_at: '2026-12-03T10:00:00Z',
            score: null,
        }],
        learned_vocabulary: {
            implemented: true,
            total_words: 2,
            items: ['café', 'obrigado'],
        },
        learned_grammar: {
            implemented: true,
            total_topics: 1,
            items: ['Practise accents'],
        },
    };

    const context = vm.createContext({
        console,
        Date,
        URL,
        document: {
            getElementById: getElement,
            addEventListener() {},
        },
        window: {location: {origin: 'http://localhost'}},
        fetch: async url => ({
            ok: true,
            status: 200,
            async json() {
                return url === '/api/learning_journey' ? journey : [];
            },
        }),
    });

    vm.runInContext(studentHomeScript, context);
    await new Promise(resolve => setImmediate(resolve));
    await new Promise(resolve => setImmediate(resolve));
    return {getElement};
}

test('learning journey renders the scene summary, level, focus, and tracked items', async () => {
    const page = await renderJourney();
    const feedback = page.getElement('recent-feedback').innerHTML;

    assert.match(feedback, /Lisbon Adventure/);
    assert.match(feedback, /Ordered and asked for the price\./);
    assert.match(feedback, /CEFR B1/);
    assert.equal(page.getElement('learning-focus').textContent, 'Add por favor');
    assert.equal(page.getElement('vocab-total').textContent, '2 words');
    assert.match(page.getElement('vocab-items').innerHTML, /café/);
    assert.equal(page.getElement('grammar-total').textContent, '1 topic');
    assert.match(page.getElement('grammar-items').innerHTML, /Practise accents/);
});
