import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const template = readFileSync(
    new URL('../../templates/admin/adventure_admin.html', import.meta.url),
    'utf8',
);
const templateIds = new Set(
    [...template.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]),
);
const inlineScripts = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const adminScript = inlineScripts.at(-1)[1];

function makeElement(tag, id, handlers) {
    const classes = new Set();
    const children = [];
    const listeners = new Map();
    return {
        tag,
        id,
        value: id === 'status-filter' ? 'all' : '',
        textContent: '',
        className: '',
        disabled: false,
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
            listeners.set(type, handler);
            handlers.set(`${id}:${type}`, handler);
        },
        async click() {
            if (!this.disabled && listeners.has('click')) {
                return listeners.get('click')();
            }
        },
        append(...nodes) { children.push(...nodes); },
        replaceChildren(...nodes) {
            children.splice(0, children.length, ...nodes);
        },
        showModal() {},
        close() {},
    };
}

function visibleText(element) {
    if (!element) return '';
    return [element.textContent, ...element.children.map(visibleText)]
        .filter(Boolean)
        .join(' ');
}

function descendants(element) {
    if (!element) return [];
    return [element, ...element.children.flatMap(descendants)];
}

async function loadAdmin() {
    const handlers = new Map();
    const elements = new Map();
    const requests = [];
    const requestDetails = [];
    const confirmations = [];
    const getElement = id => {
        if (!templateIds.has(id)) return null;
        if (!elements.has(id)) {
            elements.set(id, makeElement('div', id, handlers));
        }
        return elements.get(id);
    };
    const adventures = [
        {
            adventure_id: 1,
            family_id: 'family-lisbon',
            title: 'Active Lisbon',
            description: 'An available adventure.',
            language: 'Portuguese',
            target_locale: 'pt-PT',
            status: 'published',
            version: 2,
            complexity: 'simple',
            is_active: true,
            scenes: [],
        },
        {
            adventure_id: 2,
            family_id: 'family-lisbon',
            title: 'Inactive Porto',
            description: 'A hidden adventure.',
            language: 'Portuguese',
            target_locale: 'pt-PT',
            status: 'draft',
            version: 3,
            complexity: 'complex',
            is_active: false,
            scenes: [],
        },
        {
            adventure_id: 3,
            family_id: 'family-bologna',
            title: 'Retired Bologna',
            description: 'An Italian adventure kept for history.',
            language: 'Italian',
            target_locale: 'it-IT',
            status: 'retired',
            version: 3,
            complexity: 'moderate',
            is_active: false,
            scenes: [],
        },
    ];
    const context = vm.createContext({
        console: {log() {}, error() {}},
        alert() {},
        confirm(message) {
            confirmations.push(message);
            return true;
        },
        document: {
            getElementById: getElement,
            createElement: tag => makeElement(tag, '', handlers),
        },
        fetch: async (url, options = {}) => {
            requests.push(url);
            requestDetails.push({url, options});
            if (options.method === 'PATCH') {
                return {
                    ok: true,
                    status: 200,
                    async json() {
                        return {message: 'Adventure published.'};
                    },
                    async text() { return ''; },
                };
            }
            return {
                ok: true,
                status: 200,
                async json() {
                    if (url === '/api/content-locales') {
                        return [
                            {code: 'pt-PT', label: 'Portuguese (Portugal)'},
                            {code: 'it-IT', label: 'Italian (Italy)'},
                        ];
                    }
                    const selectedLocale = new URL(
                        url,
                        'https://linguadventure.test',
                    ).searchParams.get('target_locale');
                    return selectedLocale
                        ? adventures.filter(
                            adventure => adventure.target_locale === selectedLocale,
                        )
                        : adventures;
                },
                async text() { return ''; },
            };
        },
    });

    vm.runInContext(adminScript, context);
    await new Promise(resolve => setImmediate(resolve));
    return {
        getElement,
        handlers,
        requests,
        requestDetails,
        confirmations,
    };
}

test('admin counters and row badges use content lifecycle metadata', async () => {
    const page = await loadAdmin();
    const tableText = visibleText(page.getElement('adventure-table-body'));

    assert.equal(page.getElement('active-count')?.textContent, '1');
    assert.equal(page.getElement('inactive-count')?.textContent, '2');
    assert.match(tableText, /Active Lisbon/);
    assert.match(tableText, /Inactive Porto/);
    assert.match(tableText, /Retired Bologna/);
    assert.match(tableText, /Published · v2/);
    assert.match(tableText, /Draft · v3/);
    assert.match(tableText, /Retired · v3/);
});

test('admin defaults to the complete adventure catalog', async () => {
    const page = await loadAdmin();
    const locale = page.getElement('locale-filter');

    assert.equal(locale?.value, '');
    assert.ok(page.requests.includes('/api/adventures'));
});

test('selecting a locale scopes the server request', async () => {
    const page = await loadAdmin();
    const locale = page.getElement('locale-filter');

    locale.value = 'pt-PT';
    await page.handlers.get('locale-filter:change')();

    assert.ok(page.requests.includes('/api/adventures?target_locale=pt-PT'));
});

test('only published adventure rows offer AI localization', async () => {
    const page = await loadAdmin();
    const nodes = descendants(page.getElement('adventure-table-body'));
    const localizationLinks = nodes.filter(
        node => node.textContent === 'Localize with AI'
    );

    assert.equal(localizationLinks.length, 1);
    assert.equal(localizationLinks[0].href, '/admin/adventures/1/localize');
});

test('lifecycle actions are named publish and retire', async () => {
    const page = await loadAdmin();
    const nodes = descendants(page.getElement('adventure-table-body'));

    assert.equal(nodes.filter(node => node.textContent === 'Retire').length, 1);
    assert.equal(nodes.filter(node => node.textContent === 'Publish').length, 2);
    assert.equal(nodes.filter(node => node.textContent === 'Activate').length, 0);
    assert.equal(nodes.filter(node => node.textContent === 'Deactivate').length, 0);
});

test('publishing a replacement warns that the current edition is retired', async () => {
    const page = await loadAdmin();
    const nodes = descendants(page.getElement('adventure-table-body'));
    const publishButtons = nodes.filter(node => node.textContent === 'Publish');
    assert.equal(publishButtons.length, 2);

    await publishButtons[0].click();

    assert.equal(page.confirmations.length, 1);
    assert.match(page.confirmations[0], /Inactive Porto/);
    assert.match(page.confirmations[0], /v3/);
    assert.match(page.confirmations[0], /Published v2/);
    assert.match(page.confirmations[0], /retired/);
    assert.match(page.confirmations[0], /unstarted.*move.*v3/i);
    assert.match(page.confirmations[0], /started.*progress.*v2/i);
    const patchRequest = page.requestDetails.find(
        request => request.options.method === 'PATCH'
    );
    assert.deepEqual(JSON.parse(patchRequest.options.body), {is_active: true});
});
