import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const template = readFileSync(
    new URL('../../templates/admin/adventure_editor.html', import.meta.url),
    'utf8',
);
const templateIds = new Set(
    [...template.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]),
);
const inlineScripts = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const editorScript = inlineScripts.at(-1)[1];

function makeElement(id, handlers) {
    const classes = new Set();
    const children = [];
    return {
        id,
        value: '',
        textContent: '',
        disabled: false,
        files: [],
        children,
        classList: {
            add(...names) { names.forEach(name => classes.add(name)); },
            remove(...names) { names.forEach(name => classes.delete(name)); },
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
        add(node) { children.push(node); },
        replaceChildren(...nodes) {
            children.splice(0, children.length, ...nodes);
        },
        setAttribute() {},
        removeAttribute() {},
        focus() {},
        click() {},
    };
}

function response(status, body) {
    return {
        status,
        ok: status >= 200 && status < 300,
        async json() { return body; },
        async text() {
            return typeof body === 'string' ? body : JSON.stringify(body);
        },
    };
}

async function loadEditor({sceneSteps = 'Ask for directions.', saveResponse}) {
    const handlers = new Map();
    const elements = new Map();
    const requests = [];
    const getElement = id => {
        if (!templateIds.has(id)) return null;
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };
    const adventure = {
        adventure_id: 5,
        title: 'Lisbon Adventure',
        language: 'Portuguese',
        target_locale: 'pt-PT',
        status: 'published',
        version: 2,
        complexity: 'moderate',
        minutes: 10,
        setting: 'Lisbon',
        description: '',
        intro: '',
        objectives: '',
        story_outline: '',
        cliff_hanger: '',
        image_url: '',
        scenes: [{
            scene_id: 8,
            title: 'At the station',
            persona_id: 2,
            steps: sceneSteps,
        }],
    };

    const context = vm.createContext({
        console: {log() {}, error() {}},
        alert() {},
        confirm: () => true,
        Option: function Option(text, value) { return {text, value}; },
        FileReader: class {},
        Blob: class {},
        URL: {createObjectURL: () => '', revokeObjectURL() {}},
        localStorage: {getItem: () => null, setItem() {}},
        document: {
            getElementById: getElement,
            createElement: id => makeElement(id, handlers),
            body: {append() {}},
        },
        window: {location: {pathname: '/admin/adventures/5/edit'}},
        fetch: async (url, options = {}) => {
            requests.push({url, options});
            if (url.startsWith('/api/personas')) return response(200, [{
                persona_id: 2,
                first_name: 'Miguel',
                last_name: 'Pereira',
                target_locale: 'pt-PT',
                status: 'draft',
            }]);
            if (!options.method) return response(200, adventure);
            return saveResponse;
        },
    });

    vm.runInContext(editorScript, context);
    await new Promise(resolve => setImmediate(resolve));
    await new Promise(resolve => setImmediate(resolve));
    return {elements, handlers, requests};
}

test('existing adventure locks its locale and loads matching personas', async () => {
    const page = await loadEditor({
        saveResponse: response(200, {id: 5}),
    });

    assert.equal(page.elements.get('language').value, 'pt-PT');
    assert.equal(page.elements.get('language').disabled, true);
    assert.ok(page.elements.get('contentLifecycle'));
    assert.equal(page.elements.get('contentLifecycle').textContent, 'Published · v2');
    assert.ok(page.requests.some(
        request => request.url === '/api/personas?target_locale=pt-PT'
    ));
});

test('save sends canonical target_locale rather than a language label', async () => {
    const page = await loadEditor({
        saveResponse: response(200, {id: 5}),
    });

    await page.handlers.get('saveAdventureBtn:click')();
    const save = page.requests.find(({options}) => options.method === 'PUT');
    const payload = JSON.parse(save.options.body);

    assert.equal(payload.target_locale, 'pt-PT');
    assert.equal(Object.hasOwn(payload, 'language'), false);
});

test('save shows only the backend message with the HTTP status', async () => {
    const page = await loadEditor({
        saveResponse: response(400, {
            id: 5,
            message: 'Scene 1: select a persona.',
        }),
    });

    await page.handlers.get('saveAdventureBtn:click')();

    assert.equal(
        page.elements.get('status').textContent,
        'Scene 1: select a persona. (HTTP 400)',
    );
    assert.doesNotMatch(page.elements.get('status').textContent, /\{"id"/);
});

test('save lists missing scene fields before sending the request', async () => {
    const page = await loadEditor({
        sceneSteps: '',
        saveResponse: response(200, {id: 5}),
    });

    await page.handlers.get('saveAdventureBtn:click')();

    const saves = page.requests.filter(({options}) => options.method === 'PUT');
    assert.equal(saves.length, 0);
    assert.equal(
        page.elements.get('status').textContent,
        'Please correct the following before saving: Scene 1: enter the conversation steps.',
    );
});

test('save replaces an HTML server error page with a short fallback', async () => {
    const page = await loadEditor({
        saveResponse: response(
            500,
            '<!doctype html><title>Internal Server Error</title>',
        ),
    });

    await page.handlers.get('saveAdventureBtn:click')();

    assert.equal(
        page.elements.get('status').textContent,
        'The server could not complete the request. Try again. (HTTP 500)',
    );
    assert.doesNotMatch(page.elements.get('status').textContent, /<title>/);
});
