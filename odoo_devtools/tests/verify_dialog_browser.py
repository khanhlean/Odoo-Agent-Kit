"""Browser regression on an isolated database with seeded support/internal/portal users.

Requires Playwright and Chromium; credentials/IDs come from environment variables.
Never run this helper against a production database.
"""
import os
import re
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def main():
    base = os.environ['DEVTOOLS_TEST_URL']
    database = os.environ['DEVTOOLS_TEST_DB']
    assert database.startswith('devtools_dialog_'), 'Use an isolated dialog test database.'
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ['DEVTOOLS_TEST_CHROMIUM'],
                                             args=['--no-sandbox'], headless=True)
        context = browser.new_context(base_url=base)
        response = context.request.post('/web/session/authenticate', data={
            'jsonrpc': '2.0', 'params': {'db': database, 'login': os.environ['DEVTOOLS_TEST_LOGIN'],
                                       'password': os.environ['DEVTOOLS_TEST_PASSWORD']},
        }).json()
        assert 'result' in response, response
        actor_id = response['result']['uid']
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto('/odoo')
        for target_id, landing in [(os.environ['DEVTOOLS_TEST_INTERNAL_ID'], '/odoo'),
                                   (os.environ['DEVTOOLS_TEST_PORTAL_ID'], '/my')]:
            page.locator('.o_user_menu button').first.click()
            page.get_by_text('Switch Account for Support', exact=True).click()
            dialog = page.get_by_role('dialog')
            dialog.wait_for()
            assert '/odoo' in page.url, 'Opening the picker must not navigate.'
            assert dialog.locator('[name="reason"]').count() == 0
            dialog.locator(f'[data-target-id="{target_id}"]').click()
            assert dialog.locator('[name="actor_password"], [name="actor_otp"], input[type="password"]').count() == 0
            with page.expect_navigation(wait_until='domcontentloaded'):
                dialog.get_by_role('button', name='Switch Account', exact=True).click()
            path = re.sub(r'^/[a-z]{2}(?:_[A-Z]{2})?/', '/', urlsplit(page.url).path)
            assert path.startswith(landing), page.url
            info = context.request.post('/web/session/get_session_info', data={
                'jsonrpc': '2.0', 'params': {},
            }).json()['result']
            assert info['uid'] == int(target_id), info
            if landing == '/odoo':
                page.locator('.o_user_menu button').first.click()
                with page.expect_navigation(wait_until='domcontentloaded'):
                    page.get_by_text('Return to Original Account', exact=True).first.click()
            else:
                with page.expect_navigation(wait_until='domcontentloaded'):
                    page.get_by_role('button', name='Return to Original Account', exact=True).click()
            info = context.request.post('/web/session/get_session_info', data={
                'jsonrpc': '2.0', 'params': {},
            }).json()['result']
            assert info['uid'] == actor_id, info
            assert not info['devtools_from_uid']
            assert '/odoo_devtools/impersonation' not in page.url
        assert not errors, errors
        context.request.get('/web/session/logout')
        browser.close()
        print('Dialog switches internal/portal without reason; one-click returns; no browser errors.')


if __name__ == '__main__':
    main()
