import assert from 'node:assert/strict'
import test from 'node:test'
import {replayRun,triggerChecks} from '../src/flow.js'

test('composite trigger review shows both constraints', () => {
  assert.deepEqual(triggerChecks({type:'keyword', keyword:'DEMO', new_contact_only:true}).map(c=>c.key), ['new_contact','keyword'])
})
const event={message:'Hi',is_new_contact:true}
const source={event, replies:[{node_id:'role',question:'Buyer or seller?',answer:'not sure'}]}
function paused(text) { return {run_id:'new',status:'waiting_reply',current_question:{node_id:'role', text}} }
test('replay starts a fresh run and submits the historical answer once', async () => {
  const snapshots=[]
  await replayRun(source,async input=>{assert.equal(input,event);return paused('Buyer or seller?')},async(id,answer)=>{
    assert.equal(id,'new');assert.equal(answer,'not sure');return {run_id:'new',status:'completed'}
  }, value=>snapshots.push(value))
  assert.deepEqual(snapshots.map(s=>s.status),['waiting_reply','completed'])
})
test('changed question pauses with the fresh snapshot and preserves the original', async () => {
  let snapshot
  const reason=await replayRun(source,async()=>paused('Which department?'),()=>assert.fail('Unexpected reply'),s=>{snapshot=s})
  assert.match(reason,/question changed/)
  assert.equal(snapshot.status,'waiting_reply')
  assert.equal(source.replies[0].answer,'not sure')
})

test('replay reports a first message that no longer meets the trigger', async () => {
  const run = {run_id:'new', status:'not_triggered'}
  const reason = await replayRun(source, async () => run, () => assert.fail('Unexpected reply'), actual => assert.equal(actual, run))
  assert.match(reason, /did not trigger/)
})
test('replay reports unused answers if the new revision finishes early', async () => {
  const reason = await replayRun(source, async () => ({run_id:'new', status:'completed'}), () => assert.fail('Unexpected reply'), () => {})
  assert.match(reason, /1 saved reply left/)
})

test('replay leaves saved question answers unsent when a revised flow hands off early', async () => {
  const handedOff = {run_id:'new', status:'handed_off', handoff:{team:'Sales', assignee:'Ada'}}
  const reason = await replayRun(source, async () => handedOff, () => assert.fail('Unexpected human chat message'), snapshot => {
    assert.equal(snapshot, handedOff)
  })
  assert.match(reason, /handed off.*1 saved reply left/)
})
