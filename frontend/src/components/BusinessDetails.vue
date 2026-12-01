<script setup>
const props = defineProps({
  modelValue: {type: Object, required: true},
  disabled: Boolean,
})
const emit = defineEmits(['update:modelValue'])

const fields = [
  {key: 'product_url', label: 'Product page URL', type: 'url', placeholder: 'https://company.com/products'},
  {key: 'seller_guide_url', label: 'Seller guide URL', type: 'url', placeholder: 'https://company.com/selling-guide'},
  {key: 'sales_team', label: 'Sales team', type: 'text', placeholder: 'e.g. Retail Sales'},
  {key: 'sales_rep', label: 'Sales representative', type: 'text', placeholder: 'e.g. Alex Chen'},
]

function setField(key, value) {
  emit('update:modelValue', {...props.modelValue, [key]: value})
}
</script>

<template>
  <div class="business-fields">
    <label v-for="field in fields" :key="field.key">
      {{ field.label }}
      <input :type="field.type" :value="modelValue[field.key] || ''" :placeholder="field.placeholder"
        :pattern="field.type === 'url' ? '[Hh][Tt][Tt][Pp][Ss]?://.+' : undefined"
        :disabled="disabled" autocomplete="off" @input="setField(field.key, $event.target.value)">
    </label>
  </div>
</template>

<style scoped>
.business-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; margin: 12px 0; }
.business-fields label { display: grid; gap: 4px; font-size: 13px; font-weight: 600; }
.business-fields input { width: 100%; min-width: 0; font-weight: 400; }
@media (max-width: 640px) { .business-fields { grid-template-columns: 1fr; } }
</style>
