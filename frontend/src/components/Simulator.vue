<script setup>
import {computed,nextTick,ref,watch} from 'vue'
import Icon from './Icon.vue'
import ChatMessageText from './ChatMessageText.vue'
import {acceptsCustomerReply,acceptsFirstMessage,quickRepliesFor,replayRun,replyToSimulation,sendCustomerMessage,startSimulation,words} from '../flow.js'
const props=defineProps({build:Object,busy:Boolean,source:Object})
const emit=defineEmits(['change','testing'])
const isNew=ref(true), run=ref(null), composer=ref(null)
const speaker=ref('customer'), drafts=ref({customer:'',sales:''})
const draft=computed({
  get:()=>drafts.value[speaker.value],
  set:text=>{drafts.value[speaker.value]=text},
})
const activity=ref(''), error=ref(''), notice=ref(''), fixing=ref(false), option=ref('again'), team=ref('')
const ready=computed(()=>props.build?.status==='ready')
const locked=computed(()=>Boolean(props.busy || activity.value))
const opening=computed(()=>acceptsFirstMessage(run.value))
const handedOff=computed(()=>run.value?.status==='handed_off')
const representative=computed(()=>run.value?.handoff?.assignee || run.value?.handoff?.team || 'Representative')
const acceptsMessage=computed(()=>opening.value || acceptsCustomerReply(run.value))
const quickReplies=computed(()=>quickRepliesFor(run.value))
const openingHint=computed(()=>{
  if (!ready.value) return props.build ? 'Resolve the build before starting a conversation.' : 'Load a sample or generate a ready flow to start a conversation.'
  const trigger=props.build.flow.trigger
  if (trigger.type==='keyword') {
    return (trigger.new_contact_only ? 'As a new contact, send “' : 'Send “') + trigger.keyword + '” to trigger this flow.'
  }
  return 'As a new contact, send any message to start the conversation.'
})
const statusNames={waiting_reply:'Waiting for reply',handed_off:'Handed off',not_triggered:'Not triggered',stopped:'Stopped',completed:'Automation complete'}
const checks=computed(()=>run.value?.trace?.find(e=>e.type==='trigger_check')?.checks || {})
const unmatched=computed(()=>run.value?.trace?.find(e=>e.type==='unmatched_answer'))
const relatedQuestion=computed(()=>{
  if (!unmatched.value) return ''
  const nodes=props.build?.flow?.nodes || []
  const condition=nodes.find(n=>n.id===unmatched.value.node_id)
  const replies=run.value?.replies || []
  const match=[...replies].reverse().find(r=>nodes.some(n=>n.id===r.node_id && n.save_as===condition?.variable))
  return match?.question || replies.at(-1)?.question
})
function resetComposer() {
  speaker.value='customer'
  drafts.value={customer:'',sales:''}
}
function restart() {
  run.value=null
  fixing.value=false
  error.value=''
  notice.value=''
  team.value=''
  option.value='again'
  resetComposer()
}
watch(()=>[props.build?.revision,props.build?.status],restart)
async function perform(label,action) {
  if (locked.value || !ready.value) return
  error.value=''
  notice.value=''
  activity.value=label
  emit('testing',true)
  try { await action() } catch(e) { error.value=e.message }
  finally { activity.value=''; emit('testing',false) }
}
async function send(message = draft.value) {
  if (!ready.value || locked.value || !acceptsMessage.value || !message.trim()) return
  draft.value=message
  await perform('Sending',async()=>{
    run.value=await sendCustomerMessage(props.build,run.value,message,isNew.value,speaker.value)
    if (run.value.status!=='not_triggered') draft.value=''
  })
  await nextTick()
  composer.value?.focus()
}
function retest() {
  if (!props.source) return
  perform('Replaying',async()=>{
    const source=props.source
    isNew.value=source.event.is_new_contact
    fixing.value=false
    resetComposer()
    notice.value=await replayRun(source,event=>startSimulation(props.build,event),replyToSimulation,next=>{
      run.value=next
      if (next.status==='not_triggered') draft.value=source.event.message
    })
  })
}
function applyFallback() {
  if (!unmatched.value || (option.value==='team' && !team.value.trim())) return
  const target=unmatched.value.node_id
  const rule=option.value==='team' ? 'Assign all other answers to the '+team.value.trim()+' team.' : 'Ask one follow-up question to clarify the customer’s answer and save the reply.'
  emit('change','Add a default branch at "'+target+'". '+rule+' Preserve the existing branches and their actions.',run.value)
}
function testLabel(key) { return ({keyword:'Keyword match',new_contact:'New contact'})[key] || words(key) }
function elapsed(s) {
  if (s>0 && s%3600===0) return (s/3600)+' h'
  if (s>0 && s%60===0) return (s/60)+' min'
  return (s || 0)+' s'
}
function version(r) {return r?.revision ?? r?.flow_revision ?? '—'}
function senderName(message) {
  if (message.role==='user' || message.role==='customer') return 'Customer'
  if (message.role==='sales') return message.sender || 'Representative'
  return message.role==='assistant' ? 'Automation' : 'Simulation'
}
</script>
<template>
<section class="panel simulator">
  <div class="module-head"><div class="heading"><span class="icon-box amber"><Icon name="message"/></span><h2>Test as a customer</h2></div><span class="revision-tag" v-if="build?.revision!=null">v{{build.revision}}</span></div>
  <div class="sim-body">
    <details v-if="source" class="original"><summary>Original trial · v{{version(source)}} · {{statusNames[source.status] || source.status}}</summary>
      <div class="original-log"><p v-for="(msg,i) in source.messages" :key="i"><strong>{{senderName(msg)}}</strong> <ChatMessageText :message="msg"/></p><pre>{{JSON.stringify(source.trace,null,2)}}</pre></div>
    </details>
    <div v-if="source && ready" class="retest"><div><strong>Retest revised flow</strong><p>Replay the original inputs on v{{build.revision}}.</p></div><button class="secondary" :disabled="locked" @click="retest">Retest</button></div>
    <div v-if="opening" class="chat-settings">
      <label class="checkbox"><input v-model="isNew" type="checkbox" :disabled="!ready || locked"><span>New contact</span></label>
      <p class="hint">{{openingHint}}</p>
    </div>
    <template v-if="run">
      <div class="run-heading"><span class="status" :class="run.status"><span class="dot"></span>{{statusNames[run.status] || words(run.status)}}</span><button class="text-button" :disabled="locked" @click="restart"><Icon name="reset" :size="14"/>Restart</button></div>
      <div v-if="Object.keys(checks).length" class="check-list">
        <span v-for="(ok,key) in checks" :key="key" :class="{fail:!ok}"><Icon :name="ok?'check':'alert'" :size="13"/>{{testLabel(key)}} · {{ok?'passed':'failed'}}</span>
      </div>
      <p v-if="run.status==='not_triggered'" class="hint">Change the message or contact status, then send again.</p>
      <div class="chats" role="log" aria-label="Simulated conversation">
        <div v-for="(msg,i) in run.messages" :key="i" class="bubble" :class="msg.role"><span class="sender">{{senderName(msg)}}</span><p><ChatMessageText :message="msg"/></p></div>
      </div>
      <fieldset v-if="quickReplies.length" class="quick-replies" :disabled="locked || !ready">
        <legend>Quick replies</legend>
        <div class="quick-reply-actions">
          <button v-for="choice in quickReplies" :key="choice" type="button" @click="send(choice)">{{choice}}</button>
        </div>
      </fieldset>
      <div class="run-meta"><small>Trial v{{version(run)}}</small><small><Icon name="clock" :size="12"/>Virtual time · {{elapsed(run.virtual_seconds)}}</small></div>
      <div v-if="unmatched" class="fallback">
        <strong>Uncovered answer</strong><p v-if="relatedQuestion">{{relatedQuestion}}</p><p>“{{unmatched.answer}}” matched no branch at <code>{{unmatched.node_id}}</code>.</p>
        <button v-if="!fixing" class="secondary" @click="fixing=true" :disabled="locked">Add fallback</button>
        <form v-else @submit.prevent="applyFallback">
          <fieldset :disabled="locked"><legend>Handle other answers</legend><label class="checkbox"><input type="radio" name="fallback-action" v-model="option" value="again">Ask again</label><label class="checkbox"><input type="radio" name="fallback-action" v-model="option" value="team">Assign to team</label></fieldset>
          <template v-if="option==='team'"><label for="fallback-team">Team name</label><input id="fallback-team" v-model="team" required :disabled="locked" placeholder="Support"></template>
          <div class="inline"><button class="primary" :disabled="locked || (option==='team' && !team.trim())">Apply fallback</button><button type="button" class="text-button" :disabled="locked" @click="fixing=false">Cancel</button></div>
        </form>
      </div>
    </template>
    <p v-if="notice" role="status" class="alert info">{{notice}}</p>
    <p v-if="error" role="alert" class="alert danger">{{error}}</p>
    <form v-if="acceptsMessage" class="customer-composer" @submit.prevent="send()">
      <p v-if="run?.status==='completed'" id="completed-chat-hint" class="hint" role="status">
        You can leave follow-up messages in this chat.
      </p>
      <fieldset v-if="handedOff" class="speaker-picker" :disabled="!ready || locked">
        <legend>Send as</legend>
        <div>
          <label><input v-model="speaker" name="chat-speaker" type="radio" value="customer">Customer</label>
          <label><input v-model="speaker" name="chat-speaker" type="radio" value="sales">{{representative}}<small v-if="run.handoff?.assignee && run.handoff.team"> · {{run.handoff.team}}</small></label>
        </div>
      </fieldset>
      <label for="customer-message">{{speaker==='sales' ? 'Representative message' : 'Customer message'}}</label>
      <div class="inline stretch">
        <input id="customer-message" ref="composer" v-model="draft" :disabled="!ready || locked"
               :aria-describedby="run?.status==='completed' ? 'completed-chat-hint' : undefined" placeholder="Type a message…" required>
        <button class="primary" :disabled="!ready || locked || !draft.trim()"><Icon name="send" :size="14"/>{{activity==='Sending'?'Sending…':'Send'}}</button>
      </div>
    </form>
    <details v-if="run" class="trace"><summary>Execution trace <small>{{run.trace?.length || 0}} events</small></summary><ol><li v-for="(e,i) in run.trace" :key="i"><strong>{{words(e.type)}}</strong><small v-if="e.node_id"> · {{e.node_id}}</small><pre>{{JSON.stringify(e,null,2)}}</pre></li></ol></details>
  </div>
</section>
</template>
