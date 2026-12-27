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
        files: [],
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
    const formDataEntries = [];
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
            title: 'Porto in Review',
            description: 'An adventure ready for publishing.',
            language: 'Portuguese',
            target_locale: 'pt-PT',
            status: 'review',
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
        {
            adventure_id: 4,
            family_id: 'family-coimbra',
            title: 'Draft Coimbra',
            description: 'A draft that still needs readiness checks.',
            language: 'Portuguese',
            target_locale: 'pt-PT',
            status: 'draft',
            version: 1,
            complexity: 'simple',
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
        FormData: class {
            append(name, value) {
                formDataEntries.push({name, value});
            }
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
            if (url === '/api/admin/catalog-backup/inspect') {
                return {
                    ok: true,
                    status: 200,
                    async json() {
                        return {
                            content_digest: 'abc123',
                            exported_at: '2026-12-25T10:00:00Z',
                            entity_counts: {
                                adventure_families: 1,
                                persona_families: 1,
                                adventures: 2,
                                personas: 3,
                                scenes: 4,
                                assets: 1,
                            },
                            asset_bytes: 1200,
                            destination_counts: {
                                adventures: 0,
                                personas: 0,
                                scenes: 0,
                            },
                            warnings: ['Accounts are not restored.'],
                            blockers: [],
                            can_restore: true,
                            inspection_token: 'signed-token',
                        };
                    },
                    async text() { return ''; },
                };
            }
            if (url === '/api/admin/catalog-backup/restore') {
                return {
                    ok: true,
                    status: 200,
                    async json() {
                        return {
                            restored_counts: {adventures: 2, personas: 3},
                        };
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
        formDataEntries,
    };
}

test('admin counters and row badges use content lifecycle metadata', async () => {
    const page = await loadAdmin();
    const tableText = visibleText(page.getElement('adventure-table-body'));

    assert.equal(page.getElement('active-count')?.textContent, '1');
    assert.equal(page.getElement('inactive-count')?.textContent, '3');
    assert.match(tableText, /Active Lisbon/);
    assert.match(tableText, /Porto in Review/);
    assert.match(tableText, /Retired Bologna/);
    assert.match(tableText, /Draft Coimbra/);
    assert.match(tableText, /Published · v2/);
    assert.match(tableText, /Review · v3/);
    assert.match(tableText, /Retired · v3/);
    assert.match(tableText, /Draft · v1/);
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

test('only review editions can be published and drafts return to the editor', async () => {
    const page = await loadAdmin();
    const nodes = descendants(page.getElement('adventure-table-body'));

    assert.equal(nodes.filter(node => node.textContent === 'Retire').length, 1);
    assert.equal(nodes.filter(node => node.textContent === 'Publish').length, 1);
    assert.equal(nodes.filter(node => node.textContent === 'Check readiness').length, 1);
    assert.equal(nodes.filter(node => node.textContent === 'Activate').length, 0);
    assert.equal(nodes.filter(node => node.textContent === 'Deactivate').length, 0);
});

test('publishing a replacement warns that the current edition is retired', async () => {
    const page = await loadAdmin();
    const nodes = descendants(page.getElement('adventure-table-body'));
    const publishButtons = nodes.filter(node => node.textContent === 'Publish');
    assert.equal(publishButtons.length, 1);

    await publishButtons[0].click();

    assert.equal(page.confirmations.length, 1);
    assert.match(page.confirmations[0], /Porto in Review/);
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

test('catalog restore requires a fresh inspection and exact confirmation', async () => {
    const page = await loadAdmin();
    const fileInput = page.getElement('catalog-backup-file');
    const inspectButton = page.getElement('catalog-backup-inspect');
    const restoreButton = page.getElement('catalog-backup-restore');
    const confirmation = page.getElement('catalog-restore-confirmation');
    const report = page.getElement('catalog-backup-report');

    assert.ok(fileInput);
    assert.equal(restoreButton.disabled, true);
    fileInput.files = [{name: 'catalog.json', size: 2048}];
    await page.handlers.get('catalog-backup-file:change')();
    await inspectButton.click();

    assert.ok(page.requests.includes('/api/admin/catalog-backup/inspect'));
    assert.match(visibleText(report), /2 adventures/);
    assert.match(visibleText(report), /3 personas/);
    assert.equal(restoreButton.disabled, true);

    confirmation.value = 'RESTORE EMPTY CATALOG';
    await page.handlers.get('catalog-restore-confirmation:input')();
    assert.equal(restoreButton.disabled, false);

    await restoreButton.click();
    assert.ok(page.requests.includes('/api/admin/catalog-backup/restore'));
    assert.ok(page.formDataEntries.some(
        entry => entry.name === 'inspection_token'
            && entry.value === 'signed-token'
    ));
    assert.ok(page.requests.filter(url => url === '/api/adventures').length >= 2);
});

test('changing or oversizing the selected backup invalidates inspection', async () => {
    const page = await loadAdmin();
    const fileInput = page.getElement('catalog-backup-file');
    const inspectButton = page.getElement('catalog-backup-inspect');
    const restoreButton = page.getElement('catalog-backup-restore');
    const report = page.getElement('catalog-backup-report');

    fileInput.files = [{name: 'catalog.json', size: 1024}];
    await page.handlers.get('catalog-backup-file:change')();
    await inspectButton.click();
    assert.match(visibleText(report), /Restoration is allowed/);

    fileInput.files = [{name: 'other.json', size: 1024}];
    await page.handlers.get('catalog-backup-file:change')();
    assert.equal(restoreButton.disabled, true);
    assert.doesNotMatch(visibleText(report), /Restoration is allowed/);

    const requestCount = page.requests.length;
    fileInput.files = [{name: 'huge.json', size: 64 * 1024 * 1024 + 1}];
    await page.handlers.get('catalog-backup-file:change')();
    await inspectButton.click();
    assert.equal(page.requests.length, requestCount);
    assert.match(visibleText(report), /64 MiB/);
});
