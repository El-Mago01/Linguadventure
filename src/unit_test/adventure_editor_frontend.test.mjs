import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const editorTemplate = readFileSync(
    new URL('../../templates/admin/adventure_editor.html', import.meta.url),
    'utf8',
);

test('ending field explains the declarative closure contract', () => {
    const endingField = editorTemplate.match(
        /<label for="sceneEnding">[\s\S]*?<\/div>/,
    )?.[0] ?? '';

    assert.match(endingField, /final declarative response/i);
    assert.match(endingField, /next scene/i);
    assert.match(endingField, /final scene/i);
    assert.match(endingField, /must not ask a question/i);
});

test('editor exposes the server readiness report and review submission controls', () => {
    assert.ok(templateIds.has('readiness-panel'));
    assert.ok(templateIds.has('checkReadinessBtn'));
    assert.ok(templateIds.has('readiness-report'));
    assert.ok(templateIds.has('submitReviewBtn'));
    assert.match(editorScript, /\/readiness/);
    assert.match(editorScript, /\/submit-review/);
    assert.match(editorScript, /warning_acceptances/);
    assert.match(editorScript, /content_fingerprint/);
});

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
            contains(name) { return classes.has(name); },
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

async function loadEditor({
    sceneSteps = 'Ask for directions.',
    saveResponse,
    adventureStatus = 'published',
}) {
    const handlers = new Map();
    const elements = new Map();
    const requests = [];
    const replacedUrls = [];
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
        status: adventureStatus,
        version: 2,
        complexity: 'moderate',
        minutes: 10,
        setting: 'Lisbon',
        description: '',
        intro: '',
        objectives: '',
        story_outline: '',
        cliff_hanger: '',
        poster_visual_direction: 'Warm documentary travel photography',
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
        window: {
            location: {pathname: '/admin/adventures/5/edit'},
            history: {
                replaceState(_state, _unused, url) { replacedUrls.push(url); },
            },
        },
        fetch: async (url, options = {}) => {
            requests.push({url, options});
            if (url.endsWith('/readiness')) return response(200, {
                ready_for_review: true,
                content_fingerprint: 'a'.repeat(64),
                passed_count: 7,
                warning_count: 1,
                blocking_count: 0,
                checks: [{
                    code: 'duration_fit',
                    title: 'Duration fit',
                    status: 'warning',
                    message: 'Confirm the planned duration.',
                }],
            });
            if (url.endsWith('/submit-review')) return response(200, {
                id: 5,
                status: 'review',
                message: 'Adventure submitted for review.',
            });
            if (url.endsWith('/authoring-revisions')) return response(200, [{
                revision_number: 1,
                operation: 'generate_draft',
                summary: 'Generated the complete draft.',
                created_at: '2026-12-27T12:00:00Z',
                changed_fields: ['draft'],
                provenance_available: true,
            }]);
            if (url.startsWith('/api/personas')) return response(200, [{
                persona_id: 2,
                first_name: 'Miguel',
                last_name: 'Pereira',
                target_locale: 'pt-PT',
                status: 'draft',
            }]);
            if (!options.method) return response(200, adventure);
            if (url.endsWith('/poster/generate')) return response(200, {
                candidate: 'data:image/jpeg;base64,cG9zdGVy',
                model: 'test-image-model',
                warnings: ['One persona has no portrait.'],
            });
            return saveResponse;
        },
    });

    vm.runInContext(editorScript, context);
    await new Promise(resolve => setImmediate(resolve));
    await new Promise(resolve => setImmediate(resolve));
    return {elements, getElement, handlers, requests, replacedUrls};
}

test('draft readiness warnings require a reason before review submission', async () => {
    const page = await loadEditor({
        adventureStatus: 'draft',
        saveResponse: response(200, {id: 5}),
    });

    await page.handlers.get('checkReadinessBtn:click')();
    const reportNodes = page.getElement('readiness-report').children;
    const warningInput = reportNodes[1].children[1];

    assert.equal(page.getElement('submitReviewBtn').disabled, true);
    warningInput.value = 'Reviewed against the complete dialogue plan.';
    page.handlers.get('textarea:input')();
    assert.equal(page.getElement('submitReviewBtn').disabled, false);

    await page.handlers.get('submitReviewBtn:click')();
    const submission = page.requests.find(
        request => request.url === '/api/adventures/5/submit-review',
    );
    assert.deepEqual(JSON.parse(submission.options.body), {
        content_fingerprint: 'a'.repeat(64),
        warning_acceptances: {
            duration_fit: 'Reviewed against the complete dialogue plan.',
        },
    });
    assert.equal(page.getElement('contentLifecycle').textContent, 'Review · v2');
    assert.equal(
        page.getElement('status').textContent,
        'Adventure submitted for review.',
    );
});

