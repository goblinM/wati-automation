const names = {
  send_message: 'Send message',
  ask_question: 'Ask question',
  condition: 'Condition',
  assign_to_team: 'Assign to team',
  wait: 'Wait',
}
export function words(value = '') {
  return String(value).replaceAll('_', ' ')
}
export function nodeName(type) {
  return names[type] || words(type) || 'Unknown step'
}
export function nodeText(node) {
  if (node.type === 'condition') return 'Branch on ' + (node.variable || 'an answer')
  if (node.type === 'assign_to_team') return [node.team || 'Team missing', node.assignee].filter(Boolean).join(' · ')
  if (node.type === 'wait') return [node.duration, node.unit].filter(x => x != null).join(' ')
  return node.text || 'Message missing'
}
export function nodeIcon(type) {
  return ({send_message:'message',ask_question:'question',condition:'branch',assign_to_team:'team',wait:'clock'})[type] || 'flow'
}
export function triggerChecks(trigger) {
  if (!trigger) return []
  const checks = []
  if (trigger.type === 'new_contact_message' || trigger.new_contact_only) checks.push({key:'new_contact', label:'New contacts only'})
  if (trigger.type === 'keyword') checks.push({key:'keyword', label:'Keyword equals “' + trigger.keyword + '”'})
  return checks.length ? checks : [{key:'message', label:words(trigger.type)}]
}
export function sameQuestion(previous, current) {
  if (!previous || !current || previous.node_id !== current.node_id) return false
  const normalize = value => String(value ?? '').trim().replace(/\s+/g, ' ')
  return Boolean(normalize(previous.question)) && normalize(previous.question) === normalize(current.text)
}
export function acceptsFirstMessage(run) {
  return !run || run.status === 'not_triggered'
}
export function acceptsCustomerReply(run) {
  return ['waiting_reply', 'handed_off', 'completed'].includes(run?.status)
}
export function quickRepliesFor(run) {
  const options = run?.current_question?.options
  return run?.status === 'waiting_reply' && Array.isArray(options) ? options : []
}
export function startSimulation(build, event) {
  return request('/flows/' + build.flow_id + '/runs', {revision: build.revision, event})
}
export function replyToSimulation(runId, message, speaker = 'customer') {
  const body = speaker === 'sales' ? {message, speaker} : {message}
  return request('/runs/' + runId + '/replies', body)
}
export async function sendCustomerMessage(build, run, draft, isNewContact, speaker = 'customer') {
  const message = draft.trim()
  if (!message || build?.status !== 'ready') throw Error('A ready flow and a message are required.')
  if (speaker === 'sales' && run?.status !== 'handed_off') throw Error('Wait for a handoff before sending as the representative.')
  if (acceptsFirstMessage(run)) return startSimulation(build, {message, is_new_contact: isNewContact})
  if (acceptsCustomerReply(run)) return replyToSimulation(run.run_id, message, speaker)
  throw Error('Restart the conversation to send another message.')
}
export function messageContent(message) {
  const text = message.text || ''
  const link = message.link
  if (typeof link !== 'string' || !/^https?:\/\//i.test(link)) return {before: text}
  let url
  try {
    url = new URL(link)
  } catch {
    return {before: text}
  }
  if (url.username || url.password) return {before: text}
  const index = text.indexOf(link)
  if (index < 0) return {before: text ? text + '\n' : '', href: url.href, label: link}
  return {before: text.slice(0, index), href: url.href, label: link, after: text.slice(index + link.length)}
}
// 重放时仍通过后端模拟器推进会话，每一步都以返回的快照为准。
// A replay stays a normal simulator session with the backend as its source of truth.
export async function replayRun(source, start, reply, onSnapshot) {
  let actual = await start(source.event)
  onSnapshot(actual)
  const replies = source.replies || []
  if (actual.status === 'not_triggered') return 'The original first message did not trigger this revision. No replies were replayed.'
  for (const [index, previous] of replies.entries()) {
    if (actual.status !== 'waiting_reply') {
      const remaining = replies.length - index
      const result = actual.status === 'handed_off' ? 'The revised flow handed off the conversation' : 'The revised automation ended'
      return result + ' with ' + remaining + ' saved ' + (remaining === 1 ? 'reply' : 'replies') + ' left to replay.'
    }
    if (!sameQuestion(previous, actual.current_question)) return 'The question changed. Check the new question and reply to continue.'
    actual = await reply(actual.run_id, previous.answer)
    onSnapshot(actual)
  }
  return actual.status === 'waiting_reply' ? 'Replay reached a question that needs a new answer.' : 'Replayed the saved inputs on this revision.'
}
export async function request(path, body) {
  let response
  try {
    response = await fetch('/api' + path, body === undefined ? {} : {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body),
    })
  } catch {
    throw Error('Cannot reach the backend. Check the connection and try again.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    const detail = data?.detail
    const message = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(x => x.msg).join(' · ') : detail?.message
    throw Error(message || 'The backend could not complete this request (' + response.status + ').')
  }
  return data
}
