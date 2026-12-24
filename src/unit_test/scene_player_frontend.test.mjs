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
    const children = [];
    return {
        id,
        children,
        value: '',
        textContent: '',
        disabled: false,
        hidden: false,
        className: '',
        scrollCalls: 0,
        focusCalls: 0,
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
        append(...items) { children.push(...items); },
        appendChild(item) { children.push(item); },
        replaceChildren(...items) {
            children.splice(0, children.length, ...items);
        },
        scrollIntoView() { this.scrollCalls += 1; },
        focus() { this.focusCalls += 1; },
        setAttribute() {},
        showModal() {},
        close() {},
        requestSubmit() {},
    };
}

async function completeScene(turnOverrides = {}) {
    const handlers = new Map();
    const elements = new Map();
    const createdElements = [];
    const audioInstances = [];

    const getElement = (id) => {
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };

    class FakeAudio {
        constructor(url) {
            this.url = url;
            this.pauseCalls = 0;
            this.playCalls = 0;
            audioInstances.push(this);
        }

        play() {
            this.playCalls += 1;
            return Promise.resolve();
        }

        pause() {
            this.pauseCalls += 1;
        }
    }

    const context = vm.createContext({
        console,
        navigator: {language: 'en-US'},
        Audio: FakeAudio,
        document: {
            getElementById: getElement,
            createElement: (tag) => {
                const element = makeElement(tag, handlers);
                createdElements.push(element);
                return element;
            },
        },
        fetch: async (_url, options = {}) => ({
            ok: true,
            status: 200,
            async json() {
                if (options.method === 'PUT') {
                    return {
                        student_turn: {role: 'student', text: 'Obrigado.'},
                        persona_turn: {
                            role: 'persona',
                            text: 'Foi um prazer. Ate logo!',
                            audio_url: '/audio/final-reply.mp3',
                        },
                        scene_completed: true,
                        adventure_completed: false,
                        next_scene_id: 3,
                        next_scene_unlocked: true,
                        feedback: {summary: 'You completed the scene.'},
                        ...turnOverrides,
                    };
                }
                return {
                    adventure: {title: 'Lisbon Adventure', target_locale: 'pt-PT'},
                    scene: {
                        title: 'At the cafe',
                        goal: 'Order a coffee',
                        vocabulary: '',
                        grammar: '',
                    },
                    persona: {first_name: 'Miguel'},
                    can_play: true,
                    scene_completed: false,
                    attempt_id: 4,
                    attempt_number: 1,
                    turns: [],
                };
            },
            async text() { return ''; },
        }),
        window: {
            location: {pathname: '/play_scene/1/2'},
            addEventListener() {},
        },
    });

    getElement('auto-audio').checked = true;
    vm.runInContext(playerScript, context);
    await new Promise((resolve) => setImmediate(resolve));
    getElement('message-input').value = 'Obrigado.';
    handlers.get('message-form:submit')({preventDefault() {}});
    await new Promise((resolve) => setImmediate(resolve));

    return {audioInstances, createdElements, elements, handlers, getElement};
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

test('a completing turn leaves the final persona reply visible until feedback is requested', async () => {
    const result = await completeScene();
    const finalReply = result.createdElements.find(
        element => element.textContent === 'Foi um prazer. Ate logo!',
    );

    assert.ok(finalReply, 'the final persona reply should be rendered');
    assert.equal(result.getElement('reflection').classList.contains('hidden'), true);
    assert.equal(result.getElement('closed-note').classList.contains('hidden'), false);
    assert.equal(result.getElement('reflection').scrollCalls, 0);
    assert.equal(result.audioInstances.at(-1)?.playCalls, 1);
    assert.equal(result.audioInstances.at(-1)?.pauseCalls, 0);
});

test('ordinary completion notice appears beneath the final persona reply', async () => {
    const result = await completeScene();
    const transcript = result.getElement('transcript');
    const notice = result.getElement('closed-note');

    assert.equal(
        result.getElement('closed-note-title').textContent,
        'Scene complete. Continue when you are ready.',
    );
    assert.equal(notice.classList.contains('hidden'), false);
    assert.ok(
        result.createdElements.some(
            element => element.textContent === 'Foi um prazer. Ate logo!',
        ),
    );
    assert.ok(transcript.children.length > 0);
});

test('final-scene completion uses the adventure-complete notice', async () => {
    const result = await completeScene({
        adventure_completed: true,
        next_scene_id: null,
        next_scene_unlocked: false,
    });

    assert.equal(
        result.getElement('closed-note-title').textContent,
        'Adventure complete. The story has concluded.',
    );
});

test('unsuccessful turn-limit ending offers a retake without claiming completion', async () => {
    const result = await completeScene({
        scene_completed: false,
        adventure_completed: false,
        attempt_ended: true,
        next_scene_id: 3,
        next_scene_unlocked: false,
        feedback: {goal_achieved: false},
    });

    assert.equal(result.getElement('closed-note').classList.contains('hidden'), false);
    assert.equal(result.getElement('closed-note-title').textContent, 'Attempt ended');
    assert.equal(result.getElement('closed-retake-button').classList.contains('hidden'), false);
    assert.equal(result.getElement('message-form').classList.contains('hidden'), true);
    assert.equal(result.getElement('reflection-heading').textContent, 'Attempt ended');
    assert.equal(
        result.getElement('feedback-message').textContent,
        'This attempt ended before the scene goal was reached.',
    );
    assert.doesNotMatch(result.getElement('closed-note-title').textContent, /complete/i);
});

test('the feedback action reveals, scrolls to, and focuses the scene feedback', async () => {
    const result = await completeScene();
    const openFeedback = result.handlers.get('view-feedback-button:click');

    assert.equal(typeof openFeedback, 'function');
    openFeedback();

    assert.equal(result.getElement('reflection').classList.contains('hidden'), false);
    assert.equal(result.getElement('reflection').scrollCalls, 1);
    assert.equal(result.getElement('reflection-heading').focusCalls, 1);
});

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
