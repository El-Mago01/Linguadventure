import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const template = readFileSync(
    new URL('../../templates/play/scene_player.html', import.meta.url),
    'utf8',
);
const inlineScripts = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const playerScript = inlineScripts.at(-1)[1];

function makeElement(id, handlers) {
    const classes = new Set();
    return {
        id,
        value: '',
        textContent: '',
        disabled: false,
        hidden: false,
        className: '',
        classList: {
            add(...names) {
                names.forEach((name) => classes.add(name));
            },
            remove(...names) {
                names.forEach((name) => classes.delete(name));
            },
            contains(name) {
                return classes.has(name);
            },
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
        appendChild() {},
        replaceChildren() {},
        scrollIntoView() {},
        setAttribute() {},
        showModal() {},
        close() {},
        requestSubmit() {},
    };
}

async function clickRetake() {
    const handlers = new Map();
    const elements = new Map();
    let reloadCount = 0;

    const getElement = (id) => {
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };

    const response = {
        ok: true,
        status: 200,
        async json() {
            return {
                adventure: { title: 'Lisbon Adventure' },
                scene: {
                    title: 'At the station',
                    goal: 'Ask for directions',
                    vocabulary: '',
                    grammar: '',
                },
                persona: {},
                can_play: true,
                scene_completed: true,
                adventure_completed: false,
                next_scene_id: null,
                next_scene_unlocked: false,
                feedback: {},
                attempt_id: 2,
            };
        },
        async text() {
            return '';
        },
    };

    const context = vm.createContext({
        console,
        navigator: { language: 'en-US' },
        document: {
            getElementById: getElement,
            createElement: (tag) => makeElement(tag, handlers),
        },
        fetch: async () => response,
        window: {
            location: {
                pathname: '/play_scene/1/2',
                reload() {
                    reloadCount += 1;
                },
            },
            confirm: () => true,
            addEventListener() {},
        },
    });

    vm.runInContext(playerScript, context);
    await new Promise((resolve) => setImmediate(resolve));
    await handlers.get('retake-button:click')();

    return reloadCount;
}

test('retaking a completed scene reloads it as a fresh conversation', async () => {
    assert.equal(await clickRetake(), 1);
});
