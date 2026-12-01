<script setup>
import {ref, computed,watch} from 'vue'
import Icon from './Icon.vue'
import {nodeName,nodeText,nodeIcon,triggerChecks,words} from '../flow.js'
const props=defineProps({build:Object,sampleName:String})
const tab=ref('Steps')
const flow=computed(()=>props.build?.flow)
const nodes=computed(()=>Array.isArray(flow.value?.nodes)?flow.value.nodes.filter(n=>n && typeof n==='object'):[])
const edges=computed(()=>Array.isArray(flow.value?.edges)?flow.value.edges.filter(e=>e && typeof e==='object'):[])
const stale=computed(()=>(Boolean(flow.value) || props.build?.checked_input_version!=null) && props.build.checked_input_version!==props.build.input_version)
const validationSummary=computed(()=>{
  const issues=props.build?.issues || []
  const errors=issues.filter(issue=>issue.severity==='error').length
  const warnings=issues.filter(issue=>issue.severity==='warning').length
  const counts=[
    errors && `${errors} ${errors===1?'error':'errors'}`,
    warnings && `${warnings} ${warnings===1?'warning':'warnings'}`,
  ].filter(Boolean).join(', ')
  if (stale.value) return {text: counts ? 'Needs recheck · Last check had '+counts : 'Needs recheck', tone:'warning'}
  return {text:counts || 'No issues', tone:errors?'error':warnings?'warning':'ok'}
})
const checks=computed(()=>triggerChecks(flow.value?.trigger))
const statuses={ready:'Ready to test',blocked:'Build paused',needs_input:'Needs input'}
const status=computed(()=>statuses[props.build?.status] || 'No draft')
function connectsToPrevious(node, index) {
  if (index===0) return flow.value?.entry===node.id
  return edges.value.some(edge => edge.from===nodes.value[index-1].id && edge.to===node.id)
}
function destination(id) {
  const n=nodes.value.find(n=>n.id===id)
  return n ? nodeName(n.type)+' · '+id : String(id || 'Missing target')
}
watch(()=>props.build?.flow_id,()=>{tab.value='Steps'})
</script>
<template>
<section class="panel review">
  <div class="module-head"><div class="heading"><span class="icon-box violet"><Icon name="flow"/></span><h2>Flow review</h2></div><span class="status" :class="build?.status"><span class="dot"></span>{{status}}</span></div>
  <details v-if="build && (flow || build.issues?.length)" :key="build.flow_id" class="review-disclosure">
    <summary>
      <Icon name="chevron" :size="14" class="disclosure-chevron"/>
      <strong>Review details</strong>
      <span class="validation-count" :data-tone="validationSummary.tone">{{validationSummary.text}}</span>
    </summary>
    <div class="review-info">
      <p v-if="stale" class="stale-note">These results describe the previous inputs. The latest details still need a check.</p>
      <section v-if="build.explanation"><h3>In plain English</h3><p class="explanation">{{Array.isArray(build.explanation)?build.explanation.join('\n'):build.explanation}}</p></section>
      <section><h3>Validation</h3>
        <ul v-if="build.issues?.length" class="issues"><li v-for="(x,i) in build.issues" :key="i" :class="x.severity"><Icon name="alert" :size="15"/><div><strong>{{words(x.severity)}} · {{x.code}}<span v-if="x.node_id"> · {{x.node_id}}</span></strong><p>{{x.message}}</p></div></li></ul>
        <p v-else class="ok"><Icon name="check" :size="15"/>{{stale?'The previous check reported no issues.':'No issues reported for this revision.'}}</p>
      </section>
      <slot/>
    </div>
  </details>
  <div class="tabs" role="group" aria-label="Flow review views"><button v-for="[name,icon] in [['Steps','flow'],['JSON','code'],['Build log','log']]" :key="name" :aria-pressed="tab===name" :class="{active:tab===name}" @click="tab=name"><Icon :name="icon" :size="14"/>{{name}}</button></div>
  <div v-if="tab==='Steps'">
    <div v-if="!flow" class="canvas empty-state">
      <div class="flow-illustration" aria-hidden="true"><div class="mini-node"><Icon name="bolt" :size="21"/></div><i></i><div class="mini-node purple"><Icon name="branch" :size="21"/></div><i></i><div class="mini-node blue"><Icon name="message" :size="20"/></div></div>
      <h3>{{build?.status==='needs_input' ? 'Waiting for your details' : 'Your flow will appear here'}}</h3><p>{{build?.status==='needs_input' ? 'Answer the question above to continue building.' : 'Generate a flow or load a sample to inspect its steps.'}}</p>
    </div>
    <div v-else class="canvas populated">
      <div class="revision"><span>{{sampleName ? 'Prebuilt sample · '+sampleName : 'Flow draft'}}</span><strong>v{{build.revision}}</strong><span v-if="stale" class="flag">Needs recheck</span></div>
      <div class="flow-step"><div class="step-icon trigger"><Icon name="bolt"/></div><div><span class="step-type">Trigger</span><h3>Incoming customer message</h3><div class="chips"><span v-for="(c,i) in checks" :key="c.key"><small v-if="i">AND</small>{{c.label}}</span></div><small v-if="flow.entry">Start at {{flow.entry}}</small></div></div>
      <div v-for="(n,i) in nodes" :key="i" class="flow-step" :class="{connected:connectsToPrevious(n,i), flagged:build.question?.node_id===n.id || build.issues?.some(x=>x.node_id===n.id && x.severity==='error')}">
        <div class="step-icon" :class="n.type"><Icon :name="nodeIcon(n.type)"/></div>
        <div class="step-content"><span class="step-type">{{nodeName(n.type)}}</span><code class="node-id">{{n.id}}</code><h3>{{nodeText(n)}}</h3>
          <p v-if="n.link" class="link-text">{{n.link}}</p>
          <small v-if="n.save_as">Save reply as <code>{{n.save_as}}</code></small>
          <ul v-if="edges.some(e=>e.from===n.id)" class="routes">
            <li v-for="(e,j) in edges.filter(e=>e.from===n.id)" :key="j">
              <strong v-if="n.type==='condition'">{{e.default ? 'Otherwise' : e.equals}}</strong><Icon name="arrow" :size="12"/><span>{{destination(e.to)}}</span>
            </li>
          </ul>
          <small v-else>End of automation</small>
        </div>
      </div>
    </div>
  </div>
  <div v-else-if="tab==='JSON'" class="technical"><pre v-if="flow">{{JSON.stringify(flow,null,2)}}</pre><p v-else>Flow JSON is available after a candidate is checked.</p></div>
  <div v-else class="technical"><p v-if="!build?.events?.length">{{sampleName?'This sample was loaded without a model call.':'Build events appear when the agent starts working.'}}</p>
    <ol v-else class="events"><li v-for="(event,i) in build.events" :key="event.seq || i"><strong>{{event.tool || event.type || event.action || 'Build event'}}</strong><span v-if="event.revision"> · v{{event.revision}}</span><pre>{{JSON.stringify(event,null,2)}}</pre></li></ol>
  </div>
</section>
</template>

<style scoped>
.review-disclosure{margin:0 19px 4px;border:1px solid var(--line);border-radius:8px;min-width:0}
.review-disclosure summary{display:flex;align-items:center;gap:6px;min-height:40px;padding:8px 11px;border-radius:7px;font-size:13px}
.review-disclosure summary::-webkit-details-marker{display:none}
.review-disclosure[open] .disclosure-chevron{transform:rotate(90deg)}
.disclosure-chevron{flex:none;color:var(--muted)}
.validation-count{margin-left:auto;text-align:right;font-size:12px;font-weight:550;color:#396d51}
.validation-count[data-tone="warning"],.stale-note{color:#795c27}
.validation-count[data-tone="error"]{color:#923e35}
.review-info{border-top:1px solid var(--line);padding:13px}
.stale-note{font-size:12px;margin-bottom:10px}
@media(max-width:690px){.review-disclosure{margin-inline:15px}.review-disclosure summary{min-height:44px}}
</style>
