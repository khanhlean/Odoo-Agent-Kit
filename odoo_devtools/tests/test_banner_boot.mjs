// Run with Node: tests Odoo's actual service launcher and translation implementation.
import assert from 'assert';
import { readFileSync } from 'fs';
import { dirname, join, resolve } from 'path';
import { fileURLToPath } from 'url';
import vm from 'vm';

const odooSource = process.argv[2];
assert(Number(process.versions.node.split('.')[0]) >= 20, 'Node 20+ is required for upstream Odoo JavaScript.');
assert(odooSource, 'Usage: node test_banner_boot.mjs ODOO_SOURCE');
const moduleRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = readFileSync(join(moduleRoot, 'static/src/menu.js'), 'utf8');
// Keep upstream function bodies intact; replace imports with isolated fixtures.
const inline = (s) => s.replace(/^import\s+[\s\S]*?from\s+['"][^'"]+['"];\s*/gm, '').replace(/^export /gm, '');
const translation = inline(readFileSync(join(odooSource, 'addons/web/static/src/core/l10n/translation.js'), 'utf8'));
const launcher = inline(readFileSync(join(odooSource, 'addons/web/static/src/env.js'), 'utf8'));

async function boot(menuSource, active, warm) {
    const elements = [];
    const document = {
        createElement(tag) {
            return {
                tag, style: {}, append() {}, addEventListener() {},
                set textContent(value) { this.text = String(value); },
            };
        },
        body: { append(element) { elements.push(element); } },
    };
    const program = `
        (async () => {
            const odoo = { debug: '', translationContext: 'odoo_devtools' };
            class Deferred { constructor() { this.promise = new Promise(r => { this.resolve = r; }); } }
            class EventBus { addEventListener() {} trigger() {} }
            class Category extends EventBus {
                constructor() { super(); this.entries = new Map(); }
                add(key, value) { this.entries.set(key, value); return this; }
                addValidation() {}
                getEntries() { return [...this.entries.entries()]; }
            }
            const categories = new Map();
            const registry = { category(name) {
                if (!categories.has(name)) { categories.set(name, new Category()); }
                return categories.get(name);
            }};
            const SERVICES_METADATA = {};
            const session = { db: 'test', uid: 7, devtools_support: ${active ? "{actor:'Operator',target:'Target'}" : 'null'} };
            const user = { userId: session.uid };
            delete session.uid; // Odoo 19's core user module removes it from session.
            const listeners = {};
            let identity, reloads = 0;
            const browser = { addEventListener(type, callback) { listeners[type] = callback; },
                              localStorage: { setItem(key, value) { identity = JSON.parse(value); } },
                              location: { reload() { reloads++; }, assign() {} } };
            ${translation}
            ${launcher}
            ${inline(menuSource)}
            translatedTerms[translationLoaded] = ${warm};
            registry.category('services').add('localization', { async start() {
                await new Promise(resolve => setTimeout(resolve, 5));
                translatedTermsGlobal['Return to Original Account'] = 'Trở về tài khoản gốc';
                translatedTerms[translationLoaded] = true;
                translationIsReady.resolve(true);
            }});
            const created = [];
            const originalCreate = document.createElement.bind(document);
            document.createElement = (tag) => { const el = originalCreate(tag); created.push(el); return el; };
            try {
                await startServices(makeEnv());
                listeners.storage({key: 'devtools_support_identity:test', newValue: JSON.stringify({uid: 7})});
                listeners.storage({key: 'devtools_support_identity:test', newValue: JSON.stringify({uid: 8})});
                const link = created.find(el => el.tag === 'a');
                return {ok: true, text: link ? link.text : null, uid: identity.uid, reloads};
            } catch (error) {
                return {ok: false, error: error.message};
            }
        })()
    `;
    return vm.runInNewContext(program, { document, setTimeout }, { timeout: 1000 });
}

async function main() {
    const baseline = await boot(source.replace("    dependencies: ['localization'],\n", ''), true, false);
    assert.equal(baseline.ok, false);
    assert(/translations have not been loaded/.test(baseline.error), baseline.error);
    console.log('Reproduced original cold-start error with the upstream Odoo translator.');
    for (const warm of [false, true]) {
        const fixed = await boot(source, true, warm);
        assert.equal(fixed.ok, true, fixed.error);
        assert.equal(fixed.text, 'Trở về tài khoản gốc');
        assert.equal(fixed.uid, 7);
        assert.equal(fixed.reloads, 1);
    }
    assert.equal((await boot(source, false, false)).text, null);
    console.log('Fixed active session passes cold/warm translations; ordinary session has no banner.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
