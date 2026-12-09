import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const template = readFileSync(
    new URL('../../templates/play/adventure_evaluation.html', import.meta.url),
    'utf8',
);
const inlineScripts = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const evaluationScript = inlineScripts.at(-1)[1];

function makeElement(id, handlers) {
    const classes = new Set(['hidden']);
    const children = [];
    return {
        id,
        textContent: '',
        href: '',
        src: '',
        className: '',
        children,
        classList: {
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
        append(...nodes) { children.push(...nodes); },
        replaceChildren(...nodes) {
            children.splice(0, children.length, ...nodes);
        },
        setAttribute() {},
        focus() {},
        click() {},
    };
}

async function renderEvaluation() {
    const handlers = new Map();
    const elements = new Map();
    const getElement = id => {
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };
    const responseBody = {
        adventure: {
            title: 'A Day in Lisbon',
            description: 'Practice Portuguese.',
            completed: true,
            completed_at: null,
            total_scenes: 2,
            completed_scenes: 2,
            goal_achieved: 'completed',
            image_url: '',
        },
        evaluation: {
            summary: 'Completed every role-play successfully.',
            estimated_CEFR_level: 'A2',
            strengths: 'Clear questions;Relevant vocabulary',
            areas_to_improve: 'Verb conjugation;Longer answers',
            practice_tips: 'Practice asking follow-up questions.',
            missing_to_next_level: 'Connect sentences with linking words.',
        },
        session_data: {scenes: []},
    };
    const context = vm.createContext({
        console,
        document: {
            getElementById: getElement,
            createElement: id => makeElement(id, handlers),
            querySelectorAll: () => [],
        },
        fetch: async () => ({
            ok: true,
            status: 200,
            async json() { return responseBody; },
        }),
        location: {pathname: '/adventure_evaluation/4/'},
    });

    vm.runInContext(evaluationScript, context);
    await new Promise(resolve => setImmediate(resolve));
    return {getElement};
}

test('overall evaluation displays both practice fields separately', async () => {
    const page = await renderEvaluation();

    assert.equal(
        page.getElement('practice-tips').textContent,
        'Practice asking follow-up questions.',
    );
    assert.equal(
        page.getElement('missing-next-level').textContent,
        'Connect sentences with linking words.',
    );
});