test('editor shows saved AI history as read only and explains its boundary', async () => {
    const page = await loadEditor({saveResponse: response(200, {id: 5})});

    assert.ok(page.requests.some(
        request => request.url === '/api/adventures/5/authoring-revisions'
    ));
    assert.equal(
        page.getElement('ai-authoring-history').classList.contains('hidden'),
        false,
    );
    assert.match(
        page.getElement('ai-authoring-history-note').textContent,
        /manual editor changes are not included/i,
    );
    assert.match(
        page.getElement('ai-authoring-history-list').children[0].textContent,
        /Generated the complete draft/,
    );
    assert.equal(template.includes('restore-authoring-revision'), false);
});

test('existing adventure locks its locale and loads matching personas', async () => {
    const page = await loadEditor({
        saveResponse: response(200, {id: 5}),
    });

    assert.equal(page.elements.get('language').value, 'pt-PT');
    assert.equal(page.elements.get('language').disabled, true);
    assert.ok(page.elements.get('contentLifecycle'));
    assert.equal(page.elements.get('contentLifecycle').textContent, 'Published · v2');
    const notice = page.getElement('immutable-publishing-notice');
    assert.ok(notice);
    assert.equal(notice.classList.contains('hidden'), false);
    assert.match(notice.textContent, /including a poster/i);
    assert.match(notice.textContent, /new draft version/i);
    assert.equal(
        page.getElement('saveAdventureBtn').textContent,
        'Create Draft Version',
    );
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
    assert.equal(
        payload.poster_visual_direction,
        'Warm documentary travel photography',
    );
    assert.equal(Object.hasOwn(payload, 'language'), false);
});

test('save follows a newly created draft version without navigating away', async () => {
    const page = await loadEditor({
        saveResponse: response(200, {
            id: 6,
            message: 'Published adventure preserved; a new draft version was created.',
            update_kind: 'version_created',
            version_created: true,
            version: 3,
            status: 'draft',
            redirect_url: '/admin/adventures/6/edit',
        }),
    });

    await page.handlers.get('saveAdventureBtn:click')();

    assert.deepEqual(page.replacedUrls, ['/admin/adventures/6/edit']);
    assert.equal(page.getElement('contentLifecycle').textContent, 'Draft · v3');
    assert.ok(page.getElement('immutable-publishing-notice'));
    assert.equal(
        page.getElement('immutable-publishing-notice').classList.contains('hidden'),
        true,
    );
    assert.equal(
        page.getElement('status').textContent,
        'Published adventure preserved; a new draft version was created.',
    );
});

test('save reports when there are no semantic changes', async () => {
    const page = await loadEditor({
        saveResponse: response(200, {
            id: 5,
            message: 'No changes to save',
            update_kind: 'unchanged',
            version_created: false,
            version: 2,
            status: 'published',
            redirect_url: '/admin/adventures/5/edit',
        }),
    });

    await page.handlers.get('saveAdventureBtn:click')();

    assert.deepEqual(page.replacedUrls, []);
    assert.equal(page.getElement('status').textContent, 'No changes to save');
});

test('generated poster is selected explicitly before the normal save', async () => {
    const page = await loadEditor({
        saveResponse: response(200, {id: 5}),
    });
    page.getElement('posterFeedback').value = 'Use early morning light.';

    await page.handlers.get('generatePosterBtn:click')();

    const generation = page.requests.find(
        request => request.url === '/api/adventures/5/poster/generate'
    );
    assert.deepEqual(
        JSON.parse(generation.options.body),
        {feedback: 'Use early morning light.'},
    );
    assert.equal(
        page.getElement('posterCandidatePreview').src,
        'data:image/jpeg;base64,cG9zdGVy',
    );

    page.handlers.get('usePosterBtn:click')();
    await page.handlers.get('saveAdventureBtn:click')();
    const save = page.requests.find(({options, url}) =>
        options.method === 'PUT' && !url.endsWith('/poster/generate')
    );
    assert.equal(
        JSON.parse(save.options.body).image_url,
        'data:image/jpeg;base64,cG9zdGVy',
    );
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
