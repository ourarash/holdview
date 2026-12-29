import json
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def open_chat(page):
    if not page.locator('#chatInputEditor').is_visible():
        page.get_by_role('button', name='Toggle agents', exact=True).click()
    return page.locator('#chatInputEditor')


def test_chat_queue_edit_remove_and_auto_drain(browser_page):
    page = browser_page
    editor = open_chat(page)
    jobs = {}
    order = []

    def handle_jobs(route):
        if route.request.method == 'POST':
            body = json.loads(route.request.post_data)
            job_id = f'job-{len(order) + 1}'
            order.append((job_id, body['question']))
            jobs[job_id] = {
                'id': job_id,
                'kind': 'chat',
                'status': 'running',
                'progress': ['Reading workspace'],
                'drafts': {'answer': ''},
                'text': '',
                'context_paths': {},
            }
            route.fulfill(json=jobs[job_id])
            return
        route.continue_()

    def handle_poll(route):
        job_id = route.request.url.split('id=')[-1].split('&')[0]
        if job_id in jobs:
            route.fulfill(json=jobs[job_id])
            return
        route.continue_()

    page.route('**/api/jobs', handle_jobs)
    page.route('**/api/job?*', handle_poll)

    expect(page.locator('#discussSendNow')).to_be_hidden()

    # Start turn 1 (held running).
    editor.fill('First question')
    editor.press('Enter')
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'true')
    expect(page.locator('#discussSendNow')).to_be_visible()
    expect(page.locator('#sendChat')).to_have_attribute('aria-label', 'Queue')

    # Queue two follow-up messages while turn 1 runs.
    editor.fill('Second question')
    editor.press('Enter')
    editor.fill('Third question')
    editor.press('Enter')

    queued = page.locator('#chatLog .chat-message-card.user.is-queued')
    expect(queued).to_have_count(2)
    expect(queued.nth(0).locator('.discuss-message-queue-status')).to_have_text('Queued · Next')
    expect(queued.nth(1).locator('.discuss-message-queue-status')).to_have_text('Queued · #2')
    expect(page.locator('#discussTurnState')).to_contain_text('2 queued')

    # Edit moves queued message back to composer without interrupting turn 1.
    queued.nth(1).get_by_role('button', name='Edit queued Third question', exact=True).click()
    expect(queued).to_have_count(1)
    expect(page.locator('#chatInput')).to_have_value('Third question')
    expect(queued.nth(0).locator('.discuss-message-queue-status')).to_have_text('Queued')

    # Re-queue and remove one.
    editor.press('Enter')
    expect(queued).to_have_count(2)
    queued.nth(1).get_by_role('button', name='Remove Third question from queue', exact=True).click()
    expect(queued).to_have_count(1)

    # Complete turn 1 -> queued message automatically drains and starts as job-2.
    jobs['job-1']['status'] = 'completed'
    jobs['job-1']['text'] = 'Answer 1'
    expect(queued).to_have_count(0, timeout=5000)
    assert len(order) == 2 and order[1] == ('job-2', 'Second question')

    jobs['job-2']['status'] = 'completed'
    jobs['job-2']['text'] = 'Answer 2'
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false', timeout=5000)
    expect(page.locator('#discussSendNow')).to_be_hidden()
    expect(page.locator('#sendChat')).to_have_attribute('aria-label', 'Send')


def test_chat_send_now_stops_active_turn_and_runs_immediately(browser_page):
    page = browser_page
    editor = open_chat(page)
    jobs = {}
    stopped = []
    order = []

    def handle_jobs(route):
        if route.request.method == 'POST':
            body = json.loads(route.request.post_data)
            job_id = f'job-{len(order) + 1}'
            order.append((job_id, body['question']))
            jobs[job_id] = {
                'id': job_id,
                'kind': 'chat',
                'status': 'running',
                'progress': ['Working'],
                'drafts': {'answer': ''},
                'text': '',
                'context_paths': {},
            }
            route.fulfill(json=jobs[job_id])
            return
        route.continue_()

    def handle_poll(route):
        job_id = route.request.url.split('id=')[-1].split('&')[0]
        if job_id in jobs:
            route.fulfill(json=jobs[job_id])
            return
        route.continue_()

    def handle_stop(route):
        body = json.loads(route.request.post_data)
        stopped.append(body['id'])
        if body['id'] in jobs:
            jobs[body['id']]['status'] = 'stopped'
        route.fulfill(json={'ok': True})

    page.route('**/api/jobs', handle_jobs)
    page.route('**/api/jobs/stop', handle_stop)
    page.route('**/api/job?*', handle_poll)

    editor.fill('Slow first question')
    editor.press('Enter')
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'true')

    # Use composer Send now button.
    editor.fill('Urgent question')
    page.locator('#discussSendNow').click()

    expect(page.locator('#chatLog')).to_contain_text('Urgent question', timeout=5000)
    page.wait_for_function('() => document.querySelectorAll("#chatLog .chat-message-card.user.is-queued").length === 0')
    assert stopped == ['job-1']
    assert order == [('job-1', 'Slow first question'), ('job-2', 'Urgent question')]

    # Cleanly finish job-2.
    jobs['job-2']['status'] = 'completed'
    jobs['job-2']['text'] = 'Urgent answer'
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false', timeout=5000)
