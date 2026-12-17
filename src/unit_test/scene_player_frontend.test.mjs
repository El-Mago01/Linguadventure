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

test('desktop window scroll reaches feedback below a completed conversation', () => {
    const body = template.match(/<body class="([^"]+)"/)?.[1] ?? '';
    const conversation = template.match(
        /<section id="conversation" class="([^"]+)"/
    )?.[1] ?? '';
    const transcript = template.match(
        /<div id="transcript"[^>]*class="([^"]+)"/
    )?.[1] ?? '';

    assert.doesNotMatch(body, /(?:^|\s)lg:h-dvh(?:\s|$)/);
    assert.doesNotMatch(body, /(?:^|\s)lg:overflow-hidden(?:\s|$)/);
    assert.doesNotMatch(conversation, /(?:^|\s)lg:overflow-hidden(?:\s|$)/);
    assert.match(conversation, /lg:grid-cols-\[.*300px.*minmax\(0,1fr\).*300px.*\]/);
    assert.match(transcript, /(?:^|\s)overflow-y-auto(?:\s|$)/);
});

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
        append() {},
        appendChild() {},
        replaceChildren() {},
        scrollIntoView() {},
        setAttribute() {},
        showModal() {},
        close() {},
        requestSubmit() {},
    };
}

async function loadPersonaLabels(persona) {
    const handlers = new Map();
    const elements = new Map();
    const createdElements = [];

    const getElement = (id) => {
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };

    const response = {
        ok: true,
        status: 200,
        async json() {
            return {
                adventure: {title: 'Lisbon Adventure'},
                scene: {
                    title: 'At the café',
                    goal: 'Order a coffee',
                    vocabulary: '',
                    grammar: '',
                },
                persona,
                can_play: true,
                turns: [{role: 'persona', text: 'Bom dia!'}],
            };
        },
        async text() {
            return '';
        },
    };

    const context = vm.createContext({
        console,
        navigator: {language: 'en-US'},
        document: {
            getElementById: getElement,
            createElement: (tag) => {
                const element = makeElement(tag, handlers);
                createdElements.push(element);
                return element;
            },
        },
        fetch: async () => response,
        window: {
            location: {pathname: '/play_scene/1/1'},
            addEventListener() {},
        },
    });

    vm.runInContext(playerScript, context);
    await new Promise((resolve) => setImmediate(resolve));

    const personaTurnLabel = createdElements.find(
        element => element.className.includes('font-semibold') &&
            element.textContent === 'Miguel (Pereira)',
    );
    return {
        heading: getElement('persona-name').textContent,
        turnLabel: personaTurnLabel?.textContent,
    };
}

async function clickRetake() {
    const handlers = new Map();
    const elements = new Map();
    const requests = [];

    const getElement = (id) => {
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };

    const context = vm.createContext({
        console,
        navigator: { language: 'en-US' },
        document: {
            getElementById: getElement,
            createElement: (tag) => makeElement(tag, handlers),
        },
        fetch: async (url, options = {}) => {
            requests.push({url, method: options.method ?? 'GET'});
            if (options.method === 'POST') {
                return {
                    ok: true,
                    status: 200,
                    async json() {
                        return {
                            attempt_id: null,
                            attempt_number: 3,
                            persona_turn: null,
                        };
                    },
                    async text() { return ''; },
                };
            }
            return {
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
                        attempt_number: 2,
                    };
                },
                async text() { return ''; },
            };
        },
        window: {
            location: { pathname: '/play_scene/1/2' },
            confirm: () => true,
            addEventListener() {},
        },
    });

    vm.runInContext(playerScript, context);
    await new Promise((resolve) => setImmediate(resolve));
    await handlers.get('retake-button:click')();

    return {
        requests,
        attemptLabel: getElement('attempt-label').textContent,
        reflectionHidden: getElement('reflection').classList.contains('hidden'),
        messageFormHidden: getElement('message-form').classList.contains('hidden'),
    };
}

async function startSpeechForAdventure(responseData) {
    const handlers = new Map();
    const elements = new Map();
    let recognition = null;

    const getElement = (id) => {
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };

    class FakeSpeechRecognition {
        constructor() {
            recognition = this;
        }

        start() {}
        abort() {}
        stop() {}
    }

    const context = vm.createContext({
        console,
        navigator: {language: 'en-US'},
        document: {
            getElementById: getElement,
            createElement: (tag) => makeElement(tag, handlers),
        },
        fetch: async () => ({
            ok: true,
            status: 200,
            async json() {
                return responseData;
            },
            async text() {
                return '';
            },
        }),
        window: {
            location: {pathname: '/play_scene/1/1'},
            SpeechRecognition: FakeSpeechRecognition,
            addEventListener() {},
        },
    });

    vm.runInContext(playerScript, context);
    await new Promise((resolve) => setImmediate(resolve));
    handlers.get('speak-button:click')();

    return recognition?.lang;
}

test('retaking a completed scene explicitly starts a fresh temporary attempt', async () => {
    const result = await clickRetake();

    assert.deepEqual(result.requests.map(({url, method}) => ({url, method})), [
        {url: '/api/play_scene/1/2', method: 'GET'},
        {url: '/api/play_scene/1/2/attempts', method: 'POST'},
    ]);
    assert.equal(result.attemptLabel, '· Attempt 3');
    assert.equal(result.reflectionHidden, true);
    assert.equal(result.messageFormHidden, false);
});

test('persona first and last names label the scene and conversation', async () => {
    const labels = await loadPersonaLabels({
        first_name: 'Miguel',
        last_name: 'Pereira',
        role: 'Café owner',
        description: 'A friendly café owner',
        image_url: '',
    });

    assert.equal(labels.heading, 'Miguel (Pereira)');
    assert.equal(labels.turnLabel, 'Miguel (Pereira)');
});

test('speech recognition uses the adventure target locale, not scene learning focus', async () => {
    const recognitionLanguage = await startSpeechForAdventure({
        adventure: {
            title: 'Lisbon Adventure',
            target_locale: 'pt-PT',
        },
        scene: {
            title: 'At the café',
            goal: 'Order a coffee',
            vocabulary: '',
            grammar: '',
            language: 'No objective for this scene',
            learning_focus: 'No objective for this scene',
        },
        persona: {},
        can_play: true,
        turns: [],
    });

    assert.equal(recognitionLanguage, 'pt-PT');
});
