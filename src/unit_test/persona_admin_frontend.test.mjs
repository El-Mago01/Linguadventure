import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const template = readFileSync(
    new URL('../../templates/admin/persona_admin.html', import.meta.url),
    'utf8',
);
const inlineScripts = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const personaAdminScript = inlineScripts.at(-1)[1];

function makeElement(id, handlers) {
    const classes = new Set(['hidden']);
    const children = [];
    return {
        id,
        value: '',
        textContent: '',
        disabled: false,
        src: '',
        className: '',
        files: [],
        children,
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
        append(...nodes) { children.push(...nodes); },
        appendChild(node) { children.push(node); },
        replaceChildren(...nodes) {
            children.splice(0, children.length, ...nodes);
        },
        querySelector() { return null; },
        setAttribute() {},
        removeAttribute(attribute) {
            if (attribute === 'src') this.src = '';
        },
        click() {},
        focus() {},
    };
}

function personaFixture() {
    return {
        persona_id: 7,
        first_name: 'Miguel',
        last_name: 'Pereira',
        nationality: 'Portuguese',
        description: 'A friendly café owner',
        gender: 'male',
        age: 34,
        role: 'Café owner',
        target_locale: 'pt-PT',
        status: 'draft',
        version: 1,
        image_url: '/static/images/personas/miguel.jpg',
    };
}

async function loadPersonaAdmin() {
    const handlers = new Map();
    const elements = new Map();
    const requests = [];
    const personas = [personaFixture()];

    const getElement = id => {
        if (!elements.has(id)) elements.set(id, makeElement(id, handlers));
        return elements.get(id);
    };

    const fetch = async (url, options = {}) => {
        requests.push({url, options});
        if (!options.method || options.method === 'GET') {
            return {
                ok: true,
                status: 200,
                async json() {
                    return url === '/api/content-locales'
                        ? [{code: 'pt-PT', label: 'Portuguese (Portugal)'}]
                        : structuredClone(personas);
                },
                async text() { return ''; },
            };
        }
        return {
            ok: true,
            status: 200,
            async json() { return {id: 7, message: 'saved'}; },
            async text() { return ''; },
        };
    };

    class FileReader {
        readAsDataURL() {
            this.result = 'data:image/jpeg;base64,bmV3IGltYWdl';
            this.onload();
        }
    }

    const context = vm.createContext({
        alert() {},
        Blob,
        console,
        confirm: () => true,
        document: {
            getElementById: getElement,
            createElement: id => makeElement(id, handlers),
        },
        fetch,
        FileReader,
        setTimeout,
        structuredClone,
        URL,
    });

    vm.runInContext(personaAdminScript, context);
    await new Promise(resolve => setImmediate(resolve));

    return {elements, getElement, handlers, requests};
}

function lastWriteRequest(requests) {
    return requests.findLast(request => request.options.method === 'PUT');
}

test('loaded persona shows nationality and stored image', async () => {
    const admin = await loadPersonaAdmin();

    assert.equal(admin.getElement('personaNationality').value, 'Portuguese');
    assert.equal(
        admin.getElement('personaPreview').src,
        '/static/images/personas/miguel.jpg',
    );
    assert.equal(admin.getElement('removePhotoBtn').disabled, false);
});

test('persona catalog is loaded for the selected locale', async () => {
    const admin = await loadPersonaAdmin();

    assert.equal(admin.getElement('personaLocale').value, 'pt-PT');
    assert.ok(admin.requests.some(
        request => request.url === '/api/personas?target_locale=pt-PT'
    ));
});

test('persona list identifies lifecycle status and version', async () => {
    const admin = await loadPersonaAdmin();
    const personaButton = admin.getElement('personaList').children[0];
    const metadata = personaButton.children.at(-1).children[1].textContent;

    assert.match(metadata, /Café owner · Draft · v1/);
});

test('metadata save omits an unchanged persona image', async () => {
    const admin = await loadPersonaAdmin();

    await admin.handlers.get('savePersonaBtn:click')();
    const payload = JSON.parse(lastWriteRequest(admin.requests).options.body);

    assert.equal(payload.nationality, 'Portuguese');
    assert.equal(payload.target_locale, 'pt-PT');
    assert.equal(Object.hasOwn(payload, 'image_url'), false);
    assert.equal(Object.hasOwn(payload, 'remove_image'), false);
});

test('remove photo sends an explicit image-removal flag', async () => {
    const admin = await loadPersonaAdmin();

    admin.handlers.get('removePhotoBtn:click')();
    await admin.handlers.get('savePersonaBtn:click')();
    const payload = JSON.parse(lastWriteRequest(admin.requests).options.body);

    assert.equal(payload.remove_image, true);
    assert.equal(Object.hasOwn(payload, 'image_url'), false);
});

test('JPEG selection is sent through the canonical image_url field', async () => {
    const admin = await loadPersonaAdmin();
    const fileInput = admin.getElement('personaPhoto');

    await admin.handlers.get('personaPhoto:change')({
        target: {
            files: [{type: 'image/jpeg', size: 100}],
            value: 'miguel.jpg',
        },
    });
    await admin.handlers.get('savePersonaBtn:click')();
    const payload = JSON.parse(lastWriteRequest(admin.requests).options.body);

    assert.equal(payload.image_url, 'data:image/jpeg;base64,bmV3IGltYWdl');
    assert.equal(Object.hasOwn(payload, 'photo'), false);
    assert.equal(Object.hasOwn(payload, 'remove_image'), false);
    assert.equal(fileInput.disabled, false);
});
