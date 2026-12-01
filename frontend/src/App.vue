<script setup>
import { ref, computed, onMounted } from 'vue'
import Icon from './components/Icon.vue'
import FlowReview from './components/FlowReview.vue'
import Simulator from './components/Simulator.vue'
import BusinessDetails from './components/BusinessDetails.vue'
import {request, words} from './flow.js'

const prompt = ref('')
const resources = ref({})
const revisionResources = ref({})
const showDetails = ref(false)
const build = ref(null)
const busy = ref('')
const error = ref('')
const samples = ref([])
const sampleError = ref('')
const library = ref(true)
const loadingSamples = ref(true)
const sampleName = ref('')
const selected = ref('')
const answer = ref('')
const instructions = ref('')
const editing = ref(false)
const source = ref(null)
const testing = ref(false)
const locked = computed(() => Boolean(busy.value || testing.value))
const selectedSample = computed(() => samples.value.find(s => s.id === selected.value))
const prompts = [
  ['Contact routing', 'When a new contact messages us, ask if they are a buyer or a seller. Send buyers our product page, then connect them with our sales representative. Send sellers our selling guide.'],
  ['Keyword follow-up', 'When a contact sends the keyword DEMO, send a welcome message, wait 10 minutes, then ask which product they want to see.'],
  ['Guide delivery', 'Only when a new contact texts DEMO, send our guide later.'],
]
function cleanResources(fields) {
  return Object.fromEntries(Object.entries(fields)
    .map(([key, value]) => [key, value?.trim()])
    .filter(([, value]) => value))
}
const detailsChanged = computed(() => {
  const current = cleanResources(build.value?.resources || {})
  const edited = cleanResources(revisionResources.value)
  return [...new Set([...Object.keys(current), ...Object.keys(edited)])].some(key => current[key] !== edited[key])
})
function usePrompt(name, example) {
  prompt.value = example
  if (name === 'Contact routing') showDetails.value = true
}
async function getSamples() {
  loadingSamples.value = true
  sampleError.value = ''
  try {
    samples.value = await request('/samples')
    if (!selected.value) selected.value = samples.value.find(s => s.id === 'buyer-seller')?.id || samples.value[0]?.id || ''
  } catch(e) { sampleError.value = e.message }
  finally { loadingSamples.value = false }
}
onMounted(getSamples)
async function update(label,path,body,accept) {
  if (locked.value) return
  busy.value=label
  error.value=''
  try {
    const result=await request(path,body)
    accept?.(result)
    build.value=result
    answer.value=''
    editing.value=false
  } catch(e) { error.value=e.message }
  finally { busy.value='' }
}
function generate() {
  if (!prompt.value.trim()) return
  update('Generating','/flows',{prompt:prompt.value.trim(), resources:cleanResources(resources.value)},() => {
    sampleName.value=''
    source.value=null
    library.value=false
  })
}
function loadSample() {
  const s=selectedSample.value
  if (!s) return
  update('Loading sample','/samples/'+encodeURIComponent(s.id)+'/load',{},result => {
    prompt.value=s.prompt
    resources.value=cleanResources(result.resources || {})
    showDetails.value=false
    sampleName.value=s.name
    library.value=false
    source.value=null
  })
}
function clarify() {
  if (!answer.value.trim() || !build.value?.question) return
  update('Saving answer', '/flows/'+build.value.flow_id+'/clarifications', {
    question_id:build.value.question.question_id,answer:answer.value.trim(),
  })
}
function change(instruction, run=null, updatedResources=null) {
  if (!instruction.trim() || !build.value) return
  const body={base_revision:build.value.revision, instruction:instruction.trim()}
  if (run) body.source_run_id=run.run_id
  if (updatedResources) body.resources=updatedResources
  update('Revising', '/flows/'+build.value.flow_id+'/changes', body, result => {
    if (updatedResources) resources.value=cleanResources(result.resources || {})
    source.value=run
    sampleName.value=''
    instructions.value=''
  })
}
function toggleRevision() {
  revisionResources.value = {...build.value.resources}
  editing.value = !editing.value
}
function reviseDraft() {
  if (!detailsChanged.value && !instructions.value.trim()) return
  const instruction = instructions.value.trim() || 'Update this flow to use the revised business details. Keep the other steps and branches.'
  change(instruction, null, detailsChanged.value ? cleanResources(revisionResources.value) : null)
}
function resume() {
  update('Resuming', '/flows/'+build.value.flow_id+'/resume',{})
}
</script>
<template>
<header class="topbar">
  <div class="top-inner">
    <a class="brand" href="#main" aria-label="Wati automation builder">
      <span class="brand-mark"><i/><i/><i/></span><span>wati</span>
    </a>
    <span class="nav-divider"></span>
    <span class="crumb"><Icon name="layers" :size="15"/> Automations</span>
    <Icon name="chevron" :size="12"/><strong class="current">Builder</strong>
    <span class="safe-mode"><span class="dot"></span>Sandbox</span>
  </div>
