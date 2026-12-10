// @vitest-environment jsdom
import { expect, it } from 'vitest';
import { mount } from '@vue/test-utils';
import ResearchDashboard from './ResearchDashboard.vue';

it('shows duplicate and revision receipts on completed jobs', () => {
  const wrapper = mount(ResearchDashboard, {
    props: {
      jobs: [
        {
          id: 'j-1', url: 'https://example.com/guide', binder: 'fieldwork',
          state: 'completed', progress: 100,
          result: { duplicate: true, uid: 'web:abc', source_revision: 'def456', vault_layer: 'shared', licence: 'unknown', file: '/vault/guide.md' },
        },
        {
          id: 'j-2', url: 'https://example.com/other', binder: 'fieldwork',
          state: 'completed', progress: 100,
          result: { duplicate: false, source_revision: 'a1b2c3d4e5f6', vault_layer: 'user', licence: 'CC-BY-4.0' },
        },
      ],
      gaps: [],
    },
  });
  const text = wrapper.text();
  expect(text).toContain('Duplicate — already saved');
  expect(text).toContain('Shared vault');
  expect(text).toContain('Licence unknown');
  expect(text).toContain('Revision a1b2c3d4e5f6');
  expect(text).toContain('Personal vault');
  expect(text).toContain('Licence: CC-BY-4.0');
  wrapper.unmount();
});
