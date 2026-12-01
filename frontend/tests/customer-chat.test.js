import assert from 'node:assert/strict'
import test from 'node:test'
import { acceptsCustomerReply, messageContent, nodeText, quickRepliesFor, sendCustomerMessage } from '../src/flow.js'

const build = {flow_id: 'routing', revision: 3, status: 'ready'}

function mockRequests(t, responses) {
  const requests = []
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    requests.push({url, method: init.method, body: JSON.parse(init.body)})
    const next = responses.shift()
    assert.ok(next, 'Unexpected request ' + url)
    return Response.json(next)
  })
  return requests
}

test('the customer opens a run with their own greeting and answers its pending question', async t => {
  const requests = mockRequests(t, [
    {run_id: 'first', status: 'waiting_reply', current_question: {node_id: 'role', text: 'Buyer or seller?'}},
    {run_id: 'first', status: 'completed'},
  ])
  const waiting = await sendCustomerMessage(build, null, 'Can you help me?', true)
  const finished = await sendCustomerMessage(build, waiting, 'buyer', true)
  assert.equal(finished.status, 'completed')
  await assert.rejects(sendCustomerMessage(build, {...finished, status: 'stopped'}, 'seller', true), /Restart/)
  assert.deepEqual(requests, [
    {url: '/api/flows/routing/runs', method: 'POST', body: {revision: 3, event: {message: 'Can you help me?', is_new_contact: true}}},
    {url: '/api/runs/first/replies', method: 'POST', body: {message: 'buyer'}},
  ])
})

test('after the automated steps finish, customer notes use the same run and its returned transcript', async t => {
  const guide = {role: 'assistant', text: 'Here is your guide.', link: 'https://example.com/guide'}
  const finished = {run_id: 'seller-run', status: 'completed', messages: [guide], current_question: null}
  const thanks = {role: 'user', text: 'Thanks for the guide.'}
  const followUp = {role: 'user', text: 'I have one more question.'}
  const requests = mockRequests(t, [
    {...finished, messages: [guide, thanks]}, {...finished, messages: [guide, thanks, followUp]},
  ])
  assert.equal(acceptsCustomerReply(finished), true)
  assert.equal(acceptsCustomerReply({...finished, status: 'stopped'}), false)
  await assert.rejects(sendCustomerMessage(build, finished, 'Hello.', true, 'sales'), /handoff/)
  const first = await sendCustomerMessage(build, finished, thanks.text, true)
  const next = await sendCustomerMessage(build, first, followUp.text, true)
  assert.deepEqual(next, {...finished, messages: [guide, thanks, followUp]})
  assert.deepEqual(quickRepliesFor(next), [])
  assert.deepEqual(requests, [thanks, followUp].map(message => ({
    url: '/api/runs/seller-run/replies', method: 'POST', body: {message: message.text},
  })))
})

test('resending after a trigger miss starts a fresh run and uses the revised contact status', async t => {
  const requests = mockRequests(t, [
    {run_id: 'miss', status: 'not_triggered'},
    {run_id: 'match', status: 'waiting_reply'},
  ])
  const miss = await sendCustomerMessage(build, null, 'QUOTES', false)
  const match = await sendCustomerMessage(build, miss, 'QUOTES', true)
  assert.equal(match.run_id, 'match')
  assert.deepEqual(requests.map(request => [request.url, request.body.event]), [
    ['/api/flows/routing/runs', {message: 'QUOTES', is_new_contact: false}],
    ['/api/flows/routing/runs', {message: 'QUOTES', is_new_contact: true}],
  ])
})

test('only the pending question offers its server-provided choices, each as a normal reply', async t => {
  const question = {node_id: 'intent', text: 'How can we help?', options: ['Book a visit', 'Repair status']}
  const waiting = {run_id: 'service-run', status: 'waiting_reply', current_question: question}
  const choices = quickRepliesFor(waiting)
  assert.deepEqual(choices, ['Book a visit', 'Repair status'])
  const requests = mockRequests(t, [{...waiting, status: 'completed', current_question: null}])
  const result = await sendCustomerMessage(build, waiting, choices[1], true)
  assert.deepEqual(requests, [
    {url: '/api/runs/service-run/replies', method: 'POST', body: {message: 'Repair status'}},
  ])
  assert.deepEqual(quickRepliesFor(result), [])
  assert.deepEqual(quickRepliesFor({...waiting, status: 'stopped'}), [])
  assert.deepEqual(quickRepliesFor({...waiting, current_question: {text: 'Buyer or seller?'}}), [])
  assert.deepEqual(quickRepliesFor({...waiting, current_question: {text: 'Product?', options: []}}), [])
})

test('the customer and the assigned representative can take turns on the same run', async t => {
  const handoff = {run_id: 'buyer-run', status: 'handed_off', handoff: {team: 'Sales', assignee: 'Ada'}}
  assert.equal(nodeText({type: 'assign_to_team', ...handoff.handoff}), 'Sales · Ada')
  const requests = mockRequests(t, [handoff, handoff, handoff])
  let run = await sendCustomerMessage(build, handoff, 'Which cars are available?', true)
  run = await sendCustomerMessage(build, run, 'The blue one is available.', true, 'sales')
  await sendCustomerMessage(build, run, 'Can I visit tomorrow?', true)
  assert.deepEqual(requests.map(r => r.url), Array(3).fill('/api/runs/buyer-run/replies'))
  assert.deepEqual(requests.map(r => r.body), [
    {message: 'Which cars are available?'},
    {message: 'The blue one is available.', speaker: 'sales'},
    {message: 'Can I visit tomorrow?'},
  ])
  await assert.rejects(sendCustomerMessage(build, null, 'Hello.', true, 'sales'), /handoff/)
  assert.deepEqual(quickRepliesFor(handoff), [])
})

test('only explicit absolute web links become clickable, with their original text kept in place', () => {
  const link = 'https://example.com/guide?q=sales'
  assert.deepEqual(messageContent({text: 'Read this guide.', link}), {before: 'Read this guide.\n', href: link, label: link})
  assert.deepEqual(messageContent({text: 'See ' + link + ' today.', link}), {before: 'See ', href: link, label: link, after: ' today.'})
  assert.equal(messageContent({text: 'Guide', link: 'http://example.test/guide'}).href, 'http://example.test/guide')
  for (const unsafe of ['javascript:alert(1)', 'data:text/html,hello', '//example.test', 'https://', 'https://trusted@other.test/']) {
    assert.deepEqual(messageContent({text: 'Guide', link: unsafe}), {before: 'Guide'})
  }
  assert.deepEqual(messageContent({text: link}), {before: link})
})
