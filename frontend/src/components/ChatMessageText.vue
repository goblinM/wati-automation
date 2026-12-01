<script setup>
import { computed } from 'vue'
import { messageContent } from '../flow.js'

const props = defineProps({message: {type: Object, required: true}})
const content = computed(() => messageContent(props.message))
</script>

<template>
  <span class="chat-message-text">{{content.before}}<a v-if="content.href" :href="content.href" target="_blank" rel="noopener noreferrer">{{content.label}}</a>{{content.after}}</span>
</template>