</header>
<main id="main" class="shell">
  <div class="page-title">
    <div><h1>Automation builder<span class="accent">.</span></h1><p>Design a conversation, review its steps, and test it as a customer.</p></div>
    <button class="secondary" :aria-expanded="library" aria-controls="sample-library" :disabled="locked" @click="library=!library"><Icon name="book" :size="16"/>Sample library</button>
  </div>
  <section v-show="library" id="sample-library" class="library" aria-label="Sample library">
    <div><h3>Prebuilt samples</h3><p>Load a checked flow for a test run. Generation and revisions require a model connection.</p></div>
    <div class="inline" v-if="samples.length"><select v-model="selected" aria-label="Sample flow" :disabled="locked"><option v-for="s in samples" :key="s.id" :value="s.id">{{ s.name }}</option></select><button class="primary" :disabled="locked" @click="loadSample">Load sample</button></div>
    <div v-else-if="sampleError" role="alert" class="inline">{{sampleError}}<button class="secondary" @click="getSamples">Retry</button></div>
    <span v-else-if="loadingSamples" role="status">Loading samples…</span>
    <span v-else>No samples available.</span>
  </section>
  <section class="panel intent">
    <div class="heading"><span class="icon-box green"><Icon name="spark"/></span><div><h2><label for="prompt">Describe your automation</label></h2></div></div>
    <form @submit.prevent="generate">
      <textarea id="prompt" v-model="prompt" rows="2" :disabled="locked" placeholder="When a new contact messages us, ask if they’re a buyer or seller…" required></textarea>
      <button type="button" class="text-button business-toggle" :aria-expanded="showDetails" aria-controls="business-details" @click="showDetails=!showDetails">
        <Icon name="edit" :size="14"/> Business details<span v-if="Object.keys(cleanResources(resources)).length"> · {{ Object.keys(cleanResources(resources)).length }} set</span>
      </button>
      <div id="business-details" v-if="showDetails">
        <p class="field-note">Set the links and people this automation can use. The builder will ask for missing details when it needs them.</p>
        <BusinessDetails v-model="resources" :disabled="locked"/>
      </div>
      <div class="intent-footer">
        <div class="suggestions"><span>Try a prompt</span><button v-for="[name,example] in prompts" :key="name" type="button" :disabled="locked" @click="usePrompt(name,example)">{{ name }}</button></div>
        <button class="primary generate" :disabled="locked || !prompt.trim()"><Icon name="spark" :size="16"/>{{busy==='Generating' ? 'Generating…' : 'Generate flow'}}</button>
      </div>
    </form>
  </section>
  <p v-if="error" role="alert" class="alert danger">{{error}}</p>
  <p v-if="busy && busy!=='Generating'" role="status" class="loading">{{busy}}…</p>
  <section v-if="build && (build.question || build.answers?.length || build.status==='blocked')" class="panel checkpoint">
    <div v-if="build.answers?.length" class="saved"><Icon name="check" :size="16"/><div><strong>Saved answers</strong><ul><li v-for="item in build.answers" :key="item.question_id"><span v-if="item.text">{{item.text}} </span><b>{{item.answer}}</b></li></ul></div></div>
    <form v-if="build.status==='needs_input' && build.question" @submit.prevent="clarify">
      <h3><label for="clarify">{{build.question.text}}</label></h3>
      <div class="inline stretch"><input id="clarify" v-model="answer" placeholder="Add the missing detail…" required :disabled="locked"/><button class="primary" :disabled="locked || !answer.trim()">Send answer</button></div>
    </form>
    <div v-if="build.status==='blocked'" class="inline wrap">
      <div><strong>Build paused</strong><p>{{build.recovery?.message || words(build.recovery?.reason || 'The model could not finish this flow.')}}</p></div>
      <button v-if="build.recovery?.can_resume" class="secondary" :disabled="locked" @click="resume">Continue building</button>
    </div>
  </section>
  <div class="workbench">
    <FlowReview :build="build" :sample-name="sampleName">
      <div v-if="build?.status==='ready'" class="change">
        <button class="text-button" :disabled="locked" :aria-expanded="editing" @click="toggleRevision"><Icon name="edit" :size="14"/>Request a change</button>
        <form v-if="editing" @submit.prevent="reviseDraft"><label for="instruction">Revision instructions</label>
          <textarea id="instruction" v-model="instructions" rows="2" placeholder="Describe a rule change, or edit the business details below…" :disabled="locked"></textarea>
          <fieldset class="revision-details"><legend>Business details for this revision</legend>
            <BusinessDetails v-model="revisionResources" :disabled="locked"/>
          </fieldset>
          <button class="secondary" :disabled="locked || (!instructions.trim() && !detailsChanged)">Apply change</button>
        </form>
      </div>
    </FlowReview>
    <Simulator :key="build?.flow_id || 'empty'" :build="build" :busy="Boolean(busy)" :source="source" @testing="testing=$event" @change="change"/>
  </div>
</main>
</template>

<style scoped>
.business-toggle { margin: 6px 0; }
.field-note { margin: 4px 0; font-size: 13px; color: var(--muted, #56665f); }
.revision-details { margin: 8px 0; border: 0; padding: 0; min-width: 0; }
.revision-details legend { font-weight: 600; }
</style>
