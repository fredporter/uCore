// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { createRouter, createMemoryHistory } from 'vue-router';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import AutomationPanel from './AutomationPanel.vue';
import { useWorkflowStore } from '../../../stores/workflow';

beforeEach(() => { localStorage.clear(); setActivePinia(createPinia()); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it('shows line diagnostics and cannot run an invalid recipe', async () => {
  const wf = useWorkflowStore();
  wf.recipeDiagnostics = [{ line: 3, code: 'undeclared_variable', message: 'Variable $NOPE is not declared' }];
  wf.recipeReview = null;
  vi.spyOn(wf, 'fetchWorkflowDefinitions').mockResolvedValue();
  vi.spyOn(wf, 'fetchWorkflowRuns').mockResolvedValue();
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [] }))));
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: AutomationPanel }] });
  await router.push('/');
  await router.isReady();
  const wrapper = mount(AutomationPanel, { global: { plugins: [router], stubs: { CodeEditorCore: true } } });
  await flushPromises();
  expect(wrapper.text()).toContain('Line 3');
  expect(wrapper.text()).not.toContain('Save & run once');
  wrapper.unmount();
});

it('reviews resolved inputs, steps and output before running', async () => {
  const wf = useWorkflowStore();
  wf.recipeReview = { name: 'Preview incoming document', version: '1', version_hash: 'a'.repeat(64), inputs: { FILE: 'inbox.item' }, outputs: { PREVIEW: 'inbox.preview' }, steps: [{ type: 'skill', skill_id: 'inbox_validate', params: {}, into: 'VALIDATED' }, { type: 'skill', skill_id: 'inbox_preview', params: {}, into: 'PREVIEW' }] };
  vi.spyOn(wf, 'fetchWorkflowDefinitions').mockResolvedValue();
  vi.spyOn(wf, 'fetchWorkflowRuns').mockResolvedValue();
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [] }))));
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: AutomationPanel }] });
  await router.push('/');
  await router.isReady();
  const wrapper = mount(AutomationPanel, { global: { plugins: [router], stubs: { CodeEditorCore: true } } });
  await flushPromises();
  expect(wrapper.text()).toContain('inbox_validate');
  expect(wrapper.text()).toContain('Save & run once');
  wrapper.unmount();
});
