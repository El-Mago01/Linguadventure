import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const template = readFileSync(
    new URL('../templates/site_landing/student_profile.html', import.meta.url),
    'utf8',
);
const inlineScripts = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const profileScript = inlineScripts.at(-1)[1];

function response(status, body, { jsonError = false } = {}) {
    return {
        status,
        ok: status >= 200 && status < 300,
        redirected: false,
        async json() {
            if (jsonError) throw new SyntaxError('Not JSON');
            return body;
        },
    };
}

async function runDelete(deleteResponse) {
    const handlers = new Map();
    const elements = new Map();
    const redirects = [];
    const requests = [];
    const fieldNames = [
        'first_name',
        'last_name',
        'age',
        'gender',
        'occupation',
        'target_language',
        'current_level',
    ];
    const fields = new Map(fieldNames.map((name) => [name, { value: '' }]));

    function makeElement(id) {
        return {
            id,
            disabled: false,
            hidden: false,
            textContent: '',
            addEventListener(type, handler) {
                handlers.set(`${id}:${type}`, handler);
            },
        };
    }

    for (const id of [
        'profile-form',
        'delete-dialog',
        'profile-fields',
        'save-profile',
        'open-delete',
        'profile-error',
        'delete-error',
        'retry-profile',
        'profile-status',
        'delete-section',
        'cancel-delete',
        'confirm-delete',
        'delete-password',
    ]) {
        elements.set(id, makeElement(id));
    }

    elements.get('profile-form').elements = {
        namedItem(name) {
            return fields.get(name);
        },
    };
    elements.get('delete-dialog').showModal = () => {};
    elements.get('delete-password').value = 'current-password';

    const profileResponse = response(200, {
        first_name: 'Ada',
        last_name: 'Lovelace',
        age: 36,
        gender: '',
        occupation: 'Mathematician',
        target_language: 'Portuguese',
        current_level: 'A1',
    });

    const context = vm.createContext({
        console,
        document: {
            getElementById(id) {
                return elements.get(id);
            },
            querySelector() {
                return null;
            },
        },
        fetch: async (url, options) => {
            requests.push({url, options});
            return options.method === 'GET' ? profileResponse : deleteResponse;
        },
        window: {
            location: {
                assign(url) {
                    redirects.push(['assign', url]);
                },
                replace(url) {
                    redirects.push(['replace', url]);
                },
            },
        },
    });

    vm.runInContext(profileScript, context);
    await new Promise((resolve) => setImmediate(resolve));
    await handlers.get('confirm-delete:click')();

    return { elements, redirects, requests };
}

test('delete displays the backend JSON message when the request fails', async () => {
    const serverMessage = 'Could not delete student data. Reason: deletion failed';
    const { elements, redirects } = await runDelete(response(404, { message: serverMessage }));

    assert.equal(elements.get('delete-error').textContent, serverMessage);
    assert.equal(elements.get('delete-error').hidden, false);
    assert.equal(elements.get('cancel-delete').disabled, false);
    assert.equal(elements.get('confirm-delete').disabled, false);
    assert.deepEqual(redirects, []);
});

test('delete retains the unavailable fallback for a non-JSON 404 response', async () => {
    const { elements } = await runDelete(response(404, null, { jsonError: true }));

    assert.equal(
        elements.get('delete-error').textContent,
        'This action is unavailable. Check that the profile API supports DELETE.',
    );
});

test('delete redirects to the landing page after a successful 204 response', async () => {
    const { elements, redirects, requests } = await runDelete(response(204, null));

    assert.equal(elements.get('delete-error').hidden, true);
    const deleteRequest = requests.find(({options}) => options.method === 'DELETE');
    assert.deepEqual(JSON.parse(deleteRequest.options.body), {
        password: 'current-password',
    });
    assert.deepEqual(redirects, [['replace', '/']]);
});
