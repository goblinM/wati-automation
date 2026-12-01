<script setup>
defineProps({name:{type:String,required:true},size:{type:Number,default:18}})
const paths={
  spark:'m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3ZM19 15v5m-2.5-2.5h5',
  flow:'M4 3h8v5H4z M12 16h8v5h-8z M8 8v7a3 3 0 0 0 3 3h1 M16 9l3 3-3 3',
  branch:'M7 3v13m10-9v1c0 4-10 2-10 7 M4 19a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M14 4a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  message:'M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2Z',
  question:'M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2Z M10 8a2 2 0 1 1 3 2c-1 .6-1 1-1 2 M12 14h.01',
  team:'M14 20v-2a5 5 0 0 0-10 0v2 M6 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M17 4a3 3 0 0 1 0 6 M17 14a4 4 0 0 1 4 4v2',
  clock:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0 M12 6v6l4 2',
  play:'M7 4l13 8-13 8z',
  layers:'m3 8 9-5 9 5-9 5-9-5Zm0 5 9 5 9-5m-18 5 9 5 9-5',
  chevron:'m9 6 6 6-6 6',down:'m6 9 6 6 6-6',arrow:'M4 12h16m-6-6 6 6-6 6',
  book:'M5 3h13v15H7a2 2 0 0 0 0 4h13 M5 5v15',reset:'M4 5v5h5 M4.5 9a8 8 0 1 1 .5 8',
  code:'m8 7-5 5 5 5m8-10 5 5-5 5m-3-13-2 16',
  check:'m4 12 5 5L20 6',bolt:'m13 2-9 13h7l-1 7 10-13h-7l1-7',
  alert:'m12 3 10 18H2L12 3Zm0 6v5m0 3h.01',user:'M4 21v-2a8 8 0 0 1 16 0v2 M8 7a4 4 0 1 0 8 0 4 4 0 1 0-8 0',
  send:'M3 3l19 9-19 9 4-9-4-9ZM7 12h11',edit:'m14 5 5 5 M4 20l5-1L21 7a2 2 0 0 0-5-5L4 15l-1 6',
  log:'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01',
}
</script>
<template><svg aria-hidden="true" :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path :d="paths[name]"/></svg></template>
